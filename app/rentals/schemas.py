from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class RentalAvailabilityCheck(BaseModel):
    product_id: int
    start_date: date
    end_date: date


class RentalAvailabilityResponse(BaseModel):
    product_id: int
    is_available: bool
    message: str


class RentalBookingCreate(BaseModel):
    product_id: int
    customer_name: Optional[str] = Field(None, max_length=100, description="Họ tên người thuê (nếu để trống lấy từ tài khoản)")
    customer_phone: Optional[str] = Field(None, max_length=20, description="Số điện thoại người thuê (nếu để trống lấy từ tài khoản)")
    start_date: date
    end_date: date
    total_price: Optional[float] = Field(default=0.0, ge=0, description="Tổng giá thuê (nếu để 0 hệ thống sẽ tự tính theo đơn giá/ngày)")
    deposit_amount: Optional[float] = Field(default=0.0, ge=0, description="Tiền cọc thuê trang phục")


class RentalBookingUpdateStatus(BaseModel):
    status: Optional[str] = Field(
        None,
        description="Trạng thái đơn thuê: PENDING, CONFIRMED, ACTIVE, RETURNED, CANCELLED",
    )
    deposit_amount: Optional[float] = Field(None, ge=0, description="Số tiền cọc đã thu")
    deposit_status: Optional[str] = Field(None, description="Trạng thái cọc: PENDING_DEPOSIT, DEPOSITED, REFUNDED")
    staff_notes: Optional[str] = Field(None, description="Ghi chú của nhân viên sau khi xác nhận đơn thuê")


class RentalBookingResponse(BaseModel):
    id: int
    booking_code: Optional[str] = None
    user_id: Optional[int] = None
    product_id: int
    customer_name: str
    customer_phone: str
    start_date: date
    end_date: date
    total_price: float
    deposit_amount: float
    deposit_status: str = "PENDING_DEPOSIT"
    status: str
    staff_notes: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)
