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
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db() -> None:
    """Tự động khởi tạo bảng và migrate thêm cột mới cho SQLite khi dev."""
    Base.metadata.create_all(bind=engine)
    if settings.database_url.startswith("sqlite"):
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


def get_db() -> Generator[Session, None, None]:
    """Dependency that yields a database session and closes it afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
