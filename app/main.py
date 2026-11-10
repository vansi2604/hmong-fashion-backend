import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.core.database import Base, engine, init_db
from app.core.exceptions import register_exception_handlers
import app.auth.models  # Register auth models into Base.metadata

# Feature-based routers
from app.auth import admin_router, auth_router
from app.media.services import ensure_storage_hierarchy
from app.media.router import router as media_router
from app.products.router import router as products_router
from app.rentals.router import router as rentals_router
from app.tailors.router import router as tailors_router
from app.orders.router import router as orders_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Đảm bảo thư mục lưu trữ media phân cấp tồn tại
    ensure_storage_hierarchy()

    # 2. Tự động khởi tạo tables & migrate SQLite
    init_db()

    # 3. Tự động khởi tạo tài khoản mẫu (admin & nhanvien1)
    try:
        from app.core.database import SessionLocal
        from app.auth.services import seed_default_accounts
        with SessionLocal() as db:
            seed_default_accounts(db)
    except Exception as e:
        print(f"⚠️ Warning: Lỗi khi seed tài khoản mặc định: {e}")
    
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
    )

    # Đăng ký thư mục phục vụ static file cho media upload
    uploads_dir = os.path.join(os.getcwd(), "uploads")
    os.makedirs(uploads_dir, exist_ok=True)
    application.mount("/uploads", StaticFiles(directory=uploads_dir), name="uploads")

    # Đăng ký các feature routers
    application.include_router(auth_router, prefix="/api/v1")
    application.include_router(admin_router, prefix="/api/v1")
    application.include_router(media_router, prefix="/api/v1")
    application.include_router(products_router, prefix="/api/v1")
    application.include_router(rentals_router, prefix="/api/v1")
    application.include_router(tailors_router, prefix="/api/v1")
    application.include_router(orders_router, prefix="/api/v1")

    @application.get("/", tags=["Root"])
    def root():
        return {
            "message": f"Welcome to {settings.app_name}",
            "version": "0.1.0",
            "docs": "/docs",
            "modules": ["auth", "admin", "media", "products", "rentals", "tailors", "orders"],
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
