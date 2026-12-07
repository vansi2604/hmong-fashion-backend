import json
import math
import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SiteSettingType = Literal["STRING", "TEXT", "BOOLEAN", "NUMBER", "JSON"]
ALLOWED_SETTING_TYPES = {"STRING", "TEXT", "BOOLEAN", "NUMBER", "JSON"}
SETTING_KEY_PATTERN = re.compile(r"^[a-zA-Z0-9_.-]+$")
_BOOLEAN_VALUES = {"true", "false", "1", "0", "yes", "no"}


def _normalize_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _validate_setting_key_value(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("setting_key không được để trống.")
    if not SETTING_KEY_PATTERN.match(cleaned):
        raise ValueError(
            "setting_key chỉ được chứa chữ cái, chữ số, dấu gạch dưới (_), gạch ngang (-) hoặc dấu chấm (.)."
        )
    return cleaned


def _validate_setting_type_value(value: str | None) -> str | None:
    normalized = _normalize_optional_text(value)
    if normalized is None:
        return None
    upper = normalized.upper()
    if upper not in ALLOWED_SETTING_TYPES:
        allowed = ", ".join(sorted(ALLOWED_SETTING_TYPES))
        raise ValueError(f"setting_type không hợp lệ. Chỉ chấp nhận: {allowed}.")
    return upper


def validate_setting_value_for_type(
    setting_type: str | None,
    setting_value: str | None,
) -> None:
    """Kiểm tra tính hợp lệ của setting_value theo setting_type."""
    if setting_value is None:
        return

    normalized_type = (setting_type or "STRING").strip().upper()
    if normalized_type == "BOOLEAN":
        if setting_value.strip().lower() not in _BOOLEAN_VALUES:
            raise ValueError("Giá trị BOOLEAN phải là true/false, 1/0 hoặc yes/no.")
    elif normalized_type == "NUMBER":
        stripped = setting_value.strip()
        try:
            num = float(stripped)
        except ValueError as exc:
            raise ValueError("Giá trị NUMBER phải là số hợp lệ.") from exc
        if not math.isfinite(num):
            raise ValueError("Giá trị NUMBER không hợp lệ.")
    elif normalized_type == "JSON":
        try:
            json.loads(setting_value)
        except json.JSONDecodeError as exc:
            raise ValueError("Giá trị JSON không đúng cú pháp JSON.") from exc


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
    setting_type: SiteSettingType | None = Field(
        default="STRING",
        description="Kiểu dữ liệu của cài đặt (STRING, BOOLEAN, NUMBER, JSON, TEXT)",
    )
    description: str | None = Field(
        default=None,
        description="Mô tả ý nghĩa biến cài đặt",
    )

    @field_validator("setting_key")
    @classmethod
    def validate_setting_key(cls, value: str) -> str:
        return _validate_setting_key_value(value)

    @field_validator("setting_type", mode="before")
    @classmethod
    def validate_setting_type(cls, value: str | None) -> str | None:
        return _validate_setting_type_value(value)


class SiteSettingCreate(SiteSettingBase):
    @model_validator(mode="after")
    def validate_typed_value(self) -> "SiteSettingCreate":
        validate_setting_value_for_type(self.setting_type, self.setting_value)
        return self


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
    setting_type: SiteSettingType | None = Field(
        default=None,
        description="Kiểu dữ liệu mới (STRING, BOOLEAN, NUMBER, JSON, TEXT)",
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
        return _validate_setting_key_value(value)

    @field_validator("setting_type", mode="before")
    @classmethod
    def validate_setting_type(cls, value: str | None) -> str | None:
        return _validate_setting_type_value(value)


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


class SearchSuggestionsResponse(BaseModel):
    show_search_suggestions: bool = True
    suggestions: list[str]
    updated_at: datetime | None = None


class SearchSuggestionsUpdateRequest(BaseModel):
    show_search_suggestions: bool | None = Field(
        default=None,
        description="Bật/tắt hiển thị khối gợi ý tìm kiếm trên thanh tìm kiếm",
    )
    suggestions: list[str] = Field(
        ...,
        max_length=20,
        description="Danh sách từ khóa gợi ý tìm kiếm nhanh (tối đa 20 từ khóa)",
    )

    @field_validator("suggestions")
    @classmethod
    def validate_suggestions(cls, value: list[str]) -> list[str]:
        cleaned_list: list[str] = []
        seen_lower: set[str] = set()
        for raw_item in value:
            cleaned = raw_item.strip()
            if not cleaned:
                continue
            if len(cleaned) > 60:
                raise ValueError(
                    f"Từ khóa gợi ý '{cleaned[:20]}...' vượt quá giới hạn 60 ký tự."
                )
            lowered = cleaned.lower()
            if lowered in seen_lower:
                continue
            seen_lower.add(lowered)
            cleaned_list.append(cleaned)
        return cleaned_list
