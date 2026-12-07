from datetime import datetime
from typing import TYPE_CHECKING, Optional
from sqlalchemy import ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base

if TYPE_CHECKING:
    from app.orders.models import Order, Payment, Shipment
    from app.products.models import Product


class TailorOrder(Base):
    """Chi tiết mở rộng 1-1 cho đơn may đo theo yêu cầu (gắn với bảng gốc `orders`)."""

    __tablename__ = "tailor_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    order_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("orders.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    product_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    product_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    design_code: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    design_image_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    measurements: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    order: Mapped["Order"] = relationship("Order", back_populates="tailor_order", lazy="joined")
    product: Mapped[Optional["Product"]] = relationship("Product")

    @property
    def _primary_payment(self) -> Optional["Payment"]:
        return self.order.primary_payment if self.order else None

    @property
    def _deposit_payment(self) -> Optional["Payment"]:
        return self.order.deposit_payment if self.order else None

    @property
    def _shipment(self) -> Optional["Shipment"]:
        return self.order.shipment if self.order else None

    @property
    def order_code(self) -> str:
        return self.order.order_code if self.order else ""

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
    def customer_address(self) -> Optional[str]:
        return self.order.shipping_address if self.order else None

    @property
    def notes(self) -> Optional[str]:
        return self.order.notes if self.order else None

    @property
    def total_amount(self) -> float:
        return float(self.order.total_amount) if self.order else 0.0

    @property
    def estimated_price(self) -> float:
        return float(self.order.total_amount) if self.order else 0.0

    @property
    def payment_method(self) -> str:
        pay = self._primary_payment
        return pay.method if pay else "BANK_TRANSFER"

    @property
    def payment_status(self) -> str:
        pay = self._primary_payment
        return pay.status if pay else "UNPAID"

    @property
    def payment_proof_url(self) -> Optional[str]:
        pay = self._primary_payment
        return pay.proof_url if pay else None

    @property
    def payment_note(self) -> Optional[str]:
        pay = self._primary_payment
        return pay.note if pay else None

    @property
    def paid_at(self) -> Optional[datetime]:
        pay = self._primary_payment
        return pay.paid_at if pay else None

    @property
    def deposit_amount(self) -> float:
        dep = self._deposit_payment
        if dep is not None:
            return float(dep.amount or 0.0)
        pay = self._primary_payment
        if pay and pay.status in {"PAID", "REFUNDED"}:
            return float(pay.amount or 0.0)
        return 0.0

    @property
    def deposit_status(self) -> str:
        dep = self._deposit_payment
        if dep is not None:
            if dep.status == "PAID":
                return "DEPOSITED"
            if dep.status == "REFUNDED":
                return "REFUNDED"
            return "PENDING_DEPOSIT"
        pay = self._primary_payment
        if pay and pay.status == "PAID":
            return "DEPOSITED"
        if pay and pay.status == "REFUNDED":
            return "REFUNDED"
        return "PENDING_DEPOSIT"

    @property
    def status(self) -> str:
        return self.order.status if self.order else "PENDING_PAYMENT"

    @property
    def shipping_carrier(self) -> Optional[str]:
        ship = self._shipment
        return ship.carrier if ship else None

    @property
    def tracking_code(self) -> Optional[str]:
        ship = self._shipment
        return ship.tracking_code if ship else None

    @property
    def shipped_at(self) -> Optional[datetime]:
        ship = self._shipment
        return ship.shipped_at if ship else None

    @property
    def delivered_at(self) -> Optional[datetime]:
        ship = self._shipment
        return ship.delivered_at if ship else None

    @property
    def staff_notes(self) -> Optional[str]:
        return self.order.staff_notes if self.order else None

    @property
    def created_at(self) -> Optional[datetime]:
        return self.order.created_at if self.order else None

    @property
    def updated_at(self) -> Optional[datetime]:
        return self.order.updated_at if self.order else None
