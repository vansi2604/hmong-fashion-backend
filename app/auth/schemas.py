from datetime import date, datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


# ==========================================
# AUTH REQUEST & RESPONSE SCHEMAS
# ==========================================

class UserRegister(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    email: str = Field(..., max_length=100, description="Địa chỉ email")
    phone: Optional[str] = Field(None, min_length=8, max_length=20)
    password: str = Field(..., min_length=6, max_length=100)
    full_name: Optional[str] = Field(None, max_length=100)
    address: Optional[str] = None

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        v = v.strip().lower()
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("Định dạng email không hợp lệ.")
        return v


class UserLogin(BaseModel):
    username_or_email: str
    password: str
    device_info: Optional[str] = Field(default="Web Browser", max_length=255)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = Field(..., description="Thời gian sống của access token (giây)")


class RefreshTokenRequest(BaseModel):
    refresh_token: str


# ==========================================
# PROFILE & USER INFO SCHEMAS
# ==========================================

class CustomerProfileUpdate(BaseModel):
    # Thông tin tài khoản thay thế mới (đặt lên đầu tiên)
    new_username: Optional[str] = Field(None, min_length=3, max_length=50, description="Tên đăng nhập mới thay thế")
    
    # Xác thực bảo mật (bắt buộc phải khớp với mật khẩu hiện tại khi thay đổi tài khoản)
    current_password: Optional[str] = Field(None, description="Mật khẩu hiện tại để xác nhận thay đổi")
    new_password: Optional[str] = Field(None, min_length=6, max_length=100, description="Mật khẩu mới thay thế")
    new_phone: Optional[str] = Field(None, min_length=8, max_length=20, description="Số điện thoại mới thay thế")

    # Thông tin hồ sơ cá nhân
    full_name: Optional[str] = Field(None, max_length=100)
    avatar_url: Optional[str] = None
    gender: Optional[str] = None  # MALE, FEMALE, OTHER
    date_of_birth: Optional[date] = None
    address: Optional[str] = None

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "new_username": "new_username_example",
                "current_password": "CurrentPassword@123",
                "new_password": "NewPassword@123",
                "new_phone": "0901234567",
                "full_name": "Nguyễn Văn A",
                "avatar_url": "https://example.com/avatar.jpg",
                "gender": "MALE",
                "date_of_birth": "1995-01-01",
                "address": "Hà Nội, Việt Nam",
            }
        }
    )


class CustomerProfileResponse(BaseModel):
    id: int
    full_name: Optional[str] = None
    avatar_url: Optional[str] = None
    gender: Optional[str] = None
    date_of_birth: Optional[date] = None
    address: Optional[str] = None
    loyalty_points: int = 0

    model_config = ConfigDict(from_attributes=True)


class RoleResponse(BaseModel):
    id: int
    code: str
    name: str
    description: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class PermissionResponse(BaseModel):
    id: int
    code: str
    name: str
    module: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class UserMeResponse(BaseModel):
    id: int
    username: str
    email: str
    phone: Optional[str] = None
    status: str
    roles: List[str] = []
    permissions: List[str] = []
    profile: Optional[CustomerProfileResponse] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ==========================================
# ADMIN MANAGEMENT SCHEMAS
# ==========================================

class UserUpdateStatus(BaseModel):
    status: str = Field(..., description="ACTIVE, INACTIVE, SUSPENDED, PENDING")


class RoleCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=50, description="ROLE_ADMIN, ROLE_STAFF...")
    name: str = Field(..., min_length=2, max_length=100)
    description: Optional[str] = None


class PermissionCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=100, description="product:create, order:cancel...")
    name: str = Field(..., min_length=2, max_length=100)
    module: Optional[str] = None


class AssignPermissions(BaseModel):
    permission_ids: List[int]


class AssignRoles(BaseModel):
    role_ids: List[int]
