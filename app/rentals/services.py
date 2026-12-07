import uuid
from datetime import date, datetime, timezone
from typing import List, Optional
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.auth.models import User
from app.categories.models import ProductCategoryLink
from app.core.config import settings
from app.core.exceptions import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
)
from app.core.redis import get_redis
from app.orders.models import Order, Payment
from app.products.models import Product
from app.rentals.models import RentalBooking
from app.rentals.schemas import RentalBookingCreate, RentalBookingUpdateStatus


def get_rentable_product(db: Session, product_id: int) -> Product:
    """Nạp sản phẩm kèm danh mục và xác thực có hỗ trợ cho thuê (FOR_RENT + giá thuê > 0)."""
    product = db.scalar(
        select(Product)
        .options(selectinload(Product.category_links).selectinload(ProductCategoryLink.category))
        .where(Product.id == product_id)
    )
    if not product:
        raise NotFoundException(
            message=f"Không tìm thấy sản phẩm thuê với ID {product_id}.",
            error_code="PRODUCT_NOT_FOUND",
        )
    if not product.is_active or not product.is_for_rent:
        raise BadRequestException(
            message=f"Sản phẩm '{product.name}' hiện không thuộc danh mục cho thuê hoặc không khả dụng cho dịch vụ thuê trang phục.",
            error_code="PRODUCT_NOT_FOR_RENT",
        )
    return product


def generate_rental_code() -> str:
    """Tạo mã đơn thuê trang phục định dạng RENT-YYYYMMDD-XXXX."""
    date_str = datetime.now().strftime("%Y%m%d")
    short_uuid = uuid.uuid4().hex[:6].upper()
    return f"RENT-{date_str}-{short_uuid}"


def _rental_load_options():
    return (joinedload(RentalBooking.order).selectinload(Order.payments),)


def _sync_rental_deposit_payment(order: Order, deposit_amount: float, deposit_status: str) -> None:
    """Đồng bộ trạng thái tiền cọc thuê đồ vào bảng `payments` dùng chung."""
    pay_status = "PENDING"
    if deposit_status == "DEPOSITED":
        pay_status = "PAID"
    elif deposit_status == "REFUNDED":
        pay_status = "REFUNDED"

    dep_payment = order.deposit_payment
    if dep_payment is None:
        dep_payment = Payment(
            order_id=order.id,
            payment_type="DEPOSIT",
            method="BANK_TRANSFER",
            amount=float(deposit_amount or 0.0),
            status=pay_status,
            paid_at=datetime.now(timezone.utc) if pay_status == "PAID" else None,
        )
        order.payments.append(dep_payment)
    else:
        dep_payment.amount = float(deposit_amount or 0.0)
        dep_payment.status = pay_status
        if pay_status == "PAID" and not dep_payment.paid_at:
            dep_payment.paid_at = datetime.now(timezone.utc)


def check_rental_overlap(
    db: Session,
    product_id: int,
    start_date: date,
    end_date: date,
    exclude_booking_id: Optional[int] = None,
) -> bool:
    """Checks if overlapping active/confirmed/pending bookings exhaust available stock."""
    product = db.get(Product, product_id)
    if not product:
        return True
    capacity = max(0, int(product.stock or 0))
    if capacity <= 0:
        return True
    conditions = [
        RentalBooking.product_id == product_id,
        Order.status.in_(["PENDING", "CONFIRMED", "ACTIVE"]),
        RentalBooking.start_date <= end_date,
        RentalBooking.end_date >= start_date,
    ]
    if exclude_booking_id is not None:
        conditions.append(RentalBooking.id != exclude_booking_id)
    overlapping_count = int(
        db.scalar(
            select(func.count(RentalBooking.id))
            .join(Order, RentalBooking.order_id == Order.id)
            .where(and_(*conditions))
        )
        or 0
    )
    return overlapping_count >= capacity


def acquire_rental_hold(
    product_id: int,
    start_date: date,
    end_date: date,
    ttl_seconds: Optional[int] = None,
) -> bool:
    """Attempts to place a temporary Redis lock/hold for reserving a slot during checkout."""
    redis = get_redis()
    if not redis:
        return True

    effective_ttl = ttl_seconds or settings.rental_hold_ttl_seconds
    lock_key = f"rental:hold:{product_id}:{start_date}:{end_date}"
    try:
        acquired = redis.set(lock_key, "locked", nx=True, ex=effective_ttl)
        return bool(acquired)
    except Exception:
        return True


def release_rental_hold(product_id: int, start_date: date, end_date: date) -> None:
    """Releases the temporary Redis hold."""
    redis = get_redis()
    if redis:
        lock_key = f"rental:hold:{product_id}:{start_date}:{end_date}"
        try:
            redis.delete(lock_key)
        except Exception:
            pass


def create_rental_booking(
    db: Session,
    booking_in: RentalBookingCreate,
    user_id: Optional[int] = None,
) -> RentalBooking:
    """Tạo đơn thuê trang phục mới gắn với bảng gốc `orders` và bảng `payments`."""
    product = get_rentable_product(db, booking_in.product_id)

    customer_name = booking_in.customer_name
    customer_phone = booking_in.customer_phone
    customer_address: Optional[str] = None

    if user_id:
        user = db.get(User, user_id)
        if user:
            if not customer_name:
                customer_name = (
                    user.profile.full_name
                    if user.profile and user.profile.full_name
                    else user.username
                )
            if not customer_phone:
                customer_phone = user.phone
            if user.profile:
                customer_address = user.profile.address

    if not customer_name or not customer_phone:
        raise BadRequestException(
            message="Vui lòng cung cấp họ tên và số điện thoại liên lạc để đặt thuê đồ.",
            error_code="MISSING_CONTACT_INFO",
        )

    days = (booking_in.end_date - booking_in.start_date).days + 1
    total_price = (
        booking_in.total_price
        if (booking_in.total_price and booking_in.total_price > 0)
        else float(days * product.rental_price_per_day)
    )
    deposit_amount = float(booking_in.deposit_amount or 0.0)

    order = Order(
        order_code=generate_rental_code(),
        user_id=user_id,
        order_type="RENT",
        customer_name=customer_name,
        customer_phone=customer_phone,
        shipping_address=customer_address,
        total_amount=total_price,
        status="PENDING",
    )
    db.add(order)
    db.flush()

    booking = RentalBooking(
        order_id=order.id,
        product_id=booking_in.product_id,
        start_date=booking_in.start_date,
        end_date=booking_in.end_date,
        deposit_amount=deposit_amount,
        deposit_status="PENDING_DEPOSIT",
    )
    db.add(booking)
    _sync_rental_deposit_payment(order, deposit_amount=deposit_amount, deposit_status="PENDING_DEPOSIT")

    db.commit()
    return get_rental_booking_by_id(db, booking.id)  # type: ignore[return-value]


def get_rental_bookings(
    db: Session,
    user_id: Optional[int] = None,
    product_id: Optional[int] = None,
    order_status: Optional[str] = None,
    customer_phone: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
) -> List[RentalBooking]:
    """Retrieves list of rental bookings with filters."""
    stmt = (
        select(RentalBooking)
        .join(Order, RentalBooking.order_id == Order.id)
        .options(*_rental_load_options())
    )
    if user_id is not None:
        stmt = stmt.where(Order.user_id == user_id)
    if product_id is not None:
        stmt = stmt.where(RentalBooking.product_id == product_id)
    if order_status is not None:
        stmt = stmt.where(Order.status == order_status.upper())
    if customer_phone is not None:
        stmt = stmt.where(Order.customer_phone == customer_phone)
    stmt = stmt.order_by(RentalBooking.id.desc()).offset(skip).limit(limit)
    return list(db.scalars(stmt).all())


def get_rental_booking_by_id(db: Session, booking_id: int) -> Optional[RentalBooking]:
    """Tìm đơn thuê trang phục theo ID."""
    stmt = (
        select(RentalBooking)
        .options(*_rental_load_options())
        .where(RentalBooking.id == booking_id)
    )
    return db.scalar(stmt)


def get_rental_booking_by_code(db: Session, booking_code: str) -> Optional[RentalBooking]:
    """Tìm đơn thuê trang phục theo mã đơn (cho tra cứu công khai)."""
    stmt = (
        select(RentalBooking)
        .join(Order, RentalBooking.order_id == Order.id)
        .options(*_rental_load_options())
        .where(Order.order_code == booking_code)
    )
    return db.scalar(stmt)


VALID_RENTAL_STATUSES = {"PENDING", "CONFIRMED", "ACTIVE", "RETURNED", "CANCELLED"}
VALID_RENTAL_DEPOSIT_STATUSES = {"PENDING_DEPOSIT", "DEPOSITED", "REFUNDED"}


def update_rental_booking(
    db: Session,
    booking: RentalBooking,
    update_in: RentalBookingUpdateStatus,
) -> RentalBooking:
    """Cập nhật trạng thái đơn thuê, tiền cọc và ghi chú của nhân viên."""
    order = booking.order

    if update_in.status:
        upper_st = update_in.status.upper()
        if upper_st not in VALID_RENTAL_STATUSES:
            raise BadRequestException(
                message=f"Trạng thái '{update_in.status}' không hợp lệ. Cho phép: {', '.join(sorted(VALID_RENTAL_STATUSES))}",
                error_code="INVALID_STATUS",
            )
        if upper_st in {"CONFIRMED", "ACTIVE"} and order.status not in {"CONFIRMED", "ACTIVE"}:
            product = get_rentable_product(db, booking.product_id)
            if int(product.stock or 0) <= 0:
                raise ConflictException(
                    message="Sản phẩm hiện đã hết hàng trong kho (có thể đã được mua đứt), không thể xác nhận lịch thuê.",
                    error_code="RENTAL_OUT_OF_STOCK",
                )
            if check_rental_overlap(
                db,
                booking.product_id,
                booking.start_date,
                booking.end_date,
                exclude_booking_id=booking.id,
            ):
                raise ConflictException(
                    message="Khoảng ngày này đã hết số lượng trang phục khả dụng để xác nhận thêm lịch thuê.",
                    error_code="RENTAL_SCHEDULE_CONFLICT",
                )
        order.status = upper_st

    if update_in.deposit_status:
        upper_dep = update_in.deposit_status.upper()
        if upper_dep not in VALID_RENTAL_DEPOSIT_STATUSES:
            raise BadRequestException(
                message=f"Trạng thái cọc '{update_in.deposit_status}' không hợp lệ. Cho phép: {', '.join(sorted(VALID_RENTAL_DEPOSIT_STATUSES))}",
                error_code="INVALID_DEPOSIT_STATUS",
            )
        booking.deposit_status = upper_dep

    if update_in.deposit_amount is not None:
        booking.deposit_amount = update_in.deposit_amount
        if booking.deposit_amount > 0 and not update_in.deposit_status:
            booking.deposit_status = "DEPOSITED"

    if update_in.deposit_status is not None or update_in.deposit_amount is not None:
        _sync_rental_deposit_payment(
            order,
            deposit_amount=booking.deposit_amount,
            deposit_status=booking.deposit_status,
        )

    if update_in.staff_notes is not None:
        order.staff_notes = update_in.staff_notes

    order.updated_at = datetime.now(timezone.utc)
    db.commit()
    return get_rental_booking_by_id(db, booking.id)  # type: ignore[return-value]


def cancel_rental_booking(
    db: Session,
    booking: RentalBooking,
    user_id: Optional[int] = None,
    is_staff_or_admin: bool = False,
) -> RentalBooking:
    """Hủy lịch thuê trang phục."""
    order = booking.order

    if not is_staff_or_admin and order.user_id != user_id:
        raise ForbiddenException(
            message="Bạn không có quyền thao tác trên đơn thuê này.",
            error_code="INSUFFICIENT_PERMISSIONS",
        )

    if order.status not in ["PENDING"] and not is_staff_or_admin:
        raise BadRequestException(
            message="Đơn thuê đã được xác nhận hoặc đang hoạt động, không thể tự hủy. Vui lòng liên hệ nhân viên.",
            error_code="RENTAL_CANNOT_BE_CANCELLED",
        )

    order.status = "CANCELLED"
    order.updated_at = datetime.now(timezone.utc)
    db.commit()
    return get_rental_booking_by_id(db, booking.id)  # type: ignore[return-value]
