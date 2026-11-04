"""项目路径约定。

工具自包含：images / data / rules 均在工具程序目录内，
整个 工具程序/ 文件夹拷贝到任何电脑即可运行（数据路径以相对工具目录存储）。

- PyInstaller frozen 模式：exe 位于工具程序根目录，或 desktop/<应用名>/ 下。
- 输入只读，输出统一写入 data。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    _EXE = Path(sys.executable).resolve()
    TOOL_DIR = _EXE.parents[2] if _EXE.parent.parent.name == "desktop" else _EXE.parent
    _BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", _EXE.parent))
else:
    # 工具程序/backend/app/paths.py -> 工具程序
    TOOL_DIR = Path(__file__).resolve().parents[2]
    _BUNDLE_DIR = TOOL_DIR

RESEARCH_ROOT = TOOL_DIR.parent  # F:\ING\2026论文思路再探讨\样本识别（仅作字典回退）

# 允许用环境变量覆盖运行结果目录（测试用）
RESULTS_DIR = Path(os.environ.get("SAMPLE_TOOL_RESULTS_DIR", TOOL_DIR / "data"))

IMAGES_DIR = TOOL_DIR / "images"
DEFAULT_CLEAN_DIR = IMAGES_DIR / "clean"
DEFAULT_BOUNDARY_DIR = IMAGES_DIR / "boundary"

# 字典与清单：优先工具目录内副本（自包含，随工具分发）；缺失时回退研究目录原件
_LOCAL_RULES = TOOL_DIR / "rules"
import json
ACTIVE_PACK_ID = json.loads((_LOCAL_RULES / "active_pack.json").read_text("utf-8"))["pack_id"]
DICT_DIR = _LOCAL_RULES / "packs" / ACTIVE_PACK_ID
DICTIONARY_PATH = DICT_DIR / "dictionary.json"
SCHEMA_PATH = DICT_DIR / "output.schema.json"
PROMPT_PATH = DICT_DIR / "prompt.txt"


def _first_existing(*candidates: Path) -> Path:
    for c in candidates:
        if c.exists():
            return c
    return candidates[0]


MOCK_DRAFT_PATH = _first_existing(
    _LOCAL_RULES / "三样本试识别记录.json",
    RESEARCH_ROOT / "03_试识别与复核" / "三样本试识别记录.json")
MANIFEST_PATH = _first_existing(
    _LOCAL_RULES / "正式样本清单.json",
    RESEARCH_ROOT / "06_样本管理" / "正式样本清单.json")

DB_PATH = RESULTS_DIR / "project.sqlite"
RUNS_DIR = RESULTS_DIR / "runs"
REVIEWS_DIR = RESULTS_DIR / "reviews"
EXPORTS_DIR = RESULTS_DIR / "exports"
LOGS_DIR = RESULTS_DIR / "logs"

DEFAULT_BASE_URL = "https://maas.qianwenaiapi.com/compatible-mode/v1"
LEGACY_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
DEFAULT_MODEL = "qwen3.7-plus"

_OLD_LAYOUT = {"01_样本图片": "images", "07_运行结果": "data", "字典与清单": "rules",
               "无边界样本图": "clean", "有界面边界样本图": "boundary"}


def to_stored(p) -> str:
    """入库路径：位于工具目录内则存相对路径（可随文件夹整体拷贝），否则存绝对路径。"""
    p = Path(p)
    try:
        return p.resolve().relative_to(TOOL_DIR.resolve()).as_posix()
    except (ValueError, OSError):
        return str(p)


def from_stored(s) -> Path:
    """读取入库路径：相对路径按工具目录解析；旧绝对路径不存在时按目录标记自愈重定位。"""
    p = Path(str(s))
    if p.is_absolute() and p.exists():
        return p
    parts = p.parts
    for marker in ("01_样本图片", "07_运行结果", "字典与清单", "images", "data", "rules"):
        if marker in parts:
            relocated = [_OLD_LAYOUT.get(part, part) for part in parts[parts.index(marker):]]
            cand = TOOL_DIR.joinpath(*relocated)
            if cand.exists():
                return cand
    return p if p.is_absolute() else TOOL_DIR / p


def frontend_dist() -> Path:
    """前端构建产物目录：frozen 模式从 PyInstaller 捆绑目录读取。"""
    if getattr(sys, "frozen", False):
        return _BUNDLE_DIR / "frontend_dist"
    return TOOL_DIR / "frontend" / "dist"


def ensure_results_dirs() -> None:
    for d in (RESULTS_DIR, RUNS_DIR, REVIEWS_DIR, EXPORTS_DIR, LOGS_DIR):
        d.mkdir(parents=True, exist_ok=True)
