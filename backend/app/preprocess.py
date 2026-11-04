"""双图预处理：两图必须保持同一像素坐标系。

- mode=original：原图发送（默认）。
- mode=long_edge：两图按同一缩放因子等比缩至长边 long_edge（以较大长边为基准），
  用临时副本，不改写原图。
- 记录原始与发送尺寸、编码格式、缩放参数；坐标始终归一到整幅图0–999，与缩放无关。
"""
from __future__ import annotations

import base64
import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image


@dataclass
class PreparedImage:
    data_url: str
    orig_size: tuple[int, int]
    sent_size: tuple[int, int]
    scale: float          # sent / orig（两图相同）
    format: str           # 发送编码格式
    params: dict          # 记录用预处理参数


def _to_data_url(im: Image.Image, fmt: str = "PNG") -> tuple[str, int]:
    buf = io.BytesIO()
    im.save(buf, format=fmt)
    b = buf.getvalue()
    mime = "image/png" if fmt == "PNG" else "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(b).decode("ascii"), len(b)


def prepare_pair(clean_path: Path, boundary_path: Path,
                 mode: str = "original", long_edge: int = 2560,
                 max_bytes: int = 9 * 1024 * 1024) -> tuple[PreparedImage, PreparedImage]:
    """读取双图并返回可发送的 data URL。两图使用同一缩放因子。"""
    im_c = Image.open(clean_path).convert("RGB")
    im_b = Image.open(boundary_path).convert("RGB")
    wc, hc = im_c.size
    wb, hb = im_b.size

    if im_c.size != im_b.size:
        raise ValueError("双图尺寸不同，未发送请求")
    scale = 1.0
    if mode == "long_edge":
        longest = max(wc, hc, wb, hb)
        if longest > long_edge:
            scale = long_edge / longest  # 两图同一因子，保持同一坐标系

    def resize(im: Image.Image) -> Image.Image:
        if scale >= 1.0:
            return im
        w, h = im.size
        return im.resize((max(1, round(w * scale)), max(1, round(h * scale))),
                         Image.LANCZOS)

    sc, sb = resize(im_c), resize(im_b)

    def encode(im: Image.Image) -> tuple[str, int, str]:
        url, n = _to_data_url(im, "PNG")
        if n > max_bytes:  # 超限时降为JPEG并明确记录
            url, n = _to_data_url(im, "JPEG")
            return url, n, "JPEG"
        return url, n, "PNG"

    url_c, n_c, fmt_c = encode(sc)
    url_b, n_b, fmt_b = encode(sb)

    common = {"mode": mode, "long_edge": long_edge if mode == "long_edge" else None,
              "scale": round(scale, 6)}
    pc = PreparedImage(url_c, (wc, hc), sc.size, scale, fmt_c,
                       {**common, "bytes": n_c, "format": fmt_c})
    pb = PreparedImage(url_b, (wb, hb), sb.size, scale, fmt_b,
                       {**common, "bytes": n_b, "format": fmt_b})
    return pc, pb
