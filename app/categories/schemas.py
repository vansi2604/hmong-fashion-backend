from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _strip_optional(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class ProductCategoryBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=120, description="Tên hiển thị của danh mục")
    slug: Optional[str] = Field(
        default=None,
        max_length=140,
        description="Slug URL duy nhất (tự sinh từ name nếu bỏ trống)",
    )
    code: Optional[str] = Field(
        default=None,
        max_length=50,
        description="Mã định danh viết hoa (vd: AO_KHOAC, TRANG_PHUC_SU_KIEN)",
    )
    description: Optional[str] = Field(default=None, description="Mô tả danh mục")
    icon: Optional[str] = Field(default=None, max_length=50, description="Emoji hoặc tên icon")
    image_url: Optional[str] = Field(default=None, max_length=500, description="Ảnh đại diện danh mục")
    parent_id: Optional[int] = Field(default=None, description="ID danh mục cha (nếu là danh mục con)")
    display_order: int = Field(default=0, ge=0, description="Thứ tự hiển thị")
    is_active: bool = Field(default=True, description="Trạng thái kích hoạt hiển thị")

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Tên danh mục không được để trống.")
        return cleaned

    @field_validator("slug", "description", "icon", "image_url")
    @classmethod
    def normalize_optional_strings(cls, value: Optional[str]) -> Optional[str]:
        return _strip_optional(value)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: Optional[str]) -> Optional[str]:
        cleaned = _strip_optional(value)
        return cleaned.upper() if cleaned else None


class ProductCategoryCreate(ProductCategoryBase):
    pass


class ProductCategoryUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    slug: Optional[str] = Field(default=None, max_length=140)
    code: Optional[str] = Field(default=None, max_length=50)
    description: Optional[str] = None
    icon: Optional[str] = Field(default=None, max_length=50)
    image_url: Optional[str] = Field(default=None, max_length=500)
    parent_id: Optional[int] = None
    display_order: Optional[int] = Field(default=None, ge=0)
    is_active: Optional[bool] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Tên danh mục không được để trống.")
        return cleaned

    @field_validator("slug", "description", "icon", "image_url")
    @classmethod
    def normalize_optional_strings(cls, value: Optional[str]) -> Optional[str]:
        return _strip_optional(value)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: Optional[str]) -> Optional[str]:
        cleaned = _strip_optional(value)
        return cleaned.upper() if cleaned else None


class ProductCategoryBrief(BaseModel):
    """Thông tin tóm tắt danh mục đính kèm trong ProductResponse."""

    id: int
    name: str
    slug: str
    code: Optional[str] = None
    icon: Optional[str] = None
    image_url: Optional[str] = None
    is_primary: bool = False

    model_config = ConfigDict(from_attributes=True)


class ProductCategoryResponse(BaseModel):
    id: int
    name: str
    slug: str
    code: Optional[str] = None
    description: Optional[str] = None
    icon: Optional[str] = None
    image_url: Optional[str] = None
    parent_id: Optional[int] = None
    display_order: int
    is_active: bool
    is_system: bool = False
    product_count: int = 0
    total_product_count: int = 0
    children_count: int = 0
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class ProductCategoryTreeResponse(ProductCategoryResponse):
    children: List["ProductCategoryTreeResponse"] = []
