"""Script cập nhật mật khẩu cho người dùng trong Database.

Cách sử dụng:
1. Chạy trực tiếp (nhập từ bàn phím):
   python scripts/update_password.py

2. Hoặc truyền tham số dòng lệnh:
   python scripts/update_password.py <username> <new_password>
   Ví dụ: python scripts/update_password.py admin MyNewPass@123
"""

import getpass
import os
import sys

# Thêm thư mục gốc dự án vào đường dẫn sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy import select
from app.auth.models import User
from app.core.database import SessionLocal
from app.core.security import hash_password


def update_user_password(username: str, new_password: str) -> bool:
    """Kiểm tra username và cập nhật mật khẩu mới đã băm vào Database."""
    if not username or not new_password:
        print("❌ Lỗi: Username và mật khẩu mới không được để trống!")
        return False

    with SessionLocal() as db:
        # 1. Tìm kiếm người dùng theo username
        stmt = select(User).where(User.username == username.strip())
        user = db.scalar(stmt)

        if not user:
            print(f"❌ Thất bại: Không tìm thấy tài khoản có username là '{username}' trong Database.")
            return False

        # 2. Sử dụng hàm băm hiện tại của hệ thống để mã hóa mật khẩu mới
        user.password_hash = hash_password(new_password.strip())

        # 3. Thu hồi các refresh token cũ để bảo mật (bắt buộc đăng nhập lại)
        for token in user.tokens:
            token.is_revoked = True

        db.commit()

        print("--------------------------------------------------")
        print(f"✅ THÀNH CÔNG: Đã cập nhật mật khẩu mới cho tài khoản '{username}'!")
        print(f"   - User ID       : {user.id}")
        print(f"   - Email         : {user.email}")
        print(f"   - Mật khẩu mới  : {new_password}")
        print(f"   - Chuỗi băm mới : {user.password_hash[:20]}...")
        print("--------------------------------------------------")
        return True


def main():
    print("==================================================")
    print("🔐 TOOL CẬP NHẬT MẬT KHẨU TÀI KHOẢN (DATABASE)")
    print("==================================================")

    # Nếu truyền tham số qua dòng lệnh: python update_password.py <username> <password>
    if len(sys.argv) >= 3:
        username = sys.argv[1]
        new_password = sys.argv[2]
    elif len(sys.argv) == 2:
        username = sys.argv[1]
        new_password = getpass.getpass("Nhập mật khẩu mới: ")
    else:
        # Nhập từ bàn phím tương tác
        username = input("Nhập username cần đổi mật khẩu: ").strip()
        new_password = getpass.getpass("Nhập mật khẩu mới: ").strip()

    update_user_password(username, new_password)


if __name__ == "__main__":
    main()
