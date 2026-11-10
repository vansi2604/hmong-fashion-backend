import uuid
import pytest


def get_auth_token(client, username: str = "admin", password: str = "Admin@123456") -> str:
    res = client.post("/api/v1/auth/login", data={"username": username, "password": password})
    assert res.status_code == 200, f"Login failed for {username}: {res.text}"
    return res.json()["access_token"]


def create_customer_and_login(client):
    suffix = f"cust_{uuid.uuid4().hex[:8]}"
    phone = f"09{uuid.uuid4().int % 100000000:08d}"
    reg_payload = {
        "username": suffix,
        "email": f"{suffix}@example.com",
        "phone": phone,
        "password": "Password123",
        "full_name": f"Khách Hàng {suffix}",
        "address": "Bản Phố, Bắc Hà, Lào Cai",
    }
    reg_res = client.post("/api/v1/auth/register", json=reg_payload)
    assert reg_res.status_code == 201

    login_res = client.post("/api/v1/auth/login", data={"username": suffix, "password": "Password123"})
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]
    return suffix, token, phone


# ==============================================================================
# 1. TEST TAILORS FLOW (May đo theo yêu cầu)
# ==============================================================================

def test_tailors_guest_and_user_flow(client):
    admin_token = get_auth_token(client, "admin", "Admin@123456")
    staff_token = get_auth_token(client, "nhanvien1", "Staff@123456")
    cust_username, cust_token, cust_phone = create_customer_and_login(client)

    # 1.1 Khách vãng lai gửi yêu cầu may đo với đầy đủ thông tin cá nhân, chiều cao, số đo, mẫu may
    guest_payload = {
        "customer_name": "Vàng Thị Mây",
        "customer_phone": "0987654321",
        "customer_address": "Mèo Vạc, Hà Giang",
        "height": 160.0,
        "weight": 52.0,
        "design_code": "VAY-HMOOB-HOA-01",
        "design_image_url": "https://example.com/images/mau-vay-01.jpg",
        "measurements": {
            "bust": 88.0,
            "waist": 66.0,
            "hips": 92.0,
            "shoulder_width": 38.0,
            "arm_length": 55.0,
            "dress_length": 110.0,
            "extra_notes": "Dáng người thon, thích eo ôm nhẹ",
        },
        "notes": "Vải lanh tự nhiên dệt thủ công, thêu hoa văn hoa đào chỉ ngũ sắc",
    }
    guest_order_res = client.post("/api/v1/tailors/", json=guest_payload)
    assert guest_order_res.status_code == 201
    guest_order = guest_order_res.json()
    assert guest_order["order_code"].startswith("TAILOR-")
    assert guest_order["customer_name"] == "Vàng Thị Mây"
    assert guest_order["customer_phone"] == "0987654321"
    assert guest_order["status"] == "PENDING_CONFIRMATION"
    assert guest_order["deposit_status"] == "PENDING_DEPOSIT"
    assert guest_order["deposit_amount"] == 0.0
    assert guest_order["measurements"]["height"] == 160.0
    order_code_guest = guest_order["order_code"]
    order_id_guest = guest_order["id"]

    # 1.2 Tra cứu công khai theo mã đơn (Public Tracking)
    track_res = client.get(f"/api/v1/tailors/code/{order_code_guest}")
    assert track_res.status_code == 200
    assert track_res.json()["order_code"] == order_code_guest
    assert track_res.json()["design_code"] == "VAY-HMOOB-HOA-01"

    # 1.3 Kiểm tra validation lỗi chuẩn (Exceptions)
    # Lỗi thiếu số điện thoại liên hệ
    err_phone_res = client.post(
        "/api/v1/tailors/",
        json={
            "customer_name": "Không Có SĐT",
            "height": 165.0,
            "design_code": "MAU-TEST",
        },
    )
    assert err_phone_res.status_code == 400
    assert err_phone_res.json()["error_code"] == "MISSING_CONTACT_INFO"

    # Lỗi thiếu thông tin chiều cao và số đo
    err_meas_res = client.post(
        "/api/v1/tailors/",
        json={
            "customer_name": "Nguyễn Văn A",
            "customer_phone": "0912345678",
            "design_code": "MAU-TEST",
            "measurements": {},
        },
    )
    assert err_meas_res.status_code == 400
    assert err_meas_res.json()["error_code"] == "MISSING_MEASUREMENTS"

    # 1.4 Khách hàng đăng nhập gửi đơn (Tự động lấy họ tên, SĐT từ hồ sơ)
    user_tailor_res = client.post(
        "/api/v1/tailors/",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={
            "height": 168.0,
            "weight": 58.0,
            "design_code": "AO-NAM-HMOOB-DEN",
            "notes": "May áo nam lễ hội truyền thống",
        },
    )
    assert user_tailor_res.status_code == 201
    user_order = user_tailor_res.json()
    assert user_order["customer_phone"] == cust_phone
    assert user_order["user_id"] is not None
    user_order_id = user_order["id"]

    # 1.5 Nhân viên gọi điện tư vấn, chốt giá, lấy cọc và cập nhật tiến độ
    update_res = client.patch(
        f"/api/v1/tailors/{order_id_guest}/status",
        headers={"Authorization": f"Bearer {staff_token}"},
        json={
            "status": "CONFIRMED",
            "estimated_price": 2500000.0,
            "deposit_amount": 1000000.0,
            "deposit_status": "DEPOSITED",
            "staff_notes": "Đã gọi điện lúc 14:30 chốt mẫu hoa đào thổ cẩm, khách đã chuyển cọc 1 triệu qua ngân hàng.",
        },
    )
    assert update_res.status_code == 200
    updated_order = update_res.json()
    assert updated_order["status"] == "CONFIRMED"
    assert updated_order["estimated_price"] == 2500000.0
    assert updated_order["deposit_amount"] == 1000000.0
    assert updated_order["deposit_status"] == "DEPOSITED"
    assert "chốt mẫu hoa đào" in updated_order["staff_notes"]

    # 1.6 Khách hàng thường không có quyền cập nhật trạng thái/tiền cọc -> 403 Forbidden
    cust_forbidden_res = client.patch(
        f"/api/v1/tailors/{order_id_guest}/status",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={"status": "IN_PROGRESS"},
    )
    assert cust_forbidden_res.status_code == 403
    assert cust_forbidden_res.json()["error_code"] == "INSUFFICIENT_ROLE"

    # 1.7 Khách hàng tự hủy đơn may đo đang ở trạng thái PENDING_CONFIRMATION
    cancel_res = client.post(
        f"/api/v1/tailors/{user_order_id}/cancel",
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "CANCELLED"

    # 1.8 Cố gắng hủy đơn đã CONFIRMED -> Bị từ chối
    err_cancel_res = client.post(
        f"/api/v1/tailors/{order_id_guest}/cancel",
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert err_cancel_res.status_code == 403  # Không phải chủ sở hữu


# ==============================================================================
# 2. TEST RENTALS FLOW (Cho thuê trang phục & Phân quyền)
# ==============================================================================

def test_rentals_flow_and_authorization(client):
    admin_token = get_auth_token(client, "admin", "Admin@123456")
    staff_token = get_auth_token(client, "nhanvien1", "Staff@123456")
    _, cust_token, cust_phone = create_customer_and_login(client)

    # 2.1 Tạo một sản phẩm cho thuê mẫu bởi Admin
    prod_res = client.post(
        "/api/v1/products/",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "name": f"Trang Phục Thuê Mẫu {uuid.uuid4().hex[:6]}",
            "price": 3000000.0,
            "rental_price_per_day": 200000.0,
            "stock": 5,
            "category": "TRADITIONAL",
        },
    )
    assert prod_res.status_code == 201
    product_id = prod_res.json()["id"]

    # 2.2 Đặt thuê với product_id không tồn tại -> 404 NOT_FOUND
    res_not_found = client.post(
        "/api/v1/rentals/",
        json={
            "product_id": 999999,
            "customer_name": "Test User",
            "customer_phone": "0911222333",
            "start_date": "2026-12-01",
            "end_date": "2026-12-03",
        },
    )
    assert res_not_found.status_code == 404
    assert res_not_found.json()["error_code"] == "PRODUCT_NOT_FOUND"

    # 2.3 Khách tạo đơn thuê thành công (Tự tính tổng giá: 3 ngày * 200k = 600k)
    booking_res = client.post(
        "/api/v1/rentals/",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={
            "product_id": product_id,
            "start_date": "2026-12-01",
            "end_date": "2026-12-03",
        },
    )
    assert booking_res.status_code == 201
    booking_data = booking_res.json()
    assert booking_data["booking_code"].startswith("RENT-")
    assert booking_data["total_price"] == 600000.0
    assert booking_data["status"] == "PENDING"
    booking_id = booking_data["id"]
    booking_code = booking_data["booking_code"]

    # 2.4 Tra cứu công khai theo mã đơn thuê
    code_res = client.get(f"/api/v1/rentals/code/{booking_code}")
    assert code_res.status_code == 200
    assert code_res.json()["id"] == booking_id

    # 2.5 Nhân viên cập nhật trạng thái đơn thuê & tiền cọc
    patch_res = client.patch(
        f"/api/v1/rentals/{booking_id}/status",
        headers={"Authorization": f"Bearer {staff_token}"},
        json={
            "status": "CONFIRMED",
            "deposit_amount": 500000.0,
            "deposit_status": "DEPOSITED",
            "staff_notes": "Đã nhận cọc giữ đồ 500k",
        },
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["status"] == "CONFIRMED"
    assert patch_res.json()["deposit_amount"] == 500000.0

    # 2.6 Khách hàng thường xem danh sách thuê của mình
    my_rentals = client.get("/api/v1/rentals/", headers={"Authorization": f"Bearer {cust_token}"})
    assert my_rentals.status_code == 200
    assert any(b["id"] == booking_id for b in my_rentals.json())


# ==============================================================================
# 3. TEST ORDERS FLOW & EXCEPTIONS (Đơn hàng & Ngoại lệ chuẩn)
# ==============================================================================

def test_orders_flow_and_exceptions(client):
    admin_token = get_auth_token(client, "admin", "Admin@123456")
    _, cust_token, cust_phone = create_customer_and_login(client)

    # 3.1 Báo lỗi chuẩn khi thiếu thông tin liên lạc
    bad_order_res = client.post(
        "/api/v1/orders/",
        json={
            "order_type": "BUY",
            "total_amount": 500000.0,
            "payment_method": "COD",
        },
    )
    assert bad_order_res.status_code == 400
    assert bad_order_res.json()["error_code"] == "MISSING_CONTACT_INFO"

    # 3.2 Báo lỗi chuẩn khi loại đơn hàng không hợp lệ
    bad_type_res = client.post(
        "/api/v1/orders/",
        json={
            "customer_name": "Test",
            "customer_phone": "0911222333",
            "shipping_address": "Hà Nội",
            "order_type": "INVALID_TYPE",
            "total_amount": 500000.0,
        },
    )
    assert bad_type_res.status_code == 400
    assert bad_type_res.json()["error_code"] == "INVALID_ORDER_TYPE"

    # 3.3 Tạo đơn hàng thành công
    order_res = client.post(
        "/api/v1/orders/",
        headers={"Authorization": f"Bearer {cust_token}"},
        json={
            "order_type": "BUY",
            "total_amount": 1200000.0,
            "payment_method": "COD",
            "notes": "Giao giờ hành chính",
        },
    )
    assert order_res.status_code == 201
    order_data = order_res.json()
    assert order_data["order_code"].startswith("HMOOB-")
    order_id = order_data["id"]
    order_code = order_data["order_code"]

    # 3.4 Tra cứu công khai theo mã vận đơn HMOOB-
    track_order = client.get(f"/api/v1/orders/code/{order_code}")
    assert track_order.status_code == 200
    assert track_order.json()["id"] == order_id

    # 3.5 Khách hủy đơn hàng khi trạng thái còn PENDING
    cancel_res = client.post(
        f"/api/v1/orders/{order_id}/cancel",
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "CANCELLED"


# ==============================================================================
# 4. TEST MEDIA PERMISSIONS (Phân quyền upload ảnh mẫu may đo & Avatar)
# ==============================================================================

def test_media_upload_permissions(client):
    from app.media.router import HAS_MULTIPART
    if not HAS_MULTIPART:
        pytest.skip("python-multipart not installed")

    admin_token = get_auth_token(client, "admin", "Admin@123456")
    _, cust_token, _ = create_customer_and_login(client)

    # 4.1 Khách vãng lai upload ảnh mẫu thiết kế vào folder 'tailors' -> Cho phép
    sample_file = ("sample_design.jpg", b"\xFF\xD8\xFF\xE0\x00\x10JFIF" + b"\x00" * 100, "image/jpeg")
    res_tailor_upload = client.post(
        "/api/v1/media/upload",
        files={"file": sample_file},
        data={"folder": "tailors", "alt_text": "Mẫu váy thiết kế riêng"},
    )
    assert res_tailor_upload.status_code == 201
    assert "uploads/tailors/" in res_tailor_upload.json()["url"]

    # 4.2 Khách hàng thường upload ảnh đại diện vào 'avatars' -> Cho phép
    avatar_file = ("my_avatar.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 100, "image/png")
    res_avatar = client.post(
        "/api/v1/media/upload",
        headers={"Authorization": f"Bearer {cust_token}"},
        files={"file": avatar_file},
        data={"folder": "avatars"},
    )
    assert res_avatar.status_code == 201
    assert "uploads/avatars/" in res_avatar.json()["url"]

    # 4.3 Khách hàng thường cố tình upload vào thư mục quản trị 'products/originals' -> 403 Forbidden
    prod_file = ("product.jpg", b"\xFF\xD8\xFF\xE0\x00\x10JFIF" + b"\x00" * 100, "image/jpeg")
    res_forbidden = client.post(
        "/api/v1/media/upload",
        headers={"Authorization": f"Bearer {cust_token}"},
        files={"file": prod_file},
        data={"folder": "products/originals"},
    )
    assert res_forbidden.status_code == 403
    assert res_forbidden.json()["error_code"] == "INSUFFICIENT_ROLE"

    # 4.4 Admin upload vào 'products/originals' -> 201 Created
    res_admin = client.post(
        "/api/v1/media/upload",
        headers={"Authorization": f"Bearer {admin_token}"},
        files={"file": prod_file},
        data={"folder": "products/originals"},
    )
    assert res_admin.status_code == 201
