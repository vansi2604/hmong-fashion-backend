import uuid
from datetime import datetime, timezone
from typing import List, Optional
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.auth.models import User
from app.categories.models import ProductCategoryLink
from app.core.exceptions import BadRequestException, ForbiddenException, NotFoundException
from app.orders.models import Order, Payment, Shipment
from app.products.models import Product
from app.tailors.models import TailorOrder
from app.tailors.schemas import (
    TailorOrderCreate,
    TailorOrderUpdateStatus,
    TailorPaymentConfirm,
    TailorPaymentSubmit,
)


VALID_TAILOR_PAYMENT_METHODS = {"BANK_TRANSFER", "VNPAY"}
VALID_TAILOR_PAYMENT_STATUSES = {"UNPAID", "PENDING_VERIFICATION", "PAID", "REFUNDED"}


def generate_tailor_code() -> str:
    """Tạo mã đơn may đo định dạng TAILOR-YYYYMMDD-XXXX."""
    date_str = datetime.now().strftime("%Y%m%d")
    short_uuid = uuid.uuid4().hex[:6].upper()
    return f"TAILOR-{date_str}-{short_uuid}"


def _tailor_load_options():
    return (
        joinedload(TailorOrder.order).selectinload(Order.payments),
        joinedload(TailorOrder.order).selectinload(Order.shipment),
    )


def _validate_tailor_payment_method(payment_method: str) -> str:
    upper_method = (payment_method or "").strip().upper()
    if upper_method == "COD":
        raise BadRequestException(
            message="Đơn may đo theo yêu cầu bắt buộc thanh toán trước giá trang phục (BANK_TRANSFER hoặc VNPAY), không hỗ trợ COD.",
            error_code="PREPAYMENT_REQUIRED",
        )
    if upper_method not in VALID_TAILOR_PAYMENT_METHODS:
        raise BadRequestException(
            message=f"Phương thức thanh toán '{payment_method}' không hợp lệ. Cho phép: {', '.join(sorted(VALID_TAILOR_PAYMENT_METHODS))}",
            error_code="INVALID_PAYMENT_METHOD",
        )
    return upper_method


def _get_or_create_tailor_payment(
    order: Order,
    payment_type: str = "FULL",
    default_method: str = "BANK_TRANSFER",
    default_status: str = "UNPAID",
) -> Payment:
    for pay in reversed(order.payments):
        if pay.payment_type == payment_type:
            return pay
    pay = Payment(
        order_id=order.id,
        payment_type=payment_type,
        method=default_method,
        amount=float(order.total_amount or 0.0) if payment_type == "FULL" else 0.0,
        status=default_status,
    )
    order.payments.append(pay)
    return pay


def _get_or_create_shipment(order: Order) -> Shipment:
    if order.shipment is None:
        order.shipment = Shipment(order_id=order.id, status="PENDING")
    return order.shipment


def create_tailor_order(
    db: Session,
    order_in: TailorOrderCreate,
    user_id: Optional[int] = None,
) -> TailorOrder:
    """
    Tạo mới đơn may đo theo yêu cầu gắn với bảng gốc `orders` và bảng `payments`.
    Trạng thái ban đầu: PENDING_PAYMENT (Chờ thanh toán trước giá trang phục trước khi may).
    """
    payment_method_upper = _validate_tailor_payment_method(order_in.payment_method)

    customer_name = order_in.customer_name
    customer_phone = order_in.customer_phone
    customer_address = order_in.customer_address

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
            if not customer_address and user.profile:
                customer_address = user.profile.address

    if not customer_name or not customer_phone:
        raise BadRequestException(
            message="Vui lòng cung cấp họ tên và số điện thoại để xác nhận đơn may và giao hàng.",
            error_code="MISSING_CONTACT_INFO",
        )

    if not customer_address or not customer_address.strip():
        raise BadRequestException(
            message="Vui lòng cung cấp địa chỉ nhận hàng sau khi may hoàn thành.",
            error_code="MISSING_SHIPPING_ADDRESS",
        )

    measurements_data = order_in.measurements.model_dump(exclude_none=True) if order_in.measurements else {}
    if order_in.height is not None and "height" not in measurements_data:
        measurements_data["height"] = order_in.height
    if order_in.weight is not None and "weight" not in measurements_data:
        measurements_data["weight"] = order_in.weight

    if not measurements_data:
        raise BadRequestException(
            message="Vui lòng cung cấp ít nhất thông tin chiều cao (height) hoặc số đo cơ thể để xưởng thực hiện may đo.",
            error_code="MISSING_MEASUREMENTS",
        )

    product_id: Optional[int] = None
    product_name: Optional[str] = None
    design_code = (order_in.design_code or "").strip()
    design_image_url = order_in.design_image_url
    total_amount = 0.0

    if order_in.product_id is not None:
        product = db.scalar(
            select(Product)
            .options(selectinload(Product.category_links).selectinload(ProductCategoryLink.category))
            .where(Product.id == order_in.product_id)
        )
        if not product:
            raise NotFoundException(
                message=f"Không tìm thấy sản phẩm may đo với ID {order_in.product_id}.",
                error_code="PRODUCT_NOT_FOUND",
            )
        if not product.is_active or not product.is_for_tailor:
            raise BadRequestException(
                message=f"Sản phẩm '{product.name}' không thuộc danh mục may đo theo yêu cầu (CUSTOM_TAILOR).",
                error_code="PRODUCT_NOT_FOR_TAILOR",
            )
        product_id = product.id
        product_name = product.name
        design_code = design_code or product.slug
        design_image_url = design_image_url or product.primary_image_url
        total_amount = float(product.price)
    elif not design_code:
        raise BadRequestException(
            message="Vui lòng chọn sản phẩm may đo (product_id) hoặc nhập mã mẫu thiết kế (design_code).",
            error_code="MISSING_DESIGN_CODE",
        )

    order = Order(
        order_code=generate_tailor_code(),
        user_id=user_id,
        order_type="TAILOR",
        customer_name=customer_name,
        customer_phone=customer_phone,
        shipping_address=customer_address.strip(),
        total_amount=total_amount,
        status="PENDING_PAYMENT",
        notes=order_in.notes,
        staff_notes=None,
        payments=[
            Payment(
                payment_type="FULL",
                method=payment_method_upper,
                amount=total_amount,
                status="UNPAID",
            )
        ],
    )
    db.add(order)
    db.flush()

    tailor_order = TailorOrder(
        order_id=order.id,
        product_id=product_id,
        product_name=product_name,
        design_code=design_code,
        design_image_url=design_image_url,
        measurements=measurements_data,
    )
    db.add(tailor_order)
    db.commit()
    return get_tailor_order_by_id(db, tailor_order.id)  # type: ignore[return-value]


def get_tailor_orders(
    db: Session,
    user_id: Optional[int] = None,
    design_code: Optional[str] = None,
    order_status: Optional[str] = None,
    customer_phone: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
) -> List[TailorOrder]:
    """Lấy danh sách các đơn may đo (có phân quyền theo user_id và các bộ lọc)."""
    stmt = (
        select(TailorOrder)
        .join(Order, TailorOrder.order_id == Order.id)
        .options(*_tailor_load_options())
    )
    if user_id:
        stmt = stmt.where(Order.user_id == user_id)
    if design_code:
        stmt = stmt.where(TailorOrder.design_code == design_code)
    if order_status:
        stmt = stmt.where(Order.status == order_status.upper())
    if customer_phone:
        stmt = stmt.where(Order.customer_phone == customer_phone)
    stmt = stmt.order_by(TailorOrder.id.desc()).offset(skip).limit(limit)
    return list(db.scalars(stmt).all())


def get_tailor_order_by_id(db: Session, order_id: int) -> Optional[TailorOrder]:
    """Tìm đơn may đo theo ID."""
    stmt = (
        select(TailorOrder)
        .options(*_tailor_load_options())
        .where(TailorOrder.id == order_id)
    )
    return db.scalar(stmt)


def get_tailor_order_by_code(db: Session, order_code: str) -> Optional[TailorOrder]:
    """Tìm đơn may đo theo mã đơn (cho tra cứu công khai)."""
    stmt = (
        select(TailorOrder)
        .join(Order, TailorOrder.order_id == Order.id)
        .options(*_tailor_load_options())
        .where(Order.order_code == order_code)
    )
    return db.scalar(stmt)


VALID_TAILOR_STATUSES = {
    "PENDING_PAYMENT",
    "PENDING_CONFIRMATION",
    "PAID",
    "CONFIRMED",
    "MEASURING",
    "IN_PROGRESS",
    "READY",
    "SHIPPING",
    "DELIVERED",
    "CANCELLED",
}

PRODUCTION_AND_DELIVERY_STATUSES = {
    "MEASURING",
    "IN_PROGRESS",
    "READY",
    "SHIPPING",
    "DELIVERED",
}

VALID_DEPOSIT_STATUSES = {
    "PENDING_DEPOSIT",
    "DEPOSITED",
    "REFUNDED",
}


def submit_tailor_payment(
    db: Session,
    order: TailorOrder,
    payload: TailorPaymentSubmit,
    user_id: Optional[int] = None,
    is_staff_or_admin: bool = False,
) -> TailorOrder:
    """Khách hàng gửi xác nhận đã thanh toán trước giá trang phục (chờ nhân viên đối soát)."""
    root_order = order.order

    if root_order.user_id is not None and not is_staff_or_admin and root_order.user_id != user_id:
        raise ForbiddenException(
            message="Bạn không có quyền thao tác thanh toán trên đơn may đo này.",
            error_code="INSUFFICIENT_PERMISSIONS",
        )
    if root_order.status == "CANCELLED":
        raise BadRequestException(
            message="Đơn may đo đã bị hủy, không thể thanh toán.",
            error_code="TAILOR_ORDER_CANCELLED",
        )
    if order.payment_status == "PAID":
        raise BadRequestException(
            message="Đơn may đo này đã được thanh toán hoàn tất.",
            error_code="ALREADY_PAID",
        )
    if order.payment_status == "REFUNDED":
        raise BadRequestException(
            message="Đơn may đo đã được hoàn tiền, không thể thanh toán lại.",
            error_code="TAILOR_ORDER_REFUNDED",
        )
    if float(root_order.total_amount or 0) <= 0:
        raise BadRequestException(
            message="Đơn may đo chưa có giá chính thức để thanh toán.",
            error_code="TAILOR_PRICE_NOT_SET",
        )

    payment = _get_or_create_tailor_payment(root_order, payment_type="FULL")
    if payload.payment_method:
        payment.method = _validate_tailor_payment_method(payload.payment_method)
    if payload.payment_proof_url is not None:
        payment.proof_url = payload.payment_proof_url
    if payload.payment_note is not None:
        payment.note = payload.payment_note
    payment.amount = float(root_order.total_amount)
    payment.status = "PENDING_VERIFICATION"

    root_order.updated_at = datetime.now(timezone.utc)
    db.commit()
    return get_tailor_order_by_id(db, order.id)  # type: ignore[return-value]


def confirm_tailor_payment(
    db: Session,
    order: TailorOrder,
    payload: Optional[TailorPaymentConfirm] = None,
) -> TailorOrder:
    """Admin/Staff xác nhận đã nhận thanh toán trước đủ giá trang phục, mở khóa bước may."""
    root_order = order.order

    if root_order.status == "CANCELLED":
        raise BadRequestException(
            message="Đơn may đo đã bị hủy, không thể xác nhận thanh toán.",
            error_code="TAILOR_ORDER_CANCELLED",
        )
    if float(root_order.total_amount or 0) <= 0:
        raise BadRequestException(
            message="Vui lòng cập nhật giá trang phục (estimated_price) trước khi xác nhận thanh toán.",
            error_code="TAILOR_PRICE_NOT_SET",
        )

    payment = _get_or_create_tailor_payment(root_order, payment_type="FULL")
    payment.amount = float(root_order.total_amount)
    payment.status = "PAID"
    payment.paid_at = datetime.now(timezone.utc)

    if root_order.status in {"PENDING_PAYMENT", "PENDING_CONFIRMATION"}:
        root_order.status = "PAID"
    if payload and payload.staff_notes is not None:
        root_order.staff_notes = payload.staff_notes
    root_order.updated_at = datetime.now(timezone.utc)

    db.commit()
    return get_tailor_order_by_id(db, order.id)  # type: ignore[return-value]


def update_tailor_order(
    db: Session,
    order: TailorOrder,
    update_in: TailorOrderUpdateStatus,
) -> TailorOrder:
    """Cập nhật giá, tiến độ may đo và giao hàng theo State Guards (bắt buộc thanh toán trước khi may)."""
    root_order = order.order

    if root_order.status == "CANCELLED" and (not update_in.status or update_in.status.upper() != "CANCELLED"):
        raise BadRequestException(
            message="Đơn may đo đã bị hủy, không thể cập nhật trạng thái xử lý.",
            error_code="TAILOR_ORDER_CANCELLED",
        )
    if root_order.status == "DELIVERED" and update_in.status and update_in.status.upper() != "DELIVERED":
        raise BadRequestException(
            message="Đơn may đo đã giao hoàn tất, không thể chuyển ngược trạng thái.",
            error_code="TAILOR_ORDER_ALREADY_DELIVERED",
        )

    if update_in.estimated_price is not None:
        root_order.total_amount = update_in.estimated_price
        full_payment = _get_or_create_tailor_payment(root_order, payment_type="FULL")
        if full_payment.status in {"UNPAID", "PENDING_VERIFICATION"}:
            full_payment.amount = update_in.estimated_price

    if update_in.deposit_status or update_in.deposit_amount is not None:
        dep_payment = _get_or_create_tailor_payment(
            root_order,
            payment_type="DEPOSIT",
            default_method=order.payment_method,
            default_status="UNPAID",
        )
        if update_in.deposit_status:
            upper_dep = update_in.deposit_status.upper()
            if upper_dep not in VALID_DEPOSIT_STATUSES:
                raise BadRequestException(
                    message=f"Trạng thái cọc '{update_in.deposit_status}' không hợp lệ. Cho phép: {', '.join(sorted(VALID_DEPOSIT_STATUSES))}",
                    error_code="INVALID_DEPOSIT_STATUS",
                )
            if upper_dep == "DEPOSITED":
                dep_payment.status = "PAID"
                if not dep_payment.paid_at:
                    dep_payment.paid_at = datetime.now(timezone.utc)
            elif upper_dep == "REFUNDED":
                dep_payment.status = "REFUNDED"
            else:
                dep_payment.status = "UNPAID"

        if update_in.deposit_amount is not None:
            dep_payment.amount = update_in.deposit_amount
            if update_in.deposit_amount > 0 and not update_in.deposit_status:
                dep_payment.status = "PAID"
                if not dep_payment.paid_at:
                    dep_payment.paid_at = datetime.now(timezone.utc)

    if update_in.shipping_carrier is not None or update_in.tracking_code is not None:
        shipment = _get_or_create_shipment(root_order)
        if update_in.shipping_carrier is not None:
            shipment.carrier = update_in.shipping_carrier
        if update_in.tracking_code is not None:
            shipment.tracking_code = update_in.tracking_code

    if update_in.staff_notes is not None:
        root_order.staff_notes = update_in.staff_notes

    if update_in.status:
        upper_status = update_in.status.upper()
        if upper_status not in VALID_TAILOR_STATUSES:
            raise BadRequestException(
                message=f"Trạng thái '{update_in.status}' không hợp lệ. Cho phép: {', '.join(sorted(VALID_TAILOR_STATUSES))}",
                error_code="INVALID_STATUS",
            )

        if upper_status in PRODUCTION_AND_DELIVERY_STATUSES and order.payment_status != "PAID":
            raise BadRequestException(
                message="Đơn may đo bắt buộc phải thanh toán trước giá trang phục (PAID) mới được tiến hành may hoặc giao hàng.",
                error_code="TAILOR_PAYMENT_REQUIRED",
            )

        if upper_status == "READY" and root_order.status not in {
            "PAID",
            "CONFIRMED",
            "MEASURING",
            "IN_PROGRESS",
            "READY",
        }:
            raise BadRequestException(
                message="Chỉ có thể chuyển sang đã may xong (READY) sau khi đơn đã thanh toán hoặc đang may.",
                error_code="TAILOR_INVALID_STATUS_TRANSITION",
            )

        if upper_status == "SHIPPING" and root_order.status not in {"READY", "SHIPPING"}:
            raise BadRequestException(
                message="Chỉ có thể giao hàng sau khi trang phục đã may hoàn thành (READY).",
                error_code="TAILOR_NOT_READY_FOR_SHIPPING",
            )

        if upper_status == "DELIVERED" and root_order.status not in {"READY", "SHIPPING", "DELIVERED"}:
            raise BadRequestException(
                message="Chỉ có thể xác nhận đã giao hàng khi trang phục đã may xong (READY) hoặc đang giao (SHIPPING).",
                error_code="TAILOR_NOT_READY_FOR_DELIVERY",
            )

        if upper_status == "PAID":
            if float(root_order.total_amount or 0) <= 0:
                raise BadRequestException(
                    message="Đơn may đo chưa có giá trang phục để xác nhận đã thanh toán.",
                    error_code="TAILOR_PRICE_NOT_SET",
                )
            full_payment = _get_or_create_tailor_payment(root_order, payment_type="FULL")
            full_payment.amount = float(root_order.total_amount)
            full_payment.status = "PAID"
            if not full_payment.paid_at:
                full_payment.paid_at = datetime.now(timezone.utc)
        elif upper_status == "SHIPPING":
            shipment = _get_or_create_shipment(root_order)
            shipment.status = "SHIPPING"
            if not shipment.shipped_at:
                shipment.shipped_at = datetime.now(timezone.utc)
        elif upper_status == "DELIVERED":
            shipment = _get_or_create_shipment(root_order)
            shipment.status = "DELIVERED"
            if not shipment.delivered_at:
                shipment.delivered_at = datetime.now(timezone.utc)

        root_order.status = upper_status

    root_order.updated_at = datetime.now(timezone.utc)
    db.commit()
    return get_tailor_order_by_id(db, order.id)  # type: ignore[return-value]


def cancel_tailor_order(
    db: Session,
    order: TailorOrder,
    user_id: Optional[int] = None,
    is_staff_or_admin: bool = False,
) -> TailorOrder:
    """Hủy đơn may đo (khách chỉ được hủy trước khi xưởng tiến hành may)."""
    root_order = order.order

    if not is_staff_or_admin and root_order.user_id != user_id:
        raise ForbiddenException(
            message="Bạn không có quyền thao tác trên đơn may đo này.",
            error_code="INSUFFICIENT_PERMISSIONS",
        )

    if root_order.status == "CANCELLED":
        raise BadRequestException(
            message="Đơn may đo này đã được hủy trước đó.",
            error_code="TAILOR_ORDER_ALREADY_CANCELLED",
        )

    if root_order.status == "DELIVERED":
        raise BadRequestException(
            message="Đơn may đo đã giao hoàn tất, không thể hủy.",
            error_code="TAILOR_ORDER_ALREADY_DELIVERED",
        )

    if root_order.status not in {"PENDING_PAYMENT", "PENDING_CONFIRMATION", "PAID"} and not is_staff_or_admin:
        raise BadRequestException(
            message="Đơn may đo đang được tiến hành may hoặc giao hàng, không thể tự hủy. Vui lòng liên hệ nhân viên tư vấn.",
            error_code="TAILOR_ORDER_CANNOT_BE_CANCELLED",
        )

    for pay in root_order.payments:
        if pay.status == "PAID":
            pay.status = "REFUNDED"

    root_order.status = "CANCELLED"
    root_order.updated_at = datetime.now(timezone.utc)
    db.commit()
    return get_tailor_order_by_id(db, order.id)  # type: ignore[return-value]
