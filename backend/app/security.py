"""密钥：可选择 Windows DPAPI 加密记住或仅会话内使用；不进入业务数据库、日志或导出。"""
from __future__ import annotations

import os
import re
import threading
from pathlib import Path

_KEY_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"Bearer\s+\S+", re.IGNORECASE),
]


def redact(text: object) -> str:
    """把字符串中疑似密钥的内容替换为 ***。"""
    s = str(text)
    for pat in _KEY_PATTERNS:
        s = pat.sub("***", s)
    return s


class CredentialStore:
    """进程内密钥保管。线程安全。只暴露 configured/source，不暴露内容。"""

    def __init__(self, vault_path: Path | None = None) -> None:
        self._lock = threading.Lock()
        self._ui_key: str | None = None
        from .paths import RESULTS_DIR
        self._vault_path = vault_path or RESULTS_DIR / "private" / "credential.dpapi"
        self._loaded = False
        self._remembered = False
        self._error: str | None = None

    def set_ui_key(self, key: str | None, remember: bool = False) -> None:
        from .vault import save_key
        value = key.strip() if key and key.strip() else None
        with self._lock:
            if value and remember:
                save_key(self._vault_path, value)
            else:
                self._vault_path.unlink(missing_ok=True)
            self._ui_key = value
            self._loaded = True
            self._remembered = bool(value and remember)
            self._error = None

    def resolve(self) -> tuple[str | None, str | None]:
        """返回 (key, source)。优先界面输入，其次 QIANWEN_API_KEY，再 DASHSCOPE_API_KEY。"""
        with self._lock:
            if not self._loaded:
                from .vault import load_key
                try:
                    self._ui_key = load_key(self._vault_path)
                    self._remembered = bool(self._ui_key)
                except Exception:
                    self._error = "已保存密钥无法解密，请重新输入（可能更换了 Windows 账户）"
                self._loaded = True
            if self._ui_key:
                return self._ui_key, "windows_encrypted" if self._remembered else "ui"
        env_q = os.environ.get("QIANWEN_API_KEY", "").strip()
        if env_q:
            return env_q, "env:QIANWEN_API_KEY"
        env_d = os.environ.get("DASHSCOPE_API_KEY", "").strip()
        if env_d:
            return env_d, "env:DASHSCOPE_API_KEY"
        return None, None

    def status(self) -> dict:
        _, source = self.resolve()
        return {"configured": source is not None, "source": source,
                "remembered": self._remembered, "error": self._error}


class PathRegistry:
    """已登记图片路径白名单。只有扫描/登记过的路径才能被读取端点访问。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._paths: dict[str, Path] = {}

    def register(self, image_id: str, path: Path) -> None:
        with self._lock:
            self._paths[image_id] = Path(path).resolve()

    def get(self, image_id: str) -> Path | None:
        with self._lock:
            return self._paths.get(image_id)

    def clear(self) -> None:
        with self._lock:
            self._paths.clear()


credentials = CredentialStore()
registry = PathRegistry()
