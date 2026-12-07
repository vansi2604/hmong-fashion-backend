import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.core.database import Base, engine, init_db
from app.core.exceptions import register_exception_handlers
import app.auth.models  # Register auth models into Base.metadata
import app.cart.models  # Register carts & cart_items into Base.metadata
import app.categories.models  # Register product_categories & links into Base.metadata
import app.media.models  # Register media_files into Base.metadata
import app.orders.models  # Register orders, order_items, payments, shipments into Base.metadata
import app.products.models  # Register products & product_images into Base.metadata
import app.rentals.models  # Register rental_bookings into Base.metadata
import app.settings.models  # Register site_settings model into Base.metadata
import app.tailors.models  # Register tailor_orders into Base.metadata

# Feature-based routers
from app.auth import admin_router, auth_router
from app.cart.router import router as cart_router
from app.categories.router import router as categories_router
from app.media.services import ensure_storage_hierarchy
from app.media.router import router as media_router
from app.products.router import router as products_router
from app.rentals.router import router as rentals_router
from app.tailors.router import router as tailors_router
from app.orders.router import router as orders_router
from app.settings.router import public_router as public_settings_router
from app.settings.router import router as settings_router
from app.settings.router import staff_router as staff_settings_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Đảm bảo thư mục lưu trữ media phân cấp tồn tại
    ensure_storage_hierarchy()

    # 2. Tự động khởi tạo tables & migrate SQLite
    init_db()

    # 3. Tự động khởi tạo tài khoản mẫu & seed danh mục + backfill sản phẩm cũ
    try:
        from app.core.database import SessionLocal
        from app.auth.services import seed_default_accounts
        from app.categories.services import seed_default_categories_and_backfill
        with SessionLocal() as db:
            seed_default_accounts(db)
            seed_default_categories_and_backfill(db)
    except Exception as e:
        print(f"⚠️ Warning: Lỗi khi seed dữ liệu mặc định: {e}")
    
    yield
    # Shutdown logic


def create_app() -> FastAPI:
    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description="RESTful Backend API cho nền tảng H'Mông Fashion (Feature-based architecture)",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    # Đăng ký xử lý lỗi chuẩn hoá toàn hệ thống
    register_exception_handlers(application)

    # CORS middleware
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Cart-Token"],
    )

    # Đăng ký thư mục phục vụ static file cho media upload
    uploads_dir = os.path.join(os.getcwd(), settings.upload_dir)
    os.makedirs(uploads_dir, exist_ok=True)
    application.mount(f"/{settings.upload_dir}", StaticFiles(directory=uploads_dir), name="uploads")

    # Đăng ký các feature routers
    application.include_router(auth_router, prefix=settings.api_v1_prefix)
    application.include_router(admin_router, prefix=settings.api_v1_prefix)
    application.include_router(media_router, prefix=settings.api_v1_prefix)
    application.include_router(categories_router, prefix=settings.api_v1_prefix)
    application.include_router(products_router, prefix=settings.api_v1_prefix)
    application.include_router(rentals_router, prefix=settings.api_v1_prefix)
    application.include_router(tailors_router, prefix=settings.api_v1_prefix)
    application.include_router(orders_router, prefix=settings.api_v1_prefix)
    application.include_router(cart_router, prefix=settings.api_v1_prefix)
    application.include_router(public_settings_router, prefix=settings.api_v1_prefix)
    application.include_router(staff_settings_router, prefix=settings.api_v1_prefix)
    application.include_router(settings_router, prefix=settings.api_v1_prefix)

    @application.get("/", tags=["Root"])
    def root():
        return {
            "message": f"Welcome to {settings.app_name}",
            "version": "0.1.0",
            "docs": "/docs",
            "modules": ["auth", "admin", "media", "categories", "products", "rentals", "tailors", "orders", "cart", "site-settings"],
        }

    @application.get("/health", tags=["Health"])
    @application.get("/api/v1/health", tags=["Health"])
    def health():
        return {
            "status": "healthy",
            "app_name": settings.app_name,
            "environment": settings.app_env,
        }

    return application


app = create_app()
