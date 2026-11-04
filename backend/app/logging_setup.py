"""中文日志：文件 + 控制台，全部经脱敏过滤器。"""
from __future__ import annotations

import logging

from .paths import LOGS_DIR, ensure_results_dirs
from .security import redact


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = ()
        return True


def get_logger(name: str = "sample_tool") -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    ensure_results_dirs()
    fh = logging.FileHandler(LOGS_DIR / "tool.log", encoding="utf-8")
    ch = logging.StreamHandler()
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    for h in (fh, ch):
        h.setFormatter(fmt)
        h.addFilter(RedactFilter())
        logger.addHandler(h)
    return logger
