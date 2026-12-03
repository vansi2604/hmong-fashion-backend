import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from app.auth.models import CustomerProfile, Role, User
from app.categories.services import seed_default_categories_and_backfill
from app.core.database import Base, _migrate_sqlite_products_category, get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.products.models import Product


@pytest.fixture()
def categories_client(tmp_path):
    """Isolated SQLite database + FastAPI TestClient for N-N product categories tests."""
    db_file = tmp_path / "test_categories.db"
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
            db.add(CustomerProfile(user_id=user.id, full_name=username))
            db.flush()
            return create_access_token(
                subject=user.id,
                email=user.email,
                roles=[role.code],
                permissions=[],
            )

        admin_token = create_user("cat_admin", admin_role)
        staff_token = create_user("cat_staff", staff_role)
        customer_token = create_user("cat_customer", customer_role)

        # Tạo 2 sản phẩm cũ trước khi seed để test backfill
        db.add_all(
            [
                Product(name="Váy di sản cũ", slug="vay-di-san-cu", price=1000000, category="TRADITIONAL"),
                Product(name="Áo cách tân cũ", slug="ao-cach-tan-cu", price=900000, category="MODERN"),
            ]
        )
        db.commit()

        seed_default_categories_and_backfill(db)

    try:
        with TestClient(app) as client:
            yield {
                "client": client,
                "engine": test_engine,
                "admin_token": admin_token,
                "staff_token": staff_token,
                "customer_token": customer_token,
            }
    finally:
        app.dependency_overrides.pop(get_db, None)
        test_engine.dispose()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_categories_tables_schema_and_backfill(categories_client):
    inspector = inspect(categories_client["engine"])
    tables = set(inspector.get_table_names())
    assert "product_categories" in tables
    assert "product_category_links" in tables

    cat_cols = {col["name"] for col in inspector.get_columns("product_categories")}
    assert {
        "id",
        "name",
        "slug",
        "code",
        "description",
        "icon",
        "image_url",
        "parent_id",
        "display_order",
        "is_active",
        "created_at",
        "updated_at",
    }.issubset(cat_cols)

    link_cols = {col["name"] for col in inspector.get_columns("product_category_links")}
    assert {"product_id", "category_id", "is_primary", "created_at"}.issubset(link_cols)

    prod_cols = {col["name"]: col for col in inspector.get_columns("products")}
    assert prod_cols["category"]["nullable"] is True
    assert "140" in str(prod_cols["category"]["type"])

    client = categories_client["client"]
    res_cats = client.get("/api/v1/categories/")
    assert res_cats.status_code == 200
    slugs = {item["slug"]: item for item in res_cats.json()}
    assert "ao-khoac" in slugs
    assert "trang-phuc-su-kien" in slugs
    assert "trang-phuc-cach-tan" in slugs
    assert "trang-suc" in slugs
    assert slugs["truyen-thong-hmong"]["product_count"] == 1
    assert slugs["trang-phuc-cach-tan"]["product_count"] == 1

    # Kiểm tra sản phẩm cũ đã được backfill vào mảng categories
    res_prods = client.get("/api/v1/products/?category=truyen-thong-hmong")
    assert res_prods.status_code == 200
    prods = res_prods.json()
    assert len(prods) == 1
    assert prods[0]["name"] == "Váy di sản cũ"
    assert len(prods[0]["categories"]) == 1
    assert prods[0]["primary_category"]["code"] == "TRADITIONAL"


def test_categories_crud_permissions_and_hierarchy(categories_client):
    client = categories_client["client"]
    staff_headers = _auth(categories_client["staff_token"])
    cust_headers = _auth(categories_client["customer_token"])

    # Khách hàng không được tạo/sửa/xóa danh mục
    res_unauth = client.post("/api/v1/categories/", json={"name": "Khăn choàng"})
    assert res_unauth.status_code == 401

    res_forbidden = client.post(
        "/api/v1/categories/",
        headers=cust_headers,
        json={"name": "Khăn choàng"},
    )
    assert res_forbidden.status_code == 403

    # Nhân viên tạo danh mục cha và danh mục con với auto slug tiếng Việt
    parent_res = client.post(
        "/api/v1/categories/",
        headers=staff_headers,
        json={"name": "Trang phục lễ hội", "icon": "🎉", "display_order": 10},
    )
    assert parent_res.status_code == 201
    parent = parent_res.json()
    assert parent["slug"] == "trang-phuc-le-hoi"

    child_res = client.post(
        "/api/v1/categories/",
        headers=staff_headers,
        json={
            "name": "Áo dài thổ cẩm sự kiện",
            "parent_id": parent["id"],
            "code": "AO_DAI_SU_KIEN",
        },
    )
    assert child_res.status_code == 201
    child = child_res.json()
    assert child["slug"] == "ao-dai-tho-cam-su-kien"
    assert child["parent_id"] == parent["id"]

    # Trùng slug -> 409
    dup_res = client.post(
        "/api/v1/categories/",
        headers=staff_headers,
        json={"name": "Trang phục lễ hội"},
    )
    assert dup_res.status_code == 409
    assert dup_res.json()["error_code"] == "CATEGORY_SLUG_EXISTS"

    # Chống vòng lặp cha-con -> 400
    cycle_res = client.patch(
        f"/api/v1/categories/{parent['id']}",
        headers=staff_headers,
        json={"parent_id": child["id"]},
    )
    assert cycle_res.status_code == 400
    assert cycle_res.json()["error_code"] == "CATEGORY_CYCLE_DETECTED"

    # Tree endpoint
    tree_res = client.get("/api/v1/categories/tree")
    assert tree_res.status_code == 200
    parent_node = next(n for n in tree_res.json() if n["id"] == parent["id"])
    assert len(parent_node["children"]) == 1
    assert parent_node["children"][0]["id"] == child["id"]


def test_product_many_to_many_categories_flow(categories_client):
    client = categories_client["client"]
    admin_headers = _auth(categories_client["admin_token"])

    cats_res = client.get("/api/v1/categories/")
    cats_by_slug = {c["slug"]: c for c in cats_res.json()}
    ao_khoac_id = cats_by_slug["ao-khoac"]["id"]
    su_kien_id = cats_by_slug["trang-phuc-su-kien"]["id"]
    cach_tan_id = cats_by_slug["trang-phuc-cach-tan"]["id"]

    # 1. Tạo sản phẩm gắn đồng thời 2 danh mục: Áo khoác & Trang phục sự kiện (chính: Trang phục sự kiện)
    create_res = client.post(
        "/api/v1/products/",
        headers=admin_headers,
        json={
            "name": "Áo khoác chàm thêu bạc dự tiệc",
            "price": 2400000,
            "rental_price_per_day": 250000,
            "stock": 4,
            "category_ids": [ao_khoac_id, su_kien_id],
            "primary_category_id": su_kien_id,
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["category"] == "TRANG_PHUC_SU_KIEN"
    assert created["primary_category"]["id"] == su_kien_id
    assert {c["id"] for c in created["categories"]} == {ao_khoac_id, su_kien_id}
    prod_id = created["id"]

    # 2. Lọc theo từng danh mục đều tìm thấy đúng 1 bản ghi (không bị nhân đôi)
    res_jacket = client.get("/api/v1/products/?category=ao-khoac")
    assert res_jacket.status_code == 200
    assert [p["id"] for p in res_jacket.json()] == [prod_id]

    res_event = client.get("/api/v1/products/?category=TRANG_PHUC_SU_KIEN")
    assert res_event.status_code == 200
    assert [p["id"] for p in res_event.json()] == [prod_id]

    res_multi = client.get(
        f"/api/v1/products/?category_ids={ao_khoac_id}&category_ids={su_kien_id}"
    )
    assert res_multi.status_code == 200
    assert [p["id"] for p in res_multi.json()] == [prod_id]

    # 3. Xóa cứng danh mục đang gắn sản phẩm -> 409 CATEGORY_IN_USE
    del_conflict = client.delete(f"/api/v1/categories/{ao_khoac_id}/hard", headers=admin_headers)
    assert del_conflict.status_code == 409
    assert del_conflict.json()["error_code"] == "CATEGORY_IN_USE"

    # 4. Cập nhật sản phẩm chuyển sang [Áo khoác, Trang phục cách tân] với chính là Áo khoác
    update_res = client.put(
        f"/api/v1/products/{prod_id}",
        headers=admin_headers,
        json={
            "category_ids": [ao_khoac_id, cach_tan_id],
            "primary_category_id": ao_khoac_id,
        },
    )
    assert update_res.status_code == 200
    updated = update_res.json()
    assert updated["category"] == "AO_KHOAC"
    assert updated["primary_category"]["id"] == ao_khoac_id
    assert {c["id"] for c in updated["categories"]} == {ao_khoac_id, cach_tan_id}

    # Trang phục sự kiện không còn chứa sản phẩm này
    res_event_after = client.get("/api/v1/products/?category=trang-phuc-su-kien")
    assert res_event_after.status_code == 200
    assert res_event_after.json() == []

    # 5. Tương thích ngược: tạo sản phẩm chỉ truyền string category cũ
    legacy_res = client.post(
        "/api/v1/products/",
        headers=admin_headers,
        json={"name": "Nhẫn bạc cổ", "price": 500000, "category": "ACCESSORIES"},
    )
    assert legacy_res.status_code == 201
    legacy_prod = legacy_res.json()
    assert legacy_prod["primary_category"]["code"] == "ACCESSORIES"
    assert len(legacy_prod["categories"]) == 1

    # 6. Force delete danh mục đang gắn -> gỡ liên kết, tự đôn danh mục còn lại làm chính và đồng bộ products.category
    del_force = client.delete(
        f"/api/v1/categories/{ao_khoac_id}/hard?force=true",
        headers=admin_headers,
    )
    assert del_force.status_code == 204
    prod_after_force = client.get(f"/api/v1/products/{prod_id}").json()
    assert [c["id"] for c in prod_after_force["categories"]] == [cach_tan_id]
    assert prod_after_force["primary_category"]["id"] == cach_tan_id
    assert prod_after_force["primary_category"]["is_primary"] is True
    assert prod_after_force["category"] == "MODERN"

    # Force delete nốt danh mục cuối cùng -> products.category trở về None (NULL)
    del_last_force = client.delete(
        f"/api/v1/categories/{cach_tan_id}/hard?force=true",
        headers=admin_headers,
    )
    assert del_last_force.status_code == 204
    prod_after_last = client.get(f"/api/v1/products/{prod_id}").json()
    assert prod_after_last["categories"] == []
    assert prod_after_last["primary_category"] is None
    assert prod_after_last["category"] is None


def test_product_category_sync_long_slug_empty_and_legacy_migration(categories_client, tmp_path):
    client = categories_client["client"]
    admin_headers = _auth(categories_client["admin_token"])

    # 1. Danh mục không có code và slug dài > 50 ký tự
    long_slug = "bo-suu-tap-trang-phuc-tho-cam-le-hoi-mua-xuan-sa-pa-phien-ban-gioi-han"
    assert len(long_slug) > 50
    cat_res = client.post(
        "/api/v1/categories/",
        headers=admin_headers,
        json={"name": "Bộ sưu tập lễ hội mùa xuân", "slug": long_slug},
    )
    assert cat_res.status_code == 201
    cat_id = cat_res.json()["id"]

    prod_res = client.post(
        "/api/v1/products/",
        headers=admin_headers,
        json={"name": "Áo lễ hội đặc biệt", "price": 1800000, "category_ids": [cat_id]},
    )
    assert prod_res.status_code == 201
    prod_data = prod_res.json()
    assert prod_data["category"] == long_slug

    # 2. Đổi code/slug danh mục -> tự động đồng bộ products.category
    patch_cat = client.patch(
        f"/api/v1/categories/{cat_id}",
        headers=admin_headers,
        json={"code": "LE_HOI_XUAN"},
    )
    assert patch_cat.status_code == 200
    prod_after_cat_update = client.get(f"/api/v1/products/{prod_data['id']}").json()
    assert prod_after_cat_update["category"] == "LE_HOI_XUAN"

    # 3. Tạo sản phẩm với category_ids=[] -> category = None (NULL), không bị backfill lại
    uncat_res = client.post(
        "/api/v1/products/",
        headers=admin_headers,
        json={"name": "Sản phẩm chưa phân loại", "price": 500000, "category_ids": []},
    )
    assert uncat_res.status_code == 201
    uncat_data = uncat_res.json()
    assert uncat_data["category"] is None
    assert uncat_data["categories"] == []

    # 4. Kiểm tra hàm migrate SQLite từ bảng legacy VARCHAR(50) NOT NULL
    legacy_db = tmp_path / "legacy_products.db"
    legacy_engine = create_engine(
        f"sqlite:///{legacy_db}",
        connect_args={"check_same_thread": False},
    )
    with legacy_engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE media_files (
                    id INTEGER PRIMARY KEY
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE products (
                    id INTEGER NOT NULL PRIMARY KEY,
                    name VARCHAR(200) NOT NULL,
                    slug VARCHAR(220) NOT NULL,
                    description TEXT,
                    price FLOAT NOT NULL,
                    rental_price_per_day FLOAT NOT NULL,
                    stock INTEGER NOT NULL,
                    category VARCHAR(50) NOT NULL,
                    primary_media_id INTEGER,
                    primary_image_url VARCHAR(500),
                    is_active BOOLEAN NOT NULL,
                    created_at DATETIME NOT NULL,
                    FOREIGN KEY(primary_media_id) REFERENCES media_files (id) ON DELETE SET NULL
                )
                """
            )
        )
        conn.execute(
            text(
                """
                INSERT INTO products (id, name, slug, price, rental_price_per_day, stock, category, is_active, created_at)
                VALUES
                    (1, 'SP 1', 'sp-1', 1000, 0, 1, 'TRADITIONAL', 1, '2026-01-01 00:00:00'),
                    (2, 'SP 2', 'sp-2', 2000, 0, 1, '', 1, '2026-01-01 00:00:00')
                """
            )
        )

    _migrate_sqlite_products_category(legacy_engine)

    insp = inspect(legacy_engine)
    migrated_cols = {c["name"]: c for c in insp.get_columns("products")}
    assert migrated_cols["category"]["nullable"] is True
    assert "140" in str(migrated_cols["category"]["type"])

    with legacy_engine.connect() as conn:
        rows = conn.execute(text("SELECT id, category FROM products ORDER BY id")).fetchall()
        assert rows == [(1, "TRADITIONAL"), (2, None)]
    legacy_engine.dispose()


def test_hard_delete_product_active_rental_guard_and_204_response(categories_client):
    client = categories_client["client"]
    admin_headers = _auth(categories_client["admin_token"])
    staff_headers = _auth(categories_client["staff_token"])

    cats_res = client.get("/api/v1/categories/")
    trad_id = next(c["id"] for c in cats_res.json() if c["code"] == "TRADITIONAL")

    prod_res = client.post(
        "/api/v1/products/",
        headers=admin_headers,
        json={
            "name": "Áo thuê test xóa cứng",
            "price": 1200000,
            "rental_price_per_day": 150000,
            "stock": 2,
            "category_ids": [trad_id],
        },
    )
    assert prod_res.status_code == 201
    prod_id = prod_res.json()["id"]

    # Staff không được xóa cứng -> 403
    staff_del = client.delete(f"/api/v1/products/{prod_id}/hard", headers=staff_headers)
    assert staff_del.status_code == 403

    # Tạo đơn thuê và chuyển sang ACTIVE -> xóa cứng phải bị chặn 409 PRODUCT_HAS_ACTIVE_RENTALS
    rental_res = client.post(
        "/api/v1/rentals/",
        headers=admin_headers,
        json={
            "product_id": prod_id,
            "start_date": "2026-12-10",
            "end_date": "2026-12-12",
        },
    )
    assert rental_res.status_code == 201
    rental_id = rental_res.json()["id"]

    patch_active = client.patch(
        f"/api/v1/rentals/{rental_id}/status",
        headers=admin_headers,
        json={"status": "ACTIVE"},
    )
    assert patch_active.status_code == 200

    blocked_del = client.delete(f"/api/v1/products/{prod_id}/hard", headers=admin_headers)
    assert blocked_del.status_code == 409
    assert blocked_del.json()["error_code"] == "PRODUCT_HAS_ACTIVE_RENTALS"

    # Sau khi khách trả đồ (RETURNED) -> xóa cứng thành công 204 không kèm application/json rỗng
    patch_returned = client.patch(
        f"/api/v1/rentals/{rental_id}/status",
        headers=admin_headers,
        json={"status": "RETURNED"},
    )
    assert patch_returned.status_code == 200

    hard_del = client.delete(f"/api/v1/products/{prod_id}/hard", headers=admin_headers)
    assert hard_del.status_code == 204
    assert hard_del.text == ""
    assert "application/json" not in hard_del.headers.get("content-type", "")
    assert client.get(f"/api/v1/products/{prod_id}").status_code == 404


def test_soft_deleted_products_listing_permissions_and_restore(categories_client):
    client = categories_client["client"]
    staff_headers = _auth(categories_client["staff_token"])
    cust_headers = _auth(categories_client["customer_token"])

    create_res = client.post(
        "/api/v1/products/",
        headers=staff_headers,
        json={"name": "Áo tạm ẩn để test", "price": 750000},
    )
    assert create_res.status_code == 201
    prod_id = create_res.json()["id"]

    # Soft delete sản phẩm
    soft_del = client.delete(f"/api/v1/products/{prod_id}", headers=staff_headers)
    assert soft_del.status_code == 204

    # Public mặc định không thấy sản phẩm đã xóa mềm
    public_list = client.get("/api/v1/products/")
    assert public_list.status_code == 200
    assert all(p["id"] != prod_id for p in public_list.json())

    # Khách vãng lai / khách hàng không được xem is_active=false hay include_inactive=true
    assert client.get("/api/v1/products/?is_active=false").status_code == 401
    assert client.get("/api/v1/products/?include_inactive=true").status_code == 401
    assert client.get("/api/v1/products/?is_active=false", headers=cust_headers).status_code == 403

    # Staff/Admin xem được danh sách đã xóa mềm
    inactive_res = client.get("/api/v1/products/?is_active=false", headers=staff_headers)
    assert inactive_res.status_code == 200
    inactive_ids = [p["id"] for p in inactive_res.json()]
    assert prod_id in inactive_ids
    assert all(p["is_active"] is False for p in inactive_res.json())

    all_res = client.get("/api/v1/products/?include_inactive=true", headers=staff_headers)
    assert all_res.status_code == 200
    assert prod_id in [p["id"] for p in all_res.json()]

    # Customer không được khôi phục -> 403
    assert client.post(f"/api/v1/products/{prod_id}/restore", headers=cust_headers).status_code == 403

    # Staff khôi phục sản phẩm -> is_active=true và hiện lại trên public list
    restore_res = client.post(f"/api/v1/products/{prod_id}/restore", headers=staff_headers)
    assert restore_res.status_code == 200
    assert restore_res.json()["is_active"] is True

    inactive_after = client.get("/api/v1/products/?is_active=false", headers=staff_headers)
    assert prod_id not in [p["id"] for p in inactive_after.json()]

    public_after = client.get("/api/v1/products/")
    assert prod_id in [p["id"] for p in public_after.json()]


def test_categories_soft_delete_restore_and_admin_only_hard_delete(categories_client):
    client = categories_client["client"]
    admin_headers = _auth(categories_client["admin_token"])
    staff_headers = _auth(categories_client["staff_token"])
    cust_headers = _auth(categories_client["customer_token"])

    # Tạo danh mục cha và con để kiểm tra soft delete, restore, hard delete
    parent_res = client.post(
        "/api/v1/categories/",
        headers=staff_headers,
        json={"name": "Khăn choàng thổ cẩm", "code": "KHAN_CHOANG", "icon": "🧣"},
    )
    assert parent_res.status_code == 201
    parent_id = parent_res.json()["id"]

    child_res = client.post(
        "/api/v1/categories/",
        headers=staff_headers,
        json={"name": "Khăn lanh nhuộm chàm", "parent_id": parent_id},
    )
    assert child_res.status_code == 201
    child_id = child_res.json()["id"]

    # Gắn 1 sản phẩm đang ẩn vào danh mục cha để kiểm tra total_product_count & children_count
    prod_res = client.post(
        "/api/v1/products/",
        headers=staff_headers,
        json={"name": "Khăn chàm test", "price": 350000, "category_ids": [parent_id]},
    )
    assert prod_res.status_code == 201
    prod_id = prod_res.json()["id"]
    assert client.delete(f"/api/v1/products/{prod_id}", headers=staff_headers).status_code == 204

    parent_detail = client.get(f"/api/v1/categories/{parent_id}").json()
    assert parent_detail["product_count"] == 0
    assert parent_detail["total_product_count"] == 1
    assert parent_detail["children_count"] == 1

    # Staff thực hiện xóa mềm (DELETE /api/v1/categories/{id}) -> 204, không bị chặn bởi sản phẩm/con
    soft_del = client.delete(f"/api/v1/categories/{parent_id}", headers=staff_headers)
    assert soft_del.status_code == 204
    assert soft_del.text == ""
    assert "application/json" not in soft_del.headers.get("content-type", "")

    # Public list không thấy danh mục đã xóa mềm
    public_cats = client.get("/api/v1/categories/")
    assert public_cats.status_code == 200
    assert all(c["id"] != parent_id for c in public_cats.json())

    # Khách vãng lai / khách hàng không được xem danh mục đã ẩn
    assert client.get("/api/v1/categories/?is_active=false").status_code == 401
    assert client.get("/api/v1/categories/?include_inactive=true").status_code == 401
    assert client.get("/api/v1/categories/tree?include_inactive=true").status_code == 401
    assert client.get("/api/v1/categories/?is_active=false", headers=cust_headers).status_code == 403

    # Staff/Admin xem được danh sách đã xóa mềm & cây đầy đủ
    inactive_cats = client.get("/api/v1/categories/?is_active=false", headers=staff_headers)
    assert inactive_cats.status_code == 200
    assert [c["id"] for c in inactive_cats.json()] == [parent_id]
    assert inactive_cats.json()[0]["is_active"] is False

    all_tree = client.get("/api/v1/categories/tree?include_inactive=true", headers=staff_headers)
    assert all_tree.status_code == 200
    parent_node = next(n for n in all_tree.json() if n["id"] == parent_id)
    assert parent_node["is_active"] is False
    assert [c["id"] for c in parent_node["children"]] == [child_id]

    # Customer không được khôi phục -> 403
    assert client.post(f"/api/v1/categories/{parent_id}/restore", headers=cust_headers).status_code == 403

    # Staff khôi phục danh mục -> is_active = true
    restore_res = client.post(f"/api/v1/categories/{parent_id}/restore", headers=staff_headers)
    assert restore_res.status_code == 200
    assert restore_res.json()["is_active"] is True
    assert any(c["id"] == parent_id for c in client.get("/api/v1/categories/").json())

    # Staff không được xóa hẳn (/hard) -> 403
    staff_hard = client.delete(f"/api/v1/categories/{parent_id}/hard", headers=staff_headers)
    assert staff_hard.status_code == 403

    # Admin xóa hẳn khi chưa truyền force=true -> 409 CATEGORY_IN_USE
    admin_hard_conflict = client.delete(f"/api/v1/categories/{parent_id}/hard", headers=admin_headers)
    assert admin_hard_conflict.status_code == 409
    assert admin_hard_conflict.json()["error_code"] == "CATEGORY_IN_USE"

    # Admin xóa hẳn với force=true -> 204 và danh mục con được đặt parent_id = None
    admin_hard_force = client.delete(f"/api/v1/categories/{parent_id}/hard?force=true", headers=admin_headers)
    assert admin_hard_force.status_code == 204
    assert admin_hard_force.text == ""
    assert "application/json" not in admin_hard_force.headers.get("content-type", "")
    assert client.get(f"/api/v1/categories/{parent_id}").status_code == 404

    child_after = client.get(f"/api/v1/categories/{child_id}")
    assert child_after.status_code == 200
    assert child_after.json()["parent_id"] is None
