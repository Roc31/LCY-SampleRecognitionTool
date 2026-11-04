"""Local progress-view gate. No plaintext password, persisted session or business-table writes."""
import hashlib,hmac,secrets,threading,time

try:
    from ._gate_local import SALT as _SALT, DIGEST as _DIGEST
except ImportError:
    _SALT = _DIGEST = None
_ITERATIONS=210000
_sessions={}
_lock=threading.RLock()

def unlock(password):
    if _SALT is None or _DIGEST is None:return None
    if not isinstance(password,str) or len(password)>128:return None
    attempt=hashlib.pbkdf2_hmac('sha256',password.encode(),_SALT,_ITERATIONS)
    if not hmac.compare_digest(attempt,_DIGEST):return None
    token=secrets.token_urlsafe(32)
    with _lock:
        now=time.monotonic()
        for key in list(_sessions):
            if _sessions[key]<=now:_sessions.pop(key,None)
        _sessions[token]=now+7200
    return token

def authorized(token):
    if not isinstance(token,str) or not token:return False
    with _lock:return _sessions.get(token,0)>time.monotonic()

def revoke(token):
    with _lock:_sessions.pop(token,None)
