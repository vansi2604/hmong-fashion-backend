import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app.auth.models import CustomerProfile, Role, User
from app.core.database import Base, get_db
from app.core.security import create_access_token, hash_password
from app.main import app


@pytest.fixture()
def settings_client(tmp_path):
    """Isolated SQLite database + FastAPI TestClient for site_settings tests."""
    db_file = tmp_path / "test_site_settings.db"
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

        def create_user(username: str, role: Role) -> tuple[User, str]:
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
            token = create_access_token(
                subject=user.id,
                email=user.email,
                roles=[role.code],
                permissions=[],
            )
            return user, token

        _, admin_token = create_user("test_admin", admin_role)
        _, staff_token = create_user("test_staff", staff_role)
        _, customer_token = create_user("test_customer", customer_role)
        db.commit()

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


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_site_settings_table_schema(settings_client):
    inspector = inspect(settings_client["engine"])
    assert "site_settings" in inspector.get_table_names()

    columns = {col["name"]: col for col in inspector.get_columns("site_settings")}
    assert set(columns.keys()) == {
        "id",
        "setting_key",
        "setting_value",
        "setting_type",
        "description",
        "updated_at",
    }
    assert columns["id"]["primary_key"] == 1
    assert columns["setting_key"]["nullable"] is False

    indexes = inspector.get_indexes("site_settings")
    unique_indexed_cols = {
        tuple(idx["column_names"])
        for idx in indexes
        if idx.get("unique")
    }
    unique_constraints = {
        tuple(uc["column_names"])
        for uc in inspector.get_unique_constraints("site_settings")
    }
    assert ("setting_key",) in (unique_indexed_cols | unique_constraints)


def test_site_settings_admin_only_access(settings_client):
    client = settings_client["client"]
    admin_headers = _auth_header(settings_client["admin_token"])
    staff_headers = _auth_header(settings_client["staff_token"])
    customer_headers = _auth_header(settings_client["customer_token"])

    created = client.post(
        "/api/v1/site-settings/",
        headers=admin_headers,
        json={
            "setting_key": "showTopUtilityBar",
            "setting_value": "true",
            "setting_type": "BOOLEAN",
            "description": "Hiển thị thanh thông báo trên cùng",
        },
    )
    assert created.status_code == 201
    setting_id = created.json()["id"]

    protected_requests = [
        ("GET", "/api/v1/site-settings/", None),
        ("GET", f"/api/v1/site-settings/{setting_id}", None),
        ("GET", "/api/v1/site-settings/key/showTopUtilityBar", None),
        (
            "POST",
            "/api/v1/site-settings/",
            {"setting_key": "another_key", "setting_value": "val"},
        ),
        (
            "PUT",
            "/api/v1/site-settings/bulk",
            {"items": [{"setting_key": "bulk_test", "setting_value": "val"}]},
        ),
        ("PUT", f"/api/v1/site-settings/{setting_id}", {"setting_value": "false"}),
        ("PATCH", f"/api/v1/site-settings/{setting_id}", {"setting_value": "false"}),
        ("PUT", "/api/v1/site-settings/key/showTopUtilityBar", {"setting_value": "false"}),
        ("DELETE", f"/api/v1/site-settings/{setting_id}", None),
        ("DELETE", "/api/v1/site-settings/key/showTopUtilityBar", None),
    ]

    # 1. Unauthenticated -> 401 TOKEN_MISSING
    for method, url, payload in protected_requests:
        res = client.request(method, url, json=payload)
        assert res.status_code == 401, f"{method} {url} should reject unauthenticated"
        assert res.json()["error_code"] == "TOKEN_MISSING"

    # 2. Customer & Staff -> 403 INSUFFICIENT_ROLE
    for role_name, headers in [("customer", customer_headers), ("staff", staff_headers)]:
        for method, url, payload in protected_requests:
            res = client.request(method, url, headers=headers, json=payload)
            assert res.status_code == 403, f"{method} {url} should forbid {role_name}"
            assert res.json()["error_code"] == "INSUFFICIENT_ROLE"


def test_site_settings_crud_lifecycle(settings_client):
    client = settings_client["client"]
    admin_headers = _auth_header(settings_client["admin_token"])

    # 1. Create
    res_create = client.post(
        "/api/v1/site-settings/",
        headers=admin_headers,
        json={
            "setting_key": "  store_name  ",
            "setting_value": "HMONG.MALL",
            "setting_type": "STRING",
            "description": "Tên hiển thị cửa hàng",
        },
    )
    assert res_create.status_code == 201
    created = res_create.json()
    assert created["setting_key"] == "store_name"
    assert created["setting_value"] == "HMONG.MALL"
    assert created["setting_type"] == "STRING"
    assert created["description"] == "Tên hiển thị cửa hàng"
    assert created["updated_at"] is not None
    setting_id = created["id"]

    # Create a second setting for filter/search tests
    res_create_2 = client.post(
        "/api/v1/site-settings/",
        headers=admin_headers,
        json={
            "setting_key": "showVoucherStrip",
            "setting_value": "true",
            "setting_type": "BOOLEAN",
            "description": "Hiển thị dải mã giảm giá",
        },
    )
    assert res_create_2.status_code == 201
    second_id = res_create_2.json()["id"]

    # Duplicate setting_key -> 409 CONFLICT
    res_dup = client.post(
        "/api/v1/site-settings/",
        headers=admin_headers,
        json={"setting_key": "store_name", "setting_value": "Dup"},
    )
    assert res_dup.status_code == 409
    assert res_dup.json()["error_code"] == "SETTING_KEY_ALREADY_EXISTS"

    # Blank setting_key -> 422 VALIDATION_ERROR
    res_blank = client.post(
        "/api/v1/site-settings/",
        headers=admin_headers,
        json={"setting_key": "   ", "setting_value": "x"},
    )
    assert res_blank.status_code == 422
    assert res_blank.json()["error_code"] == "VALIDATION_ERROR"

    # 2. List & Filter
    res_list = client.get("/api/v1/site-settings/", headers=admin_headers)
    assert res_list.status_code == 200
    assert len(res_list.json()) == 2

    res_filter = client.get(
        "/api/v1/site-settings/",
        headers=admin_headers,
        params={"setting_type": "BOOLEAN", "search": "Voucher"},
    )
    assert res_filter.status_code == 200
    assert len(res_filter.json()) == 1
    assert res_filter.json()[0]["setting_key"] == "showVoucherStrip"

    # 3. Get by ID & Key
    res_get_id = client.get(f"/api/v1/site-settings/{setting_id}", headers=admin_headers)
    assert res_get_id.status_code == 200
    assert res_get_id.json()["setting_key"] == "store_name"

    res_get_key = client.get("/api/v1/site-settings/key/store_name", headers=admin_headers)
    assert res_get_key.status_code == 200
    assert res_get_key.json()["id"] == setting_id

    res_not_found = client.get("/api/v1/site-settings/999999", headers=admin_headers)
    assert res_not_found.status_code == 404
    assert res_not_found.json()["error_code"] == "SETTING_NOT_FOUND"

    # 4. Update via PUT and PATCH
    res_put = client.put(
        f"/api/v1/site-settings/{setting_id}",
        headers=admin_headers,
        json={
            "setting_value": "HMONG.MALL Official",
            "description": "Tên chính thức",
        },
    )
    assert res_put.status_code == 200
    assert res_put.json()["setting_value"] == "HMONG.MALL Official"
    assert res_put.json()["description"] == "Tên chính thức"
    assert res_put.json()["setting_type"] == "STRING"

    res_patch = client.patch(
        f"/api/v1/site-settings/{setting_id}",
        headers=admin_headers,
        json={"setting_key": "brand_name"},
    )
    assert res_patch.status_code == 200
    assert res_patch.json()["setting_key"] == "brand_name"

    # Updating key to collide with existing key -> 409
    res_put_conflict = client.put(
        f"/api/v1/site-settings/{setting_id}",
        headers=admin_headers,
        json={"setting_key": "showVoucherStrip"},
    )
    assert res_put_conflict.status_code == 409
    assert res_put_conflict.json()["error_code"] == "SETTING_KEY_ALREADY_EXISTS"

    # Update by key
    res_put_key = client.put(
        "/api/v1/site-settings/key/brand_name",
        headers=admin_headers,
        json={"setting_value": "H'Mong Heritage"},
    )
    assert res_put_key.status_code == 200
    assert res_put_key.json()["setting_value"] == "H'Mong Heritage"

    # 5. Delete by ID & by key
    res_del = client.delete(f"/api/v1/site-settings/{setting_id}", headers=admin_headers)
    assert res_del.status_code == 204

    res_after_del = client.get(f"/api/v1/site-settings/{setting_id}", headers=admin_headers)
    assert res_after_del.status_code == 404

    res_del_key = client.delete("/api/v1/site-settings/key/showVoucherStrip", headers=admin_headers)
    assert res_del_key.status_code == 204

    res_after_del_key = client.get(f"/api/v1/site-settings/{second_id}", headers=admin_headers)
    assert res_after_del_key.status_code == 404


def test_site_settings_bulk_upsert_and_public_read(settings_client):
    client = settings_client["client"]
    admin_headers = _auth_header(settings_client["admin_token"])

    # 1. Duplicate keys in bulk payload -> 422
    res_dup_bulk = client.put(
        "/api/v1/site-settings/bulk",
        headers=admin_headers,
        json={
            "items": [
                {"setting_key": "dupKey", "setting_value": "a"},
                {"setting_key": "dupKey", "setting_value": "b"},
            ]
        },
    )
    assert res_dup_bulk.status_code == 422

    # 2. Bulk upsert creates multiple typed settings + an internal key
    res_bulk = client.put(
        "/api/v1/site-settings/bulk",
        headers=admin_headers,
        json={
            "items": [
                {
                    "setting_key": "showTopUtilityBar",
                    "setting_value": "false",
                    "setting_type": "BOOLEAN",
                    "description": "Top bar toggle",
                },
                {
                    "setting_key": "maintenanceMode",
                    "setting_value": "true",
                    "setting_type": "BOOLEAN",
                    "description": "Website maintenance mode",
                },
                {
                    "setting_key": "maxItems",
                    "setting_value": "12",
                    "setting_type": "NUMBER",
                },
                {
                    "setting_key": "extraConfig",
                    "setting_value": '{"banner":"tet"}',
                    "setting_type": "JSON",
                },
                {
                    "setting_key": "secret_webhook_token",
                    "setting_value": "should-never-leak",
                    "setting_type": "STRING",
                },
            ]
        },
    )
    assert res_bulk.status_code == 200
    assert len(res_bulk.json()) == 5

    # 3. Update existing + create new via bulk upsert
    res_bulk_2 = client.put(
        "/api/v1/site-settings/bulk",
        headers=admin_headers,
        json={
            "items": [
                {
                    "setting_key": "maintenanceMode",
                    "setting_value": "false",
                    "setting_type": "BOOLEAN",
                },
                {
                    "setting_key": "storeName",
                    "setting_value": "HMONG.MALL",
                    "setting_type": "STRING",
                },
            ]
        },
    )
    assert res_bulk_2.status_code == 200

    # 4. Public read-only endpoint works WITHOUT auth token and parses types
    res_public = client.get("/api/v1/site-settings/public")
    assert res_public.status_code == 200
    data = res_public.json()
    assert data["updated_at"] is not None
    public_map = data["settings"]
    assert public_map["showTopUtilityBar"] is False
    assert public_map["maintenanceMode"] is False
    assert public_map["maxItems"] == 12
    assert public_map["extraConfig"] == {"banner": "tet"}
    assert public_map["storeName"] == "HMONG.MALL"
    assert "secret_webhook_token" not in public_map

    # 5. Public endpoint does NOT allow mutations
    res_public_post = client.post("/api/v1/site-settings/public", json={})
    assert res_public_post.status_code in (401, 405)


def test_site_settings_validation_and_cache_invalidation(settings_client):
    client = settings_client["client"]
    admin_headers = _auth_header(settings_client["admin_token"])

    # Invalid setting_type -> 422
    res_bad_type = client.post(
        "/api/v1/site-settings/",
        headers=admin_headers,
        json={"setting_key": "badTypeKey", "setting_value": "x", "setting_type": "CUSTOM"},
    )
    assert res_bad_type.status_code == 422

    # Invalid setting_key (whitespace in middle) -> 422
    res_bad_key = client.post(
        "/api/v1/site-settings/",
        headers=admin_headers,
        json={"setting_key": "bad key", "setting_value": "x", "setting_type": "STRING"},
    )
    assert res_bad_key.status_code == 422

    # Invalid JSON / NUMBER / BOOLEAN value on create -> 422
    for s_type, bad_val in [
        ("JSON", "{not-json"),
        ("NUMBER", "abc"),
        ("BOOLEAN", "maybe"),
    ]:
        res_bad_val = client.post(
            "/api/v1/site-settings/",
            headers=admin_headers,
            json={"setting_key": f"bad_{s_type}", "setting_value": bad_val, "setting_type": s_type},
        )
        assert res_bad_val.status_code == 422

    # Valid JSON created, warmed in public cache, then updated with invalid JSON -> 400
    res_json = client.post(
        "/api/v1/site-settings/",
        headers=admin_headers,
        json={"setting_key": "socialConfig", "setting_value": '{"fb":"a"}', "setting_type": "JSON"},
    )
    assert res_json.status_code == 201
    setting_id = res_json.json()["id"]

    res_pub_1 = client.get("/api/v1/site-settings/public")
    assert res_pub_1.status_code == 200
    assert res_pub_1.json()["settings"]["socialConfig"] == {"fb": "a"}

    res_bad_update = client.put(
        f"/api/v1/site-settings/{setting_id}",
        headers=admin_headers,
        json={"setting_value": "{broken"},
    )
    assert res_bad_update.status_code == 400
    assert res_bad_update.json()["error_code"] == "INVALID_SETTING_VALUE"

    # Valid update invalidates public cache immediately
    res_good_update = client.put(
        f"/api/v1/site-settings/{setting_id}",
        headers=admin_headers,
        json={"setting_value": '{"fb":"b"}'},
    )
    assert res_good_update.status_code == 200

    res_pub_2 = client.get("/api/v1/site-settings/public")
    assert res_pub_2.status_code == 200
    assert res_pub_2.json()["settings"]["socialConfig"] == {"fb": "b"}


def test_search_suggestions_staff_and_admin_access(settings_client):
    client = settings_client["client"]
    admin_headers = _auth_header(settings_client["admin_token"])
    staff_headers = _auth_header(settings_client["staff_token"])
    customer_headers = _auth_header(settings_client["customer_token"])

    # Unauthenticated -> 401
    assert client.get("/api/v1/site-settings/search-suggestions").status_code == 401
    assert (
        client.put(
            "/api/v1/site-settings/search-suggestions",
            json={"suggestions": ["Váy hoa"]},
        ).status_code
        == 401
    )

    # Customer -> 403
    assert (
        client.get("/api/v1/site-settings/search-suggestions", headers=customer_headers).status_code
        == 403
    )
    assert (
        client.put(
            "/api/v1/site-settings/search-suggestions",
            headers=customer_headers,
            json={"suggestions": ["Váy hoa"]},
        ).status_code
        == 403
    )

    # Staff can read default suggestions
    res_staff_get = client.get("/api/v1/site-settings/search-suggestions", headers=staff_headers)
    assert res_staff_get.status_code == 200
    assert res_staff_get.json()["show_search_suggestions"] is True
    assert "Áo khoác thổ cẩm" in res_staff_get.json()["suggestions"]

    # Staff can update suggestions (trims & deduplicates case-insensitively)
    res_staff_put = client.put(
        "/api/v1/site-settings/search-suggestions",
        headers=staff_headers,
        json={
            "show_search_suggestions": True,
            "suggestions": [
                "  Áo dài thổ cẩm  ",
                "áo dài thổ cẩm",
                "",
                "Khăn sáp ong Sa Pa",
            ],
        },
    )
    assert res_staff_put.status_code == 200
    assert res_staff_put.json()["suggestions"] == ["Áo dài thổ cẩm", "Khăn sáp ong Sa Pa"]

    # Admin can also update & toggle visibility, and /public reflects it
    res_admin_put = client.put(
        "/api/v1/site-settings/search-suggestions",
        headers=admin_headers,
        json={
            "show_search_suggestions": False,
            "suggestions": ["Vòng bạc Hmong", "May đo bản Tả Van"],
        },
    )
    assert res_admin_put.status_code == 200
    assert res_admin_put.json()["show_search_suggestions"] is False
    assert res_admin_put.json()["suggestions"] == ["Vòng bạc Hmong", "May đo bản Tả Van"]

    res_pub = client.get("/api/v1/site-settings/public")
    assert res_pub.status_code == 200
    assert res_pub.json()["settings"]["showSearchSuggestions"] is False
    assert res_pub.json()["settings"]["searchSuggestions"] == [
        "Vòng bạc Hmong",
        "May đo bản Tả Van",
    ]



