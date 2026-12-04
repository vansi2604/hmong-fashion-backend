# Tài Liệu API Module Sản Phẩm & Phụ Kiện (Products Module API Specification)

> **Mục đích tài liệu:** Tài liệu này được biên soạn chuẩn hóa để cung cấp trực tiếp cho **AI (LLM / Copilot / Cursor / Claude / ChatGPT)** hoặc lập trình viên Frontend (FE) đọc hiểu và sinh mã nguồn giao diện: Trang danh mục sản phẩm (Catalog / Shop), Trang chi tiết sản phẩm (Product Detail), Tìm kiếm & Lọc, và Bảng điều khiển quản trị sản phẩm (Admin / Staff CRUD).

---

## 📌 Hướng dẫn dành cho AI Lập trình Frontend (AI Prompting Context)

1. **Base URL:** `http://127.0.0.1:8000/api/v1/products`
2. **Quyền truy cập:**
   - **Khách mua hàng / Vãng lai (Public):** Xem danh sách sản phẩm, lọc theo danh mục, tìm kiếm và xem chi tiết sản phẩm (Không cần đăng nhập / không cần token).
   - **Quản trị viên & Nhân viên (`ROLE_ADMIN`, `ROLE_STAFF`):** Tạo mới, chỉnh sửa, xóa sản phẩm.
   - **Chỉ Quản trị viên (`ROLE_ADMIN`):** Xóa vĩnh viễn (Hard delete).
3. **Hiển thị hình ảnh sản phẩm:**
   - Ảnh đại diện chính: nằm ở trường `primary_image_url`. Nếu trường này là đường dẫn tương đối (ví dụ `uploads/products/...`), FE cần nối với host backend: `http://127.0.0.1:8000/uploads/...`
   - Bộ sưu tập ảnh phụ (Gallery): nằm trong mảng `images: ProductImageResponse[]`.
4. **Phân tách 3 hình thức cung cấp qua danh mục hệ thống (`SERVICE_TYPE`):**
   - Hệ thống seed sẵn 3 danh mục con được bảo vệ (`is_system = true`, không thể xóa, ẩn hoặc đổi `code`/`slug`):
     - `FOR_SALE` (*Sản phẩm bán sẵn*): Chỉ bán đứt (`is_for_sale = true`, `is_for_rent = false`). Không thể thuê dù `rental_price_per_day > 0`.
     - `FOR_RENT` (*Trang phục cho thuê*): Hỗ trợ cả cho thuê theo ngày (`is_for_rent = true`) **lẫn** thêm vào giỏ hàng mua đứt bình thường (`is_for_sale = true` khi `price > 0` và còn tồn kho khả dụng).
     - `CUSTOM_TAILOR` (*May đo theo yêu cầu*): Nhận may theo số đo & thanh toán trước (`is_for_tailor = true`). Nếu không gắn thêm `FOR_SALE`/`FOR_RENT`, `is_for_sale = false` (chỉ đặt qua `/api/v1/tailors`).
   - Không thể gắn đồng thời `FOR_SALE` và `FOR_RENT` trên cùng 1 sản phẩm (`400 CONFLICTING_SERVICE_CATEGORIES`).
   - Backend kiểm tra giá nhất quán: `FOR_RENT` cần `rental_price_per_day > 0` (`RENTAL_PRICE_REQUIRED`); `FOR_SALE` cần `price > 0` (`SALE_PRICE_REQUIRED`); `CUSTOM_TAILOR` cần `price > 0` (`TAILOR_PRICE_REQUIRED`).

---

## 📐 1. Hệ Thống Kiểu Dữ Liệu TypeScript (TypeScript Interfaces)

Hãy copy trực tiếp các type/interface dưới đây vào `src/types/product.ts`:

```typescript
// ==============================================================================
// 1. DATA MODELS & ENTITIES
// ==============================================================================

export type ProductCategory =
  | "TRADITIONAL"  // Trang phục truyền thống các nhóm H'Mông (Đen, Hoa, Trắng, Đỏ...)
  | "MODERN"       // Trang phục cách tân phong cách H'Mông
  | "ACCESSORIES"  // Phụ kiện: vòng bạc, khuyên tai, xà tích, mũ, khăn...
  | "FABRICS";     // Vải lanh dệt thủ công, sáp ong, thổ cẩm

export interface ProductImage {
  id: number;
  media_id: number | null;
  image_url: string;           // URL ảnh (tuyệt đối hoặc tương đối /uploads/...)
  display_order: number;       // Thứ tự hiển thị trong bộ sưu tập (từ 0 trở đi)
  is_primary: boolean;         // Có phải ảnh chính không
}

export interface ProductCategoryBrief {
  id: number;
  name: string;
  slug: string;
  code: string | null;
  icon: string | null;
  is_primary?: boolean;
}

export interface ProductResponse {
  id: number;
  name: string;                // Tên sản phẩm (vd: "Trang phục Nữ H'Mông Hoa Sa Pa")
  slug: string | null;         // Slug URL thân thiện SEO (vd: "trang-phuc-nu-hmong-hoa-sa-pa")
  description: string | null;  // Mô tả chi tiết, chất liệu, hướng dẫn bảo quản
  price: number;               // Giá bán lẻ / giá may đo niêm yết (VNĐ)
  rental_price_per_day: number;// Giá cho thuê mỗi ngày (VNĐ/ngày). Bằng 0 nếu không cho thuê
  stock: number;               // Số lượng tồn kho sẵn có
  category: string | null;     // TRADITIONAL, MODERN, ACCESSORIES... (ưu tiên danh mục trang phục)
  primary_media_id: number | null;
  primary_image_url: string | null; // Ảnh đại diện hiển thị ở thẻ sản phẩm (Card)
  is_active: boolean;          // true: đang mở bán; false: tạm ẩn / hết hàng
  is_for_sale: boolean;        // true nếu thuộc FOR_SALE hoặc FOR_RENT và price > 0
  is_for_rent: boolean;        // true nếu thuộc FOR_RENT và rental_price_per_day > 0
  is_for_tailor: boolean;      // true nếu thuộc CUSTOM_TAILOR và price > 0
  created_at: string;          // ISO 8601 string
  images: ProductImage[];      // Danh sách ảnh chi tiết / bộ sưu tập
  categories?: ProductCategoryBrief[]; // Danh sách danh mục N-N đang gắn
}

// ==============================================================================
// 2. REQUEST PAYLOADS
// ==============================================================================

export interface ProductQueryParams {
  category?: string;           // Lọc theo slug, mã code hoặc ID danh mục
  category_id?: number;        // Lọc theo ID danh mục
  category_ids?: number[];     // Lọc thuộc một trong các ID danh mục
  include_children?: boolean;  // Mặc định true: lọc luôn sản phẩm thuộc danh mục con
  is_active?: boolean;         // Mặc định true; truyền false để xem sản phẩm đã xóa mềm (Admin/Staff)
  include_inactive?: boolean;  // Nếu true trả về cả active & inactive (Admin/Staff)
  search?: string;             // Tìm kiếm theo tên sản phẩm
  skip?: number;               // Phân trang (mặc định: 0)
  limit?: number;              // Số lượng bản ghi (mặc định: 50, min: 1, max: 100)
}

export interface ProductCreatePayload {
  name: string;                // Bắt buộc (2 - 200 ký tự)
  slug?: string;
  description?: string;
  price?: number;              // Mặc định: 0
  rental_price_per_day?: number;// Mặc định: 0
  stock?: number;              // Mặc định: 0
  category?: string;           // Mặc định: "TRADITIONAL"
  category_ids?: number[];     // Danh sách ID danh mục N-N (bao gồm FOR_SALE/FOR_RENT/CUSTOM_TAILOR)
  primary_category_id?: number; // Danh mục chính hiển thị trên card
  primary_media_id?: number;   // ID ảnh từ module media
  primary_image_url?: string;  // Hoặc URL ảnh trực tiếp
  image_media_ids?: number[];  // Mảng ID các ảnh phụ từ module /media
}

export interface ProductUpdatePayload {
  name?: string;
  slug?: string;
  description?: string;
  price?: number;
  rental_price_per_day?: number;
  stock?: number;
  category?: string;
  category_ids?: number[];
  primary_category_id?: number;
  primary_media_id?: number;
  primary_image_url?: string;
  is_active?: boolean;
}
```

---

## 🚀 2. Danh Sách Các Endpoint Module Products (`/api/v1/products`)

| Method | Endpoint | Quyền hạn | Mục đích sử dụng trên Frontend |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/products/` | Public | Xem danh sách sản phẩm, lọc theo danh mục, tìm kiếm và phân trang |
| `GET` | `/api/v1/products/{product_id}` | Public | Xem chi tiết 1 sản phẩm (kèm giá bán, giá thuê và bộ ảnh) |
| `POST` | `/api/v1/products/` | Admin / Staff | Tạo mới sản phẩm hoặc phụ kiện |
| `PUT` | `/api/v1/products/{product_id}` | Admin / Staff | Cập nhật thông tin chi tiết sản phẩm |
| `DELETE` | `/api/v1/products/{product_id}` | Admin / Staff | Xóa mềm sản phẩm (`is_active = false`, ẩn khỏi danh sách hiển thị) |
| `POST` | `/api/v1/products/{product_id}/restore` | Admin / Staff | Khôi phục sản phẩm đã xóa mềm (`is_active = true`) |
| `DELETE` | `/api/v1/products/{product_id}/hard` | Chỉ Admin | Xóa vĩnh viễn sản phẩm khỏi Database (trả 409 nếu có lịch thuê hoạt động) |

---

### 2.1. Lấy danh sách sản phẩm (`GET /api/v1/products/`)

- **Xác thực:** Public khi xem sản phẩm đang mở bán (`is_active=true`). Bắt buộc Bearer Token `ROLE_ADMIN` hoặc `ROLE_STAFF` nếu truyền `is_active=false` hoặc `include_inactive=true` (trả `401 TOKEN_MISSING` hoặc `403 INSUFFICIENT_ROLE` nếu không đủ quyền).
- **Query Parameters:**
  - `category` (string, optional): Lọc theo slug, mã code hoặc ID danh mục (`TRADITIONAL`, `MODERN`, `ACCESSORIES`...).
  - `category_id` / `category_ids` / `include_children`: Lọc theo danh mục N-N.
  - `is_active` (boolean, default: `true`): Truyền `false` để xem các sản phẩm đã xóa mềm (`ROLE_ADMIN` / `ROLE_STAFF`).
  - `include_inactive` (boolean, default: `false`): Truyền `true` để lấy cả đang mở bán và đã xóa mềm (`ROLE_ADMIN` / `ROLE_STAFF`).
  - `search` (string, optional): Tìm kiếm gần đúng theo tên sản phẩm.
  - `skip` (integer, default: 0): Vị trí bắt đầu.
  - `limit` (integer, default: 50, max: 100): Số lượng sản phẩm mỗi trang.
- **Phản hồi thành công (HTTP 200 OK):** Mảng các `ProductResponse`.

#### Ví dụ JSON Response:
```json
[
  {
    "id": 1,
    "name": "Trang Phục Nữ H'Mông Hoa Sa Pa Cao Cấp",
    "slug": "trang-phuc-nu-hmong-hoa-sa-pa-cao-cap",
    "description": "Váy thêu tay thủ công tinh xảo, chất vải lanh nhuộm chàm truyền thống kết hợp phụ kiện bạc đính kèm.",
    "price": 2800000.0,
    "rental_price_per_day": 350000.0,
    "stock": 10,
    "category": "TRADITIONAL",
    "primary_media_id": 15,
    "primary_image_url": "uploads/products/originals/hmong_hoa_thumb.jpg",
    "is_active": true,
    "created_at": "2026-11-13T07:15:00Z",
    "images": [
      {
        "id": 1,
        "media_id": 15,
        "image_url": "uploads/products/originals/hmong_hoa_thumb.jpg",
        "display_order": 0,
        "is_primary": true
      },
      {
        "id": 2,
        "media_id": 16,
        "image_url": "uploads/products/originals/hmong_hoa_detail_1.jpg",
        "display_order": 1,
        "is_primary": false
      }
    ]
  }
]
```

---

### 2.2. Xem chi tiết sản phẩm (`GET /api/v1/products/{product_id}`)

- **Xác thực:** Public.
- **Path Parameters:** `product_id` (integer) - ID của sản phẩm.
- **Phản hồi thành công (HTTP 200 OK):** Trả về đối tượng `ProductResponse`.
- **Lỗi:** `404 Not Found` (`PRODUCT_NOT_FOUND`) nếu ID không tồn tại.

---

### 2.3. Tạo mới sản phẩm (`POST /api/v1/products/`)

- **Xác thực:** Bắt buộc (`Authorization: Bearer <access_token>`).
- **Yêu cầu vai trò:** `ROLE_ADMIN` hoặc `ROLE_STAFF`.
- **Request Body (`ProductCreatePayload`):**
  ```json
  {
    "name": "Vòng Cổ Bạc H'Mông Chạm Khắc Chim Phượng",
    "description": "Phụ kiện bạc thủ công truyền thống của nghệ nhân H'Mông Lào Cai",
    "price": 850000.0,
    "rental_price_per_day": 80000.0,
    "stock": 25,
    "category": "ACCESSORIES",
    "primary_media_id": 18,
    "primary_image_url": "uploads/products/originals/vong_bac_1.jpg",
    "image_media_ids": [18, 19, 20]
  }
  ```
- **Phản hồi thành công (HTTP 201 Created):** Đối tượng `ProductResponse` vừa tạo.

---

### 2.4. Cập nhật thông tin sản phẩm (`PUT /api/v1/products/{product_id}`)

- **Xác thực:** Bắt buộc (`Authorization: Bearer <access_token>`). Yêu cầu `ROLE_ADMIN` hoặc `ROLE_STAFF`.
- **Request Body (`ProductUpdatePayload`):** Chỉ cần truyền các trường muốn thay đổi.
  ```json
  {
    "price": 820000.0,
    "stock": 30,
    "is_active": true
  }
  ```
- **Phản hồi thành công (HTTP 200 OK):** Đối tượng `ProductResponse` đã cập nhật.

---

### 2.5. Xóa mềm sản phẩm (`DELETE /api/v1/products/{product_id}`)

- **Xác thực:** Bắt buộc (`ROLE_ADMIN` hoặc `ROLE_STAFF`).
- **Nghiệp vụ:** Chuyển `is_active = False` để sản phẩm không xuất hiện trên giao diện khách hàng nhưng vẫn lưu giữ dữ liệu cho lịch sử đơn hàng cũ.
- **Phản hồi:** `204 No Content`.

---

### 2.6. Khôi phục sản phẩm đã xóa mềm (`POST /api/v1/products/{product_id}/restore`)

- **Xác thực:** Bắt buộc (`ROLE_ADMIN` hoặc `ROLE_STAFF`).
- **Nghiệp vụ:** Chuyển `is_active = True` để sản phẩm mở bán trở lại.
- **Phản hồi thành công (HTTP 200 OK):** Đối tượng `ProductResponse` đã khôi phục.
- **Lỗi:** `404 Not Found` (`PRODUCT_NOT_FOUND`) nếu ID không tồn tại.

---

### 2.7. Xóa vĩnh viễn (`DELETE /api/v1/products/{product_id}/hard`)

- **Xác thực:** Bắt buộc (`ROLE_ADMIN` - Chỉ Quản trị viên tối cao).
- **Phản hồi:** `204 No Content`.
- **Lỗi:** `409 Conflict` (`PRODUCT_HAS_ACTIVE_RENTALS`) nếu sản phẩm đang có lịch thuê ở trạng thái `PENDING`, `CONFIRMED`, `ACTIVE` hoặc `PICKED_UP`.

---

## 💻 3. Code Mẫu Tích Hợp Frontend (Product Service & Helpers)

```typescript
import axios from "axios";
import { ProductCreatePayload, ProductQueryParams, ProductResponse, ProductUpdatePayload } from "@/types/product";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000/api/v1";
const STATIC_ASSET_BASE = process.env.NEXT_PUBLIC_STATIC_URL || "http://127.0.0.1:8000";

/**
 * Helper chuẩn hóa URL hình ảnh từ Backend
 */
export const resolveImageUrl = (imageUrl: string | null | undefined): string => {
  if (!imageUrl) return "/images/placeholder-product.png";
  if (imageUrl.startsWith("http://") || imageUrl.startsWith("https://")) {
    return imageUrl;
  }
  const cleanPath = imageUrl.startsWith("/") ? imageUrl : `/${imageUrl}`;
  return `${STATIC_ASSET_BASE}${cleanPath}`;
};

export const productService = {
  /**
   * Lấy danh sách sản phẩm công khai
   */
  getProducts: async (params?: ProductQueryParams): Promise<ProductResponse[]> => {
    const res = await axios.get<ProductResponse[]>(`${API_BASE_URL}/products/`, { params });
    return res.data;
  },

  /**
   * Xem chi tiết sản phẩm theo ID
   */
  getProductDetail: async (productId: number): Promise<ProductResponse> => {
    const res = await axios.get<ProductResponse>(`${API_BASE_URL}/products/${productId}`);
    return res.data;
  },

  /**
   * Tạo sản phẩm mới (Admin / Staff)
   */
  createProduct: async (payload: ProductCreatePayload, token: string): Promise<ProductResponse> => {
    const res = await axios.post<ProductResponse>(`${API_BASE_URL}/products/`, payload, {
      headers: { Authorization: `Bearer ${token}` },
    });
    return res.data;
  },

  /**
   * Cập nhật sản phẩm (Admin / Staff)
   */
  updateProduct: async (
    productId: number,
    payload: ProductUpdatePayload,
    token: string
  ): Promise<ProductResponse> => {
    const res = await axios.put<ProductResponse>(`${API_BASE_URL}/products/${productId}`, payload, {
      headers: { Authorization: `Bearer ${token}` },
    });
    return res.data;
  },

  /**
   * Xóa mềm sản phẩm (Admin / Staff)
   */
  deleteProduct: async (productId: number, token: string): Promise<void> => {
    await axios.delete(`${API_BASE_URL}/products/${productId}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
  },

  /**
   * Khôi phục sản phẩm đã xóa mềm (Admin / Staff)
   */
  restoreProduct: async (productId: number, token: string): Promise<ProductResponse> => {
    const res = await axios.post<ProductResponse>(
      `${API_BASE_URL}/products/${productId}/restore`,
      {},
      { headers: { Authorization: `Bearer ${token}` } }
    );
    return res.data;
  },
};
```
