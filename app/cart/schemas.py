from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CartProductSummary(BaseModel):
    """Thông tin tóm tắt sản phẩm gắn với từng dòng giỏ hàng."""

    id: int
    name: str
    slug: str
    price: float
    rental_price_per_day: float
    stock: int
    category: str | None = None
    primary_image_url: str | None = None
    is_active: bool
    is_for_sale: bool = True
    is_for_rent: bool = False
    is_for_tailor: bool = False

    model_config = ConfigDict(from_attributes=True)


class CartItemCreate(BaseModel):
    """Payload thêm sản phẩm vào giỏ hàng."""

    product_id: int = Field(..., gt=0, description="ID sản phẩm cần thêm vào giỏ")
    quantity: int = Field(default=1, ge=1, le=99, description="Số lượng sản phẩm (1 - 99)")
    size: str | None = Field(default=None, max_length=50, description="Kích cỡ / phân loại (nếu có)")


class CartItemUpdate(BaseModel):
    """Payload cập nhật số lượng hoặc size của một dòng trong giỏ hàng."""

    quantity: int | None = Field(default=None, ge=1, le=99, description="Số lượng mới (tối thiểu 1)")
    size: str | None = Field(default=None, max_length=50, description="Kích cỡ mới (nếu muốn đổi)")


class CartMergeRequest(BaseModel):
    """Payload gộp giỏ hàng tạm (guest_token hoặc danh sách từ localStorage) vào tài khoản."""

    guest_token: str | None = Field(default=None, max_length=64)
    items: list[CartItemCreate] | None = Field(
        default=None,
        description="Danh sách sản phẩm lưu tạm trên localStorage trước khi đăng nhập",
    )


class CartCheckoutRequest(BaseModel):
    """Payload đặt hàng từ giỏ hàng hiện tại."""

    customer_name: str | None = Field(
        default=None,
        max_length=100,
        description="Họ tên người nhận (nếu đã đăng nhập và để trống sẽ lấy từ hồ sơ)",
    )
    customer_phone: str | None = Field(
        default=None,
        max_length=20,
        description="Số điện thoại người nhận (nếu đã đăng nhập và để trống sẽ lấy từ hồ sơ)",
    )
    shipping_address: str | None = Field(
        default=None,
        max_length=255,
        description="Địa chỉ nhận hàng (nếu đã đăng nhập và để trống sẽ lấy từ hồ sơ)",
    )
    payment_method: str = Field(default="COD", description="COD, BANK_TRANSFER, VNPAY")
    notes: str | None = None
    item_ids: list[int] | None = Field(
        default=None,
        description="Danh sách cart_item.id muốn thanh toán (bỏ trống để đặt toàn bộ giỏ hàng)",
    )


class CartItemResponse(BaseModel):
    """Thông tin chi tiết một sản phẩm trong giỏ hàng."""

    id: int
    cart_id: int
    product_id: int
    size: str | None = None
    quantity: int
    unit_price: float
    subtotal: float
    is_available: bool
    unavailable_reason: str | None = None
    product: CartProductSummary
    created_at: datetime
    updated_at: datetime


class CartResponse(BaseModel):
    """Thông tin giỏ hàng đầy đủ trả về cho Frontend."""

    id: int
    user_id: int | None = None
    guest_token: str | None = None
    items: list[CartItemResponse] = []
    total_items: int = 0
    distinct_items: int = 0
    subtotal: float = 0.0
    has_unavailable_items: bool = False
    created_at: datetime
    updated_at: datetime
