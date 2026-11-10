import logging
import traceback
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Union

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings

logger = logging.getLogger(__name__)

# ==============================================================================
# 1. BẢNG MÃ LỖI ĐỊNH DANH (Standard Error Code Mapping)
# ==============================================================================
STATUS_CODE_MAP: Dict[int, str] = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    408: "REQUEST_TIMEOUT",
    409: "CONFLICT",
    422: "VALIDATION_ERROR",
    429: "TOO_MANY_REQUESTS",
    500: "INTERNAL_SERVER_ERROR",
    502: "BAD_GATEWAY",
    503: "SERVICE_UNAVAILABLE",
}


# ==============================================================================
# 2. SCHEMAS CẤU TRÚC LỖI TRẢ VỀ CHUẨN HOÁ (Standard Error Schemas)
# ==============================================================================

class ErrorDetail(BaseModel):
    """Chi tiết từng lỗi cụ thể (ví dụ: từng field validate thất bại)."""
    field: Optional[str] = Field(None, description="Tên trường xảy ra lỗi (nếu có)")
    location: Optional[str] = Field(None, description="Vị trí trường (body, query, path, header)")
    message: str = Field(..., description="Mô tả chi tiết lỗi")
    type: Optional[str] = Field(None, description="Loại lỗi (missing, value_error, ...)")


class ErrorResponse(BaseModel):
    """Cấu trúc dữ liệu chuẩn cho tất cả các response lỗi trong hệ thống."""
    success: bool = Field(False, description="Luôn là False với mọi phản hồi lỗi")
    status_code: int = Field(..., description="Mã trạng thái HTTP (400, 401, 404, 500...)")
    error_code: str = Field(..., description="Mã định danh lỗi (BAD_REQUEST, NOT_FOUND...)")
    message: str = Field(..., description="Thông điệp lỗi chính cho client/người dùng")
    detail: Optional[str] = Field(None, description="Bản sao thông điệp lỗi để tương thích chuẩn FastAPI/Starlette")
    details: Optional[List[ErrorDetail]] = Field(None, description="Danh sách chi tiết lỗi nếu có")
    timestamp: str = Field(..., description="Thời gian xảy ra lỗi (ISO 8601 UTC)")
    path: str = Field(..., description="Đường dẫn API xảy ra lỗi")


# ==============================================================================
# 3. CUSTOM APPLICATION EXCEPTIONS (Ngoại lệ nghiệp vụ)
# ==============================================================================

class AppException(Exception):
    """Exception cơ sở của ứng dụng, hỗ trợ cấu trúc lỗi chuẩn."""

    def __init__(
        self,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        error_code: Optional[str] = None,
        details: Optional[List[Union[ErrorDetail, Dict[str, Any]]]] = None,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code or STATUS_CODE_MAP.get(status_code, "ERROR")
        self.details = details


class BadRequestException(AppException):
    def __init__(
        self,
        message: str = "Yêu cầu không hợp lệ.",
        error_code: str = "BAD_REQUEST",
        details: Optional[List[Any]] = None,
    ):
        super().__init__(message=message, status_code=status.HTTP_400_BAD_REQUEST, error_code=error_code, details=details)


class UnauthorizedException(AppException):
    def __init__(
        self,
        message: str = "Chưa xác thực hoặc phiên đăng nhập không hợp lệ.",
        error_code: str = "UNAUTHORIZED",
    ):
        super().__init__(message=message, status_code=status.HTTP_401_UNAUTHORIZED, error_code=error_code)


class ForbiddenException(AppException):
    def __init__(
        self,
        message: str = "Bạn không có quyền thực hiện hành động này.",
        error_code: str = "FORBIDDEN",
    ):
        super().__init__(message=message, status_code=status.HTTP_403_FORBIDDEN, error_code=error_code)


class NotFoundException(AppException):
    def __init__(
        self,
        message: str = "Tài nguyên yêu cầu không tồn tại.",
        error_code: str = "NOT_FOUND",
    ):
        super().__init__(message=message, status_code=status.HTTP_404_NOT_FOUND, error_code=error_code)


class ConflictException(AppException):
    def __init__(
        self,
        message: str = "Dữ liệu bị trùng lặp hoặc xung đột.",
        error_code: str = "CONFLICT",
    ):
        super().__init__(message=message, status_code=status.HTTP_409_CONFLICT, error_code=error_code)


class InternalServerErrorException(AppException):
    def __init__(
        self,
        message: str = "Đã xảy ra lỗi máy chủ nội bộ.",
        error_code: str = "INTERNAL_SERVER_ERROR",
    ):
        super().__init__(message=message, status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, error_code=error_code)


# ==============================================================================
# 4. HÀM TẠO PHẢN HỒI LỖI (Response Builder)
# ==============================================================================

def create_error_response(
    status_code: int,
    message: str,
    error_code: Optional[str] = None,
    details: Optional[List[Dict[str, Any]]] = None,
    path: str = "",
) -> JSONResponse:
    """Tạo đối tượng JSONResponse theo đúng schema chuẩn ErrorResponse."""
    resolved_error_code = error_code or STATUS_CODE_MAP.get(status_code, "ERROR")
    content = {
        "success": False,
        "status_code": status_code,
        "error_code": resolved_error_code,
        "message": message,
        "detail": message,  # Hỗ trợ tương thích ngược cho client/test mong đợi trường detail
        "details": details,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "path": path,
    }
    return JSONResponse(status_code=status_code, content=content)


# ==============================================================================
# 5. GLOBAL EXCEPTION HANDLERS
# ==============================================================================

async def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
    """Xử lý các ngoại lệ nghiệp vụ nội bộ (AppException)."""
    details_data = None
    if exc.details:
        details_data = [
            d.model_dump() if isinstance(d, BaseModel) else d for d in exc.details
        ]
    return create_error_response(
        status_code=exc.status_code,
        message=exc.message,
        error_code=exc.error_code,
        details=details_data,
        path=request.url.path,
    )


async def http_exception_handler(
    request: Request,
    exc: Union[HTTPException, StarletteHTTPException],
) -> JSONResponse:
    """Xử lý tất cả HTTPException (400, 401, 403, 404, 405...) từ FastAPI và Starlette."""
    status_code = exc.status_code
    error_code = STATUS_CODE_MAP.get(status_code, "HTTP_ERROR")

    if isinstance(exc.detail, str):
        message = exc.detail
        details = None
    elif isinstance(exc.detail, dict):
        message = exc.detail.get("message") or exc.detail.get("detail") or str(exc.detail)
        error_code = exc.detail.get("error_code") or exc.detail.get("code") or error_code
        details = exc.detail.get("details")
    elif isinstance(exc.detail, list):
        message = f"Yêu cầu không hợp lệ (mã {status_code})."
        details = exc.detail
    else:
        message = str(exc.detail)
        details = None

    return create_error_response(
        status_code=status_code,
        message=message,
        error_code=error_code,
        details=details,
        path=request.url.path,
    )


async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    """Xử lý lỗi validate dữ liệu đầu vào (422) từ Pydantic / FastAPI."""
    formatted_details: List[Dict[str, Any]] = []
    messages: List[str] = []

    for err in exc.errors():
        loc = err.get("loc", ())
        location = str(loc[0]) if len(loc) > 0 else "unknown"
        field_name = ".".join(str(x) for x in loc[1:]) if len(loc) > 1 else (str(loc[0]) if len(loc) == 1 else None)

        msg = err.get("msg", "Dữ liệu không hợp lệ")
        # Bản địa hoá một số thông điệp thường gặp cho thân thiện
        if "Field required" in msg:
            msg = f"Trường '{field_name}' là bắt buộc."
        elif "String should have at least" in msg:
            msg = f"Trường '{field_name}' có độ dài quá ngắn."

        formatted_details.append({
            "field": field_name,
            "location": location,
            "message": msg,
            "type": err.get("type"),
        })
        messages.append(msg)

    primary_message = messages[0] if messages else "Dữ liệu đầu vào không hợp lệ."
    if len(messages) > 1:
        primary_message = f"{primary_message} (kèm {len(messages) - 1} lỗi khác)"

    return create_error_response(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        message=primary_message,
        error_code="VALIDATION_ERROR",
        details=formatted_details,
        path=request.url.path,
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Bắt và xử lý tất cả các ngoại lệ chưa được xử lý (500 Internal Server Error)."""
    tb = traceback.format_exc()
    logger.error(f"❌ Unhandled Exception tại {request.method} {request.url.path}: {exc}\n{tb}")

    error_message = (
        f"Lỗi hệ thống: {str(exc)}"
        if settings.debug
        else "Đã xảy ra lỗi máy chủ nội bộ. Vui lòng liên hệ quản trị viên."
    )
    details = (
        [{"message": str(exc), "traceback": tb.splitlines()[-4:]}]
        if settings.debug
        else None
    )

    return create_error_response(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        message=error_message,
        error_code="INTERNAL_SERVER_ERROR",
        details=details,
        path=request.url.path,
    )


# ==============================================================================
# 6. ĐĂNG KÝ VÀO FASTAPI APP
# ==============================================================================

def register_exception_handlers(app: FastAPI) -> None:
    """Đăng ký toàn bộ exception handlers chuẩn hóa vào FastAPI instance."""
    app.add_exception_handler(AppException, app_exception_handler)
    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
