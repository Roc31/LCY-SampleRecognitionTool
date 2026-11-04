"""导出图片：把复核/模型标注渲染到样本图上（PIL）。

- 坐标约定与前端一致：0–999 归一化，像素 = v/999*W。
- 配色与前端 coords.ts 完全一致：colorForOId / relColorForOId 的 Python 复刻。
- 关系线：最近边锚点 + 正交（水平/垂直）折线，虚线，尊重人工 waypoints；
  已观察的R4-4序列画方向箭头；≥3 参与者或 V 类汇成节点圆圈并避让标注框。
- 中文标签：优先微软雅黑（Windows 自带），逐级回退。
"""
from __future__ import annotations

import colorsys
import json
import math
import time
import uuid
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from .db import get_db, utc_now
from .document import project
from .dictionary import load_dictionary
from .paths import EXPORTS_DIR, ensure_results_dirs, from_stored

NORM_MAX = 999

# ---------------------------------------------------------------- 配色（与前端 coords.ts 一致）

def _js_hash(text: str) -> int:
    h = 0
    for ch in text:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return h


def _hsl_to_rgb(h: float, s: float, l: float) -> tuple[int, int, int]:
    r, g, b = colorsys.hls_to_rgb((h % 360) / 360.0, l / 100.0, s / 100.0)
    return round(r * 255), round(g * 255), round(b * 255)


def color_for_oid(o_id: str | None) -> tuple[int, int, int]:
    if not o_id:
        return (0x8A, 0x8A, 0x8A)
    digits = "".join(c for c in o_id if c.isdigit())
    hue = (int(digits) * 137.508) % 360 if digits else _js_hash(o_id) % 360
    return _hsl_to_rgb(hue, 62, 42)


def rel_color_for_oid(o_id: str | None) -> tuple[int, int, int]:
    if not o_id:
        return (0x55, 0x55, 0x55)
    return color_for_oid(o_id)


# ---------------------------------------------------------------- 字体

_FONT_CANDIDATES = [
    "C:/Windows/Fonts/msyh.ttc",      # 微软雅黑
    "C:/Windows/Fonts/msyh.ttf",
    "C:/Windows/Fonts/simhei.ttf",    # 黑体
    "C:/Windows/Fonts/simsun.ttc",    # 宋体
    "C:/Windows/Fonts/arial.ttf",
]


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in _FONT_CANDIDATES:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                continue
    return ImageFont.load_default()


# ---------------------------------------------------------------- 几何

def _px(v: float, size: int) -> float:
    return v / NORM_MAX * size


def _box_px(region: list[float], w: int, h: int) -> tuple[float, float, float, float]:
    return (_px(region[0], w), _px(region[1], h), _px(region[2], w), _px(region[3], h))


def _edge_anchors(box: tuple[float, float, float, float]) -> list[tuple[float, float, str]]:
    x1, y1, x2, y2 = box
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    return [(cx, y1, "top"), (cx, y2, "bottom"), (x1, cy, "left"), (x2, cy, "right")]


def _nearest_anchors(a: tuple, b: tuple) -> tuple[tuple[float, float, str], tuple[float, float, str]]:
    best = None
    for ea in _edge_anchors(a):
        for eb in _edge_anchors(b):
            d = abs(ea[0] - eb[0]) + abs(ea[1] - eb[1])
            if best is None or d < best[0]:
                best = (d, ea, eb)
    return best[1], best[2]


def _ortho_path(pa: tuple[float, float, str], pb: tuple[float, float, str]) -> list[tuple[float, float]]:
    """正交路由：从锚点 pa 到 pb，只含水平/垂直线段。垂直边=top/bottom（沿x出），水平边=left/right。"""
    ax, ay, adir = pa
    bx, by, bdir = pb
    a_vert = adir in ("top", "bottom")   # 从水平边出发 → 先走垂直
    b_vert = bdir in ("top", "bottom")
    if a_vert and b_vert:
        my = (ay + by) / 2
        return [(ax, ay), (ax, my), (bx, my), (bx, by)]
    if not a_vert and not b_vert:
        mx = (ax + bx) / 2
        return [(ax, ay), (mx, ay), (mx, by), (bx, by)]
    if a_vert:  # 先垂直后水平
        return [(ax, ay), (ax, by), (bx, by)]
    return [(ax, ay), (bx, ay), (bx, by)]


def _dir_vector(edge: str) -> tuple[float, float]:
    return {"top": (0, -1), "bottom": (0, 1), "left": (-1, 0), "right": (1, 0)}[edge]


def _point_in_any_box(x: float, y: float, boxes: list[tuple], margin: float) -> bool:
    for (x1, y1, x2, y2) in boxes:
        if x1 - margin <= x <= x2 + margin and y1 - margin <= y <= y2 + margin:
            return True
    return False


def _place_node(centers: list[tuple[float, float]], boxes: list[tuple], w: int, h: int,
                radius: float) -> tuple[float, float]:
    """节点圆圈避让所有标注框：质心出发，按递增环采样候选点。"""
    cx = sum(p[0] for p in centers) / len(centers)
    cy = sum(p[1] for p in centers) / len(centers)
    margin = radius + 6
    if not _point_in_any_box(cx, cy, boxes, margin):
        return cx, cy
    step = max(24.0, radius * 2)
    best = None
    for ring in range(1, 12):
        r = ring * step
        for k in range(16):
            ang = k * math.pi / 8
            nx, ny = cx + r * math.cos(ang), cy + r * math.sin(ang)
            if not (margin <= nx <= w - margin and margin <= ny <= h - margin):
                continue
            if _point_in_any_box(nx, ny, boxes, margin):
                continue
            d = (nx - cx) ** 2 + (ny - cy) ** 2
            if best is None or d < best[0]:
                best = (d, nx, ny)
        if best:
            return best[1], best[2]
    return cx, cy  # 实在找不到空位，放质心


# ---------------------------------------------------------------- 绘制辅助

def _dashed_line(draw: ImageDraw.ImageDraw, p1: tuple[float, float], p2: tuple[float, float],
                 fill: tuple, width: int, dash: float = 10.0, gap: float = 6.0) -> None:
    x1, y1 = p1
    x2, y2 = p2
    length = math.hypot(x2 - x1, y2 - y1)
    if length <= 0:
        return
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    pos = 0.0
    while pos < length:
        end = min(pos + dash, length)
        draw.line([(x1 + ux * pos, y1 + uy * pos), (x1 + ux * end, y1 + uy * end)],
                  fill=fill, width=width)
        pos = end + gap


def _dashed_polyline(draw: ImageDraw.ImageDraw, pts: list[tuple[float, float]],
                     fill: tuple, width: int) -> None:
    for i in range(len(pts) - 1):
        _dashed_line(draw, pts[i], pts[i + 1], fill, width)


def _arrow_head(draw: ImageDraw.ImageDraw, tip: tuple[float, float], edge: str,
                fill: tuple, size: float) -> None:
    dx, dy = _dir_vector(edge)
    bx, by = tip[0] - dx * size, tip[1] - dy * size
    px, py = -dy, dx  # 垂直方向
    draw.polygon([tip, (bx + px * size * 0.5, by + py * size * 0.5),
                  (bx - px * size * 0.5, by - py * size * 0.5)], fill=fill)


def _label(draw: ImageDraw.ImageDraw, xy: tuple[float, float], text: str,
           font: ImageFont.ImageFont, color: tuple, img_w: int) -> None:
    x, y = xy
    bbox = draw.textbbox((x, y), text, font=font)
    pad = 3
    # 背景条，提升可读性
    draw.rectangle([bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad],
                   fill=(255, 255, 255, 220), outline=color, width=1)
    draw.text((x, y), text, font=font, fill=color)


# ---------------------------------------------------------------- 数据装载

def _load_items(sid: str, version: str) -> tuple[dict | None, str]:
    """返回 (工作文档, 数据出处说明)。reviewed=复核版（含草稿）优先，回退最新模型结果。"""
    db = get_db()
    if version == "reviewed":
        row = db.query_one("SELECT items_json, draft, revision FROM review_revision WHERE sample_id=?", (sid,))
        if row:
            return project(json.loads(row["items_json"])), f"review_revision:{row['revision']}" + ("(草稿)" if row["draft"] else "")
    row = db.query_one(
        "SELECT model_response_json, version_id FROM response_version WHERE sample_id=? ORDER BY version_id DESC",
        (sid,))
    if row:
        mr = json.loads(row["model_response_json"])
        items = {"sample_id": sid, "roi_notes": mr.get("roi_notes", ""),
                 "roi_polygons": mr.get("roi_polygons", []),
                 "objects": mr.get("objects", []), "relations": mr.get("relations", [])}
        return project({**mr,**items}), f"response_version:{row['version_id']}"
    return None, ""


# ---------------------------------------------------------------- 主渲染

def render_sample_image(sid: str, base: str, options: dict,
                        version: str = "reviewed") -> tuple[Image.Image, str]:
    """渲染一个样本的标注图。返回 (PIL图像, 数据出处)。找不到数据/图片抛 LookupError。"""
    db = get_db()
    pair = db.query_one("SELECT clean_path, boundary_path FROM image_pair WHERE sample_id=?", (sid,))
    if not pair:
        raise LookupError("无配对图片记录，请先扫描配对")
    rel_path = pair["clean_path"] if base == "clean" else pair["boundary_path"]
    img_path = from_stored(rel_path)
    if not img_path or not img_path.is_file():
        raise LookupError(f"底图文件缺失：{rel_path}")
    items, source = _load_items(sid, version)
    if not items:
        raise LookupError("无识别结果或复核记录")

    img = Image.open(img_path).convert("RGBA")
    w, h = img.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    lw = max(2, round(w / 700))               # 线宽
    font = _font(max(13, w // 70))

    object_numbers = {o.get("instance_id"): i for i, o in enumerate(items.get("objects", []), 1)}
    objects = [o for o in items.get("objects", []) if not o.get("deleted")]
    relations = [r for r in items.get("relations", []) if not r.get("deleted")]
    focus_id = options.get("relation_id") if options.get("relations") else None
    if focus_id:
        relations = [r for r in relations if r.get("relation_instance_id") == focus_id]
        if not relations:
            raise LookupError(f"关系 {focus_id} 不在本样本中")
    obj_by_id = {o.get("instance_id"): o for o in objects}

    def obj_regions_px(o: dict) -> list[tuple]:
        return [_box_px(r, w, h) for r in o.get("regions", [])]

    # 研究边界线（roi_polygons：[[x,y],...] 0-999）
    if options.get("boundary_lines"):
        for poly in items.get("roi_polygons", []) or []:
            pts = [(_px(p[0], w), _px(p[1], h)) for p in poly]
            if len(pts) >= 2:
                draw.line(pts + [pts[0]], fill=(30, 90, 200, 255), width=lw + 1)

    # 空间包络：低透明虚线轮廓
    if options.get("envelopes"):
        for o in objects:
            if o.get("granularity") != "spatial_envelope":
                continue
            color = color_for_oid(o.get("primary_t_id"))
            for box in obj_regions_px(o):
                x1, y1, x2, y2 = box
                _dashed_polyline(draw, [(x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1)],
                                 color + (170,), lw)

    # 对象框（single/collection）
    if options.get("boxes"):
        for o in objects:
            if o.get("granularity") == "spatial_envelope" and options.get("envelopes"):
                continue  # 已由包络层绘制
            color = color_for_oid(o.get("primary_t_id"))
            for box in obj_regions_px(o):
                dash = o.get("granularity") == "spatial_envelope"
                x1, y1, x2, y2 = box
                if dash:
                    _dashed_polyline(draw, [(x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1)],
                                     color + (255,), lw)
                else:
                    draw.rectangle(box, outline=color + (255,), width=lw)

    # 名称标签
    if options.get("labels"):
        for o in objects:
            regions = obj_regions_px(o)
            if not regions:
                continue
            color = color_for_oid(o.get("primary_t_id"))
            x1, y1 = regions[0][0], regions[0][1]
            name = (o.get("short_name") or "").strip() or o.get("observed_name") or "未命名对象"
            text = f"[{object_numbers[o.get('instance_id')]:02d}] {name[:12]}"
            ly = max(2, y1 - font.size - 8)
            _label(draw, (x1, ly), text, font, color + (255,), w)

    # 关系线
    if options.get("relations"):
        all_boxes = [b for o in objects for b in obj_regions_px(o)]
        for rel in relations:
            parts = [obj_by_id.get(p) for p in rel.get("participants", [])]
            parts = [p for p in parts if p and p.get("regions")]
            if not parts:
                continue
            src_oid = parts[0].get("primary_t_id")
            color = ((192, 37, 69) if focus_id else rel_color_for_oid(src_oid)) + (255,)
            rv = rel.get("rv_id", "")
            node_mode = len(parts) >= 3 or rv.startswith("V")
            waypoints = [(_px(p[0], w), _px(p[1], h)) for p in rel.get("waypoints", []) or []]

            if not node_mode and len(parts) == 2:
                b1, b2 = obj_regions_px(parts[0])[0], obj_regions_px(parts[1])[0]
                pa, pb = _nearest_anchors(b1, b2)
                if waypoints:
                    pts = [(pa[0], pa[1])] + waypoints + [(pb[0], pb[1])]
                else:
                    pts = _ortho_path(pa, pb)
                if focus_id:
                    draw.line(pts, fill=(255, 255, 255, 255), width=lw * 5)
                    draw.line(pts, fill=color, width=lw * 2)
                else:
                    _dashed_polyline(draw, pts, color, lw + 1)
                if rv == "R4-4" and rel.get("status") == "observed":  # 顺序由角色order派生
                    _arrow_head(draw, (pb[0], pb[1]), pb[2], color, lw * 5)
            else:
                centers = []
                for p in parts:
                    b = obj_regions_px(p)[0]
                    centers.append(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
                radius = max(9.0, w / 150.0)
                nx, ny = _place_node(centers, all_boxes, w, h, radius)
                for p in parts:
                    b = obj_regions_px(p)[0]
                    # 从该框最近锚点正交连到节点
                    best = None
                    for ea in _edge_anchors(b):
                        d = abs(ea[0] - nx) + abs(ea[1] - ny)
                        if best is None or d < best[0]:
                            best = (d, ea)
                    pa = best[1]
                    node_anchor = (nx, ny, "top" if pa[1] > ny else "bottom")
                    pts = _ortho_path(pa, node_anchor)
                    if focus_id:
                        draw.line(pts, fill=(255, 255, 255, 255), width=lw * 5)
                        draw.line(pts, fill=color, width=lw * 2)
                    else:
                        _dashed_polyline(draw, pts, color, lw + 1)
                draw.ellipse([nx - radius, ny - radius, nx + radius, ny + radius],
                             outline=color, width=lw, fill=(255, 255, 255, 200))
                small = _font(max(11, int(radius * 0.9)))
                tb = draw.textbbox((0, 0), rv, font=small)
                draw.text((nx - (tb[2] - tb[0]) / 2, ny - (tb[3] - tb[1]) / 2 - tb[1]),
                          rv, font=small, fill=color)

        if focus_id:
            badge_font = _font(max(13, w // 85))
            badge_r = max(11, w // 115)
            for index, pid in enumerate(relations[0].get("participants", []), 1):
                part = obj_by_id.get(pid)
                if not part or not part.get("regions"):
                    continue
                x1, y1, x2, y2 = obj_regions_px(part)[0]
                draw.rectangle((x1, y1, x2, y2), outline=(255, 255, 255, 255), width=lw * 4)
                draw.rectangle((x1, y1, x2, y2), outline=(192, 37, 69, 255), width=lw * 2)
                draw.ellipse((x1-badge_r-2, y1-badge_r-2, x1+badge_r+2, y1+badge_r+2), fill=(255, 255, 255, 255))
                draw.ellipse((x1-badge_r, y1-badge_r, x1+badge_r, y1+badge_r), fill=(192, 37, 69, 255))
                label = str(index)
                box = draw.textbbox((0, 0), label, font=badge_font)
                draw.text((x1-(box[2]-box[0])/2, y1-(box[3]-box[1])/2-box[1]),
                          label, font=badge_font, fill=(255, 255, 255, 255))

    out = Image.alpha_composite(img, overlay).convert("RGB")
    return out, source


# ---------------------------------------------------------------- 批量导出

def create_image_export(sample_ids: list[str], base: str, version: str,
                        options: dict, output_root: Path | None = None) -> dict:
    ensure_results_dirs()
    if base not in ("clean", "boundary"):
        raise ValueError("base 必须是 clean 或 boundary")
    if version not in ("reviewed", "raw"):
        raise ValueError("version 必须是 reviewed 或 raw")
    export_id = "export_img_" + time.strftime("%Y%m%d_%H%M%S", time.gmtime()) + "_" + uuid.uuid4().hex[:4]
    root = output_root if output_root is not None else EXPORTS_DIR
    if not root.is_dir():
        raise ValueError("导出目录不存在，请重新选择")
    out_dir = root / export_id
    out_dir.mkdir(parents=True, exist_ok=False)

    files: list[str] = []
    skipped: list[dict] = []
    sources: dict[str, str] = {}
    for sid in sample_ids:
        try:
            img, source = render_sample_image(sid, base, options, version)
        except LookupError as e:
            skipped.append({"sample_id": sid, "reason": str(e)})
            continue
        except Exception as e:  # 渲染异常不拖垮整批
            skipped.append({"sample_id": sid, "reason": f"渲染失败：{type(e).__name__} {e}"})
            continue
        fp = out_dir / f"{sid}.png"
        img.save(fp, "PNG")
        files.append(str(fp))
        sources[sid] = source

    if not files:
        raise ValueError("所选样本均无法导出图片：" + "；".join(s["sample_id"] for s in skipped[:3]))

    meta = {"export_id": export_id, "created_at_utc": utc_now(),
            "producer": "LCY的样本识别器", "kind": "annotated_images",
            "base": base, "version": version, "options": options,
            "data_source": sources, "files": files, "skipped": skipped}
    (out_dir / "image_export_manifest.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    db = get_db()
    db.execute("INSERT INTO export_record(export_id,version,formats_json,files_json,created_at)"
               " VALUES(?,?,?,?,?)",
               (export_id, f"images/{base}/{version}", json.dumps([k for k, v in options.items() if v]),
                json.dumps(files, ensure_ascii=False), utc_now()))
    db.audit("export_images", {"export_id": export_id, "count": len(files), "skipped": len(skipped)})
    return {"export_id": export_id, "dir": str(out_dir), "files": files, "skipped": skipped}
