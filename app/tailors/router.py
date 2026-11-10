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
from app.tailors.schemas import (
    TailorOrderCreate,
    TailorOrderResponse,
    TailorOrderUpdateStatus,
)
from app.tailors.services import (
    cancel_tailor_order,
    create_tailor_order,
    get_tailor_order_by_code,
    get_tailor_order_by_id,
    get_tailor_orders,
    update_tailor_order,
)

router = APIRouter(
    prefix="/tailors",
    tags=["Tailors - May đo theo yêu cầu"],
    responses={
        400: {"model": ErrorResponse, "description": "Dữ liệu yêu cầu không hợp lệ"},
        401: {"model": ErrorResponse, "description": "Chưa xác thực hoặc chưa đăng nhập tài khoản"},
        403: {"model": ErrorResponse, "description": "Quyền bị từ chối"},
        404: {"model": ErrorResponse, "description": "Không tìm thấy đơn may đo"},
        422: {"model": ErrorResponse, "description": "Lỗi xác thực dữ liệu đầu vào"},
        500: {"model": ErrorResponse, "description": "Lỗi máy chủ nội bộ"},
    },
)


@router.post(
    "/",
    response_model=TailorOrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="[Khách hàng / Vãng lai] Gửi yêu cầu đặt may đo trang phục",
    description=(
        "Khách hàng điền thông tin cá nhân (họ tên, SĐT, địa chỉ), số đo (chiều cao, cân nặng, các vòng), "
        "kèm mẫu thiết kế muốn may (mã mẫu hoặc link ảnh mẫu tải lên). "
        "Đơn đặt hàng được lưu vào hệ thống ở trạng thái PENDING_CONFIRMATION để nhân viên xưởng gọi điện tư vấn, xác nhận và lấy cọc."
    ),
)
def create_order(
    payload: TailorOrderCreate,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    user_id = current_user.id if current_user else None
    return create_tailor_order(db=db, order_in=payload, user_id=user_id)


@router.get(
    "/",
    response_model=List[TailorOrderResponse],
    summary="[Tài khoản] Danh sách đơn đặt may đo",
    description=(
        "Khách hàng xem danh sách đơn may đo của chính mình. "
        "Nhân viên và Quản trị viên (ROLE_STAFF, ROLE_ADMIN) có thể xem toàn bộ hệ thống kèm bộ lọc."
    ),
)
def list_orders(
    design_code: Optional[str] = Query(None, description="Lọc theo mã mẫu thiết kế"),
    order_status: Optional[str] = Query(None, description="Lọc theo trạng thái đơn (PENDING_CONFIRMATION, CONFIRMED...)"),
    customer_phone: Optional[str] = Query(None, description="Lọc theo số điện thoại (chỉ áp dụng Admin/Staff)"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    roles, _ = extract_roles_and_permissions(current_user)
    is_staff_or_admin = "ROLE_ADMIN" in roles or "ROLE_STAFF" in roles

    # Khách hàng thường chỉ xem đơn của chính mình
    target_user_id = None if is_staff_or_admin else current_user.id
    phone_filter = customer_phone if is_staff_or_admin else None

    return get_tailor_orders(
        db=db,
        user_id=target_user_id,
        design_code=design_code,
        order_status=order_status,
        customer_phone=phone_filter,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/code/{order_code}",
    response_model=TailorOrderResponse,
    summary="[Public] Tra cứu tiến độ đơn may đo theo mã đơn (TAILOR-...)",
    description="Cho phép khách hàng tra cứu trạng thái đơn may, thỏa thuận giá, tình trạng cọc và tiến độ may đo thông qua mã vận đơn.",
)
def get_by_code(
    order_code: str,
    db: Session = Depends(get_db),
):
    order = get_tailor_order_by_code(db=db, order_code=order_code)
    if not order:
        raise NotFoundException(
            message=f"Không tìm thấy đơn may đo với mã '{order_code}'.",
            error_code="TAILOR_ORDER_NOT_FOUND",
        )
    return order


@router.get(
    "/{order_id}",
    response_model=TailorOrderResponse,
    summary="[Tài khoản] Chi tiết đơn may đo theo ID",
)
def get_order(
    order_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    order = get_tailor_order_by_id(db=db, order_id=order_id)
    if not order:
        raise NotFoundException(
            message=f"Không tìm thấy đơn may đo với ID {order_id}.",
            error_code="TAILOR_ORDER_NOT_FOUND",
        )

    roles, _ = extract_roles_and_permissions(current_user)
    is_staff_or_admin = "ROLE_ADMIN" in roles or "ROLE_STAFF" in roles

    if not is_staff_or_admin and order.user_id != current_user.id:
        raise ForbiddenException(
            message="Bạn không có quyền xem thông tin đơn may đo của khách hàng khác.",
            error_code="INSUFFICIENT_PERMISSIONS",
        )

    return order


@router.patch(
    "/{order_id}/status",
    response_model=TailorOrderResponse,
    summary="[Admin/Staff] Xác nhận đơn, cập nhật tiền cọc & tiến độ may",
    description="Nhân viên gọi điện thoại cho khách hàng xác nhận mẫu, chốt giá, ghi nhận tiền cọc và cập nhật tiến độ may.",
    dependencies=[Depends(require_roles("ROLE_ADMIN", "ROLE_STAFF"))],
)
def update_status(
    order_id: int,
    payload: TailorOrderUpdateStatus,
    db: Session = Depends(get_db),
):
    order = get_tailor_order_by_id(db=db, order_id=order_id)
    if not order:
        raise NotFoundException(
            message=f"Không tìm thấy đơn may đo với ID {order_id}.",
            error_code="TAILOR_ORDER_NOT_FOUND",
        )
    return update_tailor_order(db=db, order=order, update_in=payload)


@router.post(
    "/{order_id}/cancel",
    response_model=TailorOrderResponse,
    summary="[Tài khoản] Hủy yêu cầu may đo",
    description="Khách hàng có thể hủy yêu cầu may đo nếu đơn vẫn đang chờ liên hệ xác nhận (PENDING_CONFIRMATION).",
)
def cancel_order(
    order_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    order = get_tailor_order_by_id(db=db, order_id=order_id)
    if not order:
        raise NotFoundException(
            message=f"Không tìm thấy đơn may đo với ID {order_id}.",
            error_code="TAILOR_ORDER_NOT_FOUND",
        )

    roles, _ = extract_roles_and_permissions(current_user)
    is_staff_or_admin = "ROLE_ADMIN" in roles or "ROLE_STAFF" in roles

    return cancel_tailor_order(
        db=db,
        order=order,
        user_id=current_user.id,
        is_staff_or_admin=is_staff_or_admin,
    )
