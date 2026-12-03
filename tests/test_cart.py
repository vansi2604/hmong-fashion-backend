import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app.auth.models import CustomerProfile, Role, User
from app.core.database import Base, get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.products.models import Product


@pytest.fixture()
def cart_client(tmp_path):
    """Isolated SQLite database + FastAPI TestClient for cart tests."""
    db_file = tmp_path / "test_cart.db"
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
        customer_role = Role(code="ROLE_CUSTOMER", name="Customer")
        admin_role = Role(code="ROLE_ADMIN", name="Admin")
        db.add_all([customer_role, admin_role])
        db.flush()

        def create_user(username: str, role: Role, address: str = "Sa Pa, Lào Cai") -> tuple[User, str]:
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
                    full_name=f"Khách {username}",
                    address=address,
                )
            )
            db.flush()
            token = create_access_token(
                subject=user.id,
                email=user.email,
                roles=[role.code],
                permissions=[],
            )
            return user, token

        user_a, token_a = create_user("buyer_a", customer_role)
        user_b, token_b = create_user("buyer_b", customer_role)
        _, admin_token = create_user("cart_admin", admin_role)
        user_a_id = user_a.id
        user_b_id = user_b.id

        prod1 = Product(
            name="Áo Khoác Chàm Thêu Tay",
            slug="ao-khoac-cham-theu-tay",
            price=1500000,
            rental_price_per_day=150000,
            stock=5,
            category="TRADITIONAL",
            is_active=True,
        )
        prod2 = Product(
            name="Khăn Batik Chàm",
            slug="khan-batik-cham",
            price=450000,
            rental_price_per_day=0,
            stock=3,
            category="ACCESSORIES",
            is_active=True,
        )
        prod_inactive = Product(
            name="Sản Phẩm Tạm Ẩn",
            slug="san-pham-tam-an",
            price=800000,
            rental_price_per_day=0,
            stock=10,
            category="MODERN",
            is_active=False,
        )
        prod_oos = Product(
            name="Sản Phẩm Hết Hàng",
            slug="san-pham-het-hang",
            price=900000,
            rental_price_per_day=0,
            stock=0,
            category="MODERN",
            is_active=True,
        )
        db.add_all([prod1, prod2, prod_inactive, prod_oos])
        db.commit()

        product_ids = {
            "p1": prod1.id,
            "p2": prod2.id,
            "inactive": prod_inactive.id,
            "oos": prod_oos.id,
        }

    try:
        with TestClient(app) as client:
            yield {
                "client": client,
                "engine": test_engine,
                "session_factory": TestingSessionLocal,
                "token_a": token_a,
                "token_b": token_b,
                "admin_token": admin_token,
                "user_a_id": user_a_id,
                "user_b_id": user_b_id,
                "products": product_ids,
            }
    finally:
        app.dependency_overrides.pop(get_db, None)
        test_engine.dispose()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_cart_and_order_items_schema(cart_client):
    inspector = inspect(cart_client["engine"])
    tables = set(inspector.get_table_names())
    assert {"carts", "cart_items", "order_items"}.issubset(tables)

    cart_cols = {c["name"] for c in inspector.get_columns("carts")}
    assert {"id", "user_id", "guest_token", "created_at", "updated_at"}.issubset(cart_cols)

    item_cols = {c["name"] for c in inspector.get_columns("cart_items")}
    assert {"id", "cart_id", "product_id", "size", "quantity", "created_at", "updated_at"}.issubset(item_cols)

    uniques = inspector.get_unique_constraints("cart_items")
    assert any(set(u["column_names"]) == {"cart_id", "product_id", "size"} for u in uniques)


def test_user_cart_persistence_crud_and_isolation(cart_client):
    client = cart_client["client"]
    headers_a = _auth(cart_client["token_a"])
    headers_b = _auth(cart_client["token_b"])
    p1 = cart_client["products"]["p1"]
    p2 = cart_client["products"]["p2"]

    # Không có token và không có X-Cart-Token -> 401
    unauth = client.get("/api/v1/cart/")
    assert unauth.status_code == 401
    assert unauth.json()["error_code"] == "CART_IDENTITY_REQUIRED"

    # Thêm sản phẩm lần 1 (size L, qty 2)
    res1 = client.post(
        "/api/v1/cart/items",
        headers=headers_a,
        json={"product_id": p1, "quantity": 2, "size": "L"},
    )
    assert res1.status_code == 201
    data1 = res1.json()
    assert data1["total_items"] == 2
    assert data1["distinct_items"] == 1
    assert data1["subtotal"] == 3000000.0
    assert data1["items"][0]["size"] == "L"

    # Thêm cùng sản phẩm + size -> cộng dồn quantity
    res2 = client.post(
        "/api/v1/cart/items",
        headers=headers_a,
        json={"product_id": p1, "quantity": 1, "size": " L "},
    )
    assert res2.status_code == 201
    data2 = res2.json()
    assert data2["distinct_items"] == 1
    assert data2["total_items"] == 3
    assert data2["items"][0]["quantity"] == 3

    # Thêm cùng sản phẩm nhưng khác size -> dòng riêng
    res3 = client.post(
        "/api/v1/cart/items",
        headers=headers_a,
        json={"product_id": p1, "quantity": 1, "size": "M"},
    )
    assert res3.status_code == 201
    assert res3.json()["distinct_items"] == 2
    item_l = next(i for i in res3.json()["items"] if i["size"] == "L")
    item_m = next(i for i in res3.json()["items"] if i["size"] == "M")

    # Đọc lại giỏ hàng trong request mới -> dữ liệu vẫn còn nguyên từ DB
    get_res = client.get("/api/v1/cart/", headers=headers_a)
    assert get_res.status_code == 200
    assert get_res.json()["total_items"] == 4
    assert get_res.json()["subtotal"] == 6000000.0

    # Đổi size dòng M thành L -> gộp thành 1 dòng (3 + 1 = 4 <= stock 5)
    patch_merge = client.patch(
        f"/api/v1/cart/items/{item_m['id']}",
        headers=headers_a,
        json={"size": "L"},
    )
    assert patch_merge.status_code == 200
    assert patch_merge.json()["distinct_items"] == 1
    assert patch_merge.json()["items"][0]["quantity"] == 4

    # User B không thể sửa hoặc xóa item của User A
    assert (
        client.patch(
            f"/api/v1/cart/items/{item_l['id']}",
            headers=headers_b,
            json={"quantity": 1},
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/cart/items/{item_l['id']}", headers=headers_b).status_code == 404

    # Thêm sản phẩm 2, xóa 1 dòng, rồi clear toàn bộ
    add_p2 = client.post(
        "/api/v1/cart/items",
        headers=headers_a,
        json={"product_id": p2, "quantity": 1},
    )
    assert add_p2.status_code == 201
    assert add_p2.json()["distinct_items"] == 2

    del_res = client.delete(f"/api/v1/cart/items/{item_l['id']}", headers=headers_a)
    assert del_res.status_code == 200
    assert del_res.json()["distinct_items"] == 1

    clear_res = client.delete("/api/v1/cart/", headers=headers_a)
    assert clear_res.status_code == 200
    assert clear_res.json()["items"] == []
    assert clear_res.json()["total_items"] == 0


def test_cart_stock_and_inactive_guards(cart_client):
    client = cart_client["client"]
    headers_a = _auth(cart_client["token_a"])
    headers_admin = _auth(cart_client["admin_token"])
    p1 = cart_client["products"]["p1"]
    inactive_id = cart_client["products"]["inactive"]
    oos_id = cart_client["products"]["oos"]

    # Chặn thêm sản phẩm inactive hoặc hết hàng
    r_inactive = client.post(
        "/api/v1/cart/items",
        headers=headers_a,
        json={"product_id": inactive_id, "quantity": 1},
    )
    assert r_inactive.status_code == 400
    assert r_inactive.json()["error_code"] == "PRODUCT_INACTIVE"

    r_oos = client.post(
        "/api/v1/cart/items",
        headers=headers_a,
        json={"product_id": oos_id, "quantity": 1},
    )
    assert r_oos.status_code == 400
    assert r_oos.json()["error_code"] == "PRODUCT_OUT_OF_STOCK"

    # Thêm p1 (stock=5) với qty=6 -> INSUFFICIENT_STOCK
    r_over = client.post(
        "/api/v1/cart/items",
        headers=headers_a,
        json={"product_id": p1, "quantity": 6},
    )
    assert r_over.status_code == 400
    assert r_over.json()["error_code"] == "INSUFFICIENT_STOCK"

    # Thêm hợp lệ qty=2 rồi admin tạm ẩn sản phẩm
    assert (
        client.post(
            "/api/v1/cart/items",
            headers=headers_a,
            json={"product_id": p1, "quantity": 2},
        ).status_code
        == 201
    )
    assert client.delete(f"/api/v1/products/{p1}", headers=headers_admin).status_code == 204

    # GET cart vẫn trả về sản phẩm kèm cờ is_available=False & cảnh báo
    cart_after = client.get("/api/v1/cart/", headers=headers_a)
    assert cart_after.status_code == 200
    body = cart_after.json()
    assert body["has_unavailable_items"] is True
    assert body["items"][0]["is_available"] is False
    assert "ngừng kinh doanh" in body["items"][0]["unavailable_reason"]

    # Checkout bị chặn khi có sản phẩm ngừng kinh doanh
    checkout_fail = client.post(
        "/api/v1/cart/checkout",
        headers=headers_a,
        json={"payment_method": "COD"},
    )
    assert checkout_fail.status_code == 400
    assert checkout_fail.json()["error_code"] == "PRODUCT_INACTIVE"


def test_guest_cart_merge_and_checkout_flow(cart_client):
    client = cart_client["client"]
    headers_a = _auth(cart_client["token_a"])
    p1 = cart_client["products"]["p1"]
    p2 = cart_client["products"]["p2"]

    # 1. Khách vãng lai thêm p1 (chưa có X-Cart-Token) -> server cấp token mới
    guest_add = client.post(
        "/api/v1/cart/items",
        json={"product_id": p1, "quantity": 2, "size": "M"},
    )
    assert guest_add.status_code == 201
    guest_token = guest_add.json()["guest_token"]
    assert guest_token
    assert guest_add.headers.get("X-Cart-Token") == guest_token

    # Khách vãng lai truy cập lại với X-Cart-Token
    guest_get = client.get("/api/v1/cart/", headers={"X-Cart-Token": guest_token})
    assert guest_get.status_code == 200
    assert guest_get.json()["total_items"] == 2

    # 2. User A đã có sẵn 1 cái p1 size M trong giỏ -> merge guest cart + thêm item localStorage (p2)
    client.post(
        "/api/v1/cart/items",
        headers=headers_a,
        json={"product_id": p1, "quantity": 1, "size": "M"},
    )
    merge_res = client.post(
        "/api/v1/cart/merge",
        headers=headers_a,
        json={
            "guest_token": guest_token,
            "items": [{"product_id": p2, "quantity": 2}],
        },
    )
    assert merge_res.status_code == 200
    merged = merge_res.json()
    assert merged["distinct_items"] == 2
    assert merged["total_items"] == 5  # p1: 1+2=3, p2: 2
    assert merged["subtotal"] == 3 * 1500000 + 2 * 450000

    p1_item = next(i for i in merged["items"] if i["product_id"] == p1)
    p2_item = next(i for i in merged["items"] if i["product_id"] == p2)

    # 3. Checkout chỉ 1 phần giỏ hàng (chỉ mua p1)
    checkout_res = client.post(
        "/api/v1/cart/checkout",
        headers=headers_a,
        json={
            "payment_method": "COD",
            "item_ids": [p1_item["id"]],
            "notes": "Giao giờ hành chính",
        },
    )
    assert checkout_res.status_code == 201
    order = checkout_res.json()
    assert order["order_type"] == "BUY"
    assert order["total_amount"] == 4500000.0
    assert len(order["items"]) == 1
    assert order["items"][0]["product_id"] == p1
    assert order["items"][0]["quantity"] == 3
    assert order["items"][0]["size"] == "M"

    # Tồn kho p1 đã giảm từ 5 xuống 2; p2 vẫn giữ nguyên trong giỏ hàng
    p1_detail = client.get(f"/api/v1/products/{p1}").json()
    assert p1_detail["stock"] == 2

    cart_remaining = client.get("/api/v1/cart/", headers=headers_a).json()
    assert [i["id"] for i in cart_remaining["items"]] == [p2_item["id"]]
    assert cart_remaining["total_items"] == 2
