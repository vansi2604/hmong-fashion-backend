from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session
from app.auth.dependencies import require_roles
from app.auth.models import User
from app.auth.schemas import (
    AssignPermissions,
    AssignRoles,
    RoleCreate,
    RoleResponse,
    UserMeResponse,
    UserUpdateStatus,
)
from app.auth.services import (
    assign_permissions_to_role,
    assign_roles_to_user,
    create_new_role,
    extract_roles_and_permissions,
    get_admin_users,
    set_user_status,
)
from app.core.database import get_db
from app.core.exceptions import ErrorResponse

admin_router = APIRouter(
    prefix="/admin",
    tags=["Admin - Quản trị người dùng & Phân quyền"],
    dependencies=[Depends(require_roles("ROLE_ADMIN"))],
    responses={
        400: {"model": ErrorResponse, "description": "Dữ liệu yêu cầu không hợp lệ"},
        401: {"model": ErrorResponse, "description": "Chưa xác thực hoặc token không hợp lệ"},
        403: {"model": ErrorResponse, "description": "Yêu cầu quyền quản trị viên (ROLE_ADMIN)"},
        404: {"model": ErrorResponse, "description": "Không tìm thấy người dùng hoặc vai trò"},
        409: {"model": ErrorResponse, "description": "Dữ liệu bị xung đột hoặc trùng lặp"},
        422: {"model": ErrorResponse, "description": "Lỗi xác thực dữ liệu đầu vào"},
        500: {"model": ErrorResponse, "description": "Lỗi máy chủ nội bộ"},
    },
)


@admin_router.get(
    "/users",
    response_model=List[UserMeResponse],
    summary="Danh sách người dùng (Phân trang, lọc theo status & role)",
)
def list_users(
    status_filter: Optional[str] = Query(None, description="ACTIVE, INACTIVE, SUSPENDED, PENDING"),
    role_filter: Optional[str] = Query(None, description="ROLE_CUSTOMER, ROLE_STAFF, ROLE_ADMIN"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
):
    users = get_admin_users(
        db=db,
        status_filter=status_filter,
        role_filter=role_filter,
        skip=skip,
        limit=limit,
    )
    result = []
    for u in users:
        roles, perms = extract_roles_and_permissions(u)
        result.append(
            UserMeResponse(
                id=u.id,
                username=u.username,
                email=u.email,
                phone=u.phone,
                status=u.status,
                roles=roles,
                permissions=perms,
                profile=u.profile,
                created_at=u.created_at,
            )
        )
    return result


@admin_router.put(
    "/users/{user_id}/status",
    response_model=UserMeResponse,
    summary="Khóa hoặc mở khóa tài khoản",
)
def update_user_status_endpoint(
    user_id: int,
    payload: UserUpdateStatus,
    db: Session = Depends(get_db),
):
    user = set_user_status(db=db, user_id=user_id, new_status=payload.status)
    roles, perms = extract_roles_and_permissions(user)
    return UserMeResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        phone=user.phone,
        status=user.status,
        roles=roles,
        permissions=perms,
        profile=user.profile,
        created_at=user.created_at,
    )


@admin_router.post(
    "/roles",
    response_model=RoleResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Tạo vai trò mới",
)
def create_role_endpoint(
    payload: RoleCreate,
    db: Session = Depends(get_db),
):
    return create_new_role(db=db, role_in=payload)


@admin_router.post(
    "/roles/{role_id}/permissions",
    response_model=RoleResponse,
    summary="Gán tập quyền hạn cho một vai trò",
)
def assign_permissions_endpoint(
    role_id: int,
    payload: AssignPermissions,
    db: Session = Depends(get_db),
):
    return assign_permissions_to_role(
        db=db,
        role_id=role_id,
        permission_ids=payload.permission_ids,
    )


@admin_router.post(
    "/users/{user_id}/roles",
    response_model=UserMeResponse,
    summary="Cập nhật vai trò cho người dùng",
)
def assign_roles_endpoint(
    user_id: int,
    payload: AssignRoles,
    db: Session = Depends(get_db),
):
    user = assign_roles_to_user(
        db=db,
        user_id=user_id,
        role_ids=payload.role_ids,
    )
    roles, perms = extract_roles_and_permissions(user)
    return UserMeResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        phone=user.phone,
        status=user.status,
        roles=roles,
        permissions=perms,
        profile=user.profile,
        created_at=user.created_at,
    )
