import uuid
from datetime import datetime, timezone
from typing import List, Optional
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth.models import User
from app.core.exceptions import (
    BadRequestException,
    ForbiddenException,
)
from app.orders.models import Order, Payment, Shipment
from app.orders.schemas import OrderCreate, OrderUpdateStatus
from app.products.models import Product


def generate_order_code() -> str:
    """Tạo mã đơn hàng định dạng HMOOB-YYYYMMDD-XXXX."""
    date_str = datetime.now().strftime("%Y%m%d")
    short_uuid = uuid.uuid4().hex[:6].upper()
    return f"HMOOB-{date_str}-{short_uuid}"


VALID_ORDER_TYPES = {"BUY", "RENT", "TAILOR"}
VALID_PAYMENT_METHODS = {"COD", "BANK_TRANSFER", "VNPAY"}
VALID_ORDER_STATUSES = {"PENDING", "CONFIRMED", "PROCESSING", "SHIPPED", "COMPLETED", "CANCELLED"}
VALID_PAYMENT_STATUSES = {"PENDING", "UNPAID", "PENDING_VERIFICATION", "PAID", "FAILED", "REFUNDED"}


def validate_payment_method(payment_method: str) -> str:
    """Chuẩn hóa và kiểm tra phương thức thanh toán hợp lệ."""
    payment_method_upper = payment_method.upper()
    if payment_method_upper not in VALID_PAYMENT_METHODS:
        raise BadRequestException(
            message=f"Phương thức thanh toán '{payment_method}' không hợp lệ. Cho phép: {', '.join(sorted(VALID_PAYMENT_METHODS))}",
            error_code="INVALID_PAYMENT_METHOD",
        )
    return payment_method_upper


def _order_load_options():
    return (
        selectinload(Order.items),
        selectinload(Order.payments),
        selectinload(Order.shipment),
    )


def resolve_order_contact_info(
    db: Session,
    user_id: Optional[int],
    customer_name: Optional[str],
    customer_phone: Optional[str],
    shipping_address: Optional[str],
) -> tuple[str, str, str]:
    """Lấy thông tin người nhận từ payload hoặc hồ sơ tài khoản, báo lỗi nếu thiếu."""
    resolved_name = customer_name
    resolved_phone = customer_phone
    resolved_address = shipping_address

    if user_id:
        user = db.get(User, user_id)
        if user:
            if not resolved_name:
                resolved_name = (
                    user.profile.full_name
                    if user.profile and user.profile.full_name
                    else user.username
                )
            if not resolved_phone:
                resolved_phone = user.phone
            if not resolved_address and user.profile:
                resolved_address = user.profile.address

    if not resolved_name or not resolved_phone or not resolved_address:
        raise BadRequestException(
            message="Vui lòng cung cấp đầy đủ họ tên (customer_name), số điện thoại (customer_phone) và địa chỉ nhận hàng (shipping_address) để chúng tôi liên hệ giao hàng.",
            error_code="MISSING_CONTACT_INFO",
        )

    return resolved_name, resolved_phone, resolved_address


def create_order(
    db: Session,
    order_in: OrderCreate,
    user_id: Optional[int] = None,
) -> Order:
    """Tạo đơn hàng mới kèm bản ghi thanh toán chuẩn hóa trong `payments`."""
    order_type_upper = order_in.order_type.upper()
    if order_type_upper not in VALID_ORDER_TYPES:
        raise BadRequestException(
            message=f"Loại đơn hàng '{order_in.order_type}' không hợp lệ. Cho phép: {', '.join(sorted(VALID_ORDER_TYPES))}",
            error_code="INVALID_ORDER_TYPE",
        )

    payment_method_upper = validate_payment_method(order_in.payment_method)
    customer_name, customer_phone, shipping_address = resolve_order_contact_info(
        db=db,
        user_id=user_id,
        customer_name=order_in.customer_name,
        customer_phone=order_in.customer_phone,
        shipping_address=order_in.shipping_address,
    )

    order = Order(
        user_id=user_id,
        order_code=generate_order_code(),
        customer_name=customer_name,
        customer_phone=customer_phone,
        shipping_address=shipping_address,
        order_type=order_type_upper,
        total_amount=order_in.total_amount,
        status="PENDING",
        notes=order_in.notes,
        payments=[
            Payment(
                payment_type="FULL",
                method=payment_method_upper,
                amount=order_in.total_amount,
                status="PENDING",
            )
        ],
    )
    db.add(order)
    db.commit()
    return get_order_by_id(db, order.id)  # type: ignore[return-value]


def get_orders(
    db: Session,
    user_id: Optional[int] = None,
    order_type: Optional[str] = None,
    customer_phone: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
) -> List[Order]:
    """Lấy danh sách đơn hàng."""
    stmt = select(Order).options(*_order_load_options())
    if user_id:
        stmt = stmt.where(Order.user_id == user_id)
    if order_type:
        stmt = stmt.where(Order.order_type == order_type.upper())
    if customer_phone:
        stmt = stmt.where(Order.customer_phone == customer_phone)
    stmt = stmt.order_by(Order.id.desc()).offset(skip).limit(limit)
    return list(db.scalars(stmt).all())


def get_order_by_id(db: Session, order_id: int) -> Optional[Order]:
    """Tìm đơn hàng theo ID."""
    stmt = select(Order).options(*_order_load_options()).where(Order.id == order_id)
    return db.scalar(stmt)


def get_order_by_code(db: Session, order_code: str) -> Optional[Order]:
    """Tìm đơn hàng theo mã đơn."""
    stmt = select(Order).options(*_order_load_options()).where(Order.order_code == order_code)
    return db.scalar(stmt)


def _restore_buy_order_stock(db: Session, order: Order) -> None:
    """Hoàn trả tồn kho cho các sản phẩm trong đơn mua sắm khi hủy đơn."""
    if order.order_type == "BUY" and order.items:
        for item in order.items:
            if item.product_id:
                product = db.get(Product, item.product_id)
                if product:
                    product.stock = int(product.stock or 0) + int(item.quantity or 0)


def _ensure_shipment(order: Order) -> Shipment:
    if order.shipment is None:
        order.shipment = Shipment(order_id=order.id, status="PENDING")
    return order.shipment


def update_order(db: Session, order: Order, update_in: OrderUpdateStatus) -> Order:
    """Cập nhật trạng thái xử lý, thanh toán và vận chuyển cho đơn hàng."""
    if update_in.status:
        upper_st = update_in.status.upper()
        if upper_st not in VALID_ORDER_STATUSES:
            raise BadRequestException(
                message=f"Trạng thái đơn hàng '{update_in.status}' không hợp lệ. Cho phép: {', '.join(sorted(VALID_ORDER_STATUSES))}",
                error_code="INVALID_STATUS",
            )
        if order.status == "CANCELLED" and upper_st != "CANCELLED":
            raise BadRequestException(
                message="Đơn hàng đã bị hủy trước đó, không thể chuyển sang trạng thái khác.",
                error_code="ORDER_ALREADY_CANCELLED",
            )
        if upper_st == "CANCELLED" and order.status != "CANCELLED":
            _restore_buy_order_stock(db, order)
        if upper_st == "SHIPPED":
            ship = _ensure_shipment(order)
            ship.status = "SHIPPING"
            if not ship.shipped_at:
                ship.shipped_at = datetime.now(timezone.utc)
        elif upper_st == "COMPLETED" and order.shipment is not None:
            order.shipment.status = "DELIVERED"
            if not order.shipment.delivered_at:
                order.shipment.delivered_at = datetime.now(timezone.utc)
        order.status = upper_st

    if update_in.payment_status:
        upper_pay = update_in.payment_status.upper()
        if upper_pay not in VALID_PAYMENT_STATUSES:
            raise BadRequestException(
                message=f"Trạng thái thanh toán '{update_in.payment_status}' không hợp lệ. Cho phép: {', '.join(sorted(VALID_PAYMENT_STATUSES))}",
                error_code="INVALID_PAYMENT_STATUS",
            )
        pay = order.primary_payment
        if pay is None:
            pay = Payment(
                order_id=order.id,
                payment_type="FULL",
                method="COD",
                amount=order.total_amount,
                status=upper_pay,
            )
            order.payments.append(pay)
        else:
            pay.status = upper_pay
        if upper_pay == "PAID" and not pay.paid_at:
            pay.paid_at = datetime.now(timezone.utc)

    if update_in.shipping_carrier is not None or update_in.tracking_code is not None:
        ship = _ensure_shipment(order)
        if update_in.shipping_carrier is not None:
            ship.carrier = update_in.shipping_carrier
        if update_in.tracking_code is not None:
            ship.tracking_code = update_in.tracking_code

    if update_in.staff_notes is not None:
        order.staff_notes = update_in.staff_notes

    db.commit()
    return get_order_by_id(db, order.id)  # type: ignore[return-value]


def cancel_order(
    db: Session,
    order: Order,
    user_id: Optional[int] = None,
    is_staff_or_admin: bool = False,
) -> Order:
    """Hủy đơn hàng (khách chỉ được hủy khi PENDING; staff/admin có thể hủy bất kỳ lúc nào trước khi hoàn tất)."""
    if not is_staff_or_admin and order.user_id != user_id:
        raise ForbiddenException(
            message="Bạn không có quyền thao tác trên đơn hàng này.",
            error_code="INSUFFICIENT_PERMISSIONS",
        )

    if order.status == "CANCELLED":
        raise BadRequestException(
            message="Đơn hàng này đã được hủy trước đó.",
            error_code="ORDER_ALREADY_CANCELLED",
        )

    if order.status == "COMPLETED":
        raise BadRequestException(
            message="Đơn hàng đã hoàn tất, không thể hủy.",
            error_code="ORDER_CANNOT_BE_CANCELLED",
        )

    if order.status not in ["PENDING"] and not is_staff_or_admin:
        raise BadRequestException(
            message="Đơn hàng đang được xử lý hoặc đã hoàn tất, không thể tự hủy. Vui lòng liên hệ nhân viên.",
            error_code="ORDER_CANNOT_BE_CANCELLED",
        )

    _restore_buy_order_stock(db, order)

    order.status = "CANCELLED"
    db.commit()
    return get_order_by_id(db, order.id)  # type: ignore[return-value]
