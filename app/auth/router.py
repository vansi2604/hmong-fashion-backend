from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session
from app.auth.dependencies import get_current_user
from app.auth.models import User
from app.auth.schemas import (
    CustomerProfileResponse,
    CustomerProfileUpdate,
    RefreshTokenRequest,
    TokenResponse,
    UserLogin,
    UserMeResponse,
    UserRegister,
)
from app.auth.services import (
    authenticate_user,
    create_user_tokens,
    extract_roles_and_permissions,
    refresh_access_token,
    register_user,
    revoke_token,
    update_customer_profile,
)
from app.core.database import get_db
from app.core.exceptions import BadRequestException, ErrorResponse

router = APIRouter(
    prefix="/auth",
    tags=["Auth - Xác thực & Tài khoản"],
    responses={
        400: {"model": ErrorResponse, "description": "Dữ liệu yêu cầu không hợp lệ"},
        401: {"model": ErrorResponse, "description": "Chưa xác thực hoặc token không hợp lệ"},
        403: {"model": ErrorResponse, "description": "Không có quyền truy cập"},
        404: {"model": ErrorResponse, "description": "Không tìm thấy tài nguyên"},
        409: {"model": ErrorResponse, "description": "Dữ liệu bị xung đột hoặc trùng lặp"},
        422: {"model": ErrorResponse, "description": "Lỗi xác thực dữ liệu đầu vào"},
        500: {"model": ErrorResponse, "description": "Lỗi máy chủ nội bộ"},
    },
)


@router.post(
    "/register",
    response_model=UserMeResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Đăng ký tài khoản khách hàng mới",
)
def register(
    payload: UserRegister,
    db: Session = Depends(get_db),
):
    user = register_user(db=db, register_in=payload)
    roles, permissions = extract_roles_and_permissions(user)
    return UserMeResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        phone=user.phone,
        status=user.status,
        roles=roles,
        permissions=permissions,
        profile=user.profile,
        created_at=user.created_at,
    )


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Đăng nhập tài khoản & nhận cặp Token",
    description="Hỗ trợ cả JSON body (cho Frontend Next.js) và Form data (cho nút Authorize trên Swagger UI).",
    openapi_extra={
        "requestBody": {
            "content": {
                "application/json": {
                    "schema": UserLogin.model_json_schema()
                },
                "application/x-www-form-urlencoded": {
                    "schema": {
                        "type": "object",
                        "properties": {
                            "username": {"type": "string", "description": "Tên đăng nhập hoặc Email"},
                            "password": {"type": "string", "description": "Mật khẩu"},
                        },
                        "required": ["username", "password"],
                    }
                },
            }
        }
    },
)
async def login(
    request: Request,
    db: Session = Depends(get_db),
):
    content_type = request.headers.get("content-type", "")
    username = None
    password = None
    device_info = "Web Browser"

    # Xử lý khi Swagger UI bấm Authorize (gửi application/x-www-form-urlencoded)
    if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        form = await request.form()
        username = form.get("username") or form.get("username_or_email")
        password = form.get("password")
        device_info = form.get("device_info") or "Swagger UI"
    else:
        # Xử lý khi Frontend gửi application/json
        try:
            body = await request.json()
            username = body.get("username_or_email") or body.get("username")
            password = body.get("password")
            device_info = body.get("device_info") or "Web Browser"
        except Exception:
            raise BadRequestException(
                message="Dữ liệu đăng nhập JSON không hợp lệ.",
                error_code="INVALID_JSON",
            )

    if not username or not password:
        raise BadRequestException(
            message="Vui lòng cung cấp đầy đủ tài khoản (username) và mật khẩu (password).",
            error_code="MISSING_CREDENTIALS",
        )

    user = authenticate_user(
        db=db,
        username_or_email=str(username),
        password=str(password),
    )
    return create_user_tokens(db=db, user=user, device_info=str(device_info))


@router.post(
    "/refresh-token",
    response_model=TokenResponse,
    summary="Cấp lại Access Token bằng Refresh Token",
)
def refresh_token_endpoint(
    payload: RefreshTokenRequest,
    db: Session = Depends(get_db),
):
    return refresh_access_token(db=db, refresh_token_str=payload.refresh_token)


@router.post(
    "/logout",
    status_code=status.HTTP_200_OK,
    summary="Đăng xuất & thu hồi Refresh Token",
)
def logout(
    payload: RefreshTokenRequest,
    db: Session = Depends(get_db),
):
    revoke_token(db=db, refresh_token_str=payload.refresh_token)
    return {"message": "Đăng xuất thành công, Refresh Token đã được thu hồi."}


@router.get(
    "/me",
    response_model=UserMeResponse,
    summary="Lấy thông tin tài khoản đang đăng nhập",
)
def get_my_info(
    current_user: User = Depends(get_current_user),
):
    roles, permissions = extract_roles_and_permissions(current_user)
    return UserMeResponse(
        id=current_user.id,
        username=current_user.username,
        email=current_user.email,
        phone=current_user.phone,
        status=current_user.status,
        roles=roles,
        permissions=permissions,
        profile=current_user.profile,
        created_at=current_user.created_at,
    )


@router.put(
    "/me/profile",
    response_model=UserMeResponse,
    summary="Cập nhật hồ sơ cá nhân (hỗ trợ đổi username, mật khẩu, thông tin cá nhân)",
)
def update_profile_endpoint(
    payload: CustomerProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = update_customer_profile(db=db, user=current_user, profile_in=payload)
    roles, permissions = extract_roles_and_permissions(user)
    return UserMeResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        phone=user.phone,
        status=user.status,
        roles=roles,
        permissions=permissions,
        profile=user.profile,
        created_at=user.created_at,
    )
