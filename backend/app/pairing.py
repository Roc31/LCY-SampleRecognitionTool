"""双目录配对扫描：按文件主名严格配对，绝不按排序位置猜配对。

- 样本ID正则：^s数字_u数字_字母$（如 s1_u1_a），大小写不敏感但冲突算重复。
- 非 PNG、命名不合规文件忽略（不计为图片）。
- 缺图/同名重复/尺寸不同/无法解码 -> errors，缺图与重复样本不进 pairs。
- 与正式样本清单交叉核对：不在清单 -> in_manifest=False（归档样本不混入默认队列）。
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from PIL import Image

from . import paths
from .db import get_db, utc_now
from .dictionary import load_manifest, sha256_file
from .security import registry

SAMPLE_ID_RE = re.compile(r"^s\d+_u\d+_[A-Za-z]$")


def _index_dir(d: Path, errors: list[dict]) -> dict[str, Path]:
    """目录下 样本ID -> 图片路径；同名多文件记 duplicate 错误。"""
    out: dict[str, Path] = {}
    if not d.is_dir():
        errors.append({"sample_id": None, "kind": "missing_clean",
                       "detail": f"目录不存在：{d}", "files": []})
        return out
    seen: dict[str, list[str]] = {}
    for f in sorted(d.iterdir()):
        if not f.is_file() or f.suffix.lower() != ".png":
            continue
        stem = f.stem
        if not SAMPLE_ID_RE.match(stem):
            continue
        key = stem.lower()
        seen.setdefault(key, []).append(str(f))
    for key, files in seen.items():
        if len(files) > 1:
            errors.append({"sample_id": key, "kind": "duplicate",
                           "detail": "同一样本ID存在多个文件，需人工处理，未纳入配对", "files": files})
        else:
            out[key] = Path(files[0])
    return out


def _probe(p: Path) -> tuple[tuple[int, int] | None, str | None]:
    """返回 (尺寸, sha256)；无法解码返回 (None, None)。"""
    try:
        with Image.open(p) as im:
            im.verify()
        with Image.open(p) as im:
            size = im.size
        return size, sha256_file(p)
    except Exception:
        return None, None


def scan_pairs(clean_dir: Path, boundary_dir: Path) -> dict[str, Any]:
    errors: list[dict] = []
    clean = _index_dir(clean_dir, errors)
    if clean and not boundary_dir.is_dir():
        errors.append({"sample_id": None, "kind": "missing_boundary",
                       "detail": f"目录不存在：{boundary_dir}", "files": []})
    boundary = _index_dir(boundary_dir, errors) if boundary_dir.is_dir() else {}

    manifest = load_manifest()
    by_id: dict[str, Any] = manifest.get("_by_id", {}) if manifest else {}

    all_ids = sorted(set(clean) | set(boundary))
    pairs: list[dict] = []
    db = get_db()
    for sid in all_ids:
        c, b = clean.get(sid), boundary.get(sid)
        if c is None:
            errors.append({"sample_id": sid, "kind": "missing_clean",
                           "detail": "缺少无边界图，已阻止进入识别队列", "files": [str(b)]})
            continue
        if b is None:
            errors.append({"sample_id": sid, "kind": "missing_boundary",
                           "detail": "缺少有边界图，已阻止进入识别队列", "files": [str(c)]})
            continue
        csize, csha = _probe(c)
        bsize, bsha = _probe(b)
        if csize is None or bsize is None:
            errors.append({"sample_id": sid, "kind": "undecodable",
                           "detail": "图片无法解码，已阻止进入识别队列",
                           "files": [str(c), str(b)]})
            continue
        entry = by_id.get(sid)
        in_manifest = entry is not None
        if not in_manifest:
            errors.append({"sample_id": sid, "kind": "not_in_manifest",
                           "detail": "不在正式样本清单中（可能为归档样本），不混入默认队列",
                           "files": [str(c), str(b)]})
        size_mismatch = csize != bsize
        if size_mismatch:
            errors.append({"sample_id": sid, "kind": "size_mismatch",
                           "detail": f"双图尺寸不同：无边界{csize} / 有边界{bsize}，请人工核对",
                           "files": [str(c), str(b)]})
        if size_mismatch:
            db.execute("DELETE FROM image_pair WHERE sample_id=?", (sid,))
            continue
        c_stored, b_stored = paths.to_stored(c), paths.to_stored(b)
        clean_id = f"img_{hashlib.sha1(c_stored.encode()).hexdigest()[:12]}_c"
        boundary_id = f"img_{hashlib.sha1(b_stored.encode()).hexdigest()[:12]}_b"
        registry.register(clean_id, c)
        registry.register(boundary_id, b)
        db.execute(
            "INSERT INTO image_pair(sample_id,clean_path,boundary_path,clean_sha256,boundary_sha256,"
            "clean_width,clean_height,boundary_width,boundary_height) VALUES(?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(sample_id) DO UPDATE SET clean_path=excluded.clean_path,"
            " boundary_path=excluded.boundary_path, clean_sha256=excluded.clean_sha256,"
            " boundary_sha256=excluded.boundary_sha256, clean_width=excluded.clean_width,"
            " clean_height=excluded.clean_height, boundary_width=excluded.boundary_width,"
            " boundary_height=excluded.boundary_height",
            (sid, c_stored, b_stored, csha, bsha, csize[0], csize[1], bsize[0], bsize[1]),
        )
        db.execute(
            "INSERT INTO sample(sample_id,scene_id,building_name,in_manifest,updated_at)"
            " VALUES(?,?,?,?,?) ON CONFLICT(sample_id) DO UPDATE SET scene_id=excluded.scene_id,"
            " building_name=excluded.building_name, in_manifest=excluded.in_manifest,"
            " updated_at=excluded.updated_at",
            (sid, entry.get("scene_id") if entry else None,
             (entry.get("targets") or [{}])[0].get("buildingName") if entry else None,
             1 if in_manifest else 0, utc_now()),
        )
        pairs.append({
            "sample_id": sid,
            "clean_image_id": clean_id,
            "boundary_image_id": boundary_id,
            "clean_path": c_stored, "boundary_path": b_stored,
            "clean_size": list(csize), "boundary_size": list(bsize),
            "clean_sha256": csha, "boundary_sha256": bsha,
            "in_manifest": in_manifest,
            "scene_id": entry.get("scene_id") if entry else None,
            "building_name": (entry.get("targets") or [{}])[0].get("buildingName") if entry else None,
            "status": "paired",
        })
    db.audit("pairs_scan", {"clean_dir": str(clean_dir), "boundary_dir": str(boundary_dir),
                            "pairs": len(pairs), "errors": len(errors)})
    return {"pairs": pairs, "errors": errors, "scanned_at": utc_now(), "total_pairs": len(pairs)}
