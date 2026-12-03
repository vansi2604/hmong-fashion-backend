import json
from functools import lru_cache
from typing import List, Optional, Union
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # ==============================================================================
    # 1. THÔNG TIN ỨNG DỤNG & MÁY CHỦ (Application & Server)
    # ==============================================================================
    app_name: str = Field(default="Hmong Fashion API", description="Tên ứng dụng backend")
    app_env: str = Field(default="development", description="Môi trường chạy: development, staging, production")
    debug: bool = Field(default=True, description="Chế độ gỡ lỗi (chi tiết lỗi traceback)")
    host: str = Field(default="0.0.0.0", description="Địa chỉ IP lắng nghe")
    port: int = Field(default=8000, description="Cổng dịch vụ")
    api_v1_prefix: str = Field(default="/api/v1", description="Tiền tố đường dẫn API version 1")

    # ==============================================================================
    # 2. CẤU HÌNH CORS (Cross-Origin Resource Sharing)
    # ==============================================================================
    cors_origins: Union[List[str], str] = Field(
        default=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        description="Danh sách domain frontend được phép gọi API (hỗ trợ JSON list hoặc chuỗi phân tách bởi dấu phẩy)",
    )

    # ==============================================================================
    # 3. CƠ SỞ DỮ LIỆU (Database Configuration)
    # ==============================================================================
    database_url: str = Field(
        default="sqlite:///./hmong_fashion.db",
        description="Chuỗi kết nối database (SQLite cho local dev, PostgreSQL/MySQL cho production)",
    )
    db_echo: bool = Field(default=False, description="In câu lệnh SQL ra console terminal")

    # ==============================================================================
    # 4. REDIS CACHE & LOCK (Giữ chỗ đồ thuê, rate limit, revoked tokens)
    # ==============================================================================
    redis_url: str = Field(
        default="redis://localhost:6379/0",
        description="URL kết nối Redis server",
    )
    rental_hold_ttl_seconds: int = Field(
        default=300,
        description="Thời gian khóa giữ chỗ đồ thuê tạm thời qua Redis (giây)",
    )

    # ==============================================================================
    # 5. BẢO MẬT & JWT TOKEN (Security & JWT Authentication)
    # ==============================================================================
    secret_key: str = Field(
        default="supersecretkeychangethisinproduction_hmong_fashion_2026",
        description="Khóa bí mật ký JWT token (phải đổi bằng chuỗi ngẫu nhiên mạnh trên production)",
    )
    algorithm: str = Field(default="HS256", description="Thuật toán mã hóa JWT")
    access_token_expire_minutes: int = Field(
        default=1440,  # 24 giờ cho môi trường phát triển
        description="Thời gian sống của Access Token (phút)",
    )
    refresh_token_expire_days: int = Field(
        default=30,
        description="Thời gian sống của Refresh Token (ngày)",
    )

    # ==============================================================================
    # 6. TÀI KHOẢN MẪU KHỞI TẠO HỆ THỐNG (Default Seed Accounts)
    # ==============================================================================
    admin_username: str = Field(default="admin", description="Username tài khoản Quản trị viên")
    admin_password: str = Field(default="Admin@123456", description="Mật khẩu tài khoản Quản trị viên")
    admin_email: str = Field(default="admin@hmongfashion.com", description="Email Quản trị viên")
    admin_phone: str = Field(default="0900000001", description="Số điện thoại Quản trị viên")

    staff_username: str = Field(default="nhanvien1", description="Username tài khoản Nhân viên vận hành")
    staff_password: str = Field(default="Staff@123456", description="Mật khẩu tài khoản Nhân viên vận hành")
    staff_email: str = Field(default="nhanvien1@hmongfashion.com", description="Email Nhân viên vận hành")
    staff_phone: str = Field(default="0900000002", description="Số điện thoại Nhân viên vận hành")

    # ==============================================================================
    # 7. QUẢN LÝ LƯU TRỮ TỆP TIN MEDIA (Upload & Storage)
    # ==============================================================================
    upload_dir: str = Field(default="uploads", description="Thư mục gốc lưu trữ tệp tải lên")
    max_image_size_mb: int = Field(default=15, description="Dung lượng tối đa file ảnh (MB)")
    max_video_size_mb: int = Field(default=100, description="Dung lượng tối đa file video (MB)")

    # ==============================================================================
    # 8. CỔNG THANH TOÁN VNPAY (VNPay Payment Gateway - Sandbox)
    # ==============================================================================
    vnpay_tmn_code: Optional[str] = Field(default=None, description="Mã website định danh tại VNPAY")
    vnpay_hash_secret: Optional[str] = Field(default=None, description="Chuỗi bí mật tạo checksum VNPAY")
    vnpay_payment_url: str = Field(
        default="https://sandbox.vnpayment.vn/paymentv2/vpcpay.html",
        description="URL cổng thanh toán VNPay Sandbox",
    )
    vnpay_return_url: str = Field(
        default="http://localhost:3000/orders/payment-return",
        description="URL Frontend nhận kết quả redirect sau thanh toán",
    )

    # ==============================================================================
    # 9. THÔNG BÁO EMAIL / SMTP (Email Notifications)
    # ==============================================================================
    smtp_host: Optional[str] = Field(default=None, description="Địa chỉ máy chủ SMTP")
    smtp_port: int = Field(default=587, description="Cổng máy chủ SMTP (587 TLS, 465 SSL)")
    smtp_user: Optional[str] = Field(default=None, description="Tài khoản email gửi tin")
    smtp_password: Optional[str] = Field(default=None, description="Mật khẩu ứng dụng SMTP")
    email_from: str = Field(default="no-reply@hmongfashion.com", description="Email người gửi hiển thị")

    @field_validator("cors_origins", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str):
            v_clean = v.strip()
            if v_clean.startswith("[") and v_clean.endswith("]"):
                try:
                    return json.loads(v_clean)
                except Exception:
                    pass
            return [origin.strip() for origin in v_clean.split(",") if origin.strip()]
        return v

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
