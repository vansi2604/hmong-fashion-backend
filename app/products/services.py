import re
from typing import List, Optional
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.exceptions import ConflictException, NotFoundException
from app.media.models import MediaFile
from app.products.models import Product, ProductImage
from app.products.schemas import ProductCreate, ProductUpdate


def slugify(text: str) -> str:
    """Tạo slug đơn giản từ tên sản phẩm."""
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_-]+", "-", text)
    return text.strip("-")


def create_product(db: Session, product_in: ProductCreate) -> Product:
    """Tạo mới sản phẩm kết hợp liên kết media_id hoặc URL trực tiếp."""
    # 1. Resolve primary image URL từ media_id nếu có
    primary_image_url = product_in.primary_image_url
    if product_in.primary_media_id:
        media = db.get(MediaFile, product_in.primary_media_id)
        if not media:
            raise NotFoundException(
                message=f"Không tìm thấy tệp media với ID {product_in.primary_media_id}.",
                error_code="MEDIA_NOT_FOUND",
            )
        primary_image_url = media.url

    # 2. Xử lý slug
    slug = product_in.slug or slugify(product_in.name)
    existing_slug = db.scalar(select(Product).where(Product.slug == slug))
    if existing_slug:
        import uuid
        slug = f"{slug}-{uuid.uuid4().hex[:6]}"

    product = Product(
        name=product_in.name,
        slug=slug,
        description=product_in.description,
        price=product_in.price,
        rental_price_per_day=product_in.rental_price_per_day,
        stock=product_in.stock,
        category=product_in.category,
        primary_media_id=product_in.primary_media_id,
        primary_image_url=primary_image_url,
    )
    db.add(product)
    db.flush()

    # 3. Thêm các ảnh phụ nếu có
    if product_in.image_media_ids:
        for idx, m_id in enumerate(product_in.image_media_ids):
            media = db.get(MediaFile, m_id)
            if media:
                img = ProductImage(
                    product_id=product.id,
                    media_id=m_id,
                    image_url=media.url,
                    display_order=idx,
                    is_primary=(m_id == product_in.primary_media_id),
                )
                db.add(img)

    db.commit()
    db.refresh(product)
    return product


def get_products(
    db: Session,
    category: Optional[str] = None,
    search: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
) -> List[Product]:
    """Lấy danh sách sản phẩm có bộ lọc và phân trang."""
    stmt = select(Product).where(Product.is_active == True)
    if category:
        stmt = stmt.where(Product.category == category)
    if search:
        stmt = stmt.where(Product.name.ilike(f"%{search}%"))
    stmt = stmt.order_by(Product.id.desc()).offset(skip).limit(limit)
    return list(db.scalars(stmt).all())


def get_product_by_id(db: Session, product_id: int) -> Optional[Product]:
    """Tìm sản phẩm theo ID."""
    return db.get(Product, product_id)


def update_product(db: Session, product: Product, product_in: ProductUpdate) -> Product:
    """Cập nhật thông tin sản phẩm."""
    update_data = product_in.model_dump(exclude_unset=True)

    if "primary_media_id" in update_data and update_data["primary_media_id"]:
        media = db.get(MediaFile, update_data["primary_media_id"])
        if not media:
            raise NotFoundException(
                message=f"Không tìm thấy tệp media với ID {update_data['primary_media_id']}.",
                error_code="MEDIA_NOT_FOUND",
            )
        update_data["primary_image_url"] = media.url

    for field, value in update_data.items():
        setattr(product, field, value)

    db.commit()
    db.refresh(product)
    return product


def delete_product(db: Session, product: Product) -> None:
    """Xóa mềm (Soft delete) sản phẩm bằng cách ẩn khỏi danh sách (is_active = False)."""
    product.is_active = False
    db.commit()


def hard_delete_product(db: Session, product: Product) -> None:
    """Xóa vĩnh viễn (Hard delete) sản phẩm và các ảnh liên quan khỏi cơ sở dữ liệu."""
    # Kiểm tra xem sản phẩm có lịch thuê đang hoạt động không
    try:
        from app.rentals.models import RentalBooking
        active_rental = db.scalar(
            select(RentalBooking).where(
                RentalBooking.product_id == product.id,
                RentalBooking.status.in_(["PENDING", "CONFIRMED", "PICKED_UP"]),
            )
        )
        if active_rental:
            raise ConflictException(
                message=f"Không thể xóa vĩnh viễn sản phẩm '{product.name}' vì đang có lịch thuê hoạt động (Mã lịch thuê: {active_rental.id}).",
                error_code="PRODUCT_HAS_ACTIVE_RENTALS",
            )
    except ImportError:
        pass

    db.delete(product)
    db.commit()
