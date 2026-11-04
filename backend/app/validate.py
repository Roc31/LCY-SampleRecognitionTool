"""新版校验公开入口。"""
from .validate_v2 import validate_response
EMPTY_VALIDATION = {"schema_ok":False,"schema_errors":[],"semantic_errors":[],"semantic_warnings":[],"truncated":False}
