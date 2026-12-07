import re
from typing import List, Optional
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload
from app.categories.models import ProductCategory, ProductCategoryLink
from app.categories.services import (
    category_cache_value,
    collect_category_and_descendant_ids,
    is_system_category,
)
from app.core.exceptions import BadRequestException, ConflictException, NotFoundException
from app.media.models import MediaFile
from app.products.models import Product, ProductImage
from app.products.schemas import ProductCreate, ProductUpdate


def _product_load_options():
    return (
        selectinload(Product.images),
        selectinload(Product.category_links).selectinload(ProductCategoryLink.category),
    )


def _find_category_by_identifier(db: Session, identifier: str) -> Optional[ProductCategory]:
    cleaned = identifier.strip()
    if not cleaned:
        return None
    if cleaned.isdigit():
        by_id = db.get(ProductCategory, int(cleaned))
        if by_id:
            return by_id
    return db.scalar(
        select(ProductCategory).where(
            or_(
                ProductCategory.code == cleaned.upper(),
                ProductCategory.slug == cleaned.lower(),
            )
        )
    )


def _sync_product_categories(
    db: Session,
    product: Product,
    category_ids: Optional[List[int]],
    primary_category_id: Optional[int],
    legacy_category: Optional[str],
    clear_legacy: bool = False,
) -> None:
    """Đồng bộ liên kết N-N trong `product_category_links` và cột tương thích `products.category`."""
    if category_ids is not None:
        unique_ids = list(dict.fromkeys(category_ids))
        if not unique_ids:
            if primary_category_id is not None:
                raise BadRequestException(
                    message="Không thể chỉ định primary_category_id khi danh sách category_ids rỗng.",
                    error_code="INVALID_PRIMARY_CATEGORY",
                )
            product.category_links.clear()
            product.category = None
            return

        categories = list(
            db.scalars(select(ProductCategory).where(ProductCategory.id.in_(unique_ids))).all()
        )
        cat_map = {cat.id: cat for cat in categories}
        missing = [cid for cid in unique_ids if cid not in cat_map]
        if missing:
            raise NotFoundException(
                message=f"Không tìm thấy danh mục với ID: {missing}.",
                error_code="CATEGORY_NOT_FOUND",
            )

        if primary_category_id is not None:
            if primary_category_id not in cat_map:
                raise BadRequestException(
                    message="primary_category_id phải nằm trong danh sách category_ids.",
                    error_code="INVALID_PRIMARY_CATEGORY",
                )
            primary_id = primary_category_id
        else:
            primary_id = next(
                (cid for cid in unique_ids if not is_system_category(cat_map[cid])),
                unique_ids[0],
            )

        product.category_links.clear()
        db.flush()
        for cid in unique_ids:
            product.category_links.append(
                ProductCategoryLink(
                    product_id=product.id,
                    category_id=cid,
                    is_primary=(cid == primary_id),
                )
            )
        product.category = category_cache_value(cat_map[primary_id])
        return

    if primary_category_id is not None:
        cat = db.get(ProductCategory, primary_category_id)
        if not cat:
            raise NotFoundException(
                message=f"Không tìm thấy danh mục với ID {primary_category_id}.",
                error_code="CATEGORY_NOT_FOUND",
            )
        found_link = False
        for link in product.category_links:
            is_match = link.category_id == primary_category_id
            link.is_primary = is_match
            if is_match:
                found_link = True
        if not found_link:
            product.category_links.append(
                ProductCategoryLink(
                    product_id=product.id,
                    category_id=primary_category_id,
                    is_primary=True,
                )
            )
        product.category = category_cache_value(cat)
        return

    if legacy_category is not None:
        cleaned_legacy = legacy_category.strip()
        if not cleaned_legacy:
            product.category_links.clear()
            product.category = None
            return
        matched = _find_category_by_identifier(db, cleaned_legacy)
        if matched:
            product.category_links.clear()
            db.flush()
            product.category_links.append(
                ProductCategoryLink(
                    product_id=product.id,
                    category_id=matched.id,
                    is_primary=True,
                )
            )
            product.category = category_cache_value(matched)
        else:
            product.category = cleaned_legacy
        return

    if clear_legacy:
        product.category_links.clear()
        product.category = None


def _validate_product_service_pricing(db: Session, product: Product) -> None:
    """Kiểm tra tính nhất quán giữa danh mục hình thức dịch vụ và giá bán/thuê."""
    db.flush()
    db.refresh(product, attribute_names=["category_links"])
    for link in product.category_links:
        if link.category is None:
            link.category = db.get(ProductCategory, link.category_id)

    codes = product.service_type_codes()
    if "FOR_SALE" in codes and "FOR_RENT" in codes:
        raise BadRequestException(
            message="Không thể gắn đồng thời 'Sản phẩm bán sẵn' (FOR_SALE) và 'Trang phục cho thuê' (FOR_RENT). Sản phẩm cho thuê (FOR_RENT) mặc định đã hỗ trợ mua đứt.",
            error_code="CONFLICTING_SERVICE_CATEGORIES",
        )
    if "FOR_RENT" in codes and float(product.rental_price_per_day or 0) <= 0:
        raise BadRequestException(
            message="Sản phẩm thuộc danh mục cho thuê (FOR_RENT) phải có giá thuê/ngày lớn hơn 0.",
            error_code="RENTAL_PRICE_REQUIRED",
        )
    if "FOR_SALE" in codes and float(product.price or 0) <= 0:
        raise BadRequestException(
            message="Sản phẩm thuộc danh mục bán sẵn (FOR_SALE) phải có giá bán lớn hơn 0.",
            error_code="SALE_PRICE_REQUIRED",
        )
    if "CUSTOM_TAILOR" in codes and float(product.price or 0) <= 0:
        raise BadRequestException(
            message="Sản phẩm thuộc danh mục may đo theo yêu cầu (CUSTOM_TAILOR) phải có giá trang phục lớn hơn 0.",
            error_code="TAILOR_PRICE_REQUIRED",
        )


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

    _sync_product_categories(
        db=db,
        product=product,
        category_ids=product_in.category_ids,
        primary_category_id=product_in.primary_category_id,
        legacy_category=product_in.category,
    )
    _validate_product_service_pricing(db, product)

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
    return get_product_by_id(db, product.id)  # type: ignore[return-value]


def get_products(
    db: Session,
    category: Optional[str] = None,
    category_id: Optional[int] = None,
    category_ids: Optional[List[int]] = None,
    include_children: bool = True,
    is_active: Optional[bool] = True,
    search: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
) -> List[Product]:
    """Lấy danh sách sản phẩm có bộ lọc đa danh mục N-N và phân trang."""
    stmt = select(Product).options(*_product_load_options())
    if is_active is not None:
        stmt = stmt.where(Product.is_active == is_active)

    if category_id is not None:
        target_ids = (
            collect_category_and_descendant_ids(db, category_id)
            if include_children
            else [category_id]
        )
        stmt = stmt.where(
            Product.category_links.any(ProductCategoryLink.category_id.in_(target_ids))
        )
    elif category_ids:
        all_target_ids: List[int] = []
        for cid in category_ids:
            if include_children:
                all_target_ids.extend(collect_category_and_descendant_ids(db, cid))
            else:
                all_target_ids.append(cid)
        stmt = stmt.where(
            Product.category_links.any(
                ProductCategoryLink.category_id.in_(list(dict.fromkeys(all_target_ids)))
            )
        )
    elif category:
        matched_cat = _find_category_by_identifier(db, category)
        if matched_cat:
            target_ids = (
                collect_category_and_descendant_ids(db, matched_cat.id)
                if include_children
                else [matched_cat.id]
            )
            stmt = stmt.where(
                or_(
                    Product.category_links.any(ProductCategoryLink.category_id.in_(target_ids)),
                    Product.category == category,
                )
            )
        else:
            stmt = stmt.where(Product.category == category)

    if search:
        stmt = stmt.where(Product.name.ilike(f"%{search}%"))
    stmt = stmt.order_by(Product.id.desc()).offset(skip).limit(limit)
    return list(db.scalars(stmt).all())


def get_product_by_id(db: Session, product_id: int) -> Optional[Product]:
    """Tìm sản phẩm theo ID kèm danh mục và ảnh."""
    stmt = (
        select(Product)
        .options(*_product_load_options())
        .where(Product.id == product_id)
    )
    return db.scalar(stmt)


def update_product(db: Session, product: Product, product_in: ProductUpdate) -> Product:
    """Cập nhật thông tin sản phẩm và danh mục N-N."""
    update_data = product_in.model_dump(exclude_unset=True)

    has_cat_ids = "category_ids" in update_data
    has_primary_cat_id = "primary_category_id" in update_data
    has_legacy_cat = "category" in update_data
    new_cat_ids = update_data.pop("category_ids", None)
    new_primary_cat_id = update_data.pop("primary_category_id", None)
    new_legacy_cat = update_data.pop("category", None)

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

    if has_cat_ids or has_primary_cat_id or has_legacy_cat:
        _sync_product_categories(
            db=db,
            product=product,
            category_ids=new_cat_ids if has_cat_ids else None,
            primary_category_id=new_primary_cat_id if has_primary_cat_id else None,
            legacy_category=new_legacy_cat if has_legacy_cat else None,
            clear_legacy=(has_legacy_cat and new_legacy_cat is None and not has_cat_ids and not has_primary_cat_id),
        )
    _validate_product_service_pricing(db, product)

    db.commit()
    return get_product_by_id(db, product.id)  # type: ignore[return-value]


def delete_product(db: Session, product: Product) -> None:
    """Xóa mềm (Soft delete) sản phẩm bằng cách ẩn khỏi danh sách (is_active = False)."""
    product.is_active = False
    db.commit()


def restore_product(db: Session, product: Product) -> Product:
    """Khôi phục sản phẩm đã xóa mềm (is_active = True)."""
    product.is_active = True
    db.commit()
    return get_product_by_id(db, product.id)  # type: ignore[return-value]


def hard_delete_product(db: Session, product: Product) -> None:
    """Xóa vĩnh viễn (Hard delete) sản phẩm và các ảnh liên quan khỏi cơ sở dữ liệu."""
    # Kiểm tra xem sản phẩm có lịch thuê đang hoạt động không
    try:
        from app.orders.models import Order
        from app.rentals.models import RentalBooking
        active_rental = db.scalar(
            select(RentalBooking)
            .join(Order, RentalBooking.order_id == Order.id)
            .where(
                RentalBooking.product_id == product.id,
                Order.status.in_(["PENDING", "CONFIRMED", "ACTIVE", "PICKED_UP"]),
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
