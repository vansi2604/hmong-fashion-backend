from typing import Callable, List, Optional
from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from app.auth.models import User
from app.auth.services import extract_roles_and_permissions
from app.core.database import get_db
from app.core.exceptions import (
    ForbiddenException,
    NotFoundException,
    UnauthorizedException,
)
from app.core.security import decode_access_token

# Sử dụng OAuth2PasswordBearer để lấy Bearer token từ Authorization Header
oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/v1/auth/login",
    auto_error=False,
)


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Dependency trích xuất và xác thực User từ Access Token (JWT)."""
    if not token:
        raise UnauthorizedException(
            message="Yêu cầu cung cấp Authorization Bearer Token.",
            error_code="TOKEN_MISSING",
        )

    payload = decode_access_token(token)
    if not payload:
        raise UnauthorizedException(
            message="Access token không hợp lệ hoặc đã hết hạn.",
            error_code="TOKEN_INVALID_OR_EXPIRED",
        )

    user_id = payload.get("sub")
    if not user_id:
        raise UnauthorizedException(
            message="Token không chứa thông tin định danh người dùng.",
            error_code="TOKEN_PAYLOAD_INVALID",
        )

    user = db.get(User, int(user_id))
    if not user:
        raise NotFoundException(
            message="Người dùng không tồn tại.",
            error_code="USER_NOT_FOUND",
        )

    if user.status != "ACTIVE":
        raise ForbiddenException(
            message=f"Tài khoản đang ở trạng thái '{user.status}', không thể truy cập.",
            error_code="ACCOUNT_INACTIVE",
        )

    return user


def get_optional_current_user(
    token: Optional[str] = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> Optional[User]:
    """Dependency trích xuất User nếu có Bearer token hợp lệ; nếu khách vãng lai (không có token) thì trả về None."""
    if not token:
        return None
    try:
        payload = decode_access_token(token)
        if not payload:
            return None
        user_id = payload.get("sub")
        if not user_id:
            return None
        user = db.get(User, int(user_id))
        if not user or user.status != "ACTIVE":
            return None
        return user
    except Exception:
        return None


def require_roles(*allowed_roles: str) -> Callable[[User], User]:
    """Dependency Factory: Chặn truy cập nếu User không có vai trò phù hợp (ROLE_ADMIN luôn được phép)."""
    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        user_roles, _ = extract_roles_and_permissions(current_user)

        # ROLE_ADMIN có toàn quyền
        if "ROLE_ADMIN" in user_roles:
            return current_user

        # Kiểm tra nếu user có ít nhất một trong các vai trò được cho phép
        if not any(role in user_roles for role in allowed_roles):
            raise ForbiddenException(
                message=f"Quyền bị từ chối. Yêu cầu một trong các vai trò: {', '.join(allowed_roles)}",
                error_code="INSUFFICIENT_ROLE",
            )
        return current_user

    return role_checker


def require_permissions(*required_permissions: str) -> Callable[[User], User]:
    """Dependency Factory: Chặn truy cập nếu User thiếu một trong các quyền hạn yêu cầu."""
    def permission_checker(current_user: User = Depends(get_current_user)) -> User:
        user_roles, user_permissions = extract_roles_and_permissions(current_user)

        # ROLE_ADMIN có toàn quyền bypass
        if "ROLE_ADMIN" in user_roles:
            return current_user

        missing = [perm for perm in required_permissions if perm not in user_permissions]
        if missing:
            raise ForbiddenException(
                message=f"Quyền bị từ chối. Bạn thiếu các quyền hạn: {', '.join(missing)}",
                error_code="INSUFFICIENT_PERMISSIONS",
            )
        return current_user

    return permission_checker
