from datetime import datetime
from enum import Enum
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class MediaFolder(str, Enum):
    """Phân cấp thư mục lưu trữ media chuẩn hóa."""
    PRODUCTS_ORIGINALS = "products/originals"
    PRODUCTS_THUMBNAILS = "products/thumbnails"
    PRODUCTS_ZOOMS = "products/zooms"
    TAILORS = "tailors"
    BANNERS = "banners"
    AVATARS = "avatars"
    VIDEOS_PRODUCTS = "videos/products"


class MediaType(str, Enum):
    IMAGE = "IMAGE"
    VIDEO = "VIDEO"


class MediaUpdate(BaseModel):
    alt_text: Optional[str] = Field(None, description="Mô tả alt mới cho tệp media", max_length=255)


class MediaResponse(BaseModel):
    id: int
    filename: str
    url: str
    folder: str
    media_type: str
    file_type: str
    file_size: int
    alt_text: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
