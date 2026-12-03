# Tài Liệu API Module Cài Đặt Trang Web (Site Settings Module API Specification)

> **Mục đích tài liệu:** Tài liệu này đặc tả chi tiết bảng dữ liệu `site_settings` và các API quản trị cấu hình/biến cài đặt trang web, phục vụ lập trình viên Frontend (Next.js / React) hoặc AI Assistant xây dựng màn hình quản trị Settings (`/dashboard_control/settings`) và đồng bộ cấu hình với Backend.

---

## 📌 Hướng dẫn dành cho AI & Lập trình viên Frontend (FE Context)

1. **Base URL:** `http://127.0.0.1:8000/api/v1/site-settings`
2. **Quyền truy cập (Admin Only cho quản trị, Public Read-Only cho Storefront):**
   - Toàn bộ endpoint quản trị bảng `site_settings` (xem bảng chi tiết, thêm, sửa, xóa, bulk upsert) đều yêu cầu:
     1. Header `Authorization: Bearer <access_token>` hợp lệ.
     2. Tài khoản có vai trò **`ROLE_ADMIN`**.
   - Nếu không có token hoặc token hết hạn → Backend trả về `401 Unauthorized` (`TOKEN_MISSING` hoặc `TOKEN_INVALID_OR_EXPIRED`).
   - Nếu tài khoản chỉ có vai trò `ROLE_STAFF` hoặc `ROLE_CUSTOMER` → Backend trả về `403 Forbidden` (`INSUFFICIENT_ROLE`).
   - Riêng endpoint **`GET /api/v1/site-settings/public`** là endpoint **chỉ đọc công khai** trả về map `{ key: parsedValue }` để giao diện bán hàng (Storefront) nạp cấu hình hiển thị hoặc trạng thái bảo trì (`maintenanceMode`) do Admin đã thiết lập; các khóa có tiền tố `secret_`, `private_`, `internal_` tự động bị ẩn khỏi endpoint này.
3. **Cơ chế lưu trữ giá trị (`setting_value` & `setting_type`):**
   - Trong database (`site_settings`), `setting_value` được lưu dạng `TEXT` (`string | null`) và `setting_type` phân loại kiểu dữ liệu (mặc định `"STRING"`, độ dài tối đa 30 ký tự, ví dụ: `"STRING"`, `"BOOLEAN"`, `"NUMBER"`, `"JSON"`, `"TEXT"`).
   - Khi gửi lên Backend (ví dụ giá trị boolean `true`/`false` hoặc JSON), FE cần serialize thành chuỗi (`"true"`, `"false"`, `JSON.stringify(...)`) và parse lại khi hiển thị trên UI.

---

## 🗄️ 1. Cấu Trúc Bảng Dữ Liệu (`site_settings`)

| Cột | Kiểu dữ liệu | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `PRIMARY KEY` | ID tự tăng của bản ghi |
| `setting_key` | `VARCHAR(100)` | `UNIQUE NOT NULL` | Khóa định danh duy nhất (vd: `showTopUtilityBar`, `store_name`) |
| `setting_value` | `TEXT` | `NULL` | Giá trị của biến cài đặt lưu dạng chuỗi |
| `setting_type` | `VARCHAR(30)` | `NULL` (default `"STRING"`) | Kiểu dữ liệu gợi ý (`STRING`, `BOOLEAN`, `NUMBER`, `JSON`, `TEXT`...) |
| `description` | `TEXT` | `NULL` | Mô tả ý nghĩa biến cài đặt hiển thị cho Admin |
| `updated_at` | `TIMESTAMP` | `NULL` | Thời điểm cập nhật gần nhất (ISO 8601 UTC) |

---

## 📐 2. Hệ Thống Kiểu Dữ Liệu TypeScript (TypeScript Interfaces)

Có thể đặt vào `types/site-settings.ts`:

```typescript
// ==============================================================================
// 1. DATA MODELS & ENTITIES
// ==============================================================================

export type SiteSettingType =
  | "STRING"
  | "TEXT"
  | "BOOLEAN"
  | "NUMBER"
  | "JSON"
  | string;

export interface SiteSettingResponse {
  id: number;
  setting_key: string;
  setting_value: string | null;
  setting_type: SiteSettingType | null;
  description: string | null;
  updated_at: string | null; // ISO 8601 datetime string
}

// ==============================================================================
// 2. REQUEST PAYLOADS & QUERY PARAMS
// ==============================================================================

export interface SiteSettingQueryParams {
  setting_type?: string; // Lọc chính xác theo setting_type (vd: "BOOLEAN")
  search?: string;       // Tìm kiếm gần đúng theo setting_key hoặc description
  skip?: number;         // Mặc định: 0
  limit?: number;        // Mặc định: 100, min: 1, max: 500
}

export interface SiteSettingCreatePayload {
  setting_key: string;            // Bắt buộc (1 - 100 ký tự sau trim, duy nhất)
  setting_value?: string | null;
  setting_type?: SiteSettingType | null; // Mặc định: "STRING" (tối đa 30 ký tự)
  description?: string | null;
}

export interface SiteSettingUpdatePayload {
  setting_key?: string;           // Có thể đổi key (1 - 100 ký tự, không trùng key khác)
  setting_value?: string | null;
  setting_type?: SiteSettingType | null;
  description?: string | null;
}
```

---

## 🚀 3. Danh Sách Các Endpoint Module Site Settings (`/api/v1/site-settings`)

| Method | Endpoint | Quyền hạn | Mô tả chức năng |
| :--- | :--- | :---: | :--- |
| `GET` | `/api/v1/site-settings/public` | Public (Chỉ đọc) | Lấy map cấu hình hiển thị trang web hiện tại để áp dụng ra Storefront |
| `GET` | `/api/v1/site-settings/` | Chỉ Admin (`ROLE_ADMIN`) | Lấy danh sách toàn bộ biến cài đặt (có lọc & tìm kiếm) |
| `GET` | `/api/v1/site-settings/{setting_id}` | Chỉ Admin (`ROLE_ADMIN`) | Xem chi tiết biến cài đặt theo `id` |
| `GET` | `/api/v1/site-settings/key/{setting_key}` | Chỉ Admin (`ROLE_ADMIN`) | Xem chi tiết biến cài đặt theo `setting_key` |
| `POST` | `/api/v1/site-settings/` | Chỉ Admin (`ROLE_ADMIN`) | Thêm mới biến cài đặt (`201 Created`) |
| `PUT` | `/api/v1/site-settings/bulk` | Chỉ Admin (`ROLE_ADMIN`) | Tạo mới / cập nhật đồng thời nhiều biến cài đặt (nút **Apply Setting**) |
| `PUT` | `/api/v1/site-settings/{setting_id}` | Chỉ Admin (`ROLE_ADMIN`) | Cập nhật biến cài đặt theo `id` |
| `PATCH` | `/api/v1/site-settings/{setting_id}` | Chỉ Admin (`ROLE_ADMIN`) | Cập nhật một phần biến cài đặt theo `id` |
| `PUT` | `/api/v1/site-settings/key/{setting_key}` | Chỉ Admin (`ROLE_ADMIN`) | Cập nhật biến cài đặt theo `setting_key` |
| `DELETE` | `/api/v1/site-settings/{setting_id}` | Chỉ Admin (`ROLE_ADMIN`) | Xóa vĩnh viễn biến cài đặt theo `id` (`204 No Content`) |
| `DELETE` | `/api/v1/site-settings/key/{setting_key}` | Chỉ Admin (`ROLE_ADMIN`) | Xóa vĩnh viễn biến cài đặt theo `setting_key` (`204 No Content`) |

---

### 3.1. Lấy danh sách biến cài đặt (`GET /api/v1/site-settings/`)

- **Xác thực:** Bắt buộc `Bearer Token` (`ROLE_ADMIN`).
- **Query Parameters:**
  - `setting_type` (string, optional): Lọc theo loại biến (vd: `BOOLEAN`, `STRING`).
  - `search` (string, optional): Tìm kiếm gần đúng (`ILIKE`) theo `setting_key` hoặc `description`.
  - `skip` (integer, default `0`, min `0`).
  - `limit` (integer, default `100`, min `1`, max `500`).
- **Phản hồi thành công (`200 OK`):**
  ```json
  [
    {
      "id": 1,
      "setting_key": "showTopUtilityBar",
      "setting_value": "true",
      "setting_type": "BOOLEAN",
      "description": "Bật / tắt thanh thông báo tiện ích trên cùng",
      "updated_at": "2026-12-02T01:30:00Z"
    },
    {
      "id": 2,
      "setting_key": "store_name",
      "setting_value": "HMONG.MALL - Sàn Thời Trang & Thủ Công Hmong",
      "setting_type": "STRING",
      "description": "Tên hiển thị chính thức của cửa hàng",
      "updated_at": "2026-12-02T01:31:00Z"
    }
  ]
  ```

---

### 3.2. Xem chi tiết theo ID hoặc `setting_key`

- **`GET /api/v1/site-settings/{setting_id}`**
- **`GET /api/v1/site-settings/key/{setting_key}`**
- **Phản hồi thành công (`200 OK`):** Đối tượng `SiteSettingResponse`.
- **Lỗi:** `404 Not Found` (`SETTING_NOT_FOUND`) nếu không tìm thấy.

---

### 3.3. Thêm mới biến cài đặt (`POST /api/v1/site-settings/`)

- **Xác thực:** Bắt buộc `Bearer Token` (`ROLE_ADMIN`).
- **Request Body (`SiteSettingCreatePayload`):**
  ```json
  {
    "setting_key": "showVoucherStrip",
    "setting_value": "true",
    "setting_type": "BOOLEAN",
    "description": "Hiển thị khối Kho Mã Giảm Giá trên trang chủ"
  }
  ```
- **Lưu ý validate:**
  - `setting_key` được tự động `.strip()`, không được rỗng và tối đa 100 ký tự (nếu rỗng trả về `422 VALIDATION_ERROR`).
  - `setting_type` tối đa 30 ký tự; nếu bỏ trống mặc định là `"STRING"`.
- **Phản hồi thành công (`201 Created`):** Trả về đối tượng `SiteSettingResponse` vừa tạo.
- **Lỗi trùng khóa:** `409 Conflict` (`SETTING_KEY_ALREADY_EXISTS`) nếu `setting_key` đã tồn tại.

---

### 3.4. Cập nhật biến cài đặt (`PUT` / `PATCH`)

- **`PUT /api/v1/site-settings/{setting_id}`** (cập nhật theo ID)
- **`PATCH /api/v1/site-settings/{setting_id}`** (cập nhật một phần theo ID)
- **`PUT /api/v1/site-settings/key/{setting_key}`** (cập nhật nhanh theo key)
- **Request Body (`SiteSettingUpdatePayload`):** Chỉ truyền các trường cần thay đổi (Backend sử dụng `exclude_unset=True`).
  ```json
  {
    "setting_value": "false",
    "description": "Tạm ẩn khối VoucherStrip"
  }
  ```
- **Phản hồi thành công (`200 OK`):** Trả về đối tượng `SiteSettingResponse` sau khi cập nhật `updated_at`.
- **Lỗi:**
  - `404 Not Found` (`SETTING_NOT_FOUND`) nếu bản ghi không tồn tại.
  - `409 Conflict` (`SETTING_KEY_ALREADY_EXISTS`) nếu đổi `setting_key` sang khóa đã thuộc về bản ghi khác.

---

### 3.5. Xóa biến cài đặt (`DELETE`)

- **`DELETE /api/v1/site-settings/{setting_id}`**
- **`DELETE /api/v1/site-settings/key/{setting_key}`**
- **Phản hồi thành công:** `204 No Content`.
- **Lỗi:** `404 Not Found` (`SETTING_NOT_FOUND`) nếu không tìm thấy bản ghi.

---

## ⚠️ 4. Bảng Mã Lỗi Riêng Của Module

| Mã lỗi (`error_code`) | HTTP Status | Ý nghĩa | Gợi ý xử lý trên Frontend |
| :--- | :---: | :--- | :--- |
| `SETTING_NOT_FOUND` | `404` | Không tìm thấy biến cài đặt theo `id` hoặc `setting_key` | Refresh lại danh sách settings hoặc báo không tồn tại |
| `SETTING_KEY_ALREADY_EXISTS` | `409` | `setting_key` đã tồn tại trong bảng `site_settings` | Hiển thị lỗi tại ô input `setting_key` hoặc chuyển sang gọi API cập nhật |
| `TOKEN_MISSING` | `401` | Chưa gửi Authorization Bearer Token | Chuyển hướng sang `/login` |
| `INSUFFICIENT_ROLE` | `403` | Tài khoản không có quyền `ROLE_ADMIN` | Hiển thị thông báo "Chỉ Quản trị viên mới được phép truy cập" |
| `VALIDATION_ERROR` | `422` | Dữ liệu đầu vào không hợp lệ (vd: `setting_key` rỗng hoặc vượt 100 ký tự) | Hiển thị chi tiết lỗi theo mảng `details` |

---

## 💻 5. Code Mẫu Tích Hợp Frontend (`services/site-settings.service.ts`)

Sử dụng `apiClient` sẵn có tại `@/lib/api-client` (tự động đính kèm Bearer Token và Silent Refresh):

```typescript
import { apiClient } from "@/lib/api-client";
import type {
  SiteSettingCreatePayload,
  SiteSettingQueryParams,
  SiteSettingResponse,
  SiteSettingUpdatePayload,
} from "@/types/site-settings";

export const siteSettingsService = {
  /**
   * [Admin Only] Lấy danh sách tất cả biến cài đặt
   */
  async getAll(params?: SiteSettingQueryParams): Promise<SiteSettingResponse[]> {
    const res = await apiClient.get<SiteSettingResponse[]>("/site-settings/", {
      params: {
        setting_type: params?.setting_type || undefined,
        search: params?.search?.trim() || undefined,
        skip: params?.skip ?? 0,
        limit: params?.limit ?? 100,
      },
    });
    return res.data || [];
  },

  /**
   * [Admin Only] Lấy chi tiết biến cài đặt theo ID
   */
  async getById(settingId: number): Promise<SiteSettingResponse> {
    const res = await apiClient.get<SiteSettingResponse>(`/site-settings/${settingId}`);
    return res.data;
  },

  /**
   * [Admin Only] Lấy chi tiết biến cài đặt theo setting_key
   */
  async getByKey(settingKey: string): Promise<SiteSettingResponse> {
    const res = await apiClient.get<SiteSettingResponse>(
      `/site-settings/key/${encodeURIComponent(settingKey)}`
    );
    return res.data;
  },

  /**
   * [Admin Only] Thêm mới biến cài đặt
   */
  async create(payload: SiteSettingCreatePayload): Promise<SiteSettingResponse> {
    const res = await apiClient.post<SiteSettingResponse>("/site-settings/", payload);
    return res.data;
  },

  /**
   * [Admin Only] Cập nhật biến cài đặt theo ID
   */
  async updateById(
    settingId: number,
    payload: SiteSettingUpdatePayload
  ): Promise<SiteSettingResponse> {
    const res = await apiClient.put<SiteSettingResponse>(
      `/site-settings/${settingId}`,
      payload
    );
    return res.data;
  },

  /**
   * [Admin Only] Cập nhật biến cài đặt theo setting_key
   */
  async updateByKey(
    settingKey: string,
    payload: SiteSettingUpdatePayload
  ): Promise<SiteSettingResponse> {
    const res = await apiClient.put<SiteSettingResponse>(
      `/site-settings/key/${encodeURIComponent(settingKey)}`,
      payload
    );
    return res.data;
  },

  /**
   * [Admin Only] Xóa biến cài đặt theo ID
   */
  async deleteById(settingId: number): Promise<void> {
    await apiClient.delete(`/site-settings/${settingId}`);
  },

  /**
   * [Admin Only] Xóa biến cài đặt theo setting_key
   */
  async deleteByKey(settingKey: string): Promise<void> {
    await apiClient.delete(`/site-settings/key/${encodeURIComponent(settingKey)}`);
  },
};
```

### Helper chuyển đổi giá trị trên FE

```typescript
export function parseSettingBoolean(value: string | null | undefined, fallback = false): boolean {
  if (value === null || value === undefined) return fallback;
  return value.trim().toLowerCase() === "true";
}

export function parseSettingNumber(value: string | null | undefined, fallback = 0): number {
  if (value === null || value === undefined) return fallback;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

export function parseSettingJson<T>(value: string | null | undefined, fallback: T): T {
  if (!value) return fallback;
  try {
    return JSON.parse(value) as T;
  } catch {
    return fallback;
  }
}
```

---

## 🧩 6. Gợi Ý Màn Hình & Luồng Tích Hợp FE (`/dashboard_control/settings`)

1. **Kiểm tra quyền trước khi render/fetch:**
   - Kiểm tra `user?.roles.includes("ROLE_ADMIN")` từ `auth-context`. Nếu không phải Admin, hiển thị thông báo không có quyền truy cập thay vì gọi API gây lỗi `403`.
2. **Quản lý danh sách biến cài đặt động (CRUD Table / Form):**
   - **Danh sách & Lọc:** Ô tìm kiếm (`search`) + dropdown lọc theo `setting_type` (`ALL`, `STRING`, `BOOLEAN`, `NUMBER`, `JSON`, `TEXT`).
   - **Thêm mới:** Modal/Form nhập `setting_key`, chọn `setting_type`, nhập `setting_value` (render switch nếu `BOOLEAN`, textarea nếu `TEXT`/`JSON`, input number nếu `NUMBER`), và `description`.
   - **Sửa nhanh / Sửa chi tiết:** Gọi `PUT /api/v1/site-settings/{id}` (hoặc `PUT /key/{setting_key}` cho các toggle cố định như `showTopUtilityBar`, `showTrustBadgesStrip`, `showVoucherStrip`).
   - **Xóa:** Xác nhận trước khi gọi `DELETE /api/v1/site-settings/{id}` vì thao tác này xóa vĩnh viễn khỏi bảng `site_settings`.
3. **Storefront tự động đồng bộ:**
   - `SettingsProvider` gọi `GET /api/v1/site-settings/public` để nạp cấu hình từ DB và lắng nghe `BroadcastChannel` / `storage` / `focus` để tự động làm mới khi Admin bấm **Apply Setting**.
