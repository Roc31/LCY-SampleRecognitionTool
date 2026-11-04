"""Qwen 视觉模型适配器（OpenAI兼容SDK）。与研究字段解耦：

- build_messages：构造 system + user（样本ID、字典JSON、输出schema、无边界图、有边界图）
- request_once：执行一次请求（超时、不重试）
- request_with_retry：429/暂时性5xx指数退避最多2次；401/403立即停；超时不自动重发
- parse_response：提取JSON文本并本地解析（不依赖服务端严格json_schema）

密钥只在函数参数中传递，绝不写日志；不记录 Authorization。
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

from .dictionary import load_dictionary, load_prompt, load_schema
from .logging_setup import get_logger

logger = get_logger()


SELFCHECK_TEXT = "T归实例，O只目录；角色分槽；坐标0..999；未知值null；证据不足标candidate；不要生成哈希或人工状态。"


def build_messages(sample_id, clean_data_url, boundary_data_url, pack_id=None, stage="combined", upstream=None):
    dictionary=load_dictionary(pack_id)
    compact={k:dictionary.raw[k] for k in ('rules','objects','types','attributes','relations_visual','compatible_t','compatibility_notes')}
    # The frozen source snapshot/link register stays on disk; unnecessary source columns are omitted from requests.
    for key in ('objects','types','attributes'):
        compact[key]=[{k:v for k,v in t.items() if k not in ('source','parent_id','rule')} for t in compact[key]]
    instructions={
      'combined':'一次完成实例、属性和参与关系。',
      'instances':'本次仅识别实例与属性。relations必须为空数组，保留可定位语境。不要预判关系。',
      'relations':'基于上一阶段实例识别关系。必须原样保留已有objects及context_evidence，不能改号或改字段；如关系需要遗漏对象，可追加新ID和记录并说明。两图仍须重新观察，不能仅凭词表推关系。'
    }[stage]
    text=f"样本ID：{sample_id}\n阶段：{instructions}\n机器字典："+json.dumps(compact,ensure_ascii=False,separators=(',',':'))
    text+='\n输出Schema：'+json.dumps(dictionary.schema,ensure_ascii=False,separators=(',',':'))
    if upstream is not None:text+='\n上一阶段原始实例快照：'+json.dumps(upstream,ensure_ascii=False,separators=(',',':'))
    return [{'role':'system','content':dictionary.prompt+'\n'+SELFCHECK_TEXT},
      {'role':'user','content':[{'type':'text','text':text},
      {'type':'text','text':'图1，无边界，形态颜色及整幅0..999坐标基准'},
      {'type':'image_url','image_url':{'url':clean_data_url}},
      {'type':'text','text':'图2，黄色目标边界，覆盖色不得当建筑颜色；核对同一视点'},
      {'type':'image_url','image_url':{'url':boundary_data_url}}]}]


@dataclass
class RequestResult:
    ok: bool
    data: dict | None = None            # 解析后的JSON对象
    raw_text: str | None = None         # 模型原始文本
    error_class: str | None = None      # auth_401/auth_403/rate_429/server_5xx/timeout/network/bad_json/truncated/other
    error_detail: str | None = None
    response_model: str | None = None
    request_id: str | None = None
    usage: dict | None = None
    finish_reason: str | None = None
    latency_ms: int = 0
    retries: int = 0
    attempts_detail: list[dict] = field(default_factory=list)


def _classify_http(status: int) -> str:
    if status == 401:
        return "auth_401"
    if status == 403:
        return "auth_403"
    if status == 402:
        return "billing"
    if status == 429:
        return "rate_429"
    if 500 <= status < 600:
        return "server_5xx"
    return "other"


def _extract_json(text: str) -> tuple[dict | None, str | None]:
    """解析模型文本为JSON对象。优先直接解析；失败时做一次无额外调用的解析诊断
    （去Markdown围栏、截取首个{到末个}），仍失败则报bad_json。"""
    t = text.strip()
    try:
        obj = json.loads(t)
        return (obj if isinstance(obj, dict) else None), None
    except Exception:
        pass
    # 诊断性修复（记录在案，不额外调用API）：去围栏 + 括号范围截取
    t2 = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.MULTILINE).strip()
    i, j = t2.find("{"), t2.rfind("}")
    if i >= 0 and j > i:
        try:
            obj = json.loads(t2[i:j + 1])
            if isinstance(obj, dict):
                return obj, "经一次记录在案的格式修复后解析成功（去围栏/截取）"
        except Exception:
            pass
    return None, "模型输出不是可解析的JSON对象"


def request_once(api_key: str, base_url: str, model: str, messages: list[dict],
                 temperature: float, max_tokens: int, timeout_sec: int) -> RequestResult:
    from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI

    client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout_sec, max_retries=0)
    t0 = time.monotonic()
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=False,
            response_format={"type": "json_object"},
            extra_body={"enable_thinking": False},
        )
    except APITimeoutError:
        return RequestResult(ok=False, error_class="timeout",
                             error_detail="请求超时：服务端可能已产生费用，结果未知；未自动重发",
                             latency_ms=int((time.monotonic() - t0) * 1000))
    except APIConnectionError as e:
        return RequestResult(ok=False, error_class="network",
                             error_detail=f"网络连接失败：{type(e).__name__}",
                             latency_ms=int((time.monotonic() - t0) * 1000))
    except APIStatusError as e:
        cls = _classify_http(e.status_code)
        from .security import redact
        body=getattr(e,'body',None)
        problem=body.get('error',body) if isinstance(body,dict) else {}
        code=str(problem.get('code') or '')[:100] if isinstance(problem,dict) else ''
        message=redact(str(problem.get('message') or '')[:800]) if isinstance(problem,dict) else ''
        details=(code+' '+message).lower()
        if any(t in details for t in ('insufficient_quota','insufficient_balance','arrearage','payment required','余额不足','欠费','额度耗尽')):
            cls='billing'
        suffix=(f'；供应商代码：{redact(code)}' if code else '')+(f'；{message}' if message else '')
        return RequestResult(ok=False, error_class=cls,
                             error_detail=f"HTTP {e.status_code}：{_explain(e.status_code)}{suffix}",
                             latency_ms=int((time.monotonic() - t0) * 1000))
    except Exception as e:  # 兜底，绝不输出请求体/密钥
        return RequestResult(ok=False, error_class="other",
                             error_detail=f"{type(e).__name__}（详情已脱敏）",
                             latency_ms=int((time.monotonic() - t0) * 1000))

    latency = int((time.monotonic() - t0) * 1000)
    choice = resp.choices[0] if resp.choices else None
    text = choice.message.content if choice and choice.message else None
    finish = getattr(choice, "finish_reason", None) if choice else None
    usage = resp.usage.model_dump() if getattr(resp, "usage", None) else None
    result = RequestResult(
        ok=False, raw_text=text,
        response_model=getattr(resp, "model", None),
        request_id=getattr(resp, "id", None),
        usage=usage, finish_reason=finish, latency_ms=latency,
    )
    if finish == "length":
        result.error_class = "truncated"
        result.error_detail = "输出被max_tokens截断（finish_reason=length），标失败/待重跑，不把截断JSON补括号当有效"
        return result
    if not text:
        result.error_class = "other"
        result.error_detail = "响应无文本内容"
        return result
    obj, note = _extract_json(text)
    if obj is None:
        result.error_class = "bad_json"
        result.error_detail = note
        return result
    result.ok = True
    result.data = obj
    if note:
        result.attempts_detail.append({"note": note})
    return result


def _explain(status: int) -> str:
    return {
        401: "鉴权失败（401）。请检查Key是否正确、是否属于当前所选平台入口；不同平台/地域的Key不能混用，本工具不会自动更换入口或模型。",
        402: "供应商拒绝计费，请检查余额或额度；已停止剩余队列。",
        403: "供应商拒绝访问（403），可能涉及权限或账户额度；请结合供应商代码核查，本工具不会自动更换模型、地域或Key。",
        429: "请求受限（429）。将按指数退避最多重试2次。",
    }.get(status, "请求被拒绝")


def request_with_retry(api_key: str, base_url: str, model: str, messages: list[dict],
                       temperature: float, max_tokens: int, timeout_sec: int,
                       max_retries: int = 2) -> RequestResult:
    """429与暂时性5xx指数退避，最多2次；401/403不重试；超时不自动重发（费用未知）。"""
    attempt = 0
    while True:
        r = request_once(api_key, base_url, model, messages, temperature, max_tokens, timeout_sec)
        r.retries = attempt
        r.attempts_detail.append({"attempt": attempt + 1, "ok": r.ok,
                                  "error_class": r.error_class})
        if r.ok or r.error_class not in ("rate_429", "server_5xx") or attempt >= max_retries:
            return r
        wait = 2 ** attempt * 2
        logger.info("请求%s，%d秒后第%d次重试", r.error_class, wait, attempt + 2)
        time.sleep(wait)
        attempt += 1


def test_connection(api_key: str, base_url: str, model: str, timeout_sec: int = 60) -> RequestResult:
    """最小收费连接测试（由用户显式触发）。"""
    messages = [{"role": "user", "content": "只回复JSON：{\"ok\":true}"}]
    return request_once(api_key, base_url, model, messages, 0.0, 32, timeout_sec)
