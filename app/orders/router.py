from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    get_current_user,
    get_optional_current_user,
    require_roles,
)
from app.auth.models import User
from app.auth.services import extract_roles_and_permissions
from app.core.database import get_db
from app.core.exceptions import ErrorResponse, ForbiddenException, NotFoundException
from app.orders.schemas import OrderCreate, OrderResponse, OrderUpdateStatus
from app.orders.services import (
    cancel_order as cancel_order_service,
    create_order,
    get_order_by_code,
    get_order_by_id,
    get_orders,
    update_order,
)

router = APIRouter(
    prefix="/orders",
    tags=["Orders - Đơn hàng & Thanh toán"],
    responses={
        400: {"model": ErrorResponse, "description": "Dữ liệu yêu cầu không hợp lệ"},
        401: {"model": ErrorResponse, "description": "Chưa xác thực hoặc chưa đăng nhập tài khoản"},
        403: {"model": ErrorResponse, "description": "Quyền bị từ chối"},
        404: {"model": ErrorResponse, "description": "Không tìm thấy đơn hàng"},
        422: {"model": ErrorResponse, "description": "Lỗi xác thực dữ liệu đầu vào"},
        500: {"model": ErrorResponse, "description": "Lỗi máy chủ nội bộ"},
    },
)


@router.post(
    "/",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="[Khách hàng / Vãng lai] Đặt mua / thuê / may đo sản phẩm",
    description=(
        "Khách hàng đã đăng nhập hoặc khách vãng lai gửi đơn đặt mua/thuê/may đo. "
        "Nếu đã đăng nhập, thông tin liên lạc (họ tên, SĐT, địa chỉ) có thể tự động lấy từ hồ sơ nếu để trống."
    ),
)
def create_new_order(
    payload: OrderCreate,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    user_id = current_user.id if current_user else None
    return create_order(db=db, order_in=payload, user_id=user_id)


@router.get(
    "/",
    response_model=List[OrderResponse],
    summary="[Tài khoản] Danh sách đơn hàng",
    description="Khách hàng xem đơn của chính mình; Quản trị viên & Nhân viên có thể xem toàn bộ đơn hệ thống.",
)
def list_orders(
    order_type: Optional[str] = Query(None, description="Lọc theo loại: BUY, RENT, TAILOR"),
    customer_phone: Optional[str] = Query(None, description="Lọc theo số điện thoại (chỉ áp dụng cho Admin/Staff)"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    roles, _ = extract_roles_and_permissions(current_user)
    is_staff_or_admin = "ROLE_ADMIN" in roles or "ROLE_STAFF" in roles

    # Nếu là khách hàng thường, chỉ xem đơn hàng gắn với tài khoản của mình
    target_user_id = None if is_staff_or_admin else current_user.id
    phone_filter = customer_phone if is_staff_or_admin else None

    return get_orders(
        db=db,
        user_id=target_user_id,
        order_type=order_type,
        customer_phone=phone_filter,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/code/{order_code}",
    response_model=OrderResponse,
    summary="[Public] Tra cứu trạng thái đơn hàng theo mã đơn (HMOOB-...)",
    description="Cho phép tra cứu tiến độ xử lý và giao hàng nhanh thông qua mã vận đơn HMOOB-.",
)
def get_by_code(
    order_code: str,
    db: Session = Depends(get_db),
):
    order = get_order_by_code(db=db, order_code=order_code)
    if not order:
        raise NotFoundException(
            message=f"Không tìm thấy đơn hàng với mã '{order_code}'.",
            error_code="ORDER_NOT_FOUND",
        )
    return order


@router.get(
    "/{order_id}",
    response_model=OrderResponse,
    summary="[Tài khoản] Chi tiết đơn hàng theo ID",
)
def get_by_id(
    order_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    order = get_order_by_id(db=db, order_id=order_id)
    if not order:
        raise NotFoundException(
            message=f"Không tìm thấy đơn hàng với ID {order_id}.",
            error_code="ORDER_NOT_FOUND",
        )

    roles, _ = extract_roles_and_permissions(current_user)
    is_staff_or_admin = "ROLE_ADMIN" in roles or "ROLE_STAFF" in roles

    if not is_staff_or_admin and order.user_id != current_user.id:
        raise ForbiddenException(
            message="Bạn không có quyền truy cập thông tin đơn hàng này.",
            error_code="INSUFFICIENT_PERMISSIONS",
        )

    return order


@router.patch(
    "/{order_id}",
    response_model=OrderResponse,
    summary="[Admin/Staff] Cập nhật trạng thái đơn hàng / thanh toán",
    dependencies=[Depends(require_roles("ROLE_ADMIN", "ROLE_STAFF"))],
)
def update_status(
    order_id: int,
    payload: OrderUpdateStatus,
    db: Session = Depends(get_db),
):
    order = get_order_by_id(db=db, order_id=order_id)
    if not order:
        raise NotFoundException(
            message=f"Không tìm thấy đơn hàng với ID {order_id}.",
            error_code="ORDER_NOT_FOUND",
        )
    return update_order(db=db, order=order, update_in=payload)


@router.post(
    "/{order_id}/cancel",
    response_model=OrderResponse,
    summary="[Tài khoản] Hủy đơn hàng",
    description="Khách hàng có thể hủy đơn nếu đơn đang ở trạng thái PENDING.",
)
def cancel_order_endpoint(
    order_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    order = get_order_by_id(db=db, order_id=order_id)
    if not order:
        raise NotFoundException(
            message=f"Không tìm thấy đơn hàng với ID {order_id}.",
            error_code="ORDER_NOT_FOUND",
        )

    roles, _ = extract_roles_and_permissions(current_user)
    is_staff_or_admin = "ROLE_ADMIN" in roles or "ROLE_STAFF" in roles

    return cancel_order_service(
        db=db,
        order=order,
        user_id=current_user.id,
        is_staff_or_admin=is_staff_or_admin,
    )
