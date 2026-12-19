from enum import Enum


class ErrorCode(str, Enum):
    # 401
    BAD_CREDENTIALS = "bad_credentials"
    TOKEN_EXPIRED = "token_expired"
    UNAUTHENTICATED = "unauthenticated"
    # 403
    FORBIDDEN = "forbidden"
    # 400
    OLD_PASSWORD_WRONG = "old_password_wrong"
    VALIDATION_FAILED = "validation_failed"  # 400 / 422
    INVALID_VALUE = "invalid_value"
    # 404
    NOT_FOUND = "not_found"  # 兜底
    TASK_NOT_FOUND = "task_not_found"
    USER_NOT_FOUND = "user_not_found"
    TENANT_NOT_FOUND = "tenant_not_found"
    # 409
    EMAIL_TAKEN = "email_taken"
    CONFLICT = "conflict"
    IDEMPOTENCY_CONFLICT = "idempotency_conflict"
    TASK_NOT_CANCELLABLE = "task_not_cancellable"
    # 422
    UNKNOWN_TASK_TYPE = "unknown_task_type"
    # 429
    RATE_LIMITED = "rate_limited"
    QUEUE_FULL = "queue_full"
    # 500
    INTERNAL_ERROR = "internal_error"
    UPLOAD_FAILED = "upload_failed"
    # 503
    QUEUE_UNKNOWN = "queue_unknown"


class AppError(Exception):
    def __init__(
        self,
        status_code: int,
        code: ErrorCode,
        message: str,
        headers: dict[str, str] | None = None,
    ):
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers
