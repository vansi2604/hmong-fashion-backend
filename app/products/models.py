from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.categories.models import ProductCategoryLink
from app.core.database import Base


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(220), unique=True, index=True, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    price: Mapped[float] = mapped_column(Float, default=0.0)
    rental_price_per_day: Mapped[float] = mapped_column(Float, default=0.0)
    stock: Mapped[int] = mapped_column(Integer, default=0)
    # Cột tương thích ngược lưu code/slug của danh mục chính; nguồn chân lý N-N nằm ở product_category_links.
    category: Mapped[Optional[str]] = mapped_column(String(140), nullable=True, default=None, index=True)
    
    # Liên kết với module media (chọn media_id hoặc URL trực tiếp)
    primary_media_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("media_files.id", ondelete="SET NULL"),
        nullable=True,
    )
    primary_image_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
    )

    # Danh sách ảnh phụ của sản phẩm
    images: Mapped[List["ProductImage"]] = relationship(
        "ProductImage",
        back_populates="product",
        cascade="all, delete-orphan",
    )

    # Liên kết N-N với bảng product_categories
    category_links: Mapped[List["ProductCategoryLink"]] = relationship(
        "ProductCategoryLink",
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="desc(ProductCategoryLink.is_primary), ProductCategoryLink.category_id",
    )

    @property
    def categories(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        for link in self.category_links:
            if link.category is not None:
                items.append(
                    {
                        "id": link.category.id,
                        "name": link.category.name,
                        "slug": link.category.slug,
                        "code": link.category.code,
                        "icon": link.category.icon,
                        "image_url": link.category.image_url,
                        "is_primary": link.is_primary,
                    }
                )
        return items

    @property
    def primary_category(self) -> Optional[Dict[str, Any]]:
        cats = self.categories
        if not cats:
            return None
        for cat in cats:
            if cat["is_primary"]:
                return cat
        return cats[0]


class ProductImage(Base):
    __tablename__ = "product_images"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    product_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("products.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    media_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("media_files.id", ondelete="SET NULL"),
        nullable=True,
    )
    image_url: Mapped[str] = mapped_column(String(500), nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, default=0)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)

    product: Mapped["Product"] = relationship("Product", back_populates="images")
