"""模型输出的自动修复层（仅用于识别流水线，不用于人工提交）。

背景：qwen 视觉模型有几类高频、语义无歧义的偏差——
1. 坐标把 1000 当作右/下边界（规则是 0–999）；
2. 无内容的说明文本写成 null（Schema要求空字符串）；
3. 属性观察状态为 NV/UNK/NA 时仍给出数值（未测不能填 0）。

这些偏差修复方向唯一、不改变识别语义，因此在验证前自动修复，
每一项修复都记入 repairs 清单并作为警告随结果保存，raw 原件不动。
不改编号、分类、数量、角色或证据事实；空证据仍由语义校验拦截。
只对唯一末条关系的完整根层错位作待核恢复，并补无引用的缺失空容器；其他缺失不猜。
只规范完整合法框的1000端点；其他越界、浮点及退化框保留，不强行裁切。
"""
from __future__ import annotations

import copy
from typing import Any

COORD_MIN, COORD_MAX = 0, 999
NORMALIZER_VERSION = "4.2.4-format-r3"


def _preserve_annotation(owner: dict, field: str, target: str, path: str, repairs: list[str]) -> None:
    """Keep model commentary as commentary, never execute its suggested reclassification."""
    if field not in owner or not isinstance(owner[field], str):
        return
    if owner.get(target) is not None and not isinstance(owner.get(target), str):
        return
    text=owner.pop(field)
    owner[target]=((owner.get(target) or '')+'\n模型补充说明（待核）：'+text).strip()
    repairs.append(f'待核格式恢复：{path}/{field} 原文移入{target}，未执行注释中的改判')


def _recover_displaced_relation(repaired: dict, repairs: list[str]) -> None:
    fields=('statement','status','checks','attributes','review_reason','correspondences')
    relations=repaired.get('relations')
    if not isinstance(relations,list) or not relations or not all(isinstance(r,dict) for r in relations):
        return
    missing=[r for r in relations if any(k not in r for k in fields)]
    last=relations[-1]
    # Only one incomplete final record with a complete, unambiguous root spill.
    if len(missing)!=1 or missing[0] is not last:
        return
    keys=[k for k in fields if k not in last]
    if len(keys)<4 or 'statement' not in keys or not all(k in repaired for k in keys):
        return
    # A stray context list is safe to discard only when explicitly empty.
    if 'context_evidence_ids' in last and last['context_evidence_ids']!=[]:
        return
    for k in keys:
        last[k]=repaired.pop(k)
    if 'evidence' in repaired and isinstance(repaired['evidence'],str) and isinstance(last.get('evidence',''),str):
        extra=repaired.pop('evidence')
        if extra and extra!=last.get('evidence'):
            last['evidence']=(last.get('evidence','')+'\n'+extra).strip()
    last.pop('context_evidence_ids',None)
    # These empty containers add no participants, facts or evidence.
    if 'context_evidence' not in repaired and all(not role.get('context_evidence_ids') for r in relations for role in r.get('roles',[]) if isinstance(role,dict)):
        repaired['context_evidence']=[]
    if 'issues' not in repaired:
        repaired['issues']=[]
    repairs.append(f"待核格式恢复：末条关系{last.get('relation_instance_id','?')}唯一缺失字段从根层归位；缺失空容器补[]，未改变角色和判断")


def _blank_text(owner: dict, fields: tuple[str, ...], path: str, repairs: list[str]) -> None:
    """仅把已存在的空说明规范为无内容文本，绝不补写任何事实。"""
    for field in fields:
        if field in owner and owner[field] is None:
            owner[field] = ""
            repairs.append(f"{path}/{field}: null 已规范为空字符串（未补充内容）")


def _fix_regions(obj: dict, iid: str, repairs: list[str]) -> None:
    boxes = obj.get("regions")
    if not isinstance(boxes, list):
        return
    # Only the common 1000 endpoint convention is safe to normalize.
    # Preserve unknown scales, negative and degenerate boxes for human correction.
    for i, box in enumerate(boxes):
        if not (isinstance(box, list) and len(box) == 4):
            continue
        if all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 1000 for v in box):
            normalized = [999 if v == 1000 else v for v in box]
            if normalized != box and normalized[0] < normalized[2] and normalized[1] < normalized[3]:
                boxes[i] = normalized
                repairs.append(f"{iid}: 定位框 {box} 已规范为 {normalized}（1000端点约定）")


def _fix_attribute_values(owner: dict, iid: str, repairs: list[str]) -> None:
    for a in owner.get("attributes") or []:
        if not isinstance(a, dict):
            continue
        _blank_text(a, ("evidence",), f"{iid}/attributes/{a.get('a_id', '?')}", repairs)
        if a.get("observation_status") in ("NV", "UNK", "NA") and a.get("value") is not None:
            repairs.append(
                f"{iid}: 属性 {a.get('a_id')} 状态为{a.get('observation_status')}，"
                f"原值 {str(a.get('value'))[:30]!r} 已置为 null（未测不填数值）")
            a["value"] = None


def repair_model_output(data: Any) -> tuple[Any, list[str]]:
    """返回 (修复后的深拷贝, 修复清单)。非 dict 输入原样返回。"""
    if not isinstance(data, dict):
        return data, []
    repaired = copy.deepcopy(data)
    repairs: list[str] = []
    _recover_displaced_relation(repaired, repairs)
    _blank_text(repaired, ("roi_notes",), "response", repairs)
    for obj in repaired.get("objects") or []:
        if not isinstance(obj, dict):
            continue
        iid = str(obj.get("instance_id") or "?")
        _preserve_annotation(obj,'review_reason_updated','review_reason',iid,repairs)
        if obj.get('granularity') in ('single','spatial_envelope','collection') and 'collection' in obj and obj['collection'] is None:
            obj['collection']={'count':None,'lower_bound':None,'unit':'','evidence':'','member_ids':[]}
            if obj['granularity']=='collection':
                repairs.append(f'待核格式恢复：{iid}/collection 空集合容器已恢复，成员数量与依据未知，未补造成员')
            else:
                repairs.append(f'{iid}/collection: 非集合实例的null集合容器规范为空对象，未补数量或成员')
        _blank_text(obj, ("extent_note", "evidence", "material_appearance_note", "review_reason"), iid, repairs)
        if isinstance(obj.get("collection"), dict):
            _blank_text(obj["collection"], ("unit", "evidence"), f"{iid}/collection", repairs)
        _fix_regions(obj, iid, repairs)
        _fix_attribute_values(obj, iid, repairs)
    for rel in repaired.get("relations") or []:
        if not isinstance(rel, dict):
            continue
        rid = str(rel.get("relation_instance_id") or "?")
        # A redundant echo of status is harmless, but disagreement is not guessed away.
        if rel.get("status") in ("observed", "candidate") and rel.get("observed") == rel["status"]:
            value = rel.pop("observed")
            repairs.append(f"{rid}/observed: 移除与status完全相同的重复字段 {value!r}（原响应保留）")
        _blank_text(rel, ("statement", "evidence", "review_reason"), rid, repairs)
        _fix_attribute_values(rel, rid, repairs)
        for role in rel.get("roles") or []:
            if not isinstance(role, dict):
                continue
            role_path = f"{rid}/roles/{role.get('role_id', '?')}"
            _blank_text(role, ("evidence",), role_path, repairs)
            for member in role.get("members") or []:
                if isinstance(member, dict):
                    _preserve_annotation(member,'note','evidence',f"{role_path}/{member.get('instance_id','?')}",repairs)
                    _blank_text(member, ("evidence",), f"{role_path}/{member.get('instance_id', '?')}", repairs)
        for group in ("checks", "correspondences"):
            for i, item in enumerate(rel.get(group) or []):
                if isinstance(item, dict):
                    _blank_text(item, ("evidence",), f"{rid}/{group}/{i}", repairs)
    for ctx in repaired.get("context_evidence") or []:
        if isinstance(ctx, dict):
            _fix_regions(ctx,str(ctx.get('evidence_id','?')),repairs)
            _blank_text(ctx, ("description", "position"), str(ctx.get("evidence_id", "?")), repairs)
    return repaired, repairs
