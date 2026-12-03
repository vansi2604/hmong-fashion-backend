import os
import shutil
import uuid
from typing import List, Optional
from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.exceptions import (
    BadRequestException,
    InternalServerErrorException,
    NotFoundException,
)
from app.media.models import MediaFile
from app.media.schemas import MediaFolder, MediaType, MediaUpdate

STORAGE_ROOT = os.path.join(os.getcwd(), settings.upload_dir)

# Danh sách tất cả các thư mục phân cấp chuẩn hóa
ALL_STORAGE_FOLDERS = [
    MediaFolder.PRODUCTS_ORIGINALS.value,
    MediaFolder.PRODUCTS_THUMBNAILS.value,
    MediaFolder.PRODUCTS_ZOOMS.value,
    MediaFolder.TAILORS.value,
    MediaFolder.BANNERS.value,
    MediaFolder.AVATARS.value,
    MediaFolder.VIDEOS_PRODUCTS.value,
]

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg"}
ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv"}

MAX_IMAGE_SIZE = settings.max_image_size_mb * 1024 * 1024
MAX_VIDEO_SIZE = settings.max_video_size_mb * 1024 * 1024


def ensure_storage_hierarchy() -> str:
    """Tự động tạo cây thư mục lưu trữ media theo chuẩn phân cấp."""
    os.makedirs(STORAGE_ROOT, exist_ok=True)
    for folder in ALL_STORAGE_FOLDERS:
        full_dir = os.path.join(STORAGE_ROOT, folder)
        os.makedirs(full_dir, exist_ok=True)
    return STORAGE_ROOT


def resolve_media_type_and_validate(ext: str, file_size: int) -> str:
    """Xác định media_type và kiểm tra dung lượng theo loại tệp."""
    if ext in ALLOWED_IMAGE_EXTENSIONS:
        if file_size > MAX_IMAGE_SIZE:
            raise BadRequestException(
                message=f"Dung lượng ảnh vượt quá giới hạn cho phép ({MAX_IMAGE_SIZE // (1024*1024)}MB).",
                error_code="IMAGE_SIZE_EXCEEDED",
            )
        return MediaType.IMAGE.value
    elif ext in ALLOWED_VIDEO_EXTENSIONS:
        if file_size > MAX_VIDEO_SIZE:
            raise BadRequestException(
                message=f"Dung lượng video vượt quá giới hạn cho phép ({MAX_VIDEO_SIZE // (1024*1024)}MB).",
                error_code="VIDEO_SIZE_EXCEEDED",
            )
        return MediaType.VIDEO.value
    else:
        allowed = sorted(list(ALLOWED_IMAGE_EXTENSIONS | ALLOWED_VIDEO_EXTENSIONS))
        raise BadRequestException(
            message=f"Định dạng tệp '{ext}' không được hỗ trợ. Các định dạng cho phép: {', '.join(allowed)}",
            error_code="UNSUPPORTED_MEDIA_TYPE",
        )


def save_upload_file(
    file: UploadFile,
    folder: str,
    alt_text: Optional[str],
    db: Session,
) -> MediaFile:
    """Lưu trữ tệp upload vào thư mục phân cấp chỉ định và lưu vào database."""
    if not file or not file.filename:
        raise BadRequestException(
            message="Tệp tải lên không hợp lệ hoặc thiếu tên tệp.",
            error_code="INVALID_FILE",
        )

    # 1. Đảm bảo cấu trúc thư mục tồn tại
    ensure_storage_hierarchy()

    # 2. Chuẩn hóa và bảo mật đường dẫn thư mục (chống path traversal)
    folder_clean = folder.strip("/").replace("\\", "/")
    if folder_clean not in ALL_STORAGE_FOLDERS:
        # Nếu thư mục hợp lệ nhưng là custom subfolder
        if ".." in folder_clean or folder_clean.startswith("/"):
            raise BadRequestException(
                message="Đường dẫn thư mục phân cấp không an toàn hoặc không hợp lệ.",
                error_code="INVALID_FOLDER_PATH",
            )

    target_dir = os.path.join(STORAGE_ROOT, folder_clean)
    os.makedirs(target_dir, exist_ok=True)

    # 3. Lấy extension và kiểm tra tính hợp lệ
    _, ext = os.path.splitext(file.filename or "")
    ext = ext.lower()

    # 4. Sinh tên file duy nhất (UUID)
    unique_filename = f"{uuid.uuid4().hex}{ext}"
    destination_path = os.path.join(target_dir, unique_filename)

    # 5. Ghi file
    file_size = 0
    try:
        with open(destination_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        file_size = os.path.getsize(destination_path)
    except Exception as e:
        if os.path.exists(destination_path):
            os.remove(destination_path)
        raise InternalServerErrorException(
            message=f"Lỗi khi lưu trữ tệp lên máy chủ: {str(e)}",
            error_code="FILE_WRITE_FAILED",
        )

    # 6. Kiểm tra kích thước và loại tệp
    media_type = resolve_media_type_and_validate(ext, file_size)

    # 7. Tạo đường dẫn URL công khai
    public_url = f"/uploads/{folder_clean}/{unique_filename}"

    media = MediaFile(
        filename=file.filename or unique_filename,
        file_path=destination_path,
        url=public_url,
        folder=folder_clean,
        media_type=media_type,
        file_type=file.content_type or "application/octet-stream",
        file_size=file_size,
        alt_text=alt_text,
    )
    db.add(media)
    db.commit()
    db.refresh(media)
    return media


def get_media_files(
    db: Session,
    folder: Optional[str] = None,
    media_type: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
) -> List[MediaFile]:
    """Lấy danh sách các tệp media có bộ lọc theo folder và media_type."""
    stmt = select(MediaFile)
    if folder:
        stmt = stmt.where(MediaFile.folder == folder.strip("/"))
    if media_type:
        stmt = stmt.where(MediaFile.media_type == media_type.upper())
    stmt = stmt.order_by(MediaFile.id.desc()).offset(skip).limit(limit)
    return list(db.scalars(stmt).all())


def get_media_by_id(db: Session, media_id: int) -> Optional[MediaFile]:
    """Lấy thông tin media theo ID."""
    return db.get(MediaFile, media_id)


def update_media_file(db: Session, media_id: int, update_in: MediaUpdate) -> MediaFile:
    """Cập nhật thông tin mô tả của tệp media."""
    media = db.get(MediaFile, media_id)
    if not media:
        raise NotFoundException(
            message=f"Không tìm thấy tệp media với ID {media_id}.",
            error_code="MEDIA_NOT_FOUND",
        )

    if update_in.alt_text is not None:
        media.alt_text = update_in.alt_text

    db.commit()
    db.refresh(media)
    return media


def delete_media_file(db: Session, media_id: int) -> bool:
    """Xóa tệp media khỏi ổ đĩa và cơ sở dữ liệu."""
    media = db.get(MediaFile, media_id)
    if not media:
        raise NotFoundException(
            message=f"Không tìm thấy tệp media với ID {media_id}.",
            error_code="MEDIA_NOT_FOUND",
        )

    if os.path.exists(media.file_path):
        try:
            os.remove(media.file_path)
        except OSError:
            pass

    db.delete(media)
    db.commit()
    return True
