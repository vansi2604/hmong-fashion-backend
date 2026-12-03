# Hmong Fashion (H'Mông May) Backend API

Hệ thống RESTful Backend API xây dựng theo **Kiến trúc Feature-based (Module hóa theo nghiệp vụ)** trên nền tảng **FastAPI**, **SQLAlchemy 2.0**, và **Python 3.12+**.

---

## 📁 Cấu trúc thư mục Feature-based

```text
hmong_may_backend/
│
├── app/
│   ├── core/                  # Cấu hình chung, kết nối DB, Redis, bảo mật JWT
│   │   ├── config.py          # Đọc biến môi trường (.env)
│   │   ├── database.py        # SQLAlchemy engine, DeclarativeBase, get_db
│   │   ├── redis.py           # Redis client & helper
│   │   └── security.py        # Password hashing & JWT token
│   │
│   ├── auth/                  # ---- MODULE: XÁC THỰC & PHÂN QUYỀN RBAC ----
│   │   ├── router.py          # API Auth (/auth/register, /login, /refresh-token, /me)
│   │   ├── admin_router.py    # API Admin (/admin/users, /roles, /permissions)
│   │   ├── models.py          # Models User, CustomerProfile, Role, Permission, UserToken
│   │   ├── schemas.py         # Schemas validate request/response
│   │   ├── services.py        # Business logic đăng ký, cấp token, phân quyền
│   │   └── dependencies.py    # get_current_user, require_roles, require_permissions
│   │
│   ├── media/                 # ---- MODULE: QUẢN LÝ MEDIA TẬP TRUNG ----
│   │   ├── router.py          # API upload phân cấp (/media/upload, /list, /{id})
│   │   ├── models.py          # Model bảng media_files (folder, media_type)
│   │   ├── schemas.py         # Schemas validate media response
│   │   └── services.py        # Xử lý upload, validate file, lưu theo phân cấp
│   │
│   ├── products/              # ---- MODULE: SẢN PHẨM & PHỤ KIỆN ----
│   │   ├── router.py          # API CRUD sản phẩm (/products/...)
│   │   ├── models.py          # Model products & product_images (liên kết media_id)
│   │   ├── schemas.py         # Schemas validate sản phẩm
│   │   └── services.py        # Business logic sản phẩm & thư viện ảnh
│   │
│   ├── rentals/               # ---- MODULE: CHO THUÊ TRANG PHỤC ----
│   │   ├── router.py          # API đặt thuê, check lịch (/rentals/...)
│   │   ├── models.py          # Model rental_bookings
│   │   ├── schemas.py         # Schemas validate lịch thuê
│   │   └── services.py        # Thuật toán check trùng lịch & giữ chỗ Redis
│   │
│   ├── tailors/               # ---- MODULE: MAY ĐO THEO YÊU CẦU ----
│   │   ├── router.py          # API tiếp nhận đơn may đo (/tailors/...)
│   │   ├── models.py          # Model lưu số đo JSON & thông tin thiết kế
│   │   ├── schemas.py         # Schema validate JSON số đo chi tiết
│   │   └── services.py        # Xử lý đơn may đo & tiến độ thực hiện
│   │
│   ├── orders/                # ---- MODULE: ĐƠN HÀNG & THANH TOÁN ----
│   │   ├── router.py          # API đặt hàng & tra cứu (/orders/...)
│   │   ├── models.py          # Model bảng orders
│   │   ├── schemas.py         # Schemas đơn hàng & trạng thái
│   │   └── services.py        # Sinh mã đơn tự động & quản lý thanh toán
│   │
│   └── main.py                # Điểm khởi chạy FastAPI, mount static /uploads & routers
│
├── uploads/                   # Thư mục lưu trữ media phân cấp (được gitignore)
│   ├── products/ (originals, thumbnails, zooms)
│   ├── tailors/
│   ├── banners/
│   ├── avatars/
│   └── videos/products/
├── docs/                      # Tài liệu kỹ thuật & API Specs cho Frontend/AI
│   ├── README.md              # Bảng mục lục tổng quan & hướng dẫn Prompting cho AI
│   ├── order_api.md           # Module Đơn Hàng (Orders & Payments)
│   ├── auth_api.md            # Module Xác Thực & Phân Quyền (Auth & RBAC)
│   ├── products_api.md        # Module Sản Phẩm & Phụ Kiện (Products)
│   ├── rentals_api.md         # Module Cho Thuê Trang Phục (Rentals)
│   ├── tailors_api.md         # Module May Đo Theo Yêu Cầu (Tailors)
│   ├── media_api.md           # Module Quản Lý Media & Upload Tập Trung (Media)
│   └── system_api.md          # Module Hệ Thống, Health Check & Bảng Mã Lỗi Toàn Cục
├── tests/                     # Unit test theo từng module
│   ├── conftest.py
│   └── test_health.py
├── .env.example               # Mẫu cấu hình môi trường
├── .env                       # File cấu hình local
├── .gitignore
├── pyproject.toml
├── requirements.txt
└── README.md
```

---

## 🛠️ Cài đặt & Khởi chạy

### 1. Đồng bộ thư viện & Cấu hình môi trường
```bash
# Đồng bộ thư viện bằng uv:
uv sync

# Khởi tạo file biến môi trường từ mẫu:
cp .env.example .env
```

### 2. Khởi chạy Server
```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- **Swagger UI (Interactive API Docs):** [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- **Truy cập ảnh tĩnh:** [http://127.0.0.1:8000/uploads/{path}](http://127.0.0.1:8000/uploads/)
- **Tài liệu API chi tiết cho Frontend / AI (Thư mục `docs/`):**
  - [Tổng quan & Hướng dẫn Prompting AI](docs/README.md)
  - [Đặc tả API Module Đơn hàng (Orders)](docs/order_api.md)
  - [Đặc tả API Module Xác thực & Tài khoản (Auth & RBAC)](docs/auth_api.md)
  - [Đặc tả API Module Sản phẩm & Phụ kiện (Products)](docs/products_api.md)
  - [Đặc tả API Module Cho thuê trang phục (Rentals)](docs/rentals_api.md)
  - [Đặc tả API Module May đo theo yêu cầu (Tailors)](docs/tailors_api.md)
  - [Đặc tả API Module Media & Upload tập trung (Media)](docs/media_api.md)
  - [Đặc tả API Module Hệ thống, Health Check & Bảng mã lỗi (System)](docs/system_api.md)

### 3. Chạy kiểm thử tự động
```bash
pytest
```


---

## 👥 Tài khoản mặc định hệ thống

Hệ thống tự động khởi tạo sẵn các tài khoản sau khi khởi động server lần đầu:

| Vai trò | Username | Mật khẩu mặc định | Email | Quyền hạn |
| :--- | :--- | :--- | :--- | :--- |
| **Quản trị viên (Admin)** | `admin` | `Admin@123456` | `admin@hmongfashion.com` | `ROLE_ADMIN` (Toàn quyền hệ thống, quản trị user) |
| **Nhân viên 1 (Staff)** | `nhanvien1` | `Staff@123456` | `nhanvien1@hmongfashion.com` | `ROLE_STAFF` (Xử lý đơn hàng, may đo, sản phẩm) |
