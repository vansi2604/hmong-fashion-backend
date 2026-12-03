from typing import List, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import require_roles
from app.categories.models import ProductCategory
from app.categories.schemas import (
    ProductCategoryCreate,
    ProductCategoryResponse,
    ProductCategoryTreeResponse,
    ProductCategoryUpdate,
)
from app.categories.services import (
    create_category,
    delete_category,
    get_categories,
    get_category_detail_response,
    get_category_orm_by_id,
    get_category_orm_by_slug,
    get_category_tree,
    update_category,
)
from app.core.database import get_db
from app.core.exceptions import ErrorResponse, NotFoundException

router = APIRouter(
    prefix="/categories",
    tags=["Product Categories - Danh mục sản phẩm"],
    responses={
        400: {"model": ErrorResponse, "description": "Dữ liệu yêu cầu không hợp lệ"},
        401: {"model": ErrorResponse, "description": "Chưa xác thực hoặc token không hợp lệ"},
        403: {"model": ErrorResponse, "description": "Yêu cầu quyền Admin hoặc Nhân viên"},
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


@router.get(
    "/",
    response_model=List[ProductCategoryResponse],
    summary="[Public] Danh sách danh mục sản phẩm",
)
def list_categories(
    include_inactive: bool = Query(
        False,
        description="Nếu true sẽ trả về cả danh mục đang ẩn (is_active=false)",
    ),
    parent_id: Optional[int] = Query(None, description="Lọc theo ID danh mục cha"),
    search: Optional[str] = Query(None, description="Tìm theo tên, slug hoặc mã danh mục"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return get_categories(
        db=db,
        is_active=None if include_inactive else True,
        parent_id=parent_id,
        search=search,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/tree",
    response_model=List[ProductCategoryTreeResponse],
    summary="[Public] Cây danh mục sản phẩm cha-con",
)
def read_category_tree(
    include_inactive: bool = Query(False),
    db: Session = Depends(get_db),
):
    return get_category_tree(db=db, is_active=None if include_inactive else True)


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
    summary="[Admin/Staff] Xóa danh mục sản phẩm",
    dependencies=[Depends(require_roles("ROLE_ADMIN", "ROLE_STAFF"))],
)
def remove_category(
    category_id: int,
    force: bool = Query(
        False,
        description="Nếu true sẽ gỡ liên kết với sản phẩm/danh mục con rồi xóa vĩnh viễn",
    ),
    db: Session = Depends(get_db),
):
    category = _get_category_or_404(db=db, category_id=category_id)
    delete_category(db=db, category=category, force=force)
