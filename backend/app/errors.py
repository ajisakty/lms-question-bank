"""Standard error format: { "error": true, "message": "...", "code": "..." }"""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("lms")


class AppError(Exception):
    """Raise this anywhere in the app to return a standard error response.

    Example: raise AppError("NOT_FOUND", "Question not found", 404)
    details (optional) is added to the response, e.g. a list of row errors from an import.
    """

    def __init__(self, code: str, message: str, status_code: int, details=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


# Error codes used with AppError (see PLAN.md "Format Error"):
# VALIDATION_ERROR 422, UNAUTHORIZED 401, FORBIDDEN 403, NOT_FOUND 404, CONFLICT 409,
# INVALID_STATUS_TRANSITION 409, IMAGE_TOO_LARGE 413, INTERNAL_ERROR 500,
# EXAM_FINISHED 409 (student's exam already submitted), DEVICE_LOCKED 409 (exam open on another browser)

# Default code for plain HTTP errors (e.g. unknown URL -> 404)
HTTP_STATUS_TO_CODE = {
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "VALIDATION_ERROR",
    409: "CONFLICT",
    413: "IMAGE_TOO_LARGE",
    422: "VALIDATION_ERROR",
}


def error_response(code: str, message: str, status_code: int, details=None) -> JSONResponse:
    body = {"error": True, "message": message, "code": code}
    if details is not None:
        body["details"] = details
    return JSONResponse(status_code=status_code, content=body)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError):
        return error_response(exc.code, exc.message, exc.status_code, exc.details)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError):
        details = [
            {
                "field": ".".join(str(part) for part in err["loc"] if part != "body"),
                "message": err["msg"],
            }
            for err in exc.errors()
        ]
        return error_response("VALIDATION_ERROR", "Invalid input", 422, details)

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, exc: StarletteHTTPException):
        code = HTTP_STATUS_TO_CODE.get(exc.status_code, "INTERNAL_ERROR")
        return error_response(code, str(exc.detail), exc.status_code)

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception):
        logger.exception("Unexpected error on %s %s", request.method, request.url.path)
        return error_response("INTERNAL_ERROR", "Internal server error", 500)
