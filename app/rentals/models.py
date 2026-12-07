from datetime import date, datetime
from typing import TYPE_CHECKING, Optional
from sqlalchemy import Date, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base

if TYPE_CHECKING:
    from app.orders.models import Order
    from app.products.models import Product


class RentalBooking(Base):
    """Chi tiết mở rộng 1-1 cho đơn thuê trang phục (gắn với bảng gốc `orders`)."""

    __tablename__ = "rental_bookings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    order_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("orders.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    product_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    deposit_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    deposit_status: Mapped[str] = mapped_column(String(30), default="PENDING_DEPOSIT", nullable=False, index=True)

    order: Mapped["Order"] = relationship("Order", back_populates="rental_booking", lazy="joined")
    product: Mapped["Product"] = relationship("Product")

    @property
    def booking_code(self) -> Optional[str]:
        return self.order.order_code if self.order else None

    @property
    def user_id(self) -> Optional[int]:
        return self.order.user_id if self.order else None

    @property
    def customer_name(self) -> str:
        return self.order.customer_name if self.order else ""

    @property
    def customer_phone(self) -> str:
        return self.order.customer_phone if self.order else ""

    @property
    def total_price(self) -> float:
        return float(self.order.total_amount) if self.order else 0.0

    @property
    def status(self) -> str:
        return self.order.status if self.order else "PENDING"

    @property
    def staff_notes(self) -> Optional[str]:
        return self.order.staff_notes if self.order else None

    @property
    def created_at(self) -> Optional[datetime]:
        return self.order.created_at if self.order else None

    @property
    def updated_at(self) -> Optional[datetime]:
        return self.order.updated_at if self.order else None
