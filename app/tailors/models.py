from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


class TailorOrder(Base):
    __tablename__ = "tailor_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    order_code: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    user_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    customer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    customer_phone: Mapped[str] = mapped_column(String(20), nullable=False)
    customer_address: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    # Liên kết sản phẩm may theo yêu cầu (tùy chọn để tương thích mẫu riêng ngoài catalog)
    product_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    product_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    # Mã hoặc tên mẫu thiết kế khách chọn may
    design_code: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    design_image_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    
    # Số đo dạng JSON (chiều cao, cân nặng, ngực, eo, mông, vai, tay...)
    measurements: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    total_amount: Mapped[float] = mapped_column(Float, default=0.0)
    estimated_price: Mapped[float] = mapped_column(Float, default=0.0)

    # Thanh toán trước giá trang phục trước khi may
    payment_method: Mapped[str] = mapped_column(String(30), default="BANK_TRANSFER")  # BANK_TRANSFER, VNPAY
    payment_status: Mapped[str] = mapped_column(String(30), default="UNPAID", index=True)  # UNPAID, PENDING_VERIFICATION, PAID, REFUNDED
    payment_proof_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    payment_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Tiền cọc & trạng thái cọc (giữ tương thích ngược)
    deposit_amount: Mapped[float] = mapped_column(Float, default=0.0)
    deposit_status: Mapped[str] = mapped_column(String(30), default="PENDING_DEPOSIT", index=True)  # PENDING_DEPOSIT, DEPOSITED, REFUNDED
    
    # Trạng thái quy trình: PENDING_PAYMENT -> PAID -> MEASURING -> IN_PROGRESS -> READY -> SHIPPING -> DELIVERED / CANCELLED
    status: Mapped[str] = mapped_column(String(30), default="PENDING_PAYMENT", index=True)

    # Giao hàng sau khi may hoàn thành
    shipping_carrier: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    tracking_code: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    shipped_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    
    # Ghi chú của nhân viên sau khi xác nhận thanh toán / tiến độ may
    staff_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
