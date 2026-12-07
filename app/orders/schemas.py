from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class OrderItemResponse(BaseModel):
    id: int
    product_id: Optional[int] = None
    product_name: str
    product_slug: Optional[str] = None
    size: Optional[str] = None
    quantity: int
    unit_price: float
    subtotal: float

    model_config = ConfigDict(from_attributes=True)


class PaymentResponse(BaseModel):
    id: int
    payment_type: str
    method: str
    amount: float
    status: str
    proof_url: Optional[str] = None
    note: Optional[str] = None
    paid_at: Optional[datetime] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ShipmentResponse(BaseModel):
    id: int
    carrier: Optional[str] = None
    tracking_code: Optional[str] = None
    status: str
    shipped_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class OrderCreate(BaseModel):
    customer_name: Optional[str] = Field(None, max_length=100, description="Họ tên người nhận (nếu để trống sẽ lấy từ hồ sơ tài khoản)")
    customer_phone: Optional[str] = Field(None, max_length=20, description="Số điện thoại người nhận (nếu để trống sẽ lấy từ tài khoản)")
    shipping_address: Optional[str] = Field(None, max_length=255, description="Địa chỉ nhận hàng (nếu để trống sẽ lấy từ hồ sơ tài khoản)")
    order_type: str = Field(default="BUY", description="BUY, RENT, TAILOR")
    total_amount: float = Field(..., ge=0)
    payment_method: str = Field(default="COD", description="COD, BANK_TRANSFER, VNPAY")
    notes: Optional[str] = None


class OrderUpdateStatus(BaseModel):
    status: Optional[str] = None
    payment_status: Optional[str] = None
    shipping_carrier: Optional[str] = Field(None, max_length=100)
    tracking_code: Optional[str] = Field(None, max_length=100)
    staff_notes: Optional[str] = None


class OrderResponse(BaseModel):
    id: int
    user_id: Optional[int] = None
    order_code: str
    customer_name: str
    customer_phone: str
    shipping_address: Optional[str] = None
    order_type: str
    total_amount: float
    payment_method: str
    payment_status: str
    status: str
    notes: Optional[str] = None
    staff_notes: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    items: List[OrderItemResponse] = []
    payments: List[PaymentResponse] = []
    shipment: Optional[ShipmentResponse] = None

    model_config = ConfigDict(from_attributes=True)
