"""
Script cập nhật mật khẩu cho User trong database.
Vị trí: app/auth/update_password.py

Cách sử dụng:
1. Sửa trực tiếp biến USERNAME và PASSWORD ở bên dưới, rồi chạy:
   python app/auth/update_password.py
   hoặc:
   python -m app.auth.update_password

2. Truyền tham số qua dòng lệnh (CLI):
   python app/auth/update_password.py --username admin --password MyNewPassword123!
   hoặc:
   python -m app.auth.update_password -u admin -p MyNewPassword123!

3. Nhập interactive từ bàn phím nếu không truyền tham số:
   python app/auth/update_password.py

4. Import như 1 hàm Python:
   from app.auth.update_password import update_user_password
   update_user_password("admin", "new_secret_pass")
"""

import argparse
import getpass
import os
import sys
from datetime import datetime, timezone
from typing import Optional

# Đảm bảo import được module app khi chạy file trực tiếp từ bất kỳ thư mục nào
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, "..", ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.core.database import SessionLocal, init_db
from app.core.security import hash_password

# ==============================================================================
# BIẾN INPUT (Có thể chỉnh sửa trực tiếp giá trị tại đây trước khi chạy file)
# ==============================================================================
USERNAME: str = "admin"
PASSWORD: str = "Admin@123456"
# ==============================================================================


def update_user_password(
    username: str,
    password: str,
    db: Optional[Session] = None,
) -> bool:
    """
    Kiểm tra người dùng theo `username`.
    Nếu tồn tại trong database:
      - Sử dụng hàm hash hiện tại (`hash_password` dùng khi tạo mới tài khoản) để mã hóa.
      - Cập nhật mật khẩu đã mã hóa (`password_hash`) vào database.
    
    :param username: Tên người dùng cần đổi mật khẩu
    :param password: Mật khẩu mới dạng plain-text
    :param db: SQLAlchemy Session (tuỳ chọn)
    :return: True nếu cập nhật thành công, False nếu không tìm thấy người dùng
    """
    clean_username = username.strip() if username else ""
    if not clean_username:
        print("❌ Lỗi: Username không được để trống.")
        return False

    if not password:
        print("❌ Lỗi: Password không được để trống.")
        return False

    # Đảm bảo bảng trong DB đã được tạo
    init_db()

    should_close_db = False
    if db is None:
        db = SessionLocal()
        should_close_db = True

    try:
        # 1. Kiểm tra tài khoản có tồn tại trong database không
        stmt = select(User).where(User.username == clean_username)
        user = db.scalar(stmt)

        if not user:
            print(f"❌ Người dùng '{clean_username}' KHÔNG tồn tại trong database.")
            return False

        # 2. Băm mật khẩu mới bằng hàm hash chuẩn hiện tại (PBKDF2 SHA-256)
        hashed = hash_password(password)

        # 3. Cập nhật và lưu vào database
        user.password_hash = hashed
        user.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(user)

        print("------------------------------------------------------------")
        print("✅ CẬP NHẬT MẬT KHẨU THÀNH CÔNG!")
        print(f"   - User ID       : {user.id}")
        print(f"   - Username      : {user.username}")
        print(f"   - Email         : {user.email}")
        print(f"   - Hash mới      : {user.password_hash[:15]}...{user.password_hash[-10:]}")
        print(f"   - Thời gian cập nhật: {user.updated_at}")
        print("------------------------------------------------------------")
        return True

    except Exception as exc:
        db.rollback()
        print(f"❌ Xảy ra lỗi khi cập nhật database: {exc}")
        return False
    finally:
        if should_close_db:
            db.close()


def main():
    parser = argparse.ArgumentParser(
        description="Script cập nhật mật khẩu người dùng trong module auth."
    )
    parser.add_argument(
        "-u",
        "--username",
        dest="username",
        type=str,
        default=None,
        help="Tên đăng nhập (username) cần cập nhật mật khẩu",
    )
    parser.add_argument(
        "-p",
        "--password",
        dest="password",
        type=str,
        default=None,
        help="Mật khẩu mới",
    )
    parser.add_argument(
        "--use-defaults",
        action="store_true",
        help="Sử dụng trực tiếp giá trị trong biến USERNAME và PASSWORD định nghĩa ở đầu file",
    )

    args = parser.parse_args()

    input_username = args.username
    input_password = args.password

    # Nếu truyền cờ --use-defaults
    if args.use_defaults:
        input_username = USERNAME
        input_password = PASSWORD
    elif not input_username and not input_password:
        # Nếu không truyền qua CLI, kiểm tra terminal interactive
        if sys.stdin.isatty():
            prompt_user = input(f"Nhập username [{USERNAME}]: ").strip()
            input_username = prompt_user if prompt_user else USERNAME

            try:
                prompt_pass = getpass.getpass("Nhập password mới (để trống nếu dùng giá trị trong file): ").strip()
            except Exception:
                prompt_pass = input("Nhập password mới (để trống nếu dùng giá trị trong file): ").strip()

            input_password = prompt_pass if prompt_pass else PASSWORD
        else:
            # Chạy non-interactive -> lấy biến mặc định trong file
            input_username = USERNAME
            input_password = PASSWORD
    elif not input_password:
        if sys.stdin.isatty():
            try:
                input_password = getpass.getpass(f"Nhập password mới cho '{input_username}': ").strip()
            except Exception:
                input_password = input(f"Nhập password mới cho '{input_username}': ").strip()
        else:
            input_password = PASSWORD

    update_user_password(username=input_username, password=input_password)


if __name__ == "__main__":
    main()
