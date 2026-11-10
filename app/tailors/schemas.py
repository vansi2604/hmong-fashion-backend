from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class MeasurementDetail(BaseModel):
    """Chi tiết số đo cơ thể để may trang phục H'Mông theo dáng người."""
    height: Optional[float] = Field(None, ge=50, le=250, description="Chiều cao (cm)")
    weight: Optional[float] = Field(None, ge=20, le=300, description="Cân nặng (kg)")
    bust: Optional[float] = Field(None, ge=40, le=200, description="Vòng 1 - ngực (cm)")
    waist: Optional[float] = Field(None, ge=30, le=200, description="Vòng 2 - eo (cm)")
    hips: Optional[float] = Field(None, ge=40, le=200, description="Vòng 3 - mông (cm)")
    shoulder_width: Optional[float] = Field(None, description="Rộng vai (cm)")
    arm_length: Optional[float] = Field(None, description="Dài tay (cm)")
    dress_length: Optional[float] = Field(None, description="Dài áo / váy (cm)")
    extra_notes: Optional[str] = Field(None, description="Ghi chú thêm về dáng người (dáng đồng hồ cát, gầy, mập...)")


class TailorOrderCreate(BaseModel):
    customer_name: Optional[str] = Field(None, max_length=100, description="Họ tên người đặt (nếu để trống sẽ lấy từ hồ sơ tài khoản)")
    customer_phone: Optional[str] = Field(None, max_length=20, description="Số điện thoại để nhân viên gọi điện xác nhận (nếu để trống lấy từ tài khoản)")
    customer_address: Optional[str] = Field(None, max_length=255, description="Địa chỉ giao đồ may (nếu để trống lấy từ tài khoản)")
    
    # Chiều cao & cân nặng (có thể truyền trực tiếp hoặc trong object measurements)
    height: Optional[float] = Field(None, ge=50, le=250, description="Chiều cao cơ thể (cm)")
    weight: Optional[float] = Field(None, ge=20, le=300, description="Cân nặng (kg)")
    
    design_code: str = Field(..., min_length=2, max_length=100, description="Mã mẫu hoặc tên mẫu thiết kế khách muốn may")
    design_image_url: Optional[str] = Field(None, max_length=500, description="Link ảnh mẫu thiết kế nếu khách có ảnh riêng hoặc upload qua /media")
    measurements: Optional[MeasurementDetail] = Field(default_factory=MeasurementDetail, description="Thông tin chi tiết số đo (ngực, eo, mông, vai, tay...)")
    notes: Optional[str] = Field(None, description="Yêu cầu chi tiết về chất liệu vải thổ cẩm, màu sắc, hoa văn, nút thắt...")


class TailorOrderUpdateStatus(BaseModel):
    status: Optional[str] = Field(
        None,
        description="Trạng thái đơn: PENDING_CONFIRMATION, CONFIRMED, MEASURING, IN_PROGRESS, READY, DELIVERED, CANCELLED",
    )
    deposit_amount: Optional[float] = Field(None, ge=0, description="Số tiền cọc đã thu từ khách hàng")
    deposit_status: Optional[str] = Field(None, description="PENDING_DEPOSIT, DEPOSITED, REFUNDED")
    estimated_price: Optional[float] = Field(None, ge=0, description="Giá may đo chính thức sau khi nhân viên tư vấn chốt giá")
    staff_notes: Optional[str] = Field(None, description="Ghi chú của nhân viên sau khi gọi điện thoại xác nhận & lấy cọc")


class TailorOrderResponse(BaseModel):
    id: int
    order_code: str
    user_id: Optional[int] = None
    customer_name: str
    customer_phone: str
    customer_address: Optional[str] = None
    design_code: str
    design_image_url: Optional[str] = None
    measurements: dict
    notes: Optional[str] = None
    estimated_price: float
    deposit_amount: float
    deposit_status: str
    status: str
    staff_notes: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)
