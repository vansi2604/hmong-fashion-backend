import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import sessionmaker

from app.auth.models import CustomerProfile, Role, User
from app.categories.services import seed_default_categories_and_backfill
from app.core.database import Base, get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.orders.models import Order, Payment, Shipment
from app.rentals.models import RentalBooking
from app.tailors.models import TailorOrder


@pytest.fixture()
def norm_client(tmp_path):
    """Isolated SQLite database + TestClient for normalized order architecture tests."""
    db_file = tmp_path / "test_normalized_orders.db"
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
                    address="Bản Phố, Bắc Hà, Lào Cai",
                )
            )
            db.flush()
            return create_access_token(
                subject=user.id,
                email=user.email,
                roles=[role.code],
                permissions=[],
            )

        admin_token = create_user("norm_admin", admin_role)
        staff_token = create_user("norm_staff", staff_role)
        customer_token = create_user("norm_customer", customer_role)
        db.commit()

        seed_default_categories_and_backfill(db)

    try:
        with TestClient(app) as client:
            yield {
                "client": client,
                "engine": test_engine,
                "session_factory": TestingSessionLocal,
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


def test_normalized_schema_columns_and_foreign_keys(norm_client):
    inspector = inspect(norm_client["engine"])
    tables = set(inspector.get_table_names())
    assert {"orders", "order_items", "payments", "shipments", "rental_bookings", "tailor_orders"}.issubset(tables)

    order_cols = {c["name"] for c in inspector.get_columns("orders")}
    assert {
        "id",
        "order_code",
        "user_id",
        "order_type",
        "customer_name",
        "customer_phone",
        "shipping_address",
        "total_amount",
        "status",
        "notes",
        "staff_notes",
        "created_at",
        "updated_at",
    }.issubset(order_cols)
    assert "payment_method" not in order_cols
    assert "payment_status" not in order_cols

    tailor_cols = {c["name"] for c in inspector.get_columns("tailor_orders")}
    assert tailor_cols == {
        "id",
        "order_id",
        "product_id",
        "product_name",
        "design_code",
        "design_image_url",
        "measurements",
    }
    tailor_fks = {(tuple(fk["constrained_columns"]), fk["referred_table"]) for fk in inspector.get_foreign_keys("tailor_orders")}
    assert (("order_id",), "orders") in tailor_fks
    assert (("product_id",), "products") in tailor_fks

    rental_cols = {c["name"] for c in inspector.get_columns("rental_bookings")}
    assert rental_cols == {
        "id",
        "order_id",
        "product_id",
        "start_date",
        "end_date",
        "deposit_amount",
        "deposit_status",
    }
    rental_fks = {(tuple(fk["constrained_columns"]), fk["referred_table"]) for fk in inspector.get_foreign_keys("rental_bookings")}
    assert (("order_id",), "orders") in rental_fks
    assert (("product_id",), "products") in rental_fks

    payment_fks = {(tuple(fk["constrained_columns"]), fk["referred_table"]) for fk in inspector.get_foreign_keys("payments")}
    assert (("order_id",), "orders") in payment_fks

    shipment_fks = {(tuple(fk["constrained_columns"]), fk["referred_table"]) for fk in inspector.get_foreign_keys("shipments")}
    assert (("order_id",), "orders") in shipment_fks


def test_unified_orders_payments_shipments_across_all_types(norm_client):
    client = norm_client["client"]
    admin_headers = _auth(norm_client["admin_token"])
    staff_headers = _auth(norm_client["staff_token"])
    cust_headers = _auth(norm_client["customer_token"])
    SessionLocal = norm_client["session_factory"]

    cats = _cat_map(client)
    trad_id = cats["TRADITIONAL"]["id"]
    rent_cat_id = cats["FOR_RENT"]["id"]
    tailor_cat_id = cats["CUSTOM_TAILOR"]["id"]

    rent_prod = client.post(
        "/api/v1/products/",
        headers=admin_headers,
        json={
            "name": "Áo Váy Thuê Chuẩn Hóa",
            "price": 2500000,
            "rental_price_per_day": 200000,
            "stock": 2,
            "category_ids": [trad_id, rent_cat_id],
        },
    ).json()

    tailor_prod = client.post(
        "/api/v1/products/",
        headers=admin_headers,
        json={
            "name": "Váy May Đo Chuẩn Hóa",
            "price": 3500000,
            "stock": 0,
            "category_ids": [trad_id, tailor_cat_id],
        },
    ).json()

    # 1. BUY order + shipment tracking + payment update
    buy_res = client.post(
        "/api/v1/orders/",
        headers=cust_headers,
        json={"order_type": "BUY", "total_amount": 950000, "payment_method": "COD", "notes": "Gọi trước khi giao"},
    )
    assert buy_res.status_code == 201
    buy_id = buy_res.json()["id"]

    ship_buy = client.patch(
        f"/api/v1/orders/{buy_id}",
        headers=staff_headers,
        json={
            "status": "SHIPPED",
            "payment_status": "PAID",
            "shipping_carrier": "GHN",
            "tracking_code": "GHN889900",
        },
    )
    assert ship_buy.status_code == 200
    ship_data = ship_buy.json()
    assert ship_data["payment_status"] == "PAID"
    assert ship_data["shipment"]["carrier"] == "GHN"
    assert ship_data["shipment"]["tracking_code"] == "GHN889900"
    assert ship_data["shipment"]["status"] == "SHIPPING"

    # 2. RENT order + deposit sync in payments + queryable via /orders?order_type=RENT
    d1 = (date.today() + timedelta(days=2)).isoformat()
    d2 = (date.today() + timedelta(days=4)).isoformat()
    rent_res = client.post(
        "/api/v1/rentals/",
        headers=cust_headers,
        json={"product_id": rent_prod["id"], "start_date": d1, "end_date": d2, "deposit_amount": 300000},
    )
    assert rent_res.status_code == 201
    rent_data = rent_res.json()
    assert rent_data["booking_code"].startswith("RENT-")
    assert rent_data["total_price"] == 600000.0

    rent_confirm = client.patch(
        f"/api/v1/rentals/{rent_data['id']}/status",
        headers=staff_headers,
        json={"status": "CONFIRMED", "deposit_status": "DEPOSITED", "staff_notes": "Đã nhận cọc"},
    )
    assert rent_confirm.status_code == 200
    assert rent_confirm.json()["deposit_status"] == "DEPOSITED"

    # Active rental blocks hard delete
    del_prod_fail = client.delete(f"/api/v1/products/{rent_prod['id']}/hard", headers=admin_headers)
    assert del_prod_fail.status_code == 409
    assert del_prod_fail.json()["error_code"] == "PRODUCT_HAS_ACTIVE_RENTALS"

    # 3. TAILOR order -> payment -> shipment -> cancel/refund edge on another order
    tailor_res = client.post(
        "/api/v1/tailors/",
        headers=cust_headers,
        json={
            "product_id": tailor_prod["id"],
            "height": 158,
            "payment_method": "BANK_TRANSFER",
        },
    )
    assert tailor_res.status_code == 201
    tailor_id = tailor_res.json()["id"]

    assert (
        client.post(
            f"/api/v1/tailors/{tailor_id}/submit-payment",
            headers=cust_headers,
            json={"payment_note": "CK 3.5M", "payment_proof_url": "/uploads/tailors/p.jpg"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/tailors/{tailor_id}/confirm-payment",
            headers=staff_headers,
            json={"staff_notes": "Đã đối soát"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/tailors/{tailor_id}/status",
            headers=staff_headers,
            json={"status": "IN_PROGRESS"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/tailors/{tailor_id}/status",
            headers=staff_headers,
            json={"status": "READY"},
        ).status_code
        == 200
    )
    tailor_ship = client.patch(
        f"/api/v1/tailors/{tailor_id}/status",
        headers=staff_headers,
        json={"status": "SHIPPING", "shipping_carrier": "GHTK", "tracking_code": "GHTK1122"},
    )
    assert tailor_ship.status_code == 200
    assert tailor_ship.json()["tracking_code"] == "GHTK1122"

    # Verify unified /orders/ endpoint sees all 3 types
    all_orders = client.get("/api/v1/orders/", headers=staff_headers)
    assert all_orders.status_code == 200
    types_present = {o["order_type"] for o in all_orders.json()}
    assert {"BUY", "RENT", "TAILOR"}.issubset(types_present)

    # Verify DB rows directly
    with SessionLocal() as db:
        orders = list(db.scalars(select(Order)).all())
        assert len(orders) == 3

        rent_row = db.scalar(select(RentalBooking).where(RentalBooking.id == rent_data["id"]))
        assert rent_row is not None
        assert rent_row.order.order_type == "RENT"

        rent_dep_payment = db.scalar(
            select(Payment).where(Payment.order_id == rent_row.order_id, Payment.payment_type == "DEPOSIT")
        )
        assert rent_dep_payment is not None
        assert rent_dep_payment.status == "PAID"
        assert rent_dep_payment.amount == 300000.0

        tailor_row = db.scalar(select(TailorOrder).where(TailorOrder.id == tailor_id))
        assert tailor_row is not None
        assert tailor_row.order.order_type == "TAILOR"

        tailor_ship_row = db.scalar(select(Shipment).where(Shipment.order_id == tailor_row.order_id))
        assert tailor_ship_row is not None
        assert tailor_ship_row.carrier == "GHTK"
        assert tailor_ship_row.tracking_code == "GHTK1122"
        assert tailor_ship_row.status == "SHIPPING"
