def test_root_endpoint(client):
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert "message" in data
    assert data["docs"] == "/docs"
    assert "media" in data["modules"]


def test_health_check_endpoint(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "app_name" in data


def test_list_products_endpoint(client):
    response = client.get("/api/v1/products/")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_list_rentals_endpoint(client):
    response = client.get("/api/v1/rentals/")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_list_tailors_endpoint(client):
    response = client.get("/api/v1/tailors/")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_list_orders_endpoint(client):
    response = client.get("/api/v1/orders/")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_list_media_endpoint(client):
    response = client.get("/api/v1/media/list")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


import uuid


def test_auth_register_and_login_flow(client):
    unique_suffix = f"user_{uuid.uuid4().hex[:8]}"
    unique_phone = f"09{uuid.uuid4().int % 100000000:08d}"
    register_payload = {
        "username": unique_suffix,
        "email": f"{unique_suffix}@example.com",
        "phone": unique_phone,
        "password": "SecretPassword123",
        "full_name": "Người Dùng Thử Nghiệm",
        "address": "Hà Giang, Việt Nam",
    }
    # 1. Register
    reg_res = client.post("/api/v1/auth/register", json=register_payload)
    assert reg_res.status_code == 201
    user_data = reg_res.json()
    assert user_data["username"] == unique_suffix
    assert "ROLE_CUSTOMER" in user_data["roles"]
    assert user_data["profile"]["full_name"] == "Người Dùng Thử Nghiệm"

    # 2. Login
    login_res = client.post(
        "/api/v1/auth/login",
        json={
            "username_or_email": unique_suffix,
            "password": "SecretPassword123",
        },
    )
    assert login_res.status_code == 200
    token_data = login_res.json()
    assert "access_token" in token_data
    assert "refresh_token" in token_data
    assert token_data["token_type"] == "bearer"

    token = token_data["access_token"]

    # 3. Access protected /me
    me_res = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_res.status_code == 200
    me_data = me_res.json()
    assert me_data["username"] == unique_suffix
    assert "ROLE_CUSTOMER" in me_data["roles"]

    # 4. Access protected without token -> 401
    unauth_res = client.get("/api/v1/auth/me")
    assert unauth_res.status_code == 401


def test_auth_login_with_form_data_swagger_style(client):
    unique_suffix = f"swagger_{uuid.uuid4().hex[:8]}"
    unique_phone = f"09{uuid.uuid4().int % 100000000:08d}"
    client.post(
        "/api/v1/auth/register",
        json={
            "username": unique_suffix,
            "email": f"{unique_suffix}@example.com",
            "phone": unique_phone,
            "password": "SwaggerPassword123",
            "full_name": "Swagger Test User",
        },
    )

    # Login sending application/x-www-form-urlencoded (exact Swagger UI behavior)
    form_res = client.post(
        "/api/v1/auth/login",
        data={
            "username": unique_suffix,
            "password": "SwaggerPassword123",
        },
    )
    assert form_res.status_code == 200
    token_data = form_res.json()
    assert "access_token" in token_data
    assert token_data["token_type"] == "bearer"


def test_admin_and_staff_default_accounts(client):
    # 1. Test Admin Login
    admin_login = client.post(
        "/api/v1/auth/login",
        data={"username": "admin", "password": "Admin@123456"},
    )
    assert admin_login.status_code == 200
    admin_token = admin_login.json()["access_token"]

    admin_me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert admin_me.status_code == 200
    assert "ROLE_ADMIN" in admin_me.json()["roles"]

    # Admin accesses /admin/users -> 200 OK
    admin_users = client.get(
        "/api/v1/admin/users",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert admin_users.status_code == 200

    # 2. Test Staff Login
    staff_login = client.post(
        "/api/v1/auth/login",
        data={"username": "nhanvien1", "password": "Staff@123456"},
    )
    assert staff_login.status_code == 200
    staff_token = staff_login.json()["access_token"]

    staff_me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {staff_token}"},
    )
    assert staff_me.status_code == 200
    assert "ROLE_STAFF" in staff_me.json()["roles"]

    # Staff accesses /admin/users -> 403 Forbidden
    staff_forbidden = client.get(
        "/api/v1/admin/users",
        headers={"Authorization": f"Bearer {staff_token}"},
    )
    assert staff_forbidden.status_code == 403


def test_update_profile_username_and_password(client):
    suffix = f"update_{uuid.uuid4().hex[:8]}"
    phone = f"09{uuid.uuid4().int % 100000000:08d}"
    # 1. Đăng ký tài khoản ban đầu
    client.post(
        "/api/v1/auth/register",
        json={
            "username": suffix,
            "email": f"{suffix}@example.com",
            "phone": phone,
            "password": "OldPassword123",
            "full_name": "Tên Ban Đầu",
        },
    )

    # 2. Đăng nhập lấy token
    login_res = client.post(
        "/api/v1/auth/login",
        data={"username": suffix, "password": "OldPassword123"},
    )
    token = login_res.json()["access_token"]

    # 3. Thử đổi new_username mà sai current_password -> Bị từ chối 400
    new_suffix = f"new_{uuid.uuid4().hex[:8]}"
    wrong_pwd_res = client.put(
        "/api/v1/auth/me/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "new_username": new_suffix,
            "current_password": "WrongPassword999",
        },
    )
    assert wrong_pwd_res.status_code == 400
    assert "Mật khẩu hiện tại không chính xác" in wrong_pwd_res.json()["detail"]

    # 4. Thử đổi new_username mà không truyền current_password -> Bị từ chối 400
    no_pwd_res = client.put(
        "/api/v1/auth/me/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={"new_username": new_suffix},
    )
    assert no_pwd_res.status_code == 400

    # 5. Đổi new_username sang new_suffix và đổi new_password sang NewPassword456 khi đúng current_password
    update_res = client.put(
        "/api/v1/auth/me/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "new_username": new_suffix,
            "current_password": "OldPassword123",
            "new_password": "NewPassword456",
            "full_name": "Tên Mới Sau Cập Nhật",
            "address": "Sapa, Lào Cai",
        },
    )
    assert update_res.status_code == 200
    updated_data = update_res.json()
    assert updated_data["username"] == new_suffix
    assert updated_data["profile"]["full_name"] == "Tên Mới Sau Cập Nhật"
    assert updated_data["profile"]["address"] == "Sapa, Lào Cai"

    # 6. Đăng nhập với mật khẩu cũ -> Thất bại 401
    old_login = client.post(
        "/api/v1/auth/login",
        data={"username": new_suffix, "password": "OldPassword123"},
    )
    assert old_login.status_code == 401

    # 7. Đăng nhập với username mới & mật khẩu mới -> Thành công 200
    new_login = client.post(
        "/api/v1/auth/login",
        data={"username": new_suffix, "password": "NewPassword456"},
    )
    assert new_login.status_code == 200
