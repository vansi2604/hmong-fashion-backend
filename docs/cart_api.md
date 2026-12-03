# Tài Liệu API Module Giỏ Hàng (Cart Module API Specification)

> **Mục đích tài liệu:** Tài liệu này đặc tả chi tiết các bảng dữ liệu `carts`, `cart_items`, `order_items` và toàn bộ API module Giỏ hàng (`/api/v1/cart`), giúp Frontend (Next.js / React) hoặc AI Assistant xây dựng luồng lưu trữ giỏ hàng bền vững trong Database, gộp giỏ hàng khi đăng nhập và đặt hàng trực tiếp từ giỏ.  
> **Thiết kế tính năng & UI/UX Frontend:** Xem chi tiết tại [FE_CART_REQUIREMENTS.md](FE_CART_REQUIREMENTS.md).

---

## 📌 Hướng dẫn dành cho AI & Lập trình viên Frontend (FE Context)

1. **Base URL:** `http://127.0.0.1:8000/api/v1/cart`
2. **Cơ chế nhận diện giỏ hàng (Account & Guest):**
   - **Khách hàng đã đăng nhập:** Gửi `Authorization: Bearer <access_token>`. Giỏ hàng gắn cố định theo `user_id` trong DB nên truy cập lại trên bất kỳ thiết bị nào vẫn giữ nguyên sản phẩm.
   - **Khách vãng lai (chưa đăng nhập):** Gửi header `X-Cart-Token: <guest_token>`.
     - Nếu gọi `POST /api/v1/cart/items` lần đầu mà chưa có `X-Cart-Token`, Backend tự động sinh `guest_token` (UUID hex) và trả về trong cả JSON (`guest_token`) lẫn response header `X-Cart-Token` (đã mở CORS `expose_headers`). FE lưu token này vào `localStorage` để dùng cho các lần truy cập sau.
     - Nếu gọi `GET /api/v1/cart/` (hoặc `PATCH`/`DELETE`/`POST /checkout`) mà không có cả Bearer Token lẫn `X-Cart-Token`, Backend trả về `401 Unauthorized` (`CART_IDENTITY_REQUIRED`).
3. **Đồng bộ sau khi đăng nhập:**
   - Ngay sau khi đăng nhập/đăng ký thành công, FE gọi `POST /api/v1/cart/merge` (gửi kèm `guest_token` hoặc danh sách `items` tạm) để gộp toàn bộ giỏ hàng tạm vào giỏ của tài khoản rồi xóa `guest_token` ở local.
4. **Kiểm tra khả dụng theo thời gian thực:**
   - Giá sản phẩm không lưu cứng trong giỏ mà lấy động từ bảng `products`.
   - Khi sản phẩm bị Admin xóa mềm (`is_active = false`) hoặc giảm tồn kho (`stock < quantity`), `GET /api/v1/cart/` vẫn giữ dòng sản phẩm đó kèm cờ `is_available: false` và `unavailable_reason` để UI hiển thị cảnh báo; bước `checkout` sẽ tự động chặn cho đến khi khách điều chỉnh/xóa.

---

## 🗄️ 1. Cấu Trúc Bảng Dữ Liệu (`carts`, `cart_items`, `order_items`)

### 1.1. Bảng `carts`
| Cột | Kiểu dữ liệu | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `PRIMARY KEY` | ID tự tăng của giỏ hàng |
| `user_id` | `INTEGER` | `FOREIGN KEY (users.id) ON DELETE CASCADE`, `UNIQUE NULL` | ID tài khoản sở hữu giỏ hàng |
| `guest_token` | `VARCHAR(64)` | `UNIQUE NULL`, `INDEX` | Mã giỏ hàng cho khách chưa đăng nhập |
| `created_at` | `DATETIME` | `NOT NULL` | Thời điểm tạo (UTC) |
| `updated_at` | `DATETIME` | `NOT NULL` | Thời điểm cập nhật gần nhất (UTC) |

### 1.2. Bảng `cart_items`
| Cột | Kiểu dữ liệu | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `PRIMARY KEY` | ID tự tăng của dòng giỏ hàng |
| `cart_id` | `INTEGER` | `FOREIGN KEY (carts.id) ON DELETE CASCADE`, `NOT NULL` | Thuộc giỏ hàng nào |
| `product_id` | `INTEGER` | `FOREIGN KEY (products.id) ON DELETE CASCADE`, `NOT NULL` | Sản phẩm trong giỏ |
| `size` | `VARCHAR(50)` | `NOT NULL` (default `""`) | Kích cỡ / phân loại (chuẩn hóa `""` khi trống) |
| `quantity` | `INTEGER` | `NOT NULL` (default `1`) | Số lượng sản phẩm |
| `created_at` | `DATETIME` | `NOT NULL` | Thời điểm thêm |
| `updated_at` | `DATETIME` | `NOT NULL` | Thời điểm cập nhật |
| *Unique Constraint* | `uq_cart_product_size` | `UNIQUE (cart_id, product_id, size)` | Tránh trùng dòng; thêm lại cùng sản phẩm + size sẽ cộng dồn `quantity` |

### 1.3. Bảng `order_items` (tạo khi Checkout từ giỏ hàng)
| Cột | Kiểu dữ liệu | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `PRIMARY KEY` | ID chi tiết đơn |
| `order_id` | `INTEGER` | `FOREIGN KEY (orders.id) ON DELETE CASCADE`, `NOT NULL` | Thuộc đơn hàng `orders.id` |
| `product_id` | `INTEGER` | `FOREIGN KEY (products.id) ON DELETE SET NULL`, `NULL` | ID sản phẩm gốc (giữ lại lịch sử nếu sản phẩm bị xóa) |
| `product_name` | `VARCHAR(200)` | `NOT NULL` | Tên sản phẩm tại thời điểm đặt |
| `product_slug` | `VARCHAR(220)` | `NULL` | Slug sản phẩm |
| `size` | `VARCHAR(50)` | `NULL` | Kích cỡ đã đặt |
| `quantity` | `INTEGER` | `NOT NULL` | Số lượng đã đặt |
| `unit_price` | `FLOAT` | `NOT NULL` | Đơn giá tại thời điểm đặt |
| `subtotal` | `FLOAT` | `NOT NULL` | Thành tiền (`unit_price * quantity`) |

---

## 📐 2. Hệ Thống Kiểu Dữ Liệu TypeScript (TypeScript Interfaces)

Có thể đặt vào `types/cart.ts`:

```typescript
export interface CartProductSummary {
  id: number;
  name: string;
  slug: string;
  price: number;
  rental_price_per_day: number;
  stock: number;
  category: string | null;
  primary_image_url: string | null;
  is_active: boolean;
}

export interface CartItemResponse {
  id: number;
  cart_id: number;
  product_id: number;
  size: string | null;
  quantity: number;
  unit_price: number;
  subtotal: number;
  is_available: boolean;
  unavailable_reason: string | null;
  product: CartProductSummary;
  created_at: string;
  updated_at: string;
}

export interface CartResponse {
  id: number;
  user_id: number | null;
  guest_token: string | null;
  items: CartItemResponse[];
  total_items: number;
  distinct_items: number;
  subtotal: number;
  has_unavailable_items: boolean;
  created_at: string;
  updated_at: string;
}

export interface CartItemCreatePayload {
  product_id: number;
  quantity?: number; // 1 - 99, mặc định 1
  size?: string | null;
}

export interface CartItemUpdatePayload {
  quantity?: number; // 1 - 99
  size?: string | null;
}

export interface CartMergePayload {
  guest_token?: string | null;
  items?: CartItemCreatePayload[];
}

export interface CartCheckoutPayload {
  customer_name?: string;
  customer_phone?: string;
  shipping_address?: string;
  payment_method?: "COD" | "BANK_TRANSFER" | "VNPAY";
  notes?: string;
  item_ids?: number[]; // Bỏ trống để đặt toàn bộ giỏ hàng
}
```

---

## 🚀 3. Danh Sách Chi Tiết Các Endpoint (`/api/v1/cart`)

| Method | Endpoint | Quyền / Định danh | Mục đích |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/cart/` | Token hoặc `X-Cart-Token` | Lấy giỏ hàng hiện tại kèm trạng thái tồn kho & tạm tính |
| `POST` | `/api/v1/cart/items` | Token / `X-Cart-Token` / Guest mới | Thêm sản phẩm vào giỏ (cộng dồn nếu trùng `product_id` + `size`) |
| `PATCH` | `/api/v1/cart/items/{item_id}` | Token hoặc `X-Cart-Token` | Cập nhật `quantity` hoặc `size` (tự gộp nếu trùng size sẵn có) |
| `DELETE` | `/api/v1/cart/items/{item_id}` | Token hoặc `X-Cart-Token` | Xóa một sản phẩm khỏi giỏ |
| `DELETE` | `/api/v1/cart/` | Token hoặc `X-Cart-Token` | Xóa toàn bộ sản phẩm trong giỏ |
| `POST` | `/api/v1/cart/merge` | Bắt buộc Bearer Token | Gộp giỏ khách vãng lai (`guest_token` / `items`) vào tài khoản |
| `POST` | `/api/v1/cart/checkout` | Token hoặc `X-Cart-Token` | Đặt hàng từ giỏ (`BUY`), trừ `stock`, tạo `orders` + `order_items` |

---

### 3.1. Lấy giỏ hàng hiện tại (`GET /api/v1/cart/`)

- **Headers:** `Authorization: Bearer <access_token>` **hoặc** `X-Cart-Token: <guest_token>`.
- **Phản hồi thành công (`200 OK`):**
```json
{
  "id": 1,
  "user_id": 5,
  "guest_token": null,
  "items": [
    {
      "id": 10,
      "cart_id": 1,
      "product_id": 3,
      "size": "L",
      "quantity": 2,
      "unit_price": 1500000.0,
      "subtotal": 3000000.0,
      "is_available": true,
      "unavailable_reason": null,
      "product": {
        "id": 3,
        "name": "Áo Khoác Chàm Thêu Tay",
        "slug": "ao-khoac-cham-theu-tay",
        "price": 1500000.0,
        "rental_price_per_day": 150000.0,
        "stock": 5,
        "category": "TRADITIONAL",
        "primary_image_url": "/uploads/products/originals/sample.jpg",
        "is_active": true
      },
      "created_at": "2026-12-03T02:10:00",
      "updated_at": "2026-12-03T02:10:00"
    }
  ],
  "total_items": 2,
  "distinct_items": 1,
  "subtotal": 3000000.0,
  "has_unavailable_items": false,
  "created_at": "2026-12-03T02:10:00",
  "updated_at": "2026-12-03T02:10:00"
}
```
- **Lỗi:** `401 Unauthorized` (`CART_IDENTITY_REQUIRED`) nếu thiếu cả Bearer Token và `X-Cart-Token`.

---

### 3.2. Thêm sản phẩm vào giỏ (`POST /api/v1/cart/items`)

- **Request Body (`CartItemCreatePayload`):**
```json
{
  "product_id": 3,
  "quantity": 1,
  "size": "L"
}
```
- **Phản hồi thành công (`201 Created`):** Trả về `CartResponse` mới nhất. Nếu là khách vãng lai chưa có token, response header trả thêm `X-Cart-Token` và trường `guest_token` trong JSON.
- **Lỗi thường gặp:**
  - `404 Not Found` (`PRODUCT_NOT_FOUND`): Không tìm thấy sản phẩm.
  - `400 Bad Request` (`PRODUCT_INACTIVE`): Sản phẩm đã bị tạm ẩn / ngừng kinh doanh (`is_active = false`).
  - `400 Bad Request` (`PRODUCT_OUT_OF_STOCK`): Tồn kho bằng `0`.
  - `400 Bad Request` (`INSUFFICIENT_STOCK`): Tổng số lượng sau khi cộng dồn vượt quá `product.stock`.

---

### 3.3. Cập nhật số lượng / size (`PATCH /api/v1/cart/items/{item_id}`)

- **Request Body (`CartItemUpdatePayload`):**
```json
{
  "quantity": 3,
  "size": "XL"
}
```
- **Nghiệp vụ:** Nếu đổi `size` trùng với một dòng khác của cùng `product_id` trong cùng giỏ hàng, hệ thống tự gộp số lượng hai dòng lại (vẫn kiểm tra `stock`).
- **Phản hồi:** `200 OK` (`CartResponse`) hoặc `404 Not Found` (`CART_ITEM_NOT_FOUND`).

---

### 3.4. Xóa 1 sản phẩm (`DELETE /api/v1/cart/items/{item_id}`) & Xóa toàn bộ (`DELETE /api/v1/cart/`)

- **Phản hồi thành công (`200 OK`):** Trả về `CartResponse` đã cập nhật.
- **Lỗi:** `404 Not Found` (`CART_ITEM_NOT_FOUND`) nếu `item_id` không tồn tại hoặc không thuộc giỏ của người gọi.

---

### 3.5. Gộp giỏ hàng tạm khi đăng nhập (`POST /api/v1/cart/merge`)

- **Xác thực:** Bắt buộc `Authorization: Bearer <access_token>`.
- **Request Body (`CartMergePayload`):**
```json
{
  "guest_token": "8d1c7f902a...",
  "items": [
    { "product_id": 4, "quantity": 1, "size": "M" }
  ]
}
```
- **Nghiệp vụ:** Gộp các sản phẩm từ `guest_token` (DB, hoặc từ header `X-Cart-Token`) và mảng `items` (từ `localStorage`) vào giỏ của `current_user`, tự giới hạn theo tồn kho hiện tại (bỏ qua mục đã hết hàng/ngừng bán để không làm gián đoạn đăng nhập) và xóa giỏ khách vãng lai cũ.
- **Phản hồi (`200 OK`):** `CartResponse` của tài khoản sau khi gộp.

---

### 3.6. Đặt hàng từ giỏ hàng (`POST /api/v1/cart/checkout`)

- **Request Body (`CartCheckoutPayload`):**
```json
{
  "customer_name": "Sùng A Páo",
  "customer_phone": "0987654321",
  "shipping_address": "Bản Tả Van, Sa Pa, Lào Cai",
  "payment_method": "COD",
  "notes": "Giao giờ hành chính",
  "item_ids": [10]
}
```
> *Lưu ý:* Nếu đã đăng nhập và bỏ trống `customer_name`, `customer_phone`, `shipping_address`, server tự lấy từ hồ sơ tài khoản. Nếu bỏ trống `item_ids`, hệ thống đặt toàn bộ giỏ hàng; nếu truyền `item_ids`, chỉ đặt và xóa các mục đã chọn, các mục còn lại vẫn giữ nguyên trong giỏ.
- **Phản hồi thành công (`201 Created`):** Trả về `OrderResponse` (`order_type: "BUY"`, `total_amount` do server tự tính, kèm mảng `items: OrderItemResponse[]`).
- **Lỗi thường gặp:** `CART_EMPTY`, `CART_ITEM_NOT_FOUND`, `MISSING_CONTACT_INFO`, `INVALID_PAYMENT_METHOD`, `PRODUCT_INACTIVE`, `PRODUCT_OUT_OF_STOCK`, `INSUFFICIENT_STOCK`.

---

## 💻 4. Code Mẫu Service Frontend (`services/cart.service.ts`)

```typescript
import axios from "axios";
import type {
  CartCheckoutPayload,
  CartItemCreatePayload,
  CartItemUpdatePayload,
  CartMergePayload,
  CartResponse,
} from "@/types/cart";
import type { OrderResponse } from "@/types/order";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000/api/v1";
const GUEST_TOKEN_KEY = "hmong_cart_token";

function getCartHeaders(): Record<string, string> {
  const headers: Record<string, string> = {};
  if (typeof window !== "undefined") {
    const accessToken = localStorage.getItem("access_token");
    const guestToken = localStorage.getItem(GUEST_TOKEN_KEY);
    if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
    else if (guestToken) headers["X-Cart-Token"] = guestToken;
  }
  return headers;
}

function persistGuestToken(cart: CartResponse): void {
  if (typeof window !== "undefined" && cart.guest_token) {
    localStorage.setItem(GUEST_TOKEN_KEY, cart.guest_token);
  }
}

export const cartService = {
  async getCart(): Promise<CartResponse> {
    const res = await axios.get<CartResponse>(`${API_BASE_URL}/cart/`, {
      headers: getCartHeaders(),
    });
    persistGuestToken(res.data);
    return res.data;
  },

  async addItem(payload: CartItemCreatePayload): Promise<CartResponse> {
    const res = await axios.post<CartResponse>(`${API_BASE_URL}/cart/items`, payload, {
      headers: getCartHeaders(),
    });
    persistGuestToken(res.data);
    return res.data;
  },

  async updateItem(itemId: number, payload: CartItemUpdatePayload): Promise<CartResponse> {
    const res = await axios.patch<CartResponse>(`${API_BASE_URL}/cart/items/${itemId}`, payload, {
      headers: getCartHeaders(),
    });
    return res.data;
  },

  async removeItem(itemId: number): Promise<CartResponse> {
    const res = await axios.delete<CartResponse>(`${API_BASE_URL}/cart/items/${itemId}`, {
      headers: getCartHeaders(),
    });
    return res.data;
  },

  async clearCart(): Promise<CartResponse> {
    const res = await axios.delete<CartResponse>(`${API_BASE_URL}/cart/`, {
      headers: getCartHeaders(),
    });
    return res.data;
  },

  async mergeAfterLogin(payload: CartMergePayload = {}): Promise<CartResponse> {
    const guestToken =
      typeof window !== "undefined" ? localStorage.getItem(GUEST_TOKEN_KEY) : null;
    const res = await axios.post<CartResponse>(
      `${API_BASE_URL}/cart/merge`,
      { ...payload, guest_token: payload.guest_token ?? guestToken },
      { headers: getCartHeaders() }
    );
    if (typeof window !== "undefined") {
      localStorage.removeItem(GUEST_TOKEN_KEY);
    }
    return res.data;
  },

  async checkout(payload: CartCheckoutPayload): Promise<OrderResponse> {
    const res = await axios.post<OrderResponse>(`${API_BASE_URL}/cart/checkout`, payload, {
      headers: getCartHeaders(),
    });
    return res.data;
  },
};
```
