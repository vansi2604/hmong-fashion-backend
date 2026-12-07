from datetime import datetime, timezone
from typing import TYPE_CHECKING, List, Optional
from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base

if TYPE_CHECKING:
    from app.rentals.models import RentalBooking
    from app.tailors.models import TailorOrder


class Order(Base):
    """Bảng đơn hàng gốc dùng chung cho cả 3 nghiệp vụ: BUY, RENT, TAILOR."""

    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    order_code: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    user_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    order_type: Mapped[str] = mapped_column(String(20), default="BUY", nullable=False, index=True)  # BUY, RENT, TAILOR
    customer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    customer_phone: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    shipping_address: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    total_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="PENDING", nullable=False, index=True)

    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    staff_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=True,
    )

    items: Mapped[List["OrderItem"]] = relationship(
        "OrderItem",
        back_populates="order",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="OrderItem.id.asc()",
    )
    payments: Mapped[List["Payment"]] = relationship(
        "Payment",
        back_populates="order",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="Payment.id.asc()",
    )
    shipment: Mapped[Optional["Shipment"]] = relationship(
        "Shipment",
        back_populates="order",
        uselist=False,
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    rental_booking: Mapped[Optional["RentalBooking"]] = relationship(
        "RentalBooking",
        back_populates="order",
        uselist=False,
        cascade="all, delete-orphan",
    )
    tailor_order: Mapped[Optional["TailorOrder"]] = relationship(
        "TailorOrder",
        back_populates="order",
        uselist=False,
        cascade="all, delete-orphan",
    )

    @property
    def primary_payment(self) -> Optional["Payment"]:
        """Lấy bản ghi thanh toán chính (ưu tiên FULL, nếu không có thì lấy giao dịch mới nhất)."""
        if not self.payments:
            return None
        for pay in reversed(self.payments):
            if pay.payment_type == "FULL":
                return pay
        return self.payments[-1]

    @property
    def deposit_payment(self) -> Optional["Payment"]:
        """Lấy bản ghi thanh toán tiền cọc mới nhất (nếu có)."""
        if not self.payments:
            return None
        for pay in reversed(self.payments):
            if pay.payment_type == "DEPOSIT":
                return pay
        return None

    @property
    def payment_method(self) -> str:
        pay = self.primary_payment
        return pay.method if pay else "COD"

    @property
    def payment_status(self) -> str:
        pay = self.primary_payment
        return pay.status if pay else "PENDING"


class OrderItem(Base):
    """Chi tiết sản phẩm thuộc một đơn hàng mua sắm (BUY)."""

    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    order_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    product_name: Mapped[str] = mapped_column(String(200), nullable=False)
    product_slug: Mapped[Optional[str]] = mapped_column(String(220), nullable=True)
    size: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    unit_price: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    subtotal: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    order: Mapped["Order"] = relationship("Order", back_populates="items")


class Payment(Base):
    """Bảng quản lý thanh toán / đặt cọc / hoàn tiền dùng chung cho mọi đơn hàng."""

    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    order_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    payment_type: Mapped[str] = mapped_column(String(20), default="FULL", nullable=False, index=True)  # FULL, DEPOSIT, REFUND
    method: Mapped[str] = mapped_column(String(30), default="COD", nullable=False)  # COD, BANK_TRANSFER, VNPAY
    amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="PENDING", nullable=False, index=True)  # PENDING, UNPAID, PENDING_VERIFICATION, PAID, FAILED, REFUNDED
    proof_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=True,
    )

    order: Mapped["Order"] = relationship("Order", back_populates="payments")


class Shipment(Base):
    """Bảng quản lý thông tin vận chuyển & giao nhận dùng chung cho đơn hàng."""

    __tablename__ = "shipments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    order_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("orders.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    carrier: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    tracking_code: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(30), default="PENDING", nullable=False, index=True)  # PENDING, SHIPPING, DELIVERED, RETURNED, CANCELLED
    shipped_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=True,
    )

    order: Mapped["Order"] = relationship("Order", back_populates="shipment")
