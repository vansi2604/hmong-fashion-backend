import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.auth.models import CustomerProfile, Role, User
from app.categories.services import seed_default_categories_and_backfill
from app.core.database import Base, get_db
from app.core.security import create_access_token, hash_password
from app.main import app


@pytest.fixture()
def workflow_client(tmp_path):
    """Isolated SQLite database + TestClient for service category & tailor payment-first workflows."""
    db_file = tmp_path / "test_service_workflow.db"
    test_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    with TestingSessionLocal() as db:
        admin_role = Role(code="ROLE_ADMIN", name="Admin")
        staff_role = Role(code="ROLE_STAFF", name="Staff")
        customer_role = Role(code="ROLE_CUSTOMER", name="Customer")
        db.add_all([admin_role, staff_role, customer_role])
        db.flush()

        def create_user(username: str, role: Role) -> str:
            user = User(
                username=username,
                email=f"{username}@example.com",
                phone=f"09{uuid.uuid4().int % 100000000:08d}",
                password_hash=hash_password("TestPass123!"),
                status="ACTIVE",
            )
            user.roles = [role]
            db.add(user)
            db.flush()
            db.add(
                CustomerProfile(
                    user_id=user.id,
                    full_name=f"User {username}",
                    address="Sa Pa, Lào Cai",
                )
            )
            db.flush()
            return create_access_token(
                subject=user.id,
                email=user.email,
                roles=[role.code],
                permissions=[],
            )

        admin_token = create_user("wf_admin", admin_role)
        staff_token = create_user("wf_staff", staff_role)
        customer_token = create_user("wf_customer", customer_role)
        db.commit()

        seed_default_categories_and_backfill(db)

    try:
        with TestClient(app) as client:
            yield {
                "client": client,
                "admin_token": admin_token,
                "staff_token": staff_token,
                "customer_token": customer_token,
            }
    finally:
        app.dependency_overrides.pop(get_db, None)
        test_engine.dispose()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _cat_map(client: TestClient) -> dict[str, dict]:
    res = client.get("/api/v1/categories/?limit=200")
    assert res.status_code == 200
    return {item["code"]: item for item in res.json() if item.get("code")}


def test_system_categories_seeded_and_protected(workflow_client):
    client = workflow_client["client"]
    admin_headers = _auth(workflow_client["admin_token"])

    cats = _cat_map(client)
    for code in ("SERVICE_TYPE", "FOR_SALE", "FOR_RENT", "CUSTOM_TAILOR"):
        assert code in cats
        assert cats[code]["is_system"] is True
        assert cats[code]["is_active"] is True

    for_rent = cats["FOR_RENT"]
    assert for_rent["parent_id"] == cats["SERVICE_TYPE"]["id"]

    # Không cho tạo trùng mã hệ thống
    res_dup = client.post(
        "/api/v1/categories/",
        headers=admin_headers,
        json={"name": "Giả mạo", "code": "FOR_RENT"},
    )
    assert res_dup.status_code == 400
    assert res_dup.json()["error_code"] == "SYSTEM_CATEGORY_CODE_RESERVED"

    # Không cho đổi code / slug / tắt is_active
    res_code = client.patch(
        f"/api/v1/categories/{for_rent['id']}",
        headers=admin_headers,
        json={"code": "OTHER_CODE"},
    )
    assert res_code.status_code == 400
    assert res_code.json()["error_code"] == "SYSTEM_CATEGORY_IMMUTABLE"

    res_inactive = client.patch(
        f"/api/v1/categories/{for_rent['id']}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert res_inactive.status_code == 400
    assert res_inactive.json()["error_code"] == "SYSTEM_CATEGORY_PROTECTED"

    # Vẫn cho phép sửa tên mô tả hiển thị
    res_rename = client.patch(
        f"/api/v1/categories/{for_rent['id']}",
        headers=admin_headers,
        json={"name": "Đồ Cho Thuê Sa Pa"},
    )
    assert res_rename.status_code == 200
    assert res_rename.json()["name"] == "Đồ Cho Thuê Sa Pa"
    assert res_rename.json()["code"] == "FOR_RENT"

    # Không cho xóa mềm hoặc xóa cứng (kể cả force=true)
    res_soft = client.delete(f"/api/v1/categories/{for_rent['id']}", headers=admin_headers)
    assert res_soft.status_code == 400
    assert res_soft.json()["error_code"] == "SYSTEM_CATEGORY_PROTECTED"

    res_hard = client.delete(
        f"/api/v1/categories/{for_rent['id']}/hard?force=true",
        headers=admin_headers,
    )
    assert res_hard.status_code == 400
    assert res_hard.json()["error_code"] == "SYSTEM_CATEGORY_PROTECTED"


def test_sale_rent_tailor_matrix_and_cart_rental_rules(workflow_client):
    client = workflow_client["client"]
    admin_headers = _auth(workflow_client["admin_token"])
    staff_headers = _auth(workflow_client["staff_token"])
    cust_headers = _auth(workflow_client["customer_token"])

    cats = _cat_map(client)
    trad_id = cats["TRADITIONAL"]["id"]
    for_sale_id = cats["FOR_SALE"]["id"]
    for_rent_id = cats["FOR_RENT"]["id"]
    tailor_id = cats["CUSTOM_TAILOR"]["id"]

    # Validate FOR_RENT thiếu rental_price_per_day -> 400
    bad_rent = client.post(
        "/api/v1/products/",
        headers=admin_headers,
        json={
            "name": "Váy thuê thiếu giá thuê",
            "price": 1500000,
            "rental_price_per_day": 0,
            "stock": 2,
            "category_ids": [trad_id, for_rent_id],
        },
    )
    assert bad_rent.status_code == 400
    assert bad_rent.json()["error_code"] == "RENTAL_PRICE_REQUIRED"

    # 1. Sản phẩm CHỈ BÁN (FOR_SALE) - kể cả khi có giá thuê cũ > 0 vẫn không thể thuê
    sale_res = client.post(
        "/api/v1/products/",
        headers=admin_headers,
        json={
            "name": "Áo Chàm Chỉ Bán",
            "price": 1200000,
            "rental_price_per_day": 100000,
            "stock": 4,
            "category_ids": [for_sale_id, trad_id],
        },
    )
    assert sale_res.status_code == 201
    sale_prod = sale_res.json()
    assert sale_prod["category"] == "TRADITIONAL"  # ưu tiên danh mục trang phục làm primary
    assert sale_prod["is_for_sale"] is True
    assert sale_prod["is_for_rent"] is False
    assert sale_prod["is_for_tailor"] is False

    # Không thể đặt thuê sản phẩm chỉ bán
    today = date.today()
    tomorrow = (today + timedelta(days=1)).isoformat()
    day_after = (today + timedelta(days=3)).isoformat()

    avail_sale = client.post(
        "/api/v1/rentals/check-availability",
        json={"product_id": sale_prod["id"], "start_date": tomorrow, "end_date": day_after},
    )
    assert avail_sale.status_code == 200
    assert avail_sale.json()["is_available"] is False

    rent_sale = client.post(
        "/api/v1/rentals/",
        headers=cust_headers,
        json={"product_id": sale_prod["id"], "start_date": tomorrow, "end_date": day_after},
    )
    assert rent_sale.status_code == 400
    assert rent_sale.json()["error_code"] == "PRODUCT_NOT_FOR_RENT"

    # Nhưng mua đứt bình thường
    add_sale = client.post(
        "/api/v1/cart/items",
        headers=cust_headers,
        json={"product_id": sale_prod["id"], "quantity": 1},
    )
    assert add_sale.status_code == 201

    # 2. Sản phẩm CHO THUÊ (FOR_RENT) -> Vừa thuê được, vừa mua đứt được
    rent_prod_res = client.post(
        "/api/v1/products/",
        headers=admin_headers,
        json={
            "name": "Set Váy Lễ Hội Cho Thuê",
            "price": 3200000,
            "rental_price_per_day": 250000,
            "stock": 1,
            "category_ids": [trad_id, for_rent_id],
            "primary_category_id": trad_id,
        },
    )
    assert rent_prod_res.status_code == 201
    rent_prod = rent_prod_res.json()
    assert rent_prod["is_for_rent"] is True
    assert rent_prod["is_for_sale"] is True

    # Thêm vào giỏ hàng mua đứt bình thường khi chưa có đơn thuê xác nhận
    add_rent_to_cart = client.post(
        "/api/v1/cart/items",
        headers=cust_headers,
        json={"product_id": rent_prod["id"], "quantity": 1},
    )
    assert add_rent_to_cart.status_code == 201

    # Tạo đơn thuê và xác nhận (CONFIRMED) -> giữ 1 chiếc cuối cùng đang có lịch thuê
    booking_res = client.post(
        "/api/v1/rentals/",
        headers=cust_headers,
        json={"product_id": rent_prod["id"], "start_date": tomorrow, "end_date": day_after},
    )
    assert booking_res.status_code == 201
    booking_id = booking_res.json()["id"]

    confirm_booking = client.patch(
        f"/api/v1/rentals/{booking_id}/status",
        headers=staff_headers,
        json={"status": "CONFIRMED"},
    )
    assert confirm_booking.status_code == 200

    # Giỏ hàng hiện tự báo item không khả dụng vì chiếc duy nhất đang giữ cho lịch thuê
    cart_after_rent = client.get("/api/v1/cart/", headers=cust_headers).json()
    rent_cart_item = next(
        i for i in cart_after_rent["items"] if i["product_id"] == rent_prod["id"]
    )
    assert rent_cart_item["is_available"] is False

    # 3. Sản phẩm CHỈ MAY THEO YÊU CẦU (CUSTOM_TAILOR) -> Không thêm vào giỏ mua sẵn, không thuê được
    tailor_prod_res = client.post(
        "/api/v1/products/",
        headers=admin_headers,
        json={
            "name": "Váy Cưới H'Mông Thêu Tay May Đo",
            "price": 4500000,
            "rental_price_per_day": 0,
            "stock": 0,
            "category_ids": [trad_id, tailor_id],
            "primary_category_id": trad_id,
        },
    )
    assert tailor_prod_res.status_code == 201
    tailor_prod = tailor_prod_res.json()
    assert tailor_prod["is_for_tailor"] is True
    assert tailor_prod["is_for_sale"] is False
    assert tailor_prod["is_for_rent"] is False

    add_tailor_cart = client.post(
        "/api/v1/cart/items",
        headers=cust_headers,
        json={"product_id": tailor_prod["id"], "quantity": 1},
    )
    assert add_tailor_cart.status_code == 400
    assert add_tailor_cart.json()["error_code"] == "PRODUCT_TAILOR_ONLY"

    rent_tailor = client.post(
        "/api/v1/rentals/",
        headers=cust_headers,
        json={"product_id": tailor_prod["id"], "start_date": tomorrow, "end_date": day_after},
    )
    assert rent_tailor.status_code == 400
    assert rent_tailor.json()["error_code"] == "PRODUCT_NOT_FOR_RENT"

    # Lọc sản phẩm theo từng category
    assert len(client.get("/api/v1/products/?category=FOR_RENT").json()) == 1
    assert len(client.get("/api/v1/products/?category=CUSTOM_TAILOR").json()) == 1


def test_tailor_payment_first_then_sew_and_deliver_flow(workflow_client):
    client = workflow_client["client"]
    admin_headers = _auth(workflow_client["admin_token"])
    staff_headers = _auth(workflow_client["staff_token"])
    cust_headers = _auth(workflow_client["customer_token"])

    cats = _cat_map(client)
    trad_id = cats["TRADITIONAL"]["id"]
    for_sale_id = cats["FOR_SALE"]["id"]
    tailor_id = cats["CUSTOM_TAILOR"]["id"]

    # Tạo 1 sản phẩm chỉ bán và 1 sản phẩm may theo yêu cầu
    sale_only = client.post(
        "/api/v1/products/",
        headers=admin_headers,
        json={
            "name": "Áo Bán Sẵn",
            "price": 1000000,
            "stock": 3,
            "category_ids": [trad_id, for_sale_id],
        },
    ).json()

    tailor_prod = client.post(
        "/api/v1/products/",
        headers=admin_headers,
        json={
            "name": "Đầm Thổ Cẩm May Đo Cao Cấp",
            "price": 3800000,
            "stock": 0,
            "category_ids": [trad_id, tailor_id],
        },
    ).json()

    # Không thể đặt may sản phẩm không có CUSTOM_TAILOR
    bad_prod_res = client.post(
        "/api/v1/tailors/",
        headers=cust_headers,
        json={
            "product_id": sale_only["id"],
            "height": 160,
            "payment_method": "BANK_TRANSFER",
        },
    )
    assert bad_prod_res.status_code == 400
    assert bad_prod_res.json()["error_code"] == "PRODUCT_NOT_FOR_TAILOR"

    # Không hỗ trợ COD cho đơn may đo thanh toán trước
    bad_cod = client.post(
        "/api/v1/tailors/",
        headers=cust_headers,
        json={
            "product_id": tailor_prod["id"],
            "height": 160,
            "payment_method": "COD",
        },
    )
    assert bad_cod.status_code == 400
    assert bad_cod.json()["error_code"] == "PREPAYMENT_REQUIRED"

    # Khách gửi yêu cầu may đo thành công -> PENDING_PAYMENT + UNPAID + giá = 3.800.000
    create_res = client.post(
        "/api/v1/tailors/",
        headers=cust_headers,
        json={
            "product_id": tailor_prod["id"],
            "height": 162,
            "weight": 50,
            "measurements": {"bust": 86, "waist": 66, "hips": 90},
            "payment_method": "BANK_TRANSFER",
            "notes": "Thêu họa tiết chàm cổ điển",
        },
    )
    assert create_res.status_code == 201
    order = create_res.json()
    order_id = order["id"]
    assert order["status"] == "PENDING_PAYMENT"
    assert order["payment_status"] == "UNPAID"
    assert order["total_amount"] == 3800000.0
    assert order["product_id"] == tailor_prod["id"]
    assert order["product_name"] == "Đầm Thổ Cẩm May Đo Cao Cấp"

    # Chặn tiến hành may (IN_PROGRESS) khi chưa thanh toán trước
    sew_before_pay = client.patch(
        f"/api/v1/tailors/{order_id}/status",
        headers=staff_headers,
        json={"status": "IN_PROGRESS"},
    )
    assert sew_before_pay.status_code == 400
    assert sew_before_pay.json()["error_code"] == "TAILOR_PAYMENT_REQUIRED"

    # Khách gửi xác nhận đã chuyển khoản trước
    submit_pay = client.post(
        f"/api/v1/tailors/{order_id}/submit-payment",
        headers=cust_headers,
        json={"payment_note": "VCB CK 3800000", "payment_proof_url": "/uploads/tailors/bill.jpg"},
    )
    assert submit_pay.status_code == 200
    assert submit_pay.json()["payment_status"] == "PENDING_VERIFICATION"

    # Nhân viên xác nhận đã nhận tiền -> payment_status = PAID, status = PAID
    confirm_pay = client.patch(
        f"/api/v1/tailors/{order_id}/confirm-payment",
        headers=staff_headers,
        json={"staff_notes": "Đã nhận đủ 3.800.000đ qua VCB"},
    )
    assert confirm_pay.status_code == 200
    assert confirm_pay.json()["payment_status"] == "PAID"
    assert confirm_pay.json()["status"] == "PAID"
    assert confirm_pay.json()["paid_at"] is not None

    # Chặn chuyển sang SHIPPING nếu chưa READY
    ship_early = client.patch(
        f"/api/v1/tailors/{order_id}/status",
        headers=staff_headers,
        json={"status": "SHIPPING"},
    )
    assert ship_early.status_code == 400
    assert ship_early.json()["error_code"] == "TAILOR_NOT_READY_FOR_SHIPPING"

    # Tiến hành may -> May xong -> Giao hàng -> Hoàn tất
    assert (
        client.patch(
            f"/api/v1/tailors/{order_id}/status",
            headers=staff_headers,
            json={"status": "IN_PROGRESS"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/tailors/{order_id}/status",
            headers=staff_headers,
            json={"status": "READY"},
        ).status_code
        == 200
    )
    ship_res = client.patch(
        f"/api/v1/tailors/{order_id}/status",
        headers=staff_headers,
        json={
            "status": "SHIPPING",
            "shipping_carrier": "Viettel Post",
            "tracking_code": "VTP123456789",
        },
    )
    assert ship_res.status_code == 200
    assert ship_res.json()["status"] == "SHIPPING"
    assert ship_res.json()["tracking_code"] == "VTP123456789"
    assert ship_res.json()["shipped_at"] is not None

    deliver_res = client.patch(
        f"/api/v1/tailors/{order_id}/status",
        headers=staff_headers,
        json={"status": "DELIVERED"},
    )
    assert deliver_res.status_code == 200
    assert deliver_res.json()["status"] == "DELIVERED"
    assert deliver_res.json()["delivered_at"] is not None

    # Không thể chuyển ngược trạng thái sau khi đã DELIVERED
    back_res = client.patch(
        f"/api/v1/tailors/{order_id}/status",
        headers=staff_headers,
        json={"status": "IN_PROGRESS"},
    )
    assert back_res.status_code == 400
    assert back_res.json()["error_code"] == "TAILOR_ORDER_ALREADY_DELIVERED"


def test_conflicting_categories_non_overlapping_rentals_and_buyout_blocks_rental(workflow_client):
    client = workflow_client["client"]
    admin_headers = _auth(workflow_client["admin_token"])
    staff_headers = _auth(workflow_client["staff_token"])
    cust_headers = _auth(workflow_client["customer_token"])

    cats = _cat_map(client)
    trad_id = cats["TRADITIONAL"]["id"]
    for_sale_id = cats["FOR_SALE"]["id"]
    for_rent_id = cats["FOR_RENT"]["id"]

    # 1. Không cho gắn đồng thời FOR_SALE và FOR_RENT
    conflict_res = client.post(
        "/api/v1/products/",
        headers=admin_headers,
        json={
            "name": "Sản Phẩm Xung Đột Danh Mục",
            "price": 1200000,
            "rental_price_per_day": 150000,
            "stock": 2,
            "category_ids": [trad_id, for_sale_id, for_rent_id],
        },
    )
    assert conflict_res.status_code == 400
    assert conflict_res.json()["error_code"] == "CONFLICTING_SERVICE_CATEGORIES"

    # 2. Sản phẩm FOR_RENT stock=2 có 2 lịch thuê KHÔNG trùng ngày -> vẫn còn 1 chiếc khả dụng để mua đứt
    rent_prod = client.post(
        "/api/v1/products/",
        headers=admin_headers,
        json={
            "name": "Váy Thuê 2 Bộ",
            "price": 2000000,
            "rental_price_per_day": 200000,
            "stock": 2,
            "category_ids": [trad_id, for_rent_id],
        },
    ).json()

    d1 = (date.today() + timedelta(days=5)).isoformat()
    d2 = (date.today() + timedelta(days=6)).isoformat()
    d3 = (date.today() + timedelta(days=10)).isoformat()
    d4 = (date.today() + timedelta(days=11)).isoformat()

    b1 = client.post(
        "/api/v1/rentals/",
        headers=cust_headers,
        json={"product_id": rent_prod["id"], "start_date": d1, "end_date": d2},
    ).json()
    b2 = client.post(
        "/api/v1/rentals/",
        headers=cust_headers,
        json={"product_id": rent_prod["id"], "start_date": d3, "end_date": d4},
    ).json()
    client.patch(
        f"/api/v1/rentals/{b1['id']}/status",
        headers=staff_headers,
        json={"status": "CONFIRMED"},
    )
    client.patch(
        f"/api/v1/rentals/{b2['id']}/status",
        headers=staff_headers,
        json={"status": "CONFIRMED"},
    )

    # Peak concurrent rentals = 1 -> sellable = 2 - 1 = 1
    add_one = client.post(
        "/api/v1/cart/items",
        headers=cust_headers,
        json={"product_id": rent_prod["id"], "quantity": 1},
    )
    assert add_one.status_code == 201

    add_two = client.post(
        "/api/v1/cart/items",
        headers=cust_headers,
        json={"product_id": rent_prod["id"], "quantity": 1},
    )
    assert add_two.status_code == 400
    assert add_two.json()["error_code"] == "INSUFFICIENT_STOCK"

    # 3. Mua đứt hết tồn kho của 1 sản phẩm FOR_RENT -> không thể đặt thuê được nữa (stock=0)
    last_rent_prod = client.post(
        "/api/v1/products/",
        headers=admin_headers,
        json={
            "name": "Váy Thuê Chiếc Cuối",
            "price": 1800000,
            "rental_price_per_day": 180000,
            "stock": 1,
            "category_ids": [trad_id, for_rent_id],
        },
    ).json()

    assert (
        client.post(
            "/api/v1/cart/items",
            headers=cust_headers,
            json={"product_id": last_rent_prod["id"], "quantity": 1},
        ).status_code
        == 201
    )
    cart_items = client.get("/api/v1/cart/", headers=cust_headers).json()["items"]
    last_item_id = next(i["id"] for i in cart_items if i["product_id"] == last_rent_prod["id"])

    order_res = client.post(
        "/api/v1/cart/checkout",
        headers=cust_headers,
        json={"payment_method": "COD", "item_ids": [last_item_id]},
    )
    assert order_res.status_code == 201
    order_id = order_res.json()["id"]

    # Sau khi đã mua hết (stock=0), kiểm tra & đặt thuê phải bị chặn
    avail_after_buy = client.post(
        "/api/v1/rentals/check-availability",
        json={"product_id": last_rent_prod["id"], "start_date": d1, "end_date": d2},
    )
    assert avail_after_buy.status_code == 200
    assert avail_after_buy.json()["is_available"] is False

    rent_after_buy = client.post(
        "/api/v1/rentals/",
        headers=cust_headers,
        json={"product_id": last_rent_prod["id"], "start_date": d1, "end_date": d2},
    )
    assert rent_after_buy.status_code == 409
    assert rent_after_buy.json()["error_code"] == "RENTAL_OUT_OF_STOCK"

    # Hủy đơn mua -> tồn kho được hoàn trả về 1
    cancel_buy = client.post(f"/api/v1/orders/{order_id}/cancel", headers=cust_headers)
    assert cancel_buy.status_code == 200
    assert client.get(f"/api/v1/products/{last_rent_prod['id']}").json()["stock"] == 1

    # 4. Tạo đơn thuê PENDING khi còn hàng, sau đó khách khác mua đứt hết hàng -> Staff không thể CONFIRMED đơn thuê
    pending_booking = client.post(
        "/api/v1/rentals/",
        headers=cust_headers,
        json={"product_id": last_rent_prod["id"], "start_date": d1, "end_date": d2},
    )
    assert pending_booking.status_code == 201
    pending_booking_id = pending_booking.json()["id"]

    # Mua đứt chiếc cuối cùng
    assert (
        client.post(
            "/api/v1/cart/items",
            headers=cust_headers,
            json={"product_id": last_rent_prod["id"], "quantity": 1},
        ).status_code
        == 201
    )
    cart_items2 = client.get("/api/v1/cart/", headers=cust_headers).json()["items"]
    last_item_id2 = next(i["id"] for i in cart_items2 if i["product_id"] == last_rent_prod["id"])
    order2 = client.post(
        "/api/v1/cart/checkout",
        headers=cust_headers,
        json={"payment_method": "COD", "item_ids": [last_item_id2]},
    )
    assert order2.status_code == 201
    order2_id = order2.json()["id"]

    confirm_fail = client.patch(
        f"/api/v1/rentals/{pending_booking_id}/status",
        headers=staff_headers,
        json={"status": "CONFIRMED"},
    )
    assert confirm_fail.status_code == 409
    assert confirm_fail.json()["error_code"] == "RENTAL_OUT_OF_STOCK"

    # Staff hủy đơn mua qua PATCH /orders/{id} -> hoàn kho về 1 -> xác nhận đơn thuê thành công
    staff_cancel = client.patch(
        f"/api/v1/orders/{order2_id}",
        headers=staff_headers,
        json={"status": "CANCELLED"},
    )
    assert staff_cancel.status_code == 200
    assert client.get(f"/api/v1/products/{last_rent_prod['id']}").json()["stock"] == 1

    confirm_ok = client.patch(
        f"/api/v1/rentals/{pending_booking_id}/status",
        headers=staff_headers,
        json={"status": "CONFIRMED"},
    )
    assert confirm_ok.status_code == 200


def test_custom_tailor_design_quote_before_payment_and_cancel_guard(workflow_client):
    client = workflow_client["client"]
    staff_headers = _auth(workflow_client["staff_token"])
    cust_headers = _auth(workflow_client["customer_token"])

    # Đặt mẫu thiết kế riêng ngoài danh sách (chưa có giá)
    create_custom = client.post(
        "/api/v1/tailors/",
        headers=cust_headers,
        json={
            "design_code": "AO-CUOI-THIET-KE-RIENG",
            "height": 165,
            "weight": 54,
            "payment_method": "VNPAY",
            "notes": "Thiết kế theo ảnh gửi kèm",
        },
    )
    assert create_custom.status_code == 201
    order = create_custom.json()
    order_id = order["id"]
    assert order["total_amount"] == 0.0
    assert order["status"] == "PENDING_PAYMENT"

    # Chưa có giá -> không thể submit payment
    no_price_pay = client.post(
        f"/api/v1/tailors/{order_id}/submit-payment",
        headers=cust_headers,
        json={"payment_note": "Test"},
    )
    assert no_price_pay.status_code == 400
    assert no_price_pay.json()["error_code"] == "TAILOR_PRICE_NOT_SET"

    # Nhân viên báo giá -> đồng bộ total_amount
    quote_res = client.patch(
        f"/api/v1/tailors/{order_id}/status",
        headers=staff_headers,
        json={"estimated_price": 5200000, "staff_notes": "Đã báo giá trọn bộ"},
    )
    assert quote_res.status_code == 200
    assert quote_res.json()["total_amount"] == 5200000.0

    # Khách gửi thanh toán -> nhân viên xác nhận -> may -> giao
    assert (
        client.post(
            f"/api/v1/tailors/{order_id}/submit-payment",
            headers=cust_headers,
            json={"payment_note": "VNPAY998877"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/tailors/{order_id}/confirm-payment",
            headers=staff_headers,
            json={},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/tailors/{order_id}/status",
            headers=staff_headers,
            json={"status": "MEASURING"},
        ).status_code
        == 200
    )
    # Khách không thể tự hủy khi đang MEASURING
    cancel_fail = client.post(f"/api/v1/tailors/{order_id}/cancel", headers=cust_headers)
    assert cancel_fail.status_code == 400
    assert cancel_fail.json()["error_code"] == "TAILOR_ORDER_CANNOT_BE_CANCELLED"
