from collections.abc import Generator
from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from app.core.config import settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""
    pass


connect_args = {}
if settings.database_url.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    pool_pre_ping=True,
    echo=settings.db_echo,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _migrate_sqlite_products_category(target_engine) -> None:
    """Chuyển cột `products.category` từ `VARCHAR(50) NOT NULL` sang `VARCHAR(140) NULL` trên SQLite."""
    with target_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        cols = conn.execute(text("PRAGMA table_info(products)")).fetchall()
        cat_col = next((row for row in cols if row[1] == "category"), None)
        if not cat_col:
            return
        col_type = str(cat_col[2] or "").upper()
        is_not_null = bool(cat_col[3])
        if not is_not_null and "140" in col_type:
            return

        fk_was_on = bool(conn.execute(text("PRAGMA foreign_keys")).scalar())
        if fk_was_on:
            conn.execute(text("PRAGMA foreign_keys = OFF"))

        try:
            conn.execute(text("BEGIN IMMEDIATE"))
            conn.execute(text("DROP TABLE IF EXISTS products_new"))
            conn.execute(
                text(
                    """
                    CREATE TABLE products_new (
                        id INTEGER NOT NULL,
                        name VARCHAR(200) NOT NULL,
                        slug VARCHAR(220) NOT NULL,
                        description TEXT,
                        price FLOAT NOT NULL,
                        rental_price_per_day FLOAT NOT NULL,
                        stock INTEGER NOT NULL,
                        category VARCHAR(140),
                        primary_media_id INTEGER,
                        primary_image_url VARCHAR(500),
                        is_active BOOLEAN NOT NULL,
                        created_at DATETIME NOT NULL,
                        PRIMARY KEY (id),
                        FOREIGN KEY(primary_media_id) REFERENCES media_files (id) ON DELETE SET NULL
                    )
                    """
                )
            )
            conn.execute(
                text(
                    """
                    INSERT INTO products_new (
                        id, name, slug, description, price, rental_price_per_day,
                        stock, category, primary_media_id, primary_image_url,
                        is_active, created_at
                    )
                    SELECT
                        id, name, slug, description, price, rental_price_per_day,
                        stock, NULLIF(TRIM(category), ''), primary_media_id, primary_image_url,
                        is_active, created_at
                    FROM products
                    """
                )
            )
            conn.execute(text("DROP TABLE products"))
            conn.execute(text("ALTER TABLE products_new RENAME TO products"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_products_id ON products (id)"))
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_products_slug ON products (slug)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_products_category ON products (category)"))
            conn.execute(text("COMMIT"))
        except Exception:
            conn.execute(text("ROLLBACK"))
            raise
        finally:
            if fk_was_on:
                conn.execute(text("PRAGMA foreign_keys = ON"))


def init_db() -> None:
    """Tự động khởi tạo bảng và migrate thêm cột mới cho SQLite khi dev."""
    Base.metadata.create_all(bind=engine)
    if settings.database_url.startswith("sqlite"):
        _migrate_sqlite_products_category(engine)
        with engine.begin() as conn:
            try:
                # 1. Migrate media_files
                res = conn.execute(text("PRAGMA table_info(media_files)"))
                cols = [row[1] for row in res.fetchall()]
                if cols:
                    if "folder" not in cols:
                        conn.execute(text("ALTER TABLE media_files ADD COLUMN folder VARCHAR(100) DEFAULT 'products/originals'"))
                    if "media_type" not in cols:
                        conn.execute(text("ALTER TABLE media_files ADD COLUMN media_type VARCHAR(20) DEFAULT 'IMAGE'"))

                # 2. Migrate orders (thêm user_id)
                res_orders = conn.execute(text("PRAGMA table_info(orders)"))
                order_cols = [row[1] for row in res_orders.fetchall()]
                if order_cols and "user_id" not in order_cols:
                    conn.execute(text("ALTER TABLE orders ADD COLUMN user_id INTEGER DEFAULT NULL"))

                # 3. Migrate rental_bookings
                res_rentals = conn.execute(text("PRAGMA table_info(rental_bookings)"))
                rental_cols = [row[1] for row in res_rentals.fetchall()]
                if rental_cols:
                    if "user_id" not in rental_cols:
                        conn.execute(text("ALTER TABLE rental_bookings ADD COLUMN user_id INTEGER DEFAULT NULL"))
                    if "booking_code" not in rental_cols:
                        conn.execute(text("ALTER TABLE rental_bookings ADD COLUMN booking_code VARCHAR(50) DEFAULT NULL"))
                    if "deposit_status" not in rental_cols:
                        conn.execute(text("ALTER TABLE rental_bookings ADD COLUMN deposit_status VARCHAR(30) DEFAULT 'PENDING_DEPOSIT'"))
                    if "staff_notes" not in rental_cols:
                        conn.execute(text("ALTER TABLE rental_bookings ADD COLUMN staff_notes TEXT DEFAULT NULL"))
                    if "updated_at" not in rental_cols:
                        conn.execute(text("ALTER TABLE rental_bookings ADD COLUMN updated_at DATETIME DEFAULT NULL"))

                # 3. Migrate tailor_orders
                res_tailors = conn.execute(text("PRAGMA table_info(tailor_orders)"))
                tailor_cols = [row[1] for row in res_tailors.fetchall()]
                if tailor_cols:
                    if "order_code" not in tailor_cols:
                        conn.execute(text("ALTER TABLE tailor_orders ADD COLUMN order_code VARCHAR(50) DEFAULT NULL"))
                    if "user_id" not in tailor_cols:
                        conn.execute(text("ALTER TABLE tailor_orders ADD COLUMN user_id INTEGER DEFAULT NULL"))
                    if "customer_address" not in tailor_cols:
                        conn.execute(text("ALTER TABLE tailor_orders ADD COLUMN customer_address VARCHAR(255) DEFAULT NULL"))
                    if "design_image_url" not in tailor_cols:
                        conn.execute(text("ALTER TABLE tailor_orders ADD COLUMN design_image_url VARCHAR(500) DEFAULT NULL"))
                    if "deposit_amount" not in tailor_cols:
                        conn.execute(text("ALTER TABLE tailor_orders ADD COLUMN deposit_amount FLOAT DEFAULT 0.0"))
                    if "deposit_status" not in tailor_cols:
                        conn.execute(text("ALTER TABLE tailor_orders ADD COLUMN deposit_status VARCHAR(30) DEFAULT 'PENDING_DEPOSIT'"))
                    if "staff_notes" not in tailor_cols:
                        conn.execute(text("ALTER TABLE tailor_orders ADD COLUMN staff_notes TEXT DEFAULT NULL"))
                    if "updated_at" not in tailor_cols:
                        conn.execute(text("ALTER TABLE tailor_orders ADD COLUMN updated_at DATETIME DEFAULT NULL"))
            except Exception:
                pass
    elif settings.database_url.startswith("postgresql"):
        with engine.begin() as conn:
            row = conn.execute(
                text(
                    """
                    SELECT is_nullable, character_maximum_length
                    FROM information_schema.columns
                    WHERE table_name = 'products' AND column_name = 'category'
                    """
                )
            ).first()
            if row:
                is_nullable, max_len = row[0], row[1]
                if is_nullable == "NO":
                    conn.execute(text("ALTER TABLE products ALTER COLUMN category DROP NOT NULL"))
                if max_len is not None and max_len < 140:
                    conn.execute(text("ALTER TABLE products ALTER COLUMN category TYPE VARCHAR(140)"))


def get_db() -> Generator[Session, None, None]:
    """Dependency that yields a database session and closes it afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
