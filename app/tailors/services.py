import uuid
from datetime import datetime
from typing import List, Optional
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.core.exceptions import BadRequestException, ForbiddenException, NotFoundException
from app.tailors.models import TailorOrder
from app.tailors.schemas import TailorOrderCreate, TailorOrderUpdateStatus


def generate_tailor_code() -> str:
    """Tạo mã đơn may đo định dạng TAILOR-YYYYMMDD-XXXX."""
    date_str = datetime.now().strftime("%Y%m%d")
    short_uuid = uuid.uuid4().hex[:6].upper()
    return f"TAILOR-{date_str}-{short_uuid}"


def create_tailor_order(
    db: Session,
    order_in: TailorOrderCreate,
    user_id: Optional[int] = None,
) -> TailorOrder:
    """
    Tạo mới đơn may đo theo yêu cầu kèm số đo chiều cao, cân nặng, các vòng và mẫu thiết kế.
    Trạng thái ban đầu: PENDING_CONFIRMATION (Chờ nhân viên gọi điện xác nhận & lấy cọc).
    """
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

    # Bắt buộc phải có họ tên và số điện thoại để nhân viên gọi điện xác nhận đơn may
    if not customer_name or not customer_phone:
        raise BadRequestException(
            message="Vui lòng cung cấp họ tên và số điện thoại để nhân viên liên hệ tư vấn và xác nhận cọc may đo.",
            error_code="MISSING_CONTACT_INFO",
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

    order = TailorOrder(
        order_code=generate_tailor_code(),
        user_id=user_id,
        customer_name=customer_name,
        customer_phone=customer_phone,
        customer_address=customer_address,
        design_code=order_in.design_code,
        design_image_url=order_in.design_image_url,
        measurements=measurements_data,
        notes=order_in.notes,
        estimated_price=0.0,
        deposit_amount=0.0,
        deposit_status="PENDING_DEPOSIT",
        status="PENDING_CONFIRMATION",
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
    "PENDING_CONFIRMATION",
    "CONFIRMED",
    "MEASURING",
    "IN_PROGRESS",
    "READY",
    "DELIVERED",
    "CANCELLED",
}

VALID_DEPOSIT_STATUSES = {
    "PENDING_DEPOSIT",
    "DEPOSITED",
    "REFUNDED",
}


def update_tailor_order(
    db: Session,
    order: TailorOrder,
    update_in: TailorOrderUpdateStatus,
) -> TailorOrder:
    """Cập nhật tiến độ may đo, tiền cọc và ghi chú nhân viên sau khi liên hệ khách."""
    if update_in.status:
        upper_status = update_in.status.upper()
        if upper_status not in VALID_TAILOR_STATUSES:
            raise BadRequestException(
                message=f"Trạng thái '{update_in.status}' không hợp lệ. Cho phép: {', '.join(sorted(VALID_TAILOR_STATUSES))}",
                error_code="INVALID_STATUS",
            )
        order.status = upper_status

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

    if update_in.estimated_price is not None:
        order.estimated_price = update_in.estimated_price

    if update_in.staff_notes is not None:
        order.staff_notes = update_in.staff_notes

    db.commit()
    db.refresh(order)
    return order


def cancel_tailor_order(
    db: Session,
    order: TailorOrder,
    user_id: Optional[int] = None,
    is_staff_or_admin: bool = False,
) -> TailorOrder:
    """Hủy đơn may đo (chỉ được hủy nếu chưa chốt may hoặc là staff/admin)."""
    if not is_staff_or_admin and order.user_id != user_id:
        raise ForbiddenException(
            message="Bạn không có quyền thao tác trên đơn may đo này.",
            error_code="INSUFFICIENT_PERMISSIONS",
        )

    if order.status not in ["PENDING_CONFIRMATION"] and not is_staff_or_admin:
        raise BadRequestException(
            message="Đơn may đo đã được xác nhận hoặc đang tiến hành may, không thể tự hủy. Vui lòng liên hệ nhân viên tư vấn.",
            error_code="TAILOR_ORDER_CANNOT_BE_CANCELLED",
        )

    order.status = "CANCELLED"
    db.commit()
    db.refresh(order)
    return order
