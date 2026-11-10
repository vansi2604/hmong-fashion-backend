from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    get_current_user,
    get_optional_current_user,
    require_roles,
)
from app.auth.models import User
from app.auth.services import extract_roles_and_permissions
from app.core.database import get_db
from app.core.exceptions import (
    AppException,
    ErrorResponse,
    ForbiddenException,
    NotFoundException,
    UnauthorizedException,
)
from app.media.schemas import MediaFolder, MediaResponse, MediaUpdate
from app.media.services import (
    delete_media_file,
    get_media_by_id,
    get_media_files,
    save_upload_file,
    update_media_file,
)

# Kiểm tra thư viện python-multipart an toàn
try:
    import python_multipart
    from fastapi import File, Form, UploadFile
    HAS_MULTIPART = True
except ImportError:
    try:
        import multipart
        from fastapi import File, Form, UploadFile
        HAS_MULTIPART = True
    except ImportError:
        HAS_MULTIPART = False

router = APIRouter(
    prefix="/media",
    tags=["Media - Quản lý hình ảnh tập trung"],
    responses={
        400: {"model": ErrorResponse, "description": "Dữ liệu yêu cầu hoặc tệp tải lên không hợp lệ"},
        401: {"model": ErrorResponse, "description": "Chưa xác thực hoặc token không hợp lệ"},
        403: {"model": ErrorResponse, "description": "Quyền bị từ chối"},
        404: {"model": ErrorResponse, "description": "Không tìm thấy tệp media"},
        409: {"model": ErrorResponse, "description": "Xung đột dữ liệu"},
        422: {"model": ErrorResponse, "description": "Lỗi xác thực dữ liệu đầu vào"},
        500: {"model": ErrorResponse, "description": "Lỗi lưu trữ tệp hoặc máy chủ nội bộ"},
    },
)


if HAS_MULTIPART:
    @router.post(
        "/upload",
        response_model=MediaResponse,
        status_code=status.HTTP_201_CREATED,
        summary="Upload hình ảnh/media theo thư mục phân loại",
        description=(
            "Cho phép tải lên tệp vào các thư mục phân cấp chuẩn: "
            "`products/originals`, `products/thumbnails`, `products/zooms`, "
            "`tailors`, `banners`, `avatars`, `videos/products`. "
            "Khách hàng may đo có thể tải ảnh mẫu vào thư mục `tailors`; người dùng đăng nhập tải ảnh đại diện vào `avatars`; "
            "các thư mục quản trị sản phẩm/banner yêu cầu tài khoản Quản trị viên hoặc Nhân viên."
        ),
    )
    def upload_media(
        file: UploadFile = File(..., description="File hình ảnh hoặc video cần upload"),
        folder: MediaFolder = Form(
            MediaFolder.PRODUCTS_ORIGINALS,
            description="Thư mục phân cấp lưu trữ tệp",
        ),
        alt_text: Optional[str] = Form(None, description="Mô tả alt cho hình ảnh"),
        current_user: Optional[User] = Depends(get_optional_current_user),
        db: Session = Depends(get_db),
    ):
        # 1. Phân quyền upload theo thư mục
        if folder == MediaFolder.TAILORS:
            # Cho phép cả khách vãng lai và người dùng tải lên ảnh mẫu may đo
            pass
        elif folder == MediaFolder.AVATARS:
            # Ảnh đại diện yêu cầu đăng nhập tài khoản
            if not current_user:
                raise UnauthorizedException(
                    message="Vui lòng đăng nhập để cập nhật ảnh đại diện cá nhân.",
                    error_code="UNAUTHORIZED",
                )
        else:
            # Các thư mục quản trị (sản phẩm, banners, videos) bắt buộc quyền Staff/Admin
            if not current_user:
                raise UnauthorizedException(
                    message="Yêu cầu đăng nhập tài khoản Quản trị viên hoặc Nhân viên để tải lên media quản trị.",
                    error_code="UNAUTHORIZED",
                )
            roles, _ = extract_roles_and_permissions(current_user)
            if "ROLE_ADMIN" not in roles and "ROLE_STAFF" not in roles:
                raise ForbiddenException(
                    message="Bạn không có quyền tải lên tệp vào thư mục quản trị này.",
                    error_code="INSUFFICIENT_ROLE",
                )

        return save_upload_file(file=file, folder=folder.value, alt_text=alt_text, db=db)
else:
    @router.post(
        "/upload",
        summary="Upload hình ảnh/media lên hệ thống (Cần python-multipart)",
    )
    def upload_media_fallback():
        raise AppException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            message="Tính năng upload yêu cầu `python-multipart`. Vui lòng chạy `pip install python-multipart`.",
            error_code="NOT_IMPLEMENTED",
        )


@router.get(
    "/list",
    response_model=List[MediaResponse],
    summary="Danh sách tệp media",
    description="Hỗ trợ lọc theo thư mục phân cấp & loại tệp (IMAGE / VIDEO), kèm phân trang.",
)
def list_media(
    folder: Optional[str] = Query(None, description="Lọc theo thư mục phân cấp (vd: products/originals, banners,...)"),
    media_type: Optional[str] = Query(None, description="Lọc theo loại: IMAGE hoặc VIDEO"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return get_media_files(db=db, folder=folder, media_type=media_type, skip=skip, limit=limit)


@router.get(
    "/{media_id}",
    response_model=MediaResponse,
    summary="Lấy chi tiết file media theo ID",
)
def get_media(
    media_id: int,
    db: Session = Depends(get_db),
):
    media = get_media_by_id(db=db, media_id=media_id)
    if not media:
        raise NotFoundException(
            message=f"Không tìm thấy tệp media với ID {media_id}.",
            error_code="MEDIA_NOT_FOUND",
        )
    return media


@router.put(
    "/{media_id}",
    response_model=MediaResponse,
    summary="[Admin/Staff] Cập nhật thông tin tệp media",
    dependencies=[Depends(require_roles("ROLE_ADMIN", "ROLE_STAFF"))],
)
def update_media(
    media_id: int,
    payload: MediaUpdate,
    db: Session = Depends(get_db),
):
    return update_media_file(db=db, media_id=media_id, update_in=payload)


@router.delete(
    "/{media_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="[Admin/Staff] Xóa file media khỏi ổ đĩa và DB",
    dependencies=[Depends(require_roles("ROLE_ADMIN", "ROLE_STAFF"))],
)
def remove_media(
    media_id: int,
    db: Session = Depends(get_db),
):
    delete_media_file(db=db, media_id=media_id)
