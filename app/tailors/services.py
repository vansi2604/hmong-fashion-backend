import uuid
from datetime import datetime, timezone
from typing import List, Optional
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth.models import User
from app.categories.models import ProductCategoryLink
from app.core.exceptions import BadRequestException, ForbiddenException, NotFoundException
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


def create_tailor_order(
    db: Session,
    order_in: TailorOrderCreate,
    user_id: Optional[int] = None,
) -> TailorOrder:
    """
    Tạo mới đơn may đo theo yêu cầu kèm số đo cơ thể và mẫu sản phẩm.
    Trạng thái ban đầu: PENDING_PAYMENT (Chờ thanh toán trước giá trang phục trước khi may).
    """
    payment_method_upper = _validate_tailor_payment_method(order_in.payment_method)

    customer_name = order_in.customer_name
    customer_phone = order_in.customer_phone
    customer_address = order_in.customer_address

    # Tự động lấy thông tin liên lạc từ hồ sơ nếu khách hàng không nhập đè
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

    # Bắt buộc phải có họ tên và số điện thoại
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

    # Kiểm tra số đo cơ bản (ít nhất phải có chiều cao hoặc một trong các số đo chính)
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

    order = TailorOrder(
        order_code=generate_tailor_code(),
        user_id=user_id,
        product_id=product_id,
        product_name=product_name,
        customer_name=customer_name,
        customer_phone=customer_phone,
        customer_address=customer_address.strip(),
        design_code=design_code,
        design_image_url=design_image_url,
        measurements=measurements_data,
        notes=order_in.notes,
        total_amount=total_amount,
        estimated_price=total_amount,
        payment_method=payment_method_upper,
        payment_status="UNPAID",
        deposit_amount=0.0,
        deposit_status="PENDING_DEPOSIT",
        status="PENDING_PAYMENT",
        staff_notes=None,
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    return order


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
    stmt = select(TailorOrder)
    if user_id:
        stmt = stmt.where(TailorOrder.user_id == user_id)
    if design_code:
        stmt = stmt.where(TailorOrder.design_code == design_code)
    if order_status:
        stmt = stmt.where(TailorOrder.status == order_status.upper())
    if customer_phone:
        stmt = stmt.where(TailorOrder.customer_phone == customer_phone)
    stmt = stmt.order_by(TailorOrder.id.desc()).offset(skip).limit(limit)
    return list(db.scalars(stmt).all())


def get_tailor_order_by_id(db: Session, order_id: int) -> Optional[TailorOrder]:
    """Tìm đơn may đo theo ID."""
    return db.get(TailorOrder, order_id)


def get_tailor_order_by_code(db: Session, order_code: str) -> Optional[TailorOrder]:
    """Tìm đơn may đo theo mã đơn (cho tra cứu công khai)."""
    stmt = select(TailorOrder).where(TailorOrder.order_code == order_code)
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
    if order.user_id is not None and not is_staff_or_admin and order.user_id != user_id:
        raise ForbiddenException(
            message="Bạn không có quyền thao tác thanh toán trên đơn may đo này.",
            error_code="INSUFFICIENT_PERMISSIONS",
        )
    if order.status == "CANCELLED":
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
    if float(order.total_amount or 0) <= 0:
        raise BadRequestException(
            message="Đơn may đo chưa có giá chính thức để thanh toán.",
            error_code="TAILOR_PRICE_NOT_SET",
        )

    if payload.payment_method:
        order.payment_method = _validate_tailor_payment_method(payload.payment_method)
    if payload.payment_proof_url is not None:
        order.payment_proof_url = payload.payment_proof_url
    if payload.payment_note is not None:
        order.payment_note = payload.payment_note

    order.payment_status = "PENDING_VERIFICATION"
    db.commit()
    db.refresh(order)
    return order


def confirm_tailor_payment(
    db: Session,
    order: TailorOrder,
    payload: Optional[TailorPaymentConfirm] = None,
) -> TailorOrder:
    """Admin/Staff xác nhận đã nhận thanh toán trước đủ giá trang phục, mở khóa bước may."""
    if order.status == "CANCELLED":
        raise BadRequestException(
            message="Đơn may đo đã bị hủy, không thể xác nhận thanh toán.",
            error_code="TAILOR_ORDER_CANCELLED",
        )
    if float(order.total_amount or 0) <= 0:
        raise BadRequestException(
            message="Vui lòng cập nhật giá trang phục (estimated_price) trước khi xác nhận thanh toán.",
            error_code="TAILOR_PRICE_NOT_SET",
        )

    order.payment_status = "PAID"
    order.paid_at = datetime.now(timezone.utc)
    order.deposit_amount = float(order.total_amount)
    order.deposit_status = "DEPOSITED"
    if order.status in {"PENDING_PAYMENT", "PENDING_CONFIRMATION"}:
        order.status = "PAID"
    if payload and payload.staff_notes is not None:
        order.staff_notes = payload.staff_notes

    db.commit()
    db.refresh(order)
    return order


def update_tailor_order(
    db: Session,
    order: TailorOrder,
    update_in: TailorOrderUpdateStatus,
) -> TailorOrder:
    """Cập nhật giá, tiến độ may đo và giao hàng theo State Guards (bắt buộc thanh toán trước khi may)."""
    if order.status == "CANCELLED" and (not update_in.status or update_in.status.upper() != "CANCELLED"):
        raise BadRequestException(
            message="Đơn may đo đã bị hủy, không thể cập nhật trạng thái xử lý.",
            error_code="TAILOR_ORDER_CANCELLED",
        )
    if order.status == "DELIVERED" and update_in.status and update_in.status.upper() != "DELIVERED":
        raise BadRequestException(
            message="Đơn may đo đã giao hoàn tất, không thể chuyển ngược trạng thái.",
            error_code="TAILOR_ORDER_ALREADY_DELIVERED",
        )

    if update_in.estimated_price is not None:
        order.estimated_price = update_in.estimated_price
        if order.payment_status in {"UNPAID", "PENDING_VERIFICATION"}:
            order.total_amount = update_in.estimated_price

    if update_in.deposit_status:
        upper_dep = update_in.deposit_status.upper()
        if upper_dep not in VALID_DEPOSIT_STATUSES:
            raise BadRequestException(
                message=f"Trạng thái cọc '{update_in.deposit_status}' không hợp lệ. Cho phép: {', '.join(sorted(VALID_DEPOSIT_STATUSES))}",
                error_code="INVALID_DEPOSIT_STATUS",
            )
        order.deposit_status = upper_dep

    if update_in.deposit_amount is not None:
        order.deposit_amount = update_in.deposit_amount
        if order.deposit_amount > 0 and not update_in.deposit_status:
            order.deposit_status = "DEPOSITED"

    if update_in.shipping_carrier is not None:
        order.shipping_carrier = update_in.shipping_carrier

    if update_in.tracking_code is not None:
        order.tracking_code = update_in.tracking_code

    if update_in.staff_notes is not None:
        order.staff_notes = update_in.staff_notes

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

        if upper_status == "READY" and order.status not in {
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

        if upper_status == "SHIPPING" and order.status not in {"READY", "SHIPPING"}:
            raise BadRequestException(
                message="Chỉ có thể giao hàng sau khi trang phục đã may hoàn thành (READY).",
                error_code="TAILOR_NOT_READY_FOR_SHIPPING",
            )

        if upper_status == "DELIVERED" and order.status not in {"READY", "SHIPPING", "DELIVERED"}:
            raise BadRequestException(
                message="Chỉ có thể xác nhận đã giao hàng khi trang phục đã may xong (READY) hoặc đang giao (SHIPPING).",
                error_code="TAILOR_NOT_READY_FOR_DELIVERY",
            )

        if upper_status == "PAID":
            if float(order.total_amount or 0) <= 0:
                raise BadRequestException(
                    message="Đơn may đo chưa có giá trang phục để xác nhận đã thanh toán.",
                    error_code="TAILOR_PRICE_NOT_SET",
                )
            order.payment_status = "PAID"
            if not order.paid_at:
                order.paid_at = datetime.now(timezone.utc)
            order.deposit_amount = float(order.total_amount)
            order.deposit_status = "DEPOSITED"
        elif upper_status == "SHIPPING" and not order.shipped_at:
            order.shipped_at = datetime.now(timezone.utc)
        elif upper_status == "DELIVERED" and not order.delivered_at:
            order.delivered_at = datetime.now(timezone.utc)

        order.status = upper_status

    db.commit()
    db.refresh(order)
    return order


def cancel_tailor_order(
    db: Session,
    order: TailorOrder,
    user_id: Optional[int] = None,
    is_staff_or_admin: bool = False,
) -> TailorOrder:
    """Hủy đơn may đo (khách chỉ được hủy trước khi xưởng tiến hành may)."""
    if not is_staff_or_admin and order.user_id != user_id:
        raise ForbiddenException(
            message="Bạn không có quyền thao tác trên đơn may đo này.",
            error_code="INSUFFICIENT_PERMISSIONS",
        )

    if order.status == "CANCELLED":
        raise BadRequestException(
            message="Đơn may đo này đã được hủy trước đó.",
            error_code="TAILOR_ORDER_ALREADY_CANCELLED",
        )

    if order.status == "DELIVERED":
        raise BadRequestException(
            message="Đơn may đo đã giao hoàn tất, không thể hủy.",
            error_code="TAILOR_ORDER_ALREADY_DELIVERED",
        )

    if order.status not in {"PENDING_PAYMENT", "PENDING_CONFIRMATION", "PAID"} and not is_staff_or_admin:
        raise BadRequestException(
            message="Đơn may đo đang được tiến hành may hoặc giao hàng, không thể tự hủy. Vui lòng liên hệ nhân viên tư vấn.",
            error_code="TAILOR_ORDER_CANNOT_BE_CANCELLED",
        )

    if order.payment_status == "PAID":
        order.payment_status = "REFUNDED"
        order.deposit_status = "REFUNDED"

    order.status = "CANCELLED"
    db.commit()
    db.refresh(order)
    return order
