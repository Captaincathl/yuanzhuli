"""把认证错误与参数校验错误统一翻成 {code, message}，前端只认 code。"""

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from ..services.auth import AuthError


async def auth_error_handler(_request: Request, exc: AuthError) -> JSONResponse:
    body: dict[str, object] = {"code": exc.code, "message": exc.message}
    body.update(exc.extra)
    headers: dict[str, str] = {}
    retry_after = exc.extra.get("retry_after_seconds")
    if isinstance(retry_after, int):
        headers["Retry-After"] = str(retry_after)
    return JSONResponse(status_code=exc.status_code, content=body, headers=headers)


async def validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """默认的 422 是 {"detail": [...]}，前端读不到人话；这里换成同一套信封。"""
    errors = exc.errors()
    field = ""
    if errors:
        field = ".".join(str(part) for part in errors[0].get("loc", ()) if part != "body")
    message = f"请求参数不合法：{field}" if field else "请求参数不合法"
    return JSONResponse(status_code=422, content={"code": "invalid_request", "message": message})
