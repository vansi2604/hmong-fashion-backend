from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class ProductImageResponse(BaseModel):
    id: int
    media_id: Optional[int] = None
    image_url: str
    display_order: int
    is_primary: bool

    model_config = ConfigDict(from_attributes=True)


class ProductBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    slug: Optional[str] = Field(None, max_length=220)
    description: Optional[str] = None
    price: float = Field(default=0.0, ge=0)
    rental_price_per_day: float = Field(default=0.0, ge=0)
    stock: int = Field(default=0, ge=0)
    category: str = Field(default="TRADITIONAL")
    primary_media_id: Optional[int] = Field(None, description="ID ảnh từ module media")
    primary_image_url: Optional[str] = Field(None, description="URL ảnh trực tiếp nếu không dùng media_id")


class ProductCreate(ProductBase):
    image_media_ids: Optional[List[int]] = Field(
        default=None,
        description="Danh sách ID media làm bộ sưu tập ảnh phụ",
    )


class ProductUpdate(BaseModel):
    name: Optional[str] = None
    slug: Optional[str] = None
    description: Optional[str] = None
    price: Optional[float] = None
    rental_price_per_day: Optional[float] = None
    stock: Optional[int] = None
    category: Optional[str] = None
    primary_media_id: Optional[int] = None
    primary_image_url: Optional[str] = None
    is_active: Optional[bool] = None


class ProductResponse(ProductBase):
    id: int
    is_active: bool
    created_at: datetime
    images: List[ProductImageResponse] = []

    model_config = ConfigDict(from_attributes=True)
