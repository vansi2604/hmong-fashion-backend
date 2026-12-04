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
from app.core.exceptions import (
    AppException,
    BadRequestException,
    ConflictException,
    ErrorResponse,
    ForbiddenException,
    NotFoundException,
)
from app.rentals.schemas import (
    RentalAvailabilityCheck,
    RentalAvailabilityResponse,
    RentalBookingCreate,
    RentalBookingResponse,
    RentalBookingUpdateStatus,
)
from app.rentals.services import (
    acquire_rental_hold,
    cancel_rental_booking,
    check_rental_overlap,
    create_rental_booking,
    get_rental_booking_by_code,
    get_rental_booking_by_id,
    get_rental_bookings,
    get_rentable_product,
    update_rental_booking,
)

router = APIRouter(
    prefix="/rentals",
    tags=["Rentals - Cho thuê trang phục"],
    responses={
        400: {"model": ErrorResponse, "description": "Dữ liệu yêu cầu không hợp lệ"},
        401: {"model": ErrorResponse, "description": "Chưa xác thực hoặc chưa đăng nhập tài khoản"},
        403: {"model": ErrorResponse, "description": "Quyền bị từ chối"},
        404: {"model": ErrorResponse, "description": "Không tìm thấy dữ liệu"},
        409: {"model": ErrorResponse, "description": "Trùng lịch thuê trang phục"},
        422: {"model": ErrorResponse, "description": "Lỗi xác thực dữ liệu đầu vào"},
        429: {"model": ErrorResponse, "description": "Khung giờ đang có người giữ chỗ"},
        500: {"model": ErrorResponse, "description": "Lỗi máy chủ nội bộ"},
    },
)


@router.get(
    "/",
    response_model=List[RentalBookingResponse],
    summary="[Tài khoản] Danh sách các lịch thuê trang phục",
    description="Khách hàng xem lịch thuê của chính mình; Nhân viên và Quản trị viên xem toàn bộ kèm bộ lọc.",
)
def list_rentals(
    product_id: Optional[int] = Query(None, description="Lọc theo mã sản phẩm"),
    order_status: Optional[str] = Query(None, description="Lọc theo trạng thái: PENDING, CONFIRMED, ACTIVE, RETURNED, CANCELLED"),
    customer_phone: Optional[str] = Query(None, description="Lọc theo số điện thoại (chỉ áp dụng cho Admin/Staff)"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    roles, _ = extract_roles_and_permissions(current_user)
    is_staff_or_admin = "ROLE_ADMIN" in roles or "ROLE_STAFF" in roles

    target_user_id = None if is_staff_or_admin else current_user.id
    phone_filter = customer_phone if is_staff_or_admin else None

    return get_rental_bookings(
        db=db,
        user_id=target_user_id,
        product_id=product_id,
        order_status=order_status,
        customer_phone=phone_filter,
        skip=skip,
        limit=limit,
    )


@router.post(
    "/check-availability",
    response_model=RentalAvailabilityResponse,
    summary="[Public] Kiểm tra lịch trống thuê trang phục",
    description="Khách hàng chưa đăng nhập vẫn có thể kiểm tra xem trang phục có còn lịch trống trong khoảng thời gian mong muốn hay không.",
)
def check_availability(
    payload: RentalAvailabilityCheck,
    db: Session = Depends(get_db),
):
    if payload.start_date > payload.end_date:
        raise BadRequestException(
            message="Ngày bắt đầu phải nhỏ hơn hoặc bằng ngày kết thúc.",
            error_code="INVALID_DATE_RANGE",
        )

    try:
        product = get_rentable_product(db, payload.product_id)
    except BadRequestException as exc:
        return RentalAvailabilityResponse(
            product_id=payload.product_id,
            is_available=False,
            message=exc.message,
        )

    if int(product.stock or 0) <= 0:
        return RentalAvailabilityResponse(
            product_id=payload.product_id,
            is_available=False,
            message="Sản phẩm hiện đã hết hàng trong kho, tạm thời chưa thể đặt thuê.",
        )

    has_conflict = check_rental_overlap(
        db=db,
        product_id=payload.product_id,
        start_date=payload.start_date,
        end_date=payload.end_date,
    )

    if has_conflict:
        return RentalAvailabilityResponse(
            product_id=payload.product_id,
            is_available=False,
            message="Sản phẩm đã có lịch thuê trong khoảng thời gian này.",
        )

    return RentalAvailabilityResponse(
        product_id=payload.product_id,
        is_available=True,
        message="Lịch thuê còn trống, có thể đặt lịch.",
    )


@router.post(
    "/",
    response_model=RentalBookingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="[Khách hàng / Vãng lai] Tạo đơn đặt thuê trang phục",
    description="Khách hàng gửi yêu cầu thuê trang phục theo khoảng ngày mong muốn.",
)
def create_booking(
    payload: RentalBookingCreate,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    if payload.start_date > payload.end_date:
        raise BadRequestException(
            message="Ngày bắt đầu không thể sau ngày kết thúc.",
            error_code="INVALID_DATE_RANGE",
        )

    # 0. Kiểm tra sản phẩm hợp lệ để cho thuê (FOR_RENT + giá thuê > 0 + còn tồn kho)
    product = get_rentable_product(db, payload.product_id)
    if int(product.stock or 0) <= 0:
        raise ConflictException(
            message="Sản phẩm hiện đã hết hàng trong kho, tạm thời chưa thể đặt thuê.",
            error_code="RENTAL_OUT_OF_STOCK",
        )

    # 1. Kiểm tra trùng lịch
    if check_rental_overlap(db, payload.product_id, payload.start_date, payload.end_date):
        raise ConflictException(
            message="Sản phẩm đã được đặt thuê trong khoảng thời gian này.",
            error_code="RENTAL_SCHEDULE_CONFLICT",
        )

    # 2. Thử giữ chỗ qua Redis Lock
    if not acquire_rental_hold(payload.product_id, payload.start_date, payload.end_date):
        raise AppException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            message="Đang có người giữ chỗ khung giờ này. Vui lòng thử lại sau giây lát.",
            error_code="RENTAL_SLOT_LOCKED",
        )

    # 3. Lưu đơn thuê vào cơ sở dữ liệu
    user_id = current_user.id if current_user else None
    return create_rental_booking(db=db, booking_in=payload, user_id=user_id)


@router.get(
    "/code/{booking_code}",
    response_model=RentalBookingResponse,
    summary="[Public] Tra cứu đơn thuê theo mã (RENT-...)",
    description="Cho phép khách hàng tra cứu tiến độ đơn thuê trang phục theo mã vận đơn.",
)
def get_by_code(
    booking_code: str,
    db: Session = Depends(get_db),
):
    booking = get_rental_booking_by_code(db=db, booking_code=booking_code)
    if not booking:
        raise NotFoundException(
            message=f"Không tìm thấy đơn thuê với mã '{booking_code}'.",
            error_code="RENTAL_NOT_FOUND",
        )
    return booking


@router.get(
    "/{booking_id}",
    response_model=RentalBookingResponse,
    summary="[Tài khoản] Chi tiết lịch thuê theo ID",
)
def get_booking(
    booking_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    booking = get_rental_booking_by_id(db=db, booking_id=booking_id)
    if not booking:
        raise NotFoundException(
            message=f"Không tìm thấy lịch thuê với ID {booking_id}.",
            error_code="RENTAL_NOT_FOUND",
        )

    roles, _ = extract_roles_and_permissions(current_user)
    is_staff_or_admin = "ROLE_ADMIN" in roles or "ROLE_STAFF" in roles

    if not is_staff_or_admin and booking.user_id != current_user.id:
        raise ForbiddenException(
            message="Bạn không có quyền truy cập lịch thuê này.",
            error_code="INSUFFICIENT_PERMISSIONS",
        )

    return booking


@router.patch(
    "/{booking_id}/status",
    response_model=RentalBookingResponse,
    summary="[Admin/Staff] Cập nhật trạng thái đơn thuê & tiền cọc",
    dependencies=[Depends(require_roles("ROLE_ADMIN", "ROLE_STAFF"))],
)
def update_status(
    booking_id: int,
    payload: RentalBookingUpdateStatus,
    db: Session = Depends(get_db),
):
    booking = get_rental_booking_by_id(db=db, booking_id=booking_id)
    if not booking:
        raise NotFoundException(
            message=f"Không tìm thấy lịch thuê với ID {booking_id}.",
            error_code="RENTAL_NOT_FOUND",
        )
    return update_rental_booking(db=db, booking=booking, update_in=payload)


@router.post(
    "/{booking_id}/cancel",
    response_model=RentalBookingResponse,
    summary="[Tài khoản] Hủy yêu cầu thuê trang phục",
    description="Khách hàng có thể hủy đơn thuê nếu đơn vẫn đang ở trạng thái PENDING.",
)
def cancel_booking(
    booking_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    booking = get_rental_booking_by_id(db=db, booking_id=booking_id)
    if not booking:
        raise NotFoundException(
            message=f"Không tìm thấy lịch thuê với ID {booking_id}.",
            error_code="RENTAL_NOT_FOUND",
        )

    roles, _ = extract_roles_and_permissions(current_user)
    is_staff_or_admin = "ROLE_ADMIN" in roles or "ROLE_STAFF" in roles

    return cancel_rental_booking(
        db=db,
        booking=booking,
        user_id=current_user.id,
        is_staff_or_admin=is_staff_or_admin,
    )
