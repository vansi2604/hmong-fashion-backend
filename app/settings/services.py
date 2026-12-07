import json
import threading
import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestException, ConflictException
from app.settings.models import SiteSetting
from app.settings.schemas import (
    SiteSettingCreate,
    SiteSettingUpdate,
    validate_setting_value_for_type,
)

_PRIVATE_KEY_PREFIXES = ("secret_", "private_", "internal_")
_PUBLIC_CACHE_TTL_SECONDS = 30.0
_public_cache_lock = threading.Lock()
_public_cache: dict[str, tuple[float, dict[str, Any], datetime | None]] = {}

DEFAULT_SEARCH_SUGGESTIONS: list[str] = [
    "Áo khoác thổ cẩm",
    "Khăn batik sáp ong",
    "Đầm linen cách tân",
    "Vòng bạc Hmong",
    "May đo bản Tả Van",
]


def _get_cache_key(db: Session) -> str:
    bind = db.get_bind()
    return str(getattr(bind, "url", "default"))


def invalidate_public_settings_cache(db: Session | None = None) -> None:
    """Xóa cache cấu hình public sau khi Admin cập nhật DB."""
    with _public_cache_lock:
        if db is None:
            _public_cache.clear()
        else:
            _public_cache.pop(_get_cache_key(db), None)


def get_site_settings(
    db: Session,
    setting_type: str | None = None,
    search: str | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[SiteSetting]:
    """Lấy danh sách các biến cài đặt trang web có hỗ trợ lọc và phân trang."""
    stmt = select(SiteSetting)
    if setting_type:
        stmt = stmt.where(SiteSetting.setting_type == setting_type)
    if search:
        pattern = f"%{search}%"
        stmt = stmt.where(
            or_(
                SiteSetting.setting_key.ilike(pattern),
                SiteSetting.description.ilike(pattern),
            )
        )
    stmt = stmt.order_by(SiteSetting.id.asc()).offset(skip).limit(limit)
    return list(db.scalars(stmt).all())


def get_site_setting_by_id(db: Session, setting_id: int) -> SiteSetting | None:
    """Tìm biến cài đặt theo ID."""
    return db.get(SiteSetting, setting_id)


def get_site_setting_by_key(db: Session, setting_key: str) -> SiteSetting | None:
    """Tìm biến cài đặt theo setting_key."""
    return db.scalar(select(SiteSetting).where(SiteSetting.setting_key == setting_key))


def create_site_setting(db: Session, setting_in: SiteSettingCreate) -> SiteSetting:
    """Tạo mới biến cài đặt trang web."""
    existing = get_site_setting_by_key(db, setting_in.setting_key)
    if existing:
        raise ConflictException(
            message=f"Biến cài đặt với khóa '{setting_in.setting_key}' đã tồn tại.",
            error_code="SETTING_KEY_ALREADY_EXISTS",
        )

    setting = SiteSetting(
        setting_key=setting_in.setting_key,
        setting_value=setting_in.setting_value,
        setting_type=setting_in.setting_type,
        description=setting_in.description,
        updated_at=datetime.now(UTC),
    )
    db.add(setting)
    db.commit()
    db.refresh(setting)
    invalidate_public_settings_cache(db)
    return setting


def update_site_setting(
    db: Session,
    setting: SiteSetting,
    setting_in: SiteSettingUpdate,
) -> SiteSetting:
    """Cập nhật biến cài đặt trang web."""
    update_data = setting_in.model_dump(exclude_unset=True)

    new_key = update_data.get("setting_key")
    if new_key and new_key != setting.setting_key:
        existing = get_site_setting_by_key(db, new_key)
        if existing and existing.id != setting.id:
            raise ConflictException(
                message=f"Biến cài đặt với khóa '{new_key}' đã tồn tại.",
                error_code="SETTING_KEY_ALREADY_EXISTS",
            )

    effective_type = update_data.get("setting_type", setting.setting_type)
    effective_value = update_data.get("setting_value", setting.setting_value)
    try:
        validate_setting_value_for_type(effective_type, effective_value)
    except ValueError as exc:
        raise BadRequestException(
            message=str(exc),
            error_code="INVALID_SETTING_VALUE",
        ) from exc

    for field, value in update_data.items():
        setattr(setting, field, value)

    setting.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(setting)
    invalidate_public_settings_cache(db)
    return setting


def bulk_upsert_site_settings(
    db: Session,
    items: list[SiteSettingCreate],
) -> list[SiteSetting]:
    """Tạo mới hoặc cập nhật đồng thời nhiều biến cài đặt trong một transaction."""
    keys = [item.setting_key for item in items]
    existing_rows = list(db.scalars(select(SiteSetting).where(SiteSetting.setting_key.in_(keys))).all())
    existing_map = {row.setting_key: row for row in existing_rows}

    now = datetime.now(UTC)
    saved_rows: list[SiteSetting] = []

    for item in items:
        row = existing_map.get(item.setting_key)
        if row:
            row.setting_value = item.setting_value
            if item.setting_type is not None:
                row.setting_type = item.setting_type
            if item.description is not None:
                row.description = item.description
            row.updated_at = now
        else:
            row = SiteSetting(
                setting_key=item.setting_key,
                setting_value=item.setting_value,
                setting_type=item.setting_type,
                description=item.description,
                updated_at=now,
            )
            db.add(row)
        saved_rows.append(row)

    db.commit()
    for row in saved_rows:
        db.refresh(row)
    invalidate_public_settings_cache(db)
    return saved_rows


def _parse_public_setting_value(setting: SiteSetting) -> Any:
    raw = setting.setting_value
    if raw is None:
        return None

    setting_type = (setting.setting_type or "STRING").strip().upper()
    if setting_type == "BOOLEAN":
        lowered = raw.strip().lower()
        if lowered in {"true", "1", "yes"}:
            return True
        if lowered in {"false", "0", "no"}:
            return False
        return raw

    if setting_type == "NUMBER":
        stripped = raw.strip()
        try:
            return float(stripped) if "." in stripped else int(stripped)
        except ValueError:
            return raw

    if setting_type == "JSON":
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return raw

    return raw


def get_public_site_settings(db: Session) -> tuple[dict[str, Any], datetime | None]:
    """Trả về cấu hình hiển thị công khai (chỉ đọc) để website áp dụng cài đặt từ DB."""
    cache_key = _get_cache_key(db)
    now_monotonic = time.monotonic()
    with _public_cache_lock:
        cached = _public_cache.get(cache_key)
        if cached and (now_monotonic - cached[0]) < _PUBLIC_CACHE_TTL_SECONDS:
            return dict(cached[1]), cached[2]

    rows = list(db.scalars(select(SiteSetting).order_by(SiteSetting.id.asc())).all())
    result: dict[str, Any] = {}
    latest_updated_at: datetime | None = None

    for row in rows:
        key_lower = row.setting_key.lower()
        if key_lower.startswith(_PRIVATE_KEY_PREFIXES):
            continue
        result[row.setting_key] = _parse_public_setting_value(row)
        if row.updated_at and (latest_updated_at is None or row.updated_at > latest_updated_at):
            latest_updated_at = row.updated_at

    with _public_cache_lock:
        _public_cache[cache_key] = (now_monotonic, dict(result), latest_updated_at)

    return result, latest_updated_at


def delete_site_setting(db: Session, setting: SiteSetting) -> None:
    """Xóa biến cài đặt khỏi cơ sở dữ liệu."""
    db.delete(setting)
    db.commit()
    invalidate_public_settings_cache(db)


def get_search_suggestions(db: Session) -> tuple[bool, list[str], datetime | None]:
    """Lấy cấu hình gợi ý tìm kiếm nhanh từ `site_settings` (kèm mặc định)."""
    show_row = get_site_setting_by_key(db, "showSearchSuggestions")
    tags_row = get_site_setting_by_key(db, "searchSuggestions")

    show_enabled = True
    if show_row is not None:
        parsed_show = _parse_public_setting_value(show_row)
        if isinstance(parsed_show, bool):
            show_enabled = parsed_show

    suggestions = list(DEFAULT_SEARCH_SUGGESTIONS)
    if tags_row is not None:
        parsed_tags = _parse_public_setting_value(tags_row)
        if isinstance(parsed_tags, list):
            suggestions = [
                item.strip()
                for item in parsed_tags
                if isinstance(item, str) and item.strip()
            ]

    timestamps = [
        row.updated_at
        for row in (show_row, tags_row)
        if row is not None and row.updated_at is not None
    ]
    latest_updated_at = max(timestamps) if timestamps else None
    return show_enabled, suggestions, latest_updated_at


def update_search_suggestions(
    db: Session,
    suggestions: list[str],
    show_search_suggestions: bool | None = None,
) -> tuple[bool, list[str], datetime | None]:
    """Cập nhật danh sách từ khóa gợi ý tìm kiếm nhanh (cho phép Staff và Admin)."""
    items = [
        SiteSettingCreate(
            setting_key="searchSuggestions",
            setting_value=json.dumps(suggestions, ensure_ascii=False),
            setting_type="JSON",
            description="Danh sách từ khóa gợi ý tìm kiếm nhanh trên thanh tìm kiếm",
        )
    ]
    if show_search_suggestions is not None:
        items.append(
            SiteSettingCreate(
                setting_key="showSearchSuggestions",
                setting_value="true" if show_search_suggestions else "false",
                setting_type="BOOLEAN",
                description="Bật / tắt dòng gợi ý từ khóa dưới thanh tìm kiếm",
            )
        )

    bulk_upsert_site_settings(db=db, items=items)
    return get_search_suggestions(db=db)
