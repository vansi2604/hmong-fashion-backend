from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_optional_current_user, require_roles
from app.auth.models import User
from app.auth.services import extract_roles_and_permissions
from app.categories.models import ProductCategory
from app.categories.schemas import (
    ProductCategoryCreate,
    ProductCategoryResponse,
    ProductCategoryTreeResponse,
    ProductCategoryUpdate,
)
from app.categories.services import (
    create_category,
    get_categories,
    get_category_detail_response,
    get_category_orm_by_id,
    get_category_orm_by_slug,
    get_category_tree,
    hard_delete_category,
    restore_category,
    soft_delete_category,
    update_category,
)
from app.core.database import get_db
from app.core.exceptions import (
    ErrorResponse,
    ForbiddenException,
    NotFoundException,
    UnauthorizedException,
)

router = APIRouter(
    prefix="/categories",
    tags=["Product Categories - Danh mục sản phẩm"],
    responses={
        400: {"model": ErrorResponse, "description": "Dữ liệu yêu cầu không hợp lệ"},
        401: {"model": ErrorResponse, "description": "Chưa xác thực hoặc token không hợp lệ"},
        403: {"model": ErrorResponse, "description": "Không đủ quyền thực hiện thao tác"},
        404: {"model": ErrorResponse, "description": "Không tìm thấy danh mục"},
        409: {"model": ErrorResponse, "description": "Trùng slug/code hoặc danh mục đang được sử dụng"},
        422: {"model": ErrorResponse, "description": "Lỗi xác thực dữ liệu đầu vào"},
        500: {"model": ErrorResponse, "description": "Lỗi máy chủ nội bộ"},
    },
)


def _get_category_or_404(db: Session, category_id: int) -> ProductCategory:
    category = get_category_orm_by_id(db=db, category_id=category_id)
    if not category:
        raise NotFoundException(
            message=f"Không tìm thấy danh mục với ID {category_id}.",
            error_code="CATEGORY_NOT_FOUND",
        )
    return category


def _require_staff_or_admin_for_inactive(current_user: Optional[User]) -> None:
    if not current_user:
        raise UnauthorizedException(
            message="Yêu cầu đăng nhập tài khoản Quản trị hoặc Nhân viên để xem danh mục đã ẩn.",
            error_code="TOKEN_MISSING",
        )
    user_roles, _ = extract_roles_and_permissions(current_user)
    if not any(role in user_roles for role in ("ROLE_ADMIN", "ROLE_STAFF")):
        raise ForbiddenException(
            message="Quyền bị từ chối. Chỉ Admin hoặc Nhân viên mới được xem danh mục đã ẩn.",
            error_code="INSUFFICIENT_ROLE",
        )


@router.get(
    "/",
    response_model=List[ProductCategoryResponse],
    summary="[Public / Admin] Danh sách danh mục sản phẩm",
)
def list_categories(
    is_active: Optional[bool] = Query(
        True,
        description="Lọc theo trạng thái hoạt động (mặc định true; truyền false để xem danh mục đã xóa mềm - yêu cầu Admin/Staff)",
    ),
    include_inactive: bool = Query(
        False,
        description="Nếu true sẽ trả về cả danh mục đang hoạt động và đã tạm ẩn (yêu cầu Admin/Staff)",
    ),
    parent_id: Optional[int] = Query(None, description="Lọc theo ID danh mục cha"),
    search: Optional[str] = Query(None, description="Tìm theo tên, slug hoặc mã danh mục"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    effective_is_active: Optional[bool] = None if include_inactive else is_active
    if effective_is_active is not True:
        _require_staff_or_admin_for_inactive(current_user)

    return get_categories(
        db=db,
        is_active=effective_is_active,
        parent_id=parent_id,
        search=search,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/tree",
    response_model=List[ProductCategoryTreeResponse],
    summary="[Public / Admin] Cây danh mục sản phẩm cha-con",
)
def read_category_tree(
    is_active: Optional[bool] = Query(
        True,
        description="Lọc theo trạng thái hoạt động (mặc định true; truyền false cần Admin/Staff)",
    ),
    include_inactive: bool = Query(
        False,
        description="Nếu true trả về cả cây gồm danh mục đã tạm ẩn (yêu cầu Admin/Staff)",
    ),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    effective_is_active: Optional[bool] = None if include_inactive else is_active
    if effective_is_active is not True:
        _require_staff_or_admin_for_inactive(current_user)

    return get_category_tree(db=db, is_active=effective_is_active)


@router.get(
    "/slug/{slug}",
    response_model=ProductCategoryResponse,
    summary="[Public] Chi tiết danh mục theo slug",
)
def get_category_by_slug(
    slug: str,
    db: Session = Depends(get_db),
):
    category = get_category_orm_by_slug(db=db, slug=slug)
    if not category:
        raise NotFoundException(
            message=f"Không tìm thấy danh mục với slug '{slug}'.",
            error_code="CATEGORY_NOT_FOUND",
        )
    return get_category_detail_response(db=db, category=category)


@router.get(
    "/{category_id}",
    response_model=ProductCategoryResponse,
    summary="[Public] Chi tiết danh mục theo ID",
)
def get_category_detail(
    category_id: int,
    db: Session = Depends(get_db),
):
    category = _get_category_or_404(db=db, category_id=category_id)
    return get_category_detail_response(db=db, category=category)


@router.post(
    "/",
    response_model=ProductCategoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="[Admin/Staff] Tạo mới danh mục sản phẩm",
    dependencies=[Depends(require_roles("ROLE_ADMIN", "ROLE_STAFF"))],
)
def create_new_category(
    payload: ProductCategoryCreate,
    db: Session = Depends(get_db),
):
    return create_category(db=db, category_in=payload)


@router.put(
    "/{category_id}",
    response_model=ProductCategoryResponse,
    summary="[Admin/Staff] Cập nhật danh mục sản phẩm",
    dependencies=[Depends(require_roles("ROLE_ADMIN", "ROLE_STAFF"))],
)
def update_category_endpoint(
    category_id: int,
    payload: ProductCategoryUpdate,
    db: Session = Depends(get_db),
):
    category = _get_category_or_404(db=db, category_id=category_id)
    return update_category(db=db, category=category, category_in=payload)


@router.patch(
    "/{category_id}",
    response_model=ProductCategoryResponse,
    summary="[Admin/Staff] Cập nhật một phần danh mục sản phẩm",
    dependencies=[Depends(require_roles("ROLE_ADMIN", "ROLE_STAFF"))],
)
def patch_category_endpoint(
    category_id: int,
    payload: ProductCategoryUpdate,
    db: Session = Depends(get_db),
):
    category = _get_category_or_404(db=db, category_id=category_id)
    return update_category(db=db, category=category, category_in=payload)


@router.delete(
    "/{category_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="[Admin/Staff] Xóa tạm thời danh mục sản phẩm (Soft delete)",
    description="Chuyển trạng thái danh mục sang tạm ẩn (is_active = false), giữ nguyên liên kết sản phẩm để có thể khôi phục.",
    dependencies=[Depends(require_roles("ROLE_ADMIN", "ROLE_STAFF"))],
)
def soft_remove_category(
    category_id: int,
    db: Session = Depends(get_db),
):
    category = _get_category_or_404(db=db, category_id=category_id)
    soft_delete_category(db=db, category=category)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{category_id}/restore",
    response_model=ProductCategoryResponse,
    summary="[Admin/Staff] Khôi phục danh mục đã xóa mềm (is_active = true)",
    dependencies=[Depends(require_roles("ROLE_ADMIN", "ROLE_STAFF"))],
)
def restore_soft_deleted_category(
    category_id: int,
    db: Session = Depends(get_db),
):
    category = _get_category_or_404(db=db, category_id=category_id)
    return restore_category(db=db, category=category)


@router.delete(
    "/{category_id}/hard",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="[Admin Only] Xóa vĩnh viễn danh mục sản phẩm (Hard delete)",
    description=(
        "Xóa vĩnh viễn danh mục khỏi cơ sở dữ liệu. Mặc định chặn với lỗi 409 nếu đang có sản phẩm "
        "hoặc danh mục con liên kết; truyền force=true để gỡ liên kết rồi xóa hẳn. "
        "Chỉ Quản trị viên (ROLE_ADMIN) mới có quyền thực hiện."
    ),
    dependencies=[Depends(require_roles("ROLE_ADMIN"))],
)
def hard_remove_category(
    category_id: int,
    force: bool = Query(
        False,
        description="Nếu true sẽ gỡ liên kết với sản phẩm/danh mục con rồi xóa vĩnh viễn",
    ),
    db: Session = Depends(get_db),
):
    category = _get_category_or_404(db=db, category_id=category_id)
    hard_delete_category(db=db, category=category, force=force)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
