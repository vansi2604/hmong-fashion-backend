from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import require_roles
from app.core.database import get_db
from app.core.exceptions import ErrorResponse, NotFoundException
from app.settings.models import SiteSetting
from app.settings.schemas import (
    PublicSiteSettingsResponse,
    SearchSuggestionsResponse,
    SearchSuggestionsUpdateRequest,
    SiteSettingBulkUpsertRequest,
    SiteSettingCreate,
    SiteSettingResponse,
    SiteSettingUpdate,
)
from app.settings.services import (
    bulk_upsert_site_settings,
    create_site_setting,
    delete_site_setting,
    get_public_site_settings,
    get_search_suggestions,
    get_site_setting_by_id,
    get_site_setting_by_key,
    get_site_settings,
    update_search_suggestions,
    update_site_setting,
)

DbSession = Annotated[Session, Depends(get_db)]

public_router = APIRouter(
    prefix="/site-settings",
    tags=["Site Settings - Cài đặt trang web (Public Read)"],
)

staff_router = APIRouter(
    prefix="/site-settings",
    tags=["Site Settings - Gợi ý tìm kiếm (Staff & Admin)"],
    dependencies=[Depends(require_roles("ROLE_ADMIN", "ROLE_STAFF"))],
    responses={
        401: {"model": ErrorResponse, "description": "Chưa xác thực hoặc token không hợp lệ"},
        403: {"model": ErrorResponse, "description": "Yêu cầu quyền nhân viên hoặc quản trị viên"},
        422: {"model": ErrorResponse, "description": "Lỗi xác thực dữ liệu đầu vào"},
    },
)

router = APIRouter(
    prefix="/site-settings",
    tags=["Site Settings - Cài đặt trang web (Admin Only)"],
    dependencies=[Depends(require_roles("ROLE_ADMIN"))],
    responses={
        400: {"model": ErrorResponse, "description": "Dữ liệu yêu cầu không hợp lệ"},
        401: {"model": ErrorResponse, "description": "Chưa xác thực hoặc token không hợp lệ"},
        403: {"model": ErrorResponse, "description": "Yêu cầu quyền quản trị viên (ROLE_ADMIN)"},
        404: {"model": ErrorResponse, "description": "Không tìm thấy biến cài đặt"},
        409: {"model": ErrorResponse, "description": "Khóa cài đặt (setting_key) đã tồn tại"},
        422: {"model": ErrorResponse, "description": "Lỗi xác thực dữ liệu đầu vào"},
        500: {"model": ErrorResponse, "description": "Lỗi máy chủ nội bộ"},
    },
)


def _get_setting_or_404(db: Session, setting_id: int) -> SiteSetting:
    setting = get_site_setting_by_id(db=db, setting_id=setting_id)
    if not setting:
        raise NotFoundException(
            message=f"Không tìm thấy biến cài đặt với ID {setting_id}.",
            error_code="SETTING_NOT_FOUND",
        )
    return setting


def _get_setting_by_key_or_404(db: Session, setting_key: str) -> SiteSetting:
    setting = get_site_setting_by_key(db=db, setting_key=setting_key)
    if not setting:
        raise NotFoundException(
            message=f"Không tìm thấy biến cài đặt với khóa '{setting_key}'.",
            error_code="SETTING_NOT_FOUND",
        )
    return setting


@public_router.get(
    "/public",
    response_model=PublicSiteSettingsResponse,
    summary="[Public Read-Only] Lấy cấu hình hiển thị trang web hiện tại",
    description=(
        "API công khai chỉ đọc trả về cặp key-value cấu hình hiển thị website do Quản trị viên thiết lập. "
        "Không cho phép chỉnh sửa và tự động loại bỏ các khóa nội bộ (secret_/private_/internal_)."
    ),
)
def read_public_site_settings(db: DbSession):
    parsed_settings, latest_updated_at = get_public_site_settings(db=db)
    return PublicSiteSettingsResponse(
        settings=parsed_settings,
        updated_at=latest_updated_at,
    )


@staff_router.get(
    "/search-suggestions",
    response_model=SearchSuggestionsResponse,
    summary="[Staff & Admin] Lấy cấu hình từ khóa gợi ý tìm kiếm nhanh",
)
def read_search_suggestions(db: DbSession):
    show_enabled, suggestions, updated_at = get_search_suggestions(db=db)
    return SearchSuggestionsResponse(
        show_search_suggestions=show_enabled,
        suggestions=suggestions,
        updated_at=updated_at,
    )


@staff_router.put(
    "/search-suggestions",
    response_model=SearchSuggestionsResponse,
    summary="[Staff & Admin] Cập nhật từ khóa gợi ý tìm kiếm nhanh",
)
def save_search_suggestions(
    payload: SearchSuggestionsUpdateRequest,
    db: DbSession,
):
    show_enabled, suggestions, updated_at = update_search_suggestions(
        db=db,
        suggestions=payload.suggestions,
        show_search_suggestions=payload.show_search_suggestions,
    )
    return SearchSuggestionsResponse(
        show_search_suggestions=show_enabled,
        suggestions=suggestions,
        updated_at=updated_at,
    )


@router.get(
    "/",
    response_model=list[SiteSettingResponse],
    summary="[Admin Only] Danh sách biến cài đặt trang web",
)
def list_site_settings(
    db: DbSession,
    setting_type: str | None = Query(
        None,
        description="Lọc theo loại biến cài đặt (STRING, BOOLEAN, NUMBER, JSON...)",
    ),
    search: str | None = Query(None, description="Tìm kiếm theo setting_key hoặc description"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
):
    return get_site_settings(
        db=db,
        setting_type=setting_type,
        search=search,
        skip=skip,
        limit=limit,
    )


@router.put(
    "/bulk",
    response_model=list[SiteSettingResponse],
    summary="[Admin Only] Tạo mới hoặc cập nhật đồng thời nhiều biến cài đặt (Apply Setting)",
)
def bulk_upsert_site_settings_endpoint(
    payload: SiteSettingBulkUpsertRequest,
    db: DbSession,
):
    return bulk_upsert_site_settings(db=db, items=payload.items)


@router.get(
    "/key/{setting_key}",
    response_model=SiteSettingResponse,
    summary="[Admin Only] Chi tiết biến cài đặt theo setting_key",
)
def get_site_setting_detail_by_key(
    setting_key: str,
    db: DbSession,
):
    return _get_setting_by_key_or_404(db=db, setting_key=setting_key)


@router.get(
    "/{setting_id}",
    response_model=SiteSettingResponse,
    summary="[Admin Only] Chi tiết biến cài đặt theo ID",
)
def get_site_setting_detail(
    setting_id: int,
    db: DbSession,
):
    return _get_setting_or_404(db=db, setting_id=setting_id)


@router.post(
    "/",
    response_model=SiteSettingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="[Admin Only] Thêm mới biến cài đặt trang web",
)
def create_new_site_setting(
    payload: SiteSettingCreate,
    db: DbSession,
):
    return create_site_setting(db=db, setting_in=payload)


@router.put(
    "/key/{setting_key}",
    response_model=SiteSettingResponse,
    summary="[Admin Only] Cập nhật biến cài đặt theo setting_key",
)
def update_site_setting_by_key_endpoint(
    setting_key: str,
    payload: SiteSettingUpdate,
    db: DbSession,
):
    setting = _get_setting_by_key_or_404(db=db, setting_key=setting_key)
    return update_site_setting(db=db, setting=setting, setting_in=payload)


@router.put(
    "/{setting_id}",
    response_model=SiteSettingResponse,
    summary="[Admin Only] Cập nhật biến cài đặt theo ID",
)
def update_site_setting_endpoint(
    setting_id: int,
    payload: SiteSettingUpdate,
    db: DbSession,
):
    setting = _get_setting_or_404(db=db, setting_id=setting_id)
    return update_site_setting(db=db, setting=setting, setting_in=payload)


@router.patch(
    "/{setting_id}",
    response_model=SiteSettingResponse,
    summary="[Admin Only] Cập nhật một phần biến cài đặt theo ID",
)
def patch_site_setting_endpoint(
    setting_id: int,
    payload: SiteSettingUpdate,
    db: DbSession,
):
    setting = _get_setting_or_404(db=db, setting_id=setting_id)
    return update_site_setting(db=db, setting=setting, setting_in=payload)


@router.delete(
    "/key/{setting_key}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="[Admin Only] Xóa biến cài đặt theo setting_key",
)
def remove_site_setting_by_key(
    setting_key: str,
    db: DbSession,
):
    setting = _get_setting_by_key_or_404(db=db, setting_key=setting_key)
    delete_site_setting(db=db, setting=setting)


@router.delete(
    "/{setting_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="[Admin Only] Xóa biến cài đặt theo ID",
)
def remove_site_setting(
    setting_id: int,
    db: DbSession,
):
    setting = _get_setting_or_404(db=db, setting_id=setting_id)
    delete_site_setting(db=db, setting=setting)
