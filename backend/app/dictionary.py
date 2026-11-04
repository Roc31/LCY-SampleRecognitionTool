"""机器字典 / 输出 schema / 识别提示词 / 样本清单的只读加载与索引。

程序以机器 JSON 为规范来源，不从 xlsx 猜结构；清单缺失时仍可运行。
"""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import paths


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


class Dictionary:
    """OTARV 机器字典索引。"""

    def __init__(self, raw: dict[str, Any], sha256: str) -> None:
        self.raw = raw
        self.sha256 = sha256
        self.version = raw.get("dictionary_version", "unknown")
        self.objects: dict[str, dict] = {o["id"]: o for o in raw.get("objects", [])}
        self.types: dict[str, dict] = {t["id"]: t for t in raw.get("types", [])}
        self.attributes: dict[str, dict] = {a["id"]: a for a in raw.get("attributes", [])}
        self.rv: dict[str, dict] = {r["id"]: r for r in raw.get("relations_visual", [])}
        self.compatible = raw.get("compatible_t", {})
        self.primary_o_by_t = {t['id']:t.get('o_id') for t in raw.get('types',[])}

    def identities(self, t_id):
        return [t_id, self.compatible[t_id]] if t_id in self.compatible else ([t_id] if t_id else [])

    def typical_attributes(self, t_id):
        return {a for tid in self.identities(t_id) for a in self.types.get(tid, {}).get("typical_a_ids", [])}


def verify_pack(pack_id=None):
    pack_id = pack_id or paths.ACTIVE_PACK_ID
    if Path(pack_id).name != pack_id or pack_id in (".", ".."):
        raise ValueError("非法规则包编号")
    folder = paths.TOOL_DIR / "rules/packs" / pack_id
    manifest = json.loads((folder / "manifest.json").read_text("utf-8"))
    for name, expected in manifest["files"].items():
        if Path(name).name != name or sha256_file(folder / name) != expected:
            raise ValueError(f"冻结规则包文件被修改：{name}；请恢复原包或生成新版本")
    return folder, manifest


@lru_cache(maxsize=8)
def load_dictionary(pack_id=None) -> Dictionary:
    folder, manifest = verify_pack(pack_id)
    text = (folder / "dictionary.json").read_text(encoding="utf-8")
    d = Dictionary(json.loads(text), sha256_text(text))
    d.manifest = manifest
    d.policy = json.loads((folder / "policy.json").read_text("utf-8"))
    d.pack_sha256 = sha256_file(folder / "manifest.json")
    d.schema = json.loads((folder / "output.schema.json").read_text("utf-8"))
    d.schema_sha256 = sha256_text((folder / "output.schema.json").read_text("utf-8"))
    d.prompt = (folder / "prompt.txt").read_text("utf-8")
    return d


@lru_cache(maxsize=1)
def load_schema() -> tuple[dict[str, Any], str]:
    text = paths.SCHEMA_PATH.read_text(encoding="utf-8")
    return json.loads(text), sha256_text(text)


@lru_cache(maxsize=1)
def load_prompt() -> tuple[str, str]:
    """提取 system 提示词正文（'你是' 开始的部分）。"""
    text = paths.PROMPT_PATH.read_text(encoding="utf-8")
    body = text
    marker = "\n你是"
    idx = text.find(marker)
    if idx >= 0:
        body = text[idx + 1:].strip()
    # 去掉文件尾部的分隔符
    body = body.strip().strip("-").strip()
    return body, sha256_text(text)


@lru_cache(maxsize=1)
def load_manifest() -> dict[str, Any] | None:
    p = paths.MANIFEST_PATH
    if not p.exists():
        return None
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    raw["_sha256"] = sha256_file(p)
    raw["_by_id"] = {e.get("sample_id"): e for e in raw.get("entries", []) if e.get("sample_id")}
    return raw
