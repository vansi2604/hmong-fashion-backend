hmong_may_backend/
│
├── alembic/                 # Quản lý migration database (SQLAlchemy)
├── app/
│   ├── core/                # Các thành phần cốt lõi dùng chung toàn app
│   │   ├── config.py        # Đọc biến môi trường (.env)
│   │   ├── database.py      # Khởi tạo SQLAlchemy session/engine
│   │   ├── redis.py         # Khởi tạo Redis client
│   │   └── security.py      # JWT token, password hashing
│   │
│   ├── rentals/             # ---- MODULE: CHO THUÊ TRANG PHỤC ----
│   │   ├── router.py        # Các API endpoint của thuê đồ (/rentals/...)
│   │   ├── models.py        # SQLAlchemy model cho bảng cho thuê

│   │   ├── schemas.py       # Pydantic schemas validate request/response
│   │   └── services.py      # Thuật toán check trùng lịch, giữ chỗ Redis
│   │
│   ├── tailors/             # ---- MODULE: MAY ĐO THEO YÊU CẦU ----
│   │   ├── router.py        # API endpoint nhận số đo, yêu cầu may
│   │   ├── models.py        # Model lưu thông tin số đo & mẫu thiết kế
│   │   ├── schemas.py       # Schema validate JSONB số đo
│   │   └── services.py      # Business logic xử lý đơn may đo
│   │
│   ├── products/            # ---- MODULE: SẢN PHẨM & PHỤ KIỆN BÁN SẴN ----
│   │   ├── router.py
│   │   ├── models.py
│   │   ├── schemas.py
│   │   └── crud.py
│   │
│   ├── orders/              # ---- MODULE: ĐƠN HÀNG & THANH TOÁN CHUNG ----
│   │   ├── router.py
│   │   ├── models.py
│   │   ├── schemas.py
│   │   └── services.py
│   │
│   └── main.py              # Điểm khởi chạy FastAPI, đăng ký các router từ các module
│
├── .env
├── pyproject.toml
└── README.md