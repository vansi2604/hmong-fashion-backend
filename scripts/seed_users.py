"""Script khởi tạo thủ công tài khoản Admin và Nhân viên 1."""
import os
import sys

# Thêm đường dẫn gốc dự án vào sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.database import SessionLocal, init_db
from app.auth.services import seed_default_accounts


def main():
    print("⏳ Đang khởi tạo bảng cơ sở dữ liệu...")
    init_db()

    print("⏳ Đang tạo tài khoản admin và nhanvien1...")
    with SessionLocal() as db:
        seed_default_accounts(db)

    print("✅ Đã khởi tạo thành công!")
    print("--------------------------------------------------")
    print("👑 TÀI KHOẢN ADMIN:")
    print("   - Username : admin")
    print("   - Password : Admin@123456")
    print("   - Email    : admin@hmongfashion.com")
    print("   - Vai trò  : ROLE_ADMIN (Toàn quyền)")
    print("--------------------------------------------------")
    print("👔 TÀI KHOẢN NHÂN VIÊN 1:")
    print("   - Username : nhanvien1")
    print("   - Password : Staff@123456")
    print("   - Email    : nhanvien1@hmongfashion.com")
    print("   - Vai trò  : ROLE_STAFF (Xử lý đơn hàng, may đo)")
    print("--------------------------------------------------")


if __name__ == "__main__":
    main()
