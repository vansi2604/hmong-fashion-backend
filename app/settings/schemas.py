from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _normalize_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


class SiteSettingBase(BaseModel):
    setting_key: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Khóa định danh duy nhất của biến cài đặt (ví dụ: showTopUtilityBar, storeName)",
    )
    setting_value: str | None = Field(
        default=None,
        description="Giá trị cài đặt lưu dạng chuỗi/TEXT",
    )
    setting_type: str | None = Field(
        default="STRING",
        max_length=30,
        description="Kiểu dữ liệu của cài đặt (STRING, BOOLEAN, NUMBER, JSON, TEXT...)",
    )
    description: str | None = Field(
        default=None,
        description="Mô tả ý nghĩa biến cài đặt",
    )

    @field_validator("setting_key")
    @classmethod
    def validate_setting_key(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("setting_key không được để trống.")
        return cleaned

    @field_validator("setting_type")
    @classmethod
    def validate_setting_type(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value)


class SiteSettingCreate(SiteSettingBase):
    pass


class SiteSettingUpdate(BaseModel):
    setting_key: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Khóa định danh mới (nếu đổi key)",
    )
    setting_value: str | None = Field(
        default=None,
        description="Giá trị cài đặt mới",
    )
    setting_type: str | None = Field(
        default=None,
        max_length=30,
        description="Kiểu dữ liệu mới",
    )
    description: str | None = Field(
        default=None,
        description="Mô tả mới",
    )

    @field_validator("setting_key")
    @classmethod
    def validate_setting_key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("setting_key không được để trống.")
        return cleaned

    @field_validator("setting_type")
    @classmethod
    def validate_setting_type(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value)


class SiteSettingBulkUpsertRequest(BaseModel):
    items: list[SiteSettingCreate] = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Danh sách các biến cài đặt cần tạo mới hoặc cập nhật đồng thời",
    )

    @field_validator("items")
    @classmethod
    def validate_unique_keys(cls, items: list[SiteSettingCreate]) -> list[SiteSettingCreate]:
        seen: set[str] = set()
        for item in items:
            if item.setting_key in seen:
                raise ValueError(f"Trùng lặp setting_key '{item.setting_key}' trong danh sách.")
            seen.add(item.setting_key)
        return items


class SiteSettingResponse(SiteSettingBase):
    id: int
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class PublicSiteSettingsResponse(BaseModel):
    settings: dict[str, Any]
    updated_at: datetime | None = None
