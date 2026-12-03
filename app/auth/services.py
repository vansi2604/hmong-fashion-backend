from datetime import datetime, timedelta, timezone
from typing import List, Optional, Set, Tuple
from fastapi import status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from app.auth.models import CustomerProfile, Permission, Role, User, UserToken
from app.auth.schemas import (
    CustomerProfileUpdate,
    RoleCreate,
    TokenResponse,
    UserRegister,
)
from app.core.config import settings
from app.core.exceptions import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
    UnauthorizedException,
)
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    verify_password,
)


def get_or_create_role(
    db: Session,
    code: str = "ROLE_CUSTOMER",
    name: str = "Khách hàng",
    description: str = "Vai trò mặc định của khách hàng",
) -> Role:
    """Đảm bảo vai trò tồn tại trong DB, nếu chưa có thì tự động tạo."""
    role = db.scalar(select(Role).where(Role.code == code))
    if not role:
        role = Role(code=code, name=name, description=description)
        db.add(role)
        db.commit()
        db.refresh(role)
    return role


def seed_default_accounts(db: Session) -> None:
    """Tự động khởi tạo các vai trò và tài khoản quản trị (admin), nhân viên (nhanvien1)."""
    try:
        # 1. Khởi tạo 3 vai trò chuẩn
        admin_role = get_or_create_role(
            db,
            code="ROLE_ADMIN",
            name="Quản trị viên",
            description="Toàn quyền quản trị hệ thống",
        )
        staff_role = get_or_create_role(
            db,
            code="ROLE_STAFF",
            name="Nhân viên",
            description="Nhân viên xử lý đơn hàng, may đo và sản phẩm",
        )
        get_or_create_role(
            db,
            code="ROLE_CUSTOMER",
            name="Khách hàng",
            description="Khách hàng mua sắm và thuê trang phục",
        )

        # 2. Khởi tạo tài khoản Admin nếu chưa có (kiểm tra cả username, email, phone)
        admin_user = db.scalar(
            select(User).where(
                or_(
                    User.username == settings.admin_username,
                    User.email == settings.admin_email,
                    User.phone == settings.admin_phone,
                )
            )
        )
        if not admin_user:
            admin_user = User(
                username=settings.admin_username,
                email=settings.admin_email,
                phone=settings.admin_phone,
                password_hash=hash_password(settings.admin_password),
                status="ACTIVE",
            )
            admin_user.roles = [admin_role]
            db.add(admin_user)
            db.flush()
            db.add(CustomerProfile(user_id=admin_user.id, full_name="Quản Trị Viên Hệ Thống"))
            db.commit()
        else:
            if admin_role not in admin_user.roles:
                admin_user.roles.append(admin_role)
                db.commit()

        # 3. Khởi tạo tài khoản Nhân viên 1 nếu chưa có (kiểm tra cả username, email, phone)
        staff_user = db.scalar(
            select(User).where(
                or_(
                    User.username == settings.staff_username,
                    User.email == settings.staff_email,
                    User.phone == settings.staff_phone,
                )
            )
        )
        if not staff_user:
            staff_user = User(
                username=settings.staff_username,
                email=settings.staff_email,
                phone=settings.staff_phone,
                password_hash=hash_password(settings.staff_password),
                status="ACTIVE",
            )
            staff_user.roles = [staff_role]
            db.add(staff_user)
            db.flush()
            db.add(CustomerProfile(user_id=staff_user.id, full_name="Nhân Viên Vận Hành 1"))
            db.commit()
        else:
            if staff_role not in staff_user.roles:
                staff_user.roles.append(staff_role)
                db.commit()

    except Exception:
        db.rollback()


def extract_roles_and_permissions(user: User) -> Tuple[List[str], List[str]]:
    """Trích xuất danh sách mã Roles và Permissions tương ứng của User."""
    role_codes = [r.code for r in user.roles]
    perm_codes: Set[str] = set()
    for role in user.roles:
        for perm in role.permissions:
            perm_codes.add(perm.code)
    return role_codes, sorted(list(perm_codes))


def register_user(db: Session, register_in: UserRegister) -> User:
    """Đăng ký tài khoản khách hàng mới."""
    # 1. Kiểm tra trùng username / email / phone
    stmt = select(User).where(
        or_(
            User.username == register_in.username,
            User.email == register_in.email,
            (User.phone == register_in.phone) if register_in.phone else False,
        )
    )
    existing_user = db.scalar(stmt)
    if existing_user:
        if existing_user.username == register_in.username:
            raise ConflictException(
                message="Tên đăng nhập đã tồn tại.",
                error_code="USERNAME_ALREADY_EXISTS",
            )
        elif existing_user.email == register_in.email:
            raise ConflictException(
                message="Email đã được đăng ký.",
                error_code="EMAIL_ALREADY_EXISTS",
            )
        else:
            raise ConflictException(
                message="Số điện thoại đã được đăng ký.",
                error_code="PHONE_ALREADY_EXISTS",
            )

    # 2. Tạo User & băm mật khẩu
    user = User(
        username=register_in.username,
        email=register_in.email,
        phone=register_in.phone,
        password_hash=hash_password(register_in.password),
        status="ACTIVE",
    )

    # 3. Gán Role mặc định: ROLE_CUSTOMER
    customer_role = get_or_create_role(db, "ROLE_CUSTOMER", "Khách hàng")
    user.roles.append(customer_role)
    db.add(user)
    db.flush()

    # 4. Tạo CustomerProfile liên kết 1-1
    profile = CustomerProfile(
        user_id=user.id,
        full_name=register_in.full_name or register_in.username,
        address=register_in.address,
    )
    db.add(profile)

    db.commit()
    db.refresh(user)
    return user


def authenticate_user(db: Session, username_or_email: str, password: str) -> User:
    """Xác thực tài khoản và mật khẩu."""
    stmt = select(User).where(
        or_(
            User.username == username_or_email,
            User.email == username_or_email,
        )
    )
    user = db.scalar(stmt)
    if not user or not verify_password(password, user.password_hash):
        raise UnauthorizedException(
            message="Tên đăng nhập hoặc mật khẩu không chính xác.",
            error_code="INVALID_CREDENTIALS",
        )

    if user.status != "ACTIVE":
        raise ForbiddenException(
            message=f"Tài khoản đang ở trạng thái '{user.status}', vui lòng liên hệ hỗ trợ.",
            error_code="ACCOUNT_INACTIVE",
        )

    return user


def create_user_tokens(
    db: Session,
    user: User,
    device_info: Optional[str] = "Web Browser",
) -> TokenResponse:
    """Sinh cặp Access Token (JWT) và Refresh Token (DB)."""
    roles, permissions = extract_roles_and_permissions(user)

    # 1. Access Token JWT
    access_token = create_access_token(
        subject=user.id,
        email=user.email,
        roles=roles,
        permissions=permissions,
    )

    # 2. Refresh Token lưu Database (hạn 14 ngày)
    raw_refresh_token = generate_refresh_token()
    token_record = UserToken(
        user_id=user.id,
        refresh_token=raw_refresh_token,
        device_info=device_info,
        expires_at=datetime.now(timezone.utc) + timedelta(days=14),
    )
    db.add(token_record)
    db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=raw_refresh_token,
        expires_in=settings.access_token_expire_minutes * 60,
    )


def refresh_access_token(db: Session, refresh_token_str: str) -> TokenResponse:
    """Cấp lại Access Token mới bằng Refresh Token hợp lệ."""
    stmt = select(UserToken).where(
        UserToken.refresh_token == refresh_token_str,
        UserToken.is_revoked == False,
    )
    token_record = db.scalar(stmt)

    if not token_record:
        raise UnauthorizedException(
            message="Refresh token không hợp lệ hoặc đã bị thu hồi.",
            error_code="INVALID_REFRESH_TOKEN",
        )

    # Kiểm tra hạn dùng
    now = datetime.now(timezone.utc)
    token_expires_at = token_record.expires_at
    if token_expires_at.tzinfo is None:
        token_expires_at = token_expires_at.replace(tzinfo=timezone.utc)

    if token_expires_at < now:
        token_record.is_revoked = True
        db.commit()
        raise UnauthorizedException(
            message="Refresh token đã hết hạn, vui lòng đăng nhập lại.",
            error_code="EXPIRED_REFRESH_TOKEN",
        )

    user = token_record.user
    if not user or user.status != "ACTIVE":
        raise ForbiddenException(
            message="Tài khoản không hoạt động.",
            error_code="ACCOUNT_INACTIVE",
        )

    roles, permissions = extract_roles_and_permissions(user)
    new_access_token = create_access_token(
        subject=user.id,
        email=user.email,
        roles=roles,
        permissions=permissions,
    )

    return TokenResponse(
        access_token=new_access_token,
        refresh_token=token_record.refresh_token,
        expires_in=settings.access_token_expire_minutes * 60,
    )


def revoke_token(db: Session, refresh_token_str: str) -> None:
    """Thu hồi Refresh Token khi đăng xuất."""
    stmt = select(UserToken).where(UserToken.refresh_token == refresh_token_str)
    token_record = db.scalar(stmt)
    if token_record:
        token_record.is_revoked = True
        db.commit()


def update_customer_profile(
    db: Session,
    user: User,
    profile_in: CustomerProfileUpdate,
) -> User:
    """Cập nhật thông tin tài khoản (new_username, new_password, new_phone) và hồ sơ cá nhân."""
    # Kiểm tra nếu người dùng muốn thay đổi các thông tin tài khoản cốt lõi
    wants_account_changes = bool(
        profile_in.new_username or profile_in.new_password or profile_in.new_phone
    )

    if wants_account_changes:
        # Bắt buộc phải cung cấp mật khẩu hiện tại
        if not profile_in.current_password:
            raise BadRequestException(
                message="Vui lòng cung cấp mật khẩu hiện tại (current_password) để xác nhận thay đổi thông tin tài khoản.",
                error_code="CURRENT_PASSWORD_REQUIRED",
            )
        # Mật khẩu hiện tại phải khớp chính xác
        if not verify_password(profile_in.current_password, user.password_hash):
            raise BadRequestException(
                message="Mật khẩu hiện tại không chính xác. Yêu cầu thay đổi bị từ chối.",
                error_code="INVALID_CURRENT_PASSWORD",
            )

        # 1. Cập nhật tên đăng nhập mới (new_username)
        if profile_in.new_username and profile_in.new_username != user.username:
            existing = db.scalar(
                select(User).where(User.username == profile_in.new_username, User.id != user.id)
            )
            if existing:
                raise ConflictException(
                    message=f"Tên đăng nhập '{profile_in.new_username}' đã được sử dụng.",
                    error_code="USERNAME_ALREADY_EXISTS",
                )
            user.username = profile_in.new_username

        # 2. Cập nhật số điện thoại mới (new_phone)
        if profile_in.new_phone and profile_in.new_phone != user.phone:
            existing_phone = db.scalar(
                select(User).where(User.phone == profile_in.new_phone, User.id != user.id)
            )
            if existing_phone:
                raise ConflictException(
                    message=f"Số điện thoại '{profile_in.new_phone}' đã được đăng ký.",
                    error_code="PHONE_ALREADY_EXISTS",
                )
            user.phone = profile_in.new_phone

        # 3. Đổi sang mật khẩu mới (new_password)
        if profile_in.new_password:
            user.password_hash = hash_password(profile_in.new_password)

    # 4. Cập nhật các trường hồ sơ cá nhân (không yêu cầu mật khẩu nếu chỉ sửa tên/địa chỉ)
    profile = user.profile
    if not profile:
        profile = CustomerProfile(user_id=user.id)
        db.add(profile)

    profile_fields = ["full_name", "avatar_url", "gender", "date_of_birth", "address"]
    update_data = profile_in.model_dump(exclude_unset=True)
    for field in profile_fields:
        if field in update_data:
            setattr(profile, field, update_data[field])

    db.commit()
    db.refresh(user)
    return user


# ==========================================
# ADMIN MANAGEMENT SERVICES
# ==========================================

def get_admin_users(
    db: Session,
    status_filter: Optional[str] = None,
    role_filter: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
) -> List[User]:
    """Danh sách người dùng cho Admin."""
    stmt = select(User)
    if status_filter:
        stmt = stmt.where(User.status == status_filter.upper())
    if role_filter:
        stmt = stmt.join(User.roles).where(Role.code == role_filter.upper())
    stmt = stmt.order_by(User.id.desc()).offset(skip).limit(limit)
    return list(db.scalars(stmt).unique().all())


def set_user_status(db: Session, user_id: int, new_status: str) -> User:
    """Khóa hoặc mở khóa tài khoản."""
    user = db.get(User, user_id)
    if not user:
        raise NotFoundException(
            message=f"Không tìm thấy người dùng với ID {user_id}.",
            error_code="USER_NOT_FOUND",
        )
    user.status = new_status.upper()
    db.commit()
    db.refresh(user)
    return user


def create_new_role(db: Session, role_in: RoleCreate) -> Role:
    """Tạo vai trò mới."""
    existing = db.scalar(select(Role).where(Role.code == role_in.code.upper()))
    if existing:
        raise ConflictException(
            message=f"Mã vai trò '{role_in.code.upper()}' đã tồn tại.",
            error_code="ROLE_ALREADY_EXISTS",
        )
    role = Role(code=role_in.code.upper(), name=role_in.name, description=role_in.description)
    db.add(role)
    db.commit()
    db.refresh(role)
    return role


def assign_permissions_to_role(db: Session, role_id: int, permission_ids: List[int]) -> Role:
    """Gán tập quyền hạn cho một vai trò."""
    role = db.get(Role, role_id)
    if not role:
        raise NotFoundException(
            message=f"Không tìm thấy vai trò với ID {role_id}.",
            error_code="ROLE_NOT_FOUND",
        )
    
    perms = list(db.scalars(select(Permission).where(Permission.id.in_(permission_ids))).all())
    role.permissions = perms
    db.commit()
    db.refresh(role)
    return role


def assign_roles_to_user(db: Session, user_id: int, role_ids: List[int]) -> User:
    """Cập nhật vai trò cho người dùng."""
    user = db.get(User, user_id)
    if not user:
        raise NotFoundException(
            message=f"Không tìm thấy người dùng với ID {user_id}.",
            error_code="USER_NOT_FOUND",
        )
    
    roles = list(db.scalars(select(Role).where(Role.id.in_(role_ids))).all())
    user.roles = roles
    db.commit()
    db.refresh(user)
    return user
