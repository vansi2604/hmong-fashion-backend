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
    
    # Mã hoặc tên mẫu thiết kế khách chọn may
    design_code: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    design_image_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    
    # Số đo dạng JSON (chiều cao, cân nặng, ngực, eo, mông, vai, tay...)
    measurements: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    estimated_price: Mapped[float] = mapped_column(Float, default=0.0)
    
    # Tiền cọc & trạng thái cọc
    deposit_amount: Mapped[float] = mapped_column(Float, default=0.0)
    deposit_status: Mapped[str] = mapped_column(String(30), default="PENDING_DEPOSIT", index=True)  # PENDING_DEPOSIT, DEPOSITED, REFUNDED
    
    # Trạng thái quy trình: PENDING_CONFIRMATION -> CONFIRMED -> MEASURING -> IN_PROGRESS -> READY -> DELIVERED -> CANCELLED
    status: Mapped[str] = mapped_column(String(30), default="PENDING_CONFIRMATION", index=True)
    
    # Ghi chú của nhân viên sau khi gọi điện thoại xác nhận đơn & thỏa thuận cọc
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
