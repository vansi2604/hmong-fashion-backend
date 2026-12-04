import re
import unicodedata
from datetime import UTC, datetime
from typing import Dict, List, Optional

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, selectinload

from app.categories.models import ProductCategory, ProductCategoryLink
from app.categories.schemas import (
    ProductCategoryCreate,
    ProductCategoryResponse,
    ProductCategoryTreeResponse,
    ProductCategoryUpdate,
)
from app.core.exceptions import (
    BadRequestException,
    ConflictException,
    NotFoundException,
)

SYSTEM_SERVICE_PARENT_CODE = "SERVICE_TYPE"
SERVICE_TYPE_CODES = ("FOR_SALE", "FOR_RENT", "CUSTOM_TAILOR")
SYSTEM_CATEGORY_CODES = {SYSTEM_SERVICE_PARENT_CODE, *SERVICE_TYPE_CODES}

SYSTEM_SERVICE_CATEGORIES = [
    {
        "name": "Sản phẩm bán sẵn",
        "slug": "san-pham-ban-san",
        "code": "FOR_SALE",
        "icon": "🛍️",
        "description": "Sản phẩm bán lẻ có sẵn trong kho (không áp dụng cho thuê)",
        "display_order": 101,
    },
    {
        "name": "Trang phục cho thuê",
        "slug": "trang-phuc-cho-thue",
        "code": "FOR_RENT",
        "icon": "👘",
        "description": "Trang phục cho thuê theo ngày (vẫn có thể thêm giỏ hàng mua đứt nếu còn hàng)",
        "display_order": 102,
    },
    {
        "name": "May đo theo yêu cầu",
        "slug": "may-do-theo-yeu-cau",
        "code": "CUSTOM_TAILOR",
        "icon": "✂️",
        "description": "Mẫu thiết kế nhận may đo theo số đo riêng, thanh toán trước và giao sau khi hoàn thành",
        "display_order": 103,
    },
]

DEFAULT_CATEGORIES = [
    {
        "name": "Truyền thống H'Mông",
        "slug": "truyen-thong-hmong",
        "code": "TRADITIONAL",
        "icon": "👘",
        "description": "Trang phục dân tộc H'Mông truyền thống thủ công",
        "display_order": 1,
    },
    {
        "name": "Trang phục cách tân",
        "slug": "trang-phuc-cach-tan",
        "code": "MODERN",
        "icon": "✨",
        "description": "Thiết kế cách tân hiện đại kết hợp họa tiết thổ cẩm & sáp ong",
        "display_order": 2,
    },
    {
        "name": "Phụ kiện & Trang sức",
        "slug": "phu-kien-trang-suc",
        "code": "ACCESSORIES",
        "icon": "💍",
        "description": "Phụ kiện thời trang, khăn choàng, túi thêu và trang sức",
        "display_order": 3,
    },
    {
        "name": "Áo khoác",
        "slug": "ao-khoac",
        "code": "AO_KHOAC",
        "icon": "🧥",
        "description": "Áo khoác thổ cẩm, bomber chàm và áo choàng vùng cao",
        "display_order": 4,
    },
    {
        "name": "Trang phục sự kiện",
        "slug": "trang-phuc-su-kien",
        "code": "TRANG_PHUC_SU_KIEN",
        "icon": "🎭",
        "description": "Trang phục biểu diễn, lễ hội, cưới hỏi và chụp ảnh sự kiện",
        "display_order": 5,
    },
    {
        "name": "Trang sức",
        "slug": "trang-suc",
        "code": "TRANG_SUC",
        "icon": "📿",
        "description": "Trang sức bạc chạm khắc thủ công Sa Pa",
        "display_order": 6,
    },
]


def slugify_vi(text: str) -> str:
    """Chuyển chuỗi tiếng Việt có dấu thành slug URL sạch."""
    normalized = text.strip().replace("đ", "d").replace("Đ", "D")
    normalized = unicodedata.normalize("NFKD", normalized)
    ascii_text = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    ascii_text = ascii_text.lower()
    ascii_text = re.sub(r"[^a-z0-9\s-]", "", ascii_text)
    ascii_text = re.sub(r"[\s_-]+", "-", ascii_text)
    return ascii_text.strip("-")


def category_cache_value(category: Optional[ProductCategory]) -> Optional[str]:
    """Giá trị cache tương thích ngược cho cột `products.category` từ danh mục chính."""
    if category is None:
        return None
    return category.code or category.slug


def _sync_affected_products_after_category_change(db: Session, product_ids: List[int]) -> None:
    """Đảm bảo mỗi sản phẩm bị ảnh hưởng luôn có đúng 1 danh mục chính (nếu còn) và đồng bộ `products.category`."""
    if not product_ids:
        return
    from app.products.models import Product

    products = list(
        db.scalars(
            select(Product)
            .options(selectinload(Product.category_links).selectinload(ProductCategoryLink.category))
            .where(Product.id.in_(product_ids))
        ).all()
    )
    for product in products:
        links = sorted(
            product.category_links,
            key=lambda link: (not link.is_primary, link.category_id),
        )
        if not links:
            product.category = None
            continue
        if not any(link.is_primary for link in links):
            links[0].is_primary = True
        primary_link = next((link for link in links if link.is_primary), links[0])
        product.category = category_cache_value(primary_link.category)


def _get_active_product_counts(db: Session, category_ids: List[int]) -> Dict[int, int]:
    if not category_ids:
        return {}
    from app.products.models import Product

    stmt = (
        select(ProductCategoryLink.category_id, func.count(ProductCategoryLink.product_id))
        .join(Product, Product.id == ProductCategoryLink.product_id)
        .where(
            ProductCategoryLink.category_id.in_(category_ids),
            Product.is_active == True,  # noqa: E712
        )
        .group_by(ProductCategoryLink.category_id)
    )
    rows = db.execute(stmt).all()
    return {cat_id: int(count) for cat_id, count in rows}


def _get_total_product_counts(db: Session, category_ids: List[int]) -> Dict[int, int]:
    if not category_ids:
        return {}
    stmt = (
        select(ProductCategoryLink.category_id, func.count(ProductCategoryLink.product_id))
        .where(ProductCategoryLink.category_id.in_(category_ids))
        .group_by(ProductCategoryLink.category_id)
    )
    rows = db.execute(stmt).all()
    return {cat_id: int(count) for cat_id, count in rows}


def _get_children_counts(db: Session, category_ids: List[int]) -> Dict[int, int]:
    if not category_ids:
        return {}
    stmt = (
        select(ProductCategory.parent_id, func.count(ProductCategory.id))
        .where(ProductCategory.parent_id.in_(category_ids))
        .group_by(ProductCategory.parent_id)
    )
    rows = db.execute(stmt).all()
    return {parent_id: int(count) for parent_id, count in rows if parent_id is not None}


def is_system_category(category: ProductCategory) -> bool:
    """Kiểm tra danh mục có thuộc nhóm danh mục hệ thống được bảo vệ hay không."""
    if getattr(category, "is_system", False):
        return True
    return bool(category.code and category.code.upper() in SYSTEM_CATEGORY_CODES)


def _to_category_response(
    category: ProductCategory,
    product_count: int = 0,
    total_product_count: int = 0,
    children_count: int = 0,
) -> ProductCategoryResponse:
    return ProductCategoryResponse(
        id=category.id,
        name=category.name,
        slug=category.slug,
        code=category.code,
        description=category.description,
        icon=category.icon,
        image_url=category.image_url,
        parent_id=category.parent_id,
        display_order=category.display_order,
        is_active=category.is_active,
        is_system=is_system_category(category),
        product_count=product_count,
        total_product_count=total_product_count,
        children_count=children_count,
        created_at=category.created_at,
        updated_at=category.updated_at,
    )


def get_categories(
    db: Session,
    is_active: Optional[bool] = True,
    parent_id: Optional[int] = None,
    search: Optional[str] = None,
    skip: int = 0,
    limit: int = 100,
) -> List[ProductCategoryResponse]:
    """Lấy danh sách danh mục kèm số lượng sản phẩm và danh mục con."""
    stmt = select(ProductCategory)
    if is_active is not None:
        stmt = stmt.where(ProductCategory.is_active == is_active)
    if parent_id is not None:
        stmt = stmt.where(ProductCategory.parent_id == parent_id)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                ProductCategory.name.ilike(pattern),
                ProductCategory.slug.ilike(pattern),
                ProductCategory.code.ilike(pattern),
            )
        )
    stmt = (
        stmt.order_by(ProductCategory.display_order.asc(), ProductCategory.id.asc())
        .offset(skip)
        .limit(limit)
    )
    categories = list(db.scalars(stmt).all())
    category_ids = [c.id for c in categories]
    active_counts = _get_active_product_counts(db, category_ids)
    total_counts = _get_total_product_counts(db, category_ids)
    children_counts = _get_children_counts(db, category_ids)
    return [
        _to_category_response(
            c,
            product_count=active_counts.get(c.id, 0),
            total_product_count=total_counts.get(c.id, 0),
            children_count=children_counts.get(c.id, 0),
        )
        for c in categories
    ]


def get_category_tree(
    db: Session,
    is_active: Optional[bool] = True,
) -> List[ProductCategoryTreeResponse]:
    """Trả về cây danh mục cha-con."""
    flat = get_categories(db=db, is_active=is_active, skip=0, limit=500)
    node_map: Dict[int, ProductCategoryTreeResponse] = {
        item.id: ProductCategoryTreeResponse(**item.model_dump(), children=[])
        for item in flat
    }
    roots: List[ProductCategoryTreeResponse] = []
    for item in flat:
        node = node_map[item.id]
        if item.parent_id and item.parent_id in node_map:
            node_map[item.parent_id].children.append(node)
        else:
            roots.append(node)
    return roots


def get_category_orm_by_id(db: Session, category_id: int) -> Optional[ProductCategory]:
    return db.get(ProductCategory, category_id)


def get_category_orm_by_slug(db: Session, slug: str) -> Optional[ProductCategory]:
    return db.scalar(select(ProductCategory).where(ProductCategory.slug == slug.strip().lower()))


def get_category_detail_response(db: Session, category: ProductCategory) -> ProductCategoryResponse:
    active_counts = _get_active_product_counts(db, [category.id])
    total_counts = _get_total_product_counts(db, [category.id])
    children_counts = _get_children_counts(db, [category.id])
    return _to_category_response(
        category,
        product_count=active_counts.get(category.id, 0),
        total_product_count=total_counts.get(category.id, 0),
        children_count=children_counts.get(category.id, 0),
    )


def _ensure_parent_valid(
    db: Session,
    parent_id: Optional[int],
    current_category_id: Optional[int] = None,
) -> None:
    if parent_id is None:
        return
    if current_category_id is not None and parent_id == current_category_id:
        raise BadRequestException(
            message="Danh mục không thể chọn chính nó làm danh mục cha.",
            error_code="CATEGORY_SELF_PARENT",
        )
    parent = db.get(ProductCategory, parent_id)
    if not parent:
        raise NotFoundException(
            message=f"Không tìm thấy danh mục cha với ID {parent_id}.",
            error_code="CATEGORY_PARENT_NOT_FOUND",
        )
    if current_category_id is not None:
        # Kiểm tra vòng lặp cha-con
        cursor = parent
        visited = {current_category_id}
        while cursor is not None:
            if cursor.id in visited:
                raise BadRequestException(
                    message="Phát hiện vòng lặp phân cấp danh mục cha-con.",
                    error_code="CATEGORY_CYCLE_DETECTED",
                )
            visited.add(cursor.id)
            cursor = db.get(ProductCategory, cursor.parent_id) if cursor.parent_id else None


def create_category(db: Session, category_in: ProductCategoryCreate) -> ProductCategoryResponse:
    if category_in.code and category_in.code.upper() in SYSTEM_CATEGORY_CODES:
        raise BadRequestException(
            message=f"Mã danh mục '{category_in.code}' thuộc danh mục hệ thống được bảo vệ, không thể tạo thủ công.",
            error_code="SYSTEM_CATEGORY_CODE_RESERVED",
        )

    slug = slugify_vi(category_in.slug or category_in.name)
    if not slug:
        raise BadRequestException(
            message="Không thể tạo slug hợp lệ từ tên danh mục.",
            error_code="INVALID_CATEGORY_SLUG",
        )

    if db.scalar(select(ProductCategory).where(ProductCategory.slug == slug)):
        raise ConflictException(
            message=f"Slug danh mục '{slug}' đã tồn tại.",
            error_code="CATEGORY_SLUG_EXISTS",
        )

    if category_in.code and db.scalar(
        select(ProductCategory).where(ProductCategory.code == category_in.code)
    ):
        raise ConflictException(
            message=f"Mã danh mục '{category_in.code}' đã tồn tại.",
            error_code="CATEGORY_CODE_EXISTS",
        )

    _ensure_parent_valid(db, category_in.parent_id)

    now = datetime.now(UTC)
    category = ProductCategory(
        name=category_in.name,
        slug=slug,
        code=category_in.code,
        description=category_in.description,
        icon=category_in.icon,
        image_url=category_in.image_url,
        parent_id=category_in.parent_id,
        display_order=category_in.display_order,
        is_active=category_in.is_active,
        created_at=now,
        updated_at=now,
    )
    db.add(category)
    db.commit()
    db.refresh(category)
    return _to_category_response(category, 0)


def update_category(
    db: Session,
    category: ProductCategory,
    category_in: ProductCategoryUpdate,
) -> ProductCategoryResponse:
    update_data = category_in.model_dump(exclude_unset=True)
    protected = is_system_category(category)

    if protected:
        if "code" in update_data:
            incoming_code = (update_data["code"] or "").strip().upper()
            current_code = (category.code or "").strip().upper()
            if incoming_code != current_code:
                raise BadRequestException(
                    message="Không thể thay đổi hoặc xóa mã code của danh mục hệ thống.",
                    error_code="SYSTEM_CATEGORY_IMMUTABLE",
                )
        if "slug" in update_data and update_data["slug"] is not None:
            cleaned_incoming_slug = slugify_vi(update_data["slug"])
            if cleaned_incoming_slug != category.slug:
                raise BadRequestException(
                    message="Không thể thay đổi slug của danh mục hệ thống.",
                    error_code="SYSTEM_CATEGORY_IMMUTABLE",
                )
        if "is_active" in update_data and update_data["is_active"] is False:
            raise BadRequestException(
                message="Không thể tắt kích hoạt danh mục hệ thống.",
                error_code="SYSTEM_CATEGORY_PROTECTED",
            )
    elif "code" in update_data and update_data["code"]:
        if update_data["code"].upper() in SYSTEM_CATEGORY_CODES:
            raise BadRequestException(
                message=f"Mã danh mục '{update_data['code']}' thuộc danh mục hệ thống được bảo vệ.",
                error_code="SYSTEM_CATEGORY_CODE_RESERVED",
            )

    if "slug" in update_data:
        if update_data["slug"] is None:
            update_data.pop("slug")
        else:
            cleaned_slug = slugify_vi(update_data["slug"])
            if not cleaned_slug:
                raise BadRequestException(
                    message="Slug danh mục không hợp lệ.",
                    error_code="INVALID_CATEGORY_SLUG",
                )
            existing_slug = db.scalar(
                select(ProductCategory).where(
                    ProductCategory.slug == cleaned_slug,
                    ProductCategory.id != category.id,
                )
            )
            if existing_slug:
                raise ConflictException(
                    message=f"Slug danh mục '{cleaned_slug}' đã tồn tại.",
                    error_code="CATEGORY_SLUG_EXISTS",
                )
            update_data["slug"] = cleaned_slug

    if "code" in update_data and update_data["code"] is not None:
        existing_code = db.scalar(
            select(ProductCategory).where(
                ProductCategory.code == update_data["code"],
                ProductCategory.id != category.id,
            )
        )
        if existing_code:
            raise ConflictException(
                message=f"Mã danh mục '{update_data['code']}' đã tồn tại.",
                error_code="CATEGORY_CODE_EXISTS",
            )

    if "parent_id" in update_data:
        _ensure_parent_valid(db, update_data["parent_id"], current_category_id=category.id)

    for field, value in update_data.items():
        setattr(category, field, value)

    category.updated_at = datetime.now(UTC)

    if "code" in update_data or "slug" in update_data:
        from app.products.models import Product

        primary_product_ids = list(
            db.scalars(
                select(ProductCategoryLink.product_id).where(
                    ProductCategoryLink.category_id == category.id,
                    ProductCategoryLink.is_primary == True,  # noqa: E712
                )
            ).all()
        )
        if primary_product_ids:
            db.execute(
                update(Product)
                .where(Product.id.in_(primary_product_ids))
                .values(category=category_cache_value(category))
            )

    db.commit()
    db.refresh(category)
    return get_category_detail_response(db, category)


def soft_delete_category(db: Session, category: ProductCategory) -> ProductCategory:
    """Xóa mềm danh mục (tạm ẩn khỏi storefront, giữ nguyên liên kết sản phẩm và danh mục con)."""
    if is_system_category(category):
        raise BadRequestException(
            message=f"Không thể xóa hoặc ẩn danh mục hệ thống '{category.name}'.",
            error_code="SYSTEM_CATEGORY_PROTECTED",
        )
    category.is_active = False
    category.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(category)
    return category


def restore_category(db: Session, category: ProductCategory) -> ProductCategoryResponse:
    """Khôi phục danh mục đã xóa mềm (đặt is_active = true)."""
    category.is_active = True
    category.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(category)
    return get_category_detail_response(db, category)


def hard_delete_category(db: Session, category: ProductCategory, force: bool = False) -> None:
    """Xóa vĩnh viễn danh mục; mặc định bảo vệ nếu đang có sản phẩm hoặc danh mục con liên kết."""
    if is_system_category(category):
        raise BadRequestException(
            message=f"Không thể xóa vĩnh viễn danh mục hệ thống '{category.name}'.",
            error_code="SYSTEM_CATEGORY_PROTECTED",
        )
    linked_product_ids = list(
        db.scalars(
            select(ProductCategoryLink.product_id).where(
                ProductCategoryLink.category_id == category.id
            )
        ).all()
    )
    linked_count = len(linked_product_ids)
    children = list(
        db.scalars(select(ProductCategory).where(ProductCategory.parent_id == category.id)).all()
    )

    if not force and (linked_count > 0 or len(children) > 0):
        raise ConflictException(
            message=(
                f"Không thể xóa danh mục '{category.name}' vì đang có {linked_count} sản phẩm "
                f"và {len(children)} danh mục con liên kết. Dùng force=true hoặc tắt is_active."
            ),
            error_code="CATEGORY_IN_USE",
        )

    for child in children:
        child.parent_id = None

    db.delete(category)
    db.flush()

    if linked_product_ids:
        _sync_affected_products_after_category_change(db, linked_product_ids)

    db.commit()


def collect_category_and_descendant_ids(db: Session, root_category_id: int) -> List[int]:
    """Thu thập ID của danh mục và tất cả danh mục con (phục vụ lọc sản phẩm theo cây danh mục)."""
    rows = list(db.execute(select(ProductCategory.id, ProductCategory.parent_id)).all())
    children_map: Dict[Optional[int], List[int]] = {}
    for cid, pid in rows:
        children_map.setdefault(pid, []).append(cid)

    result: List[int] = []
    stack = [root_category_id]
    seen = set()
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        result.append(current)
        stack.extend(children_map.get(current, []))
    return result


def ensure_system_categories(db: Session) -> None:
    """Đảm bảo các danh mục hệ thống (SERVICE_TYPE, FOR_SALE, FOR_RENT, CUSTOM_TAILOR) luôn tồn tại."""
    now = datetime.now(UTC)
    changed = False

    parent = db.scalar(
        select(ProductCategory).where(
            or_(
                ProductCategory.code == SYSTEM_SERVICE_PARENT_CODE,
                ProductCategory.slug == "hinh-thuc-dich-vu",
            )
        )
    )
    if parent is None:
        parent = ProductCategory(
            name="Hình thức dịch vụ",
            slug="hinh-thuc-dich-vu",
            code=SYSTEM_SERVICE_PARENT_CODE,
            icon="🏷️",
            description="Phân loại hình thức cung cấp sản phẩm (Bán sẵn, Cho thuê, May đo)",
            display_order=100,
            is_active=True,
            is_system=True,
            created_at=now,
            updated_at=now,
        )
        db.add(parent)
        db.flush()
        changed = True
    else:
        if not parent.is_system or not parent.is_active or parent.code != SYSTEM_SERVICE_PARENT_CODE:
            parent.is_system = True
            parent.is_active = True
            parent.code = SYSTEM_SERVICE_PARENT_CODE
            parent.updated_at = now
            changed = True

    for item in SYSTEM_SERVICE_CATEGORIES:
        cat = db.scalar(
            select(ProductCategory).where(
                or_(
                    ProductCategory.code == item["code"],
                    ProductCategory.slug == item["slug"],
                )
            )
        )
        if cat is None:
            db.add(
                ProductCategory(
                    name=item["name"],
                    slug=item["slug"],
                    code=item["code"],
                    icon=item["icon"],
                    description=item["description"],
                    parent_id=parent.id,
                    display_order=item["display_order"],
                    is_active=True,
                    is_system=True,
                    created_at=now,
                    updated_at=now,
                )
            )
            changed = True
        else:
            needs_sync = (
                not cat.is_system
                or not cat.is_active
                or cat.code != item["code"]
                or cat.parent_id is None
            )
            if needs_sync:
                cat.is_system = True
                cat.is_active = True
                cat.code = item["code"]
                if cat.parent_id is None:
                    cat.parent_id = parent.id
                cat.updated_at = now
                changed = True

    if changed:
        db.commit()


def seed_default_categories_and_backfill(db: Session) -> None:
    """Seed danh mục mặc định nếu bảng rỗng và tự động map sản phẩm cũ sang bảng N-N."""
    existing_count = db.scalar(select(func.count(ProductCategory.id))) or 0
    if existing_count == 0:
        now = datetime.now(UTC)
        for idx, item in enumerate(DEFAULT_CATEGORIES, start=1):
            db.add(
                ProductCategory(
                    name=item["name"],
                    slug=item["slug"],
                    code=item["code"],
                    icon=item["icon"],
                    description=item["description"],
                    display_order=item.get("display_order", idx),
                    is_active=True,
                    is_system=False,
                    created_at=now,
                    updated_at=now,
                )
            )
        db.commit()

    ensure_system_categories(db)

    # Backfill các sản phẩm chưa có bản ghi trong product_category_links
    from app.products.models import Product

    all_categories = list(db.scalars(select(ProductCategory)).all())
    if not all_categories:
        return

    by_id = {c.id: c for c in all_categories}
    by_code = {c.code.upper(): c for c in all_categories if c.code}
    by_slug = {c.slug.lower(): c for c in all_categories}
    fallback_category = by_code.get("TRADITIONAL") or all_categories[0]

    existing_links = list(
        db.scalars(
            select(ProductCategoryLink).order_by(
                ProductCategoryLink.product_id.asc(),
                ProductCategoryLink.is_primary.desc(),
                ProductCategoryLink.category_id.asc(),
            )
        ).all()
    )
    links_by_product: Dict[int, List[ProductCategoryLink]] = {}
    for link in existing_links:
        links_by_product.setdefault(link.product_id, []).append(link)

    products = list(db.scalars(select(Product)).all())
    changed_any = False

    for product in products:
        prod_links = links_by_product.get(product.id)
        if prod_links:
            if not any(link.is_primary for link in prod_links):
                prod_links[0].is_primary = True
                changed_any = True
            primary_link = next((link for link in prod_links if link.is_primary), prod_links[0])
            expected_cache = category_cache_value(by_id.get(primary_link.category_id))
            if product.category != expected_cache:
                product.category = expected_cache
                changed_any = True
            continue

        raw = (product.category or "").strip()
        if not raw:
            if product.category is not None:
                product.category = None
                changed_any = True
            continue

        matched = by_code.get(raw.upper()) or by_slug.get(raw.lower()) or fallback_category
        db.add(
            ProductCategoryLink(
                product_id=product.id,
                category_id=matched.id,
                is_primary=True,
            )
        )
        expected_cache = category_cache_value(matched)
        if product.category != expected_cache:
            product.category = expected_cache
        changed_any = True

    if changed_any:
        db.commit()
