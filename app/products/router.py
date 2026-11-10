from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import require_roles
from app.core.database import get_db
from app.core.exceptions import ErrorResponse, NotFoundException
from app.products.schemas import ProductCreate, ProductResponse, ProductUpdate
from app.products.services import (
    create_product,
    delete_product,
    get_product_by_id,
    get_products,
    hard_delete_product,
    update_product,
)

router = APIRouter(
    prefix="/products",
    tags=["Products - Sản phẩm & Phụ kiện"],
    responses={
        400: {"model": ErrorResponse, "description": "Dữ liệu yêu cầu không hợp lệ"},
        401: {"model": ErrorResponse, "description": "Chưa xác thực hoặc token không hợp lệ"},
        403: {"model": ErrorResponse, "description": "Quyền bị từ chối (Yêu cầu tài khoản Admin hoặc Nhân viên)"},
        404: {"model": ErrorResponse, "description": "Không tìm thấy sản phẩm"},
        422: {"model": ErrorResponse, "description": "Lỗi xác thực dữ liệu đầu vào"},
        500: {"model": ErrorResponse, "description": "Lỗi máy chủ nội bộ"},
    },
)


# ==============================================================================
# 1. CÁC API CÔNG KHAI (PUBLIC - Khách vãng lai chưa có tài khoản xem bình thường)
# ==============================================================================

@router.get(
    "/",
    response_model=List[ProductResponse],
    summary="[Public] Danh sách sản phẩm & phụ kiện (mua, cho thuê)",
    description=(
        "API công khai cho phép khách vãng lai duyệt danh sách sản phẩm, "
        "lọc theo danh mục (TRADITIONAL, MODERN, ACCESSORIES...), tìm kiếm theo tên và phân trang."
    ),
)
def list_products(
    category: Optional[str] = Query(None, description="Lọc theo danh mục (ví dụ: TRADITIONAL, MODERN, ACCESSORIES)"),
    search: Optional[str] = Query(None, description="Tìm kiếm theo tên sản phẩm"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return get_products(db=db, category=category, search=search, skip=skip, limit=limit)


@router.get(
    "/{product_id}",
    response_model=ProductResponse,
    summary="[Public] Chi tiết sản phẩm & phụ kiện theo ID",
    description="API công khai cho phép xem thông tin chi tiết, giá bán, giá thuê và bộ sưu tập hình ảnh.",
)
def get_product_detail(
    product_id: int,
    db: Session = Depends(get_db),
):
    product = get_product_by_id(db=db, product_id=product_id)
    if not product:
        raise NotFoundException(
            message=f"Không tìm thấy sản phẩm với ID {product_id}.",
            error_code="PRODUCT_NOT_FOUND",
        )
    return product


# ==============================================================================
# 2. CÁC API QUẢN TRỊ (PROTECTED - Yêu cầu vai trò Admin hoặc Nhân viên)
# ==============================================================================

@router.post(
    "/",
    response_model=ProductResponse,
    status_code=status.HTTP_201_CREATED,
    summary="[Admin/Staff] Tạo mới sản phẩm hoặc phụ kiện",
    dependencies=[Depends(require_roles("ROLE_ADMIN", "ROLE_STAFF"))],
)
def create_new_product(
    payload: ProductCreate,
    db: Session = Depends(get_db),
):
    return create_product(db=db, product_in=payload)


@router.put(
    "/{product_id}",
    response_model=ProductResponse,
    summary="[Admin/Staff] Cập nhật thông tin sản phẩm",
    dependencies=[Depends(require_roles("ROLE_ADMIN", "ROLE_STAFF"))],
)
def update_product_detail(
    product_id: int,
    payload: ProductUpdate,
    db: Session = Depends(get_db),
):
    product = get_product_by_id(db=db, product_id=product_id)
    if not product:
        raise NotFoundException(
            message=f"Không tìm thấy sản phẩm với ID {product_id}.",
            error_code="PRODUCT_NOT_FOUND",
        )
    return update_product(db=db, product=product, product_in=payload)


@router.delete(
    "/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="[Admin/Staff] Xóa sản phẩm (Soft delete)",
    dependencies=[Depends(require_roles("ROLE_ADMIN", "ROLE_STAFF"))],
)
def remove_product(
    product_id: int,
    db: Session = Depends(get_db),
):
    product = get_product_by_id(db=db, product_id=product_id)
    if not product:
        raise NotFoundException(
            message=f"Không tìm thấy sản phẩm với ID {product_id}.",
            error_code="PRODUCT_NOT_FOUND",
        )
    delete_product(db=db, product=product)


@router.delete(
    "/{product_id}/hard",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="[Admin Only] Xóa vĩnh viễn (Hard delete) sản phẩm khỏi database",
    description="Xóa vĩnh viễn sản phẩm và bộ sưu tập ảnh liên quan khỏi hệ thống. Chỉ Quản trị viên (ROLE_ADMIN) mới có quyền thực hiện.",
    dependencies=[Depends(require_roles("ROLE_ADMIN"))],
)
def hard_remove_product(
    product_id: int,
    db: Session = Depends(get_db),
):
    product = get_product_by_id(db=db, product_id=product_id)
    if not product:
        raise NotFoundException(
            message=f"Không tìm thấy sản phẩm với ID {product_id}.",
            error_code="PRODUCT_NOT_FOUND",
        )
    hard_delete_product(db=db, product=product)
