# TÀI LIỆU ĐẶC TẢ THIẾT KẾ & TÍCH HỢP FRONTEND - MODULE GIỎ HÀNG (CART)
## CART PERSISTENCE, GUEST MERGE & CHECKOUT DESIGN SPECIFICATION FOR AI & FRONTEND DEVELOPER
**Dự án:** Hmong Fashion (H'Mông May)  
**Nền tảng Backend:** FastAPI + SQLAlchemy 2.0 (`/api/v1/cart`)  
**Nền tảng Frontend:** Next.js App Router (`hmong-fashion`)  
**Tài liệu API liên quan:** [cart_api.md](cart_api.md) | [order_api.md](order_api.md) | [system_api.md](system_api.md)

---

## 1. TỔNG QUAN & PHẠM VI NGHIỆP VỤ (CART OVERVIEW)

Module **Giỏ hàng (Cart)** phục vụ luồng **Mua đứt sản phẩm (`order_type = "BUY"`)** trên nền tảng H'Mông May với mục tiêu lưu trữ bền vững trong cơ sở dữ liệu thay vì chỉ giữ tạm trên client:

1. **Giỏ hàng bền vững hai chế độ (Hybrid Persistent Cart):**
   - **Tài khoản đã đăng nhập (`Bearer Token`):** Gắn cố định theo `user_id` trong bảng `carts`, đồng bộ tức thì trên mọi thiết bị.
   - **Khách vãng lai (`X-Cart-Token`):** Khi chưa đăng nhập, lần đầu gọi `POST /api/v1/cart/items` không kèm token, Backend tự sinh `guest_token` (UUID hex) và trả về qua cả JSON (`guest_token`) lẫn HTTP Header `X-Cart-Token`. Frontend lưu vào `localStorage` (`hmong_cart_token`).
2. **Phân tách rõ ranh giới nghiệp vụ (Buy vs Rent vs Tailor):**
   - Giỏ hàng (`/cart`) chỉ xử lý các sản phẩm mua đứt dựa trên giá bán (`product.price`) và tồn kho (`product.stock`).
   - Đặt thuê trang phục theo ngày (`RENT`) đi qua module Rentals (`/rentals`); đặt may đo theo số đo (`TAILOR`) đi qua module Tailors (`/tailors`).
3. **Chuẩn hóa phân loại & Cộng dồn thông minh:**
   - Khóa duy nhất trên mỗi giỏ là `(cart_id, product_id, size)` (Backend tự trim khoảng trắng ở `size`, giá trị trống chuẩn hóa thành `""` trong DB và `null` trong JSON).
   - Thêm sản phẩm trùng `product_id` + `size` sẽ tự động cộng dồn `quantity` (tối đa `min(product.stock, 99)`).
   - Đổi `size` trên một dòng đã có trong giỏ: nếu trùng với dòng khác cùng `product_id`, Backend tự gộp hai dòng thành một.
4. **Kiểm tra khả dụng theo thời gian thực (Real-time Availability):**
   - Đơn giá (`unit_price`) luôn lấy động từ bảng `products` tại thời điểm truy vấn, không đóng cứng giá cũ trong giỏ.
   - Nếu sản phẩm bị Admin ẩn (`is_active = false`), hết hàng (`stock <= 0`) hoặc tồn kho bị giảm thấp hơn `quantity`, `GET /api/v1/cart/` vẫn giữ dòng sản phẩm đó kèm `is_available: false` và `unavailable_reason` để UI hiển thị cảnh báo; `POST /api/v1/cart/checkout` sẽ chặn cho đến khi khách điều chỉnh hoặc bỏ chọn/xóa.
5. **Gộp giỏ hàng sau đăng nhập (`POST /api/v1/cart/merge`):**
   - Ngay khi khách đăng nhập hoặc đăng ký thành công, Frontend gộp toàn bộ giỏ hàng khách vãng lai (`guest_token` và/hoặc danh sách tạm nếu có) vào giỏ hàng tài khoản rồi xóa `hmong_cart_token` khỏi `localStorage`.
6. **Đặt hàng toàn bộ hoặc chọn lọc (`item_ids`):**
   - Hỗ trợ thanh toán toàn bộ giỏ hoặc chỉ các dòng được tick chọn (`item_ids`). Các dòng không được chọn vẫn giữ nguyên trong giỏ sau khi đặt hàng thành công.

---

## 2. MA TRẬN ĐỊNH DANH & PHÂN QUYỀN (IDENTITY & ACCESS MATRIX)

| Hành động / API | Khách vãng lai chưa có token | Khách vãng lai có `X-Cart-Token` | Khách đã đăng nhập (`ROLE_CUSTOMER` / `STAFF` / `ADMIN`) | Hành vi & Ghi chú kỹ thuật |
| :--- | :---: | :---: | :---: | :--- |
| **Xem trang `/cart` (UI)** | ✅ *(Empty State)* | ✅ | ✅ | Không gọi `GET /cart/` nếu chưa có `access_token` và chưa có `hmong_cart_token` (tránh `401 CART_IDENTITY_REQUIRED`) |
| **Lấy giỏ hàng (`GET /cart/`)** | ❌ *(401)* | ✅ | ✅ | Nếu có cả 2 header, Backend ưu tiên `Authorization: Bearer` |
| **Thêm vào giỏ (`POST /cart/items`)** | ✅ *(Tự cấp token)* | ✅ | ✅ | Guest chưa có token nhận `guest_token` mới qua JSON & Header `X-Cart-Token` |
| **Sửa số lượng / size (`PATCH /cart/items/{id}`)** | ❌ *(401)* | ✅ | ✅ | Chỉ thao tác được trên dòng thuộc giỏ của chính mình (`404` nếu khác chủ) |
| **Xóa 1 dòng (`DELETE /cart/items/{id}`)** | ❌ *(401)* | ✅ | ✅ | Trả về `CartResponse` mới nhất |
| **Xóa toàn bộ (`DELETE /cart/`)** | ❌ *(401)* | ✅ | ✅ | Xóa toàn bộ `cart_items`, giữ bản ghi `carts` |
| **Gộp giỏ hàng (`POST /cart/merge`)** | ❌ *(401)* | ❌ *(401)* | ✅ | Bắt buộc `Bearer Token`; tự giới hạn số lượng theo tồn kho, bỏ qua sản phẩm đã ẩn/hết |
| **Đặt hàng (`POST /cart/checkout`)** | ❌ *(401)* | ✅ *(Nhập đủ liên hệ)* | ✅ *(Tự điền từ Profile)* | Trừ `product.stock`, tạo `orders` (`order_type="BUY"`) + `order_items`, xóa item đã đặt |

---

## 3. HỆ THỐNG KIỂU DỮ LIỆU TYPESCRIPT (`types/cart.ts` & `types/order.ts`)

```typescript
// ==========================================
// 1. Tóm tắt sản phẩm trong dòng giỏ hàng
// ==========================================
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

// ==========================================
// 2. Chi tiết dòng giỏ hàng & Giỏ hàng tổng
// ==========================================
export interface CartItemResponse {
  id: number;
  cart_id: number;
  product_id: number;
  size: string | null;
  quantity: number;               // 1 - 99
  unit_price: number;             // Đơn giá động từ products.price
  subtotal: number;               // unit_price * quantity
  is_available: boolean;          // false nếu ẩn / hết hàng / vượt stock
  unavailable_reason: string | null;
  product: CartProductSummary;
  created_at: string;             // ISO 8601
  updated_at: string;             // ISO 8601
}

export interface CartResponse {
  id: number;
  user_id: number | null;
  guest_token: string | null;
  items: CartItemResponse[];
  total_items: number;            // Tổng quantity của tất cả dòng
  distinct_items: number;         // Số dòng sản phẩm khác nhau
  subtotal: number;               // Tổng tạm tính toàn giỏ (VNĐ)
  has_unavailable_items: boolean; // Có ít nhất 1 dòng is_available = false
  created_at: string;
  updated_at: string;
}

// ==========================================
// 3. Request Payloads
// ==========================================
export interface CartItemCreatePayload {
  product_id: number;
  quantity?: number;              // 1 - 99, mặc định 1
  size?: string | null;           // Tối đa 50 ký tự
}

export interface CartItemUpdatePayload {
  quantity?: number;              // 1 - 99
  size?: string | null;           // Tối đa 50 ký tự
}

export interface CartMergePayload {
  guest_token?: string | null;
  items?: CartItemCreatePayload[];
}

export type PaymentMethod = "COD" | "BANK_TRANSFER" | "VNPAY";

export interface CartCheckoutPayload {
  customer_name?: string;
  customer_phone?: string;
  shipping_address?: string;
  payment_method?: PaymentMethod; // Mặc định "COD"
  notes?: string;
  item_ids?: number[];            // Bỏ trống để đặt toàn bộ giỏ hàng
}
```

> Lưu ý: Kết quả trả về của `POST /api/v1/cart/checkout` là `OrderResponse` (xem chi tiết tại [order_api.md](order_api.md)), trong đó trường `items: OrderItemResponse[]` chứa snapshot tên, slug, size, số lượng, đơn giá và thành tiền tại thời điểm đặt.

---

## 4. LUỒNG NGHIỆP VỤ & SƠ ĐỒ TƯƠNG TÁC (USER FLOWS)

### 4.1. Luồng Thêm vào giỏ hàng & Khởi tạo định danh Guest

```mermaid
flowchart TD
    A[Người dùng bấm 'Thêm vào giỏ' trên ProductCard / Chi tiết SP] --> B{Còn hàng & is_active?}
    B -->|Không| C[Disable nút / Hiển thị badge 'Hết hàng']
    B -->|Có| D[Kiểm tra access_token & hmong_cart_token]
    D --> E[Gọi POST /api/v1/cart/items]
    E -->|201 Created| F{Response có guest_token?}
    F -->|Có| G[Lưu guest_token vào localStorage: hmong_cart_token]
    F -->|Không| H[Giỏ gắn theo user_id]
    G --> I[Cập nhật CartContext & Navbar Badge]
    H --> I
    I --> J[Hiển thị Toast / Trạng thái '✓ Đã thêm']
    E -->|400 INSUFFICIENT_STOCK| K[Toast báo số lượng vượt tồn kho]
```

### 4.2. Luồng Đăng nhập / Đăng ký & Gộp giỏ hàng (Cart Merge)

```mermaid
sequenceDiagram
    actor User as Khách hàng
    participant UI as Auth Form / AuthContext
    participant CartCtx as CartContext
    participant API as FastAPI (/api/v1/cart/merge)

    User->>UI: Đăng nhập hoặc Đăng ký thành công
    UI->>UI: Lưu access_token & refresh_token
    UI->>CartCtx: Trigger syncAfterLogin()
    CartCtx->>CartCtx: Đọc guest_token từ localStorage (hmong_cart_token)
    alt Có guest_token hoặc local draft items
        CartCtx->>API: POST /api/v1/cart/merge (Bearer Token + guest_token)
        API-->>CartCtx: 200 OK (CartResponse đã gộp & giới hạn theo stock)
        CartCtx->>CartCtx: Xóa hmong_cart_token khỏi localStorage
    else Không có giỏ tạm
        CartCtx->>API: GET /api/v1/cart/ (Bearer Token)
        API-->>CartCtx: 200 OK (CartResponse của tài khoản)
    end
    CartCtx-->>UI: Cập nhật Badge & Danh sách /cart
```

### 4.3. Luồng Kiểm tra tồn kho & Thanh toán chọn lọc (`item_ids`)

```mermaid
flowchart TD
    A[Mở trang /cart] --> B[Gọi GET /api/v1/cart/]
    B --> C{Giỏ có sản phẩm?}
    C -->|items.length == 0| D[Hiển thị Empty State + CTA /products]
    C -->|Có sản phẩm| E[Mặc định chọn tất cả item có is_available = true]
    E --> F{Có item is_available = false?}
    F -->|Có| G[Hiển thị Banner cảnh báo + Tag unavailable_reason trên từng dòng lỗi]
    G --> H[Khóa checkbox dòng lỗi, chỉ cho phép Giảm SL hoặc Xóa]
    F -->|Không| I[Hiển thị Tóm tắt & Form giao hàng]
    H --> I
    I --> J[User chọn item_ids, điền địa chỉ & payment_method]
    J --> K[Bấm 'Tiến Hành Đặt Hàng' -> POST /api/v1/cart/checkout]
    K -->|201 Created| L[Hiển thị OrderResponse HMOOB-... & Refresh lại giỏ hàng]
    K -->|400 / 404| M[Refresh GET /cart/ để đồng bộ tồn kho mới nhất + Toast lỗi]
```

---

## 5. THIẾT KẾ GIAO DIỆN & TRẢI NGHIỆM NGƯỜI DÙNG (UI/UX DESIGN SPECS)

Thiết kế giao diện tuân theo hệ thống màu sắc và typography hiện tại của `hmong-fashion` (Tailwind CSS, nền trắng/stone, điểm nhấn `amber-800`, `rose-600`, `emerald-700`, bo góc `rounded-xl` / `rounded-2xl`).

### 5.1. Thanh Điều Hướng (`Navbar.tsx`) — Cart Indicator
* **Vị trí:** Góc trên bên phải thanh Navbar (desktop & mobile menu).
* **Hiển thị:**
  * Icon túi mua sắm kèm **Badge số lượng** (`total_items` từ `CartContext`).
  * Ẩn badge khi `total_items === 0`; hiển thị `"99+"` nếu `total_items > 99`.
  * Khi đang đồng bộ dữ liệu, không nhấp nháy số 0 trước khi load xong.
* **Tương tác:** Click điều hướng trực tiếp tới `/cart` (hoặc mở Quick Cart Drawer nếu bổ sung ở giai đoạn sau).

### 5.2. Điểm vào Thêm vào giỏ (`ProductCard.tsx` & `/products/[slug]`)
1. **Trên thẻ sản phẩm (`components/features/ProductCard.tsx`):**
   * Nút **"🛒 Thêm vào giỏ"**:
     * Nếu `!product.is_active || product.stock <= 0`: Hiển thị trạng thái **disabled** (`"Hết hàng"`), không cho gửi request.
     * Khi click: Gọi `addItem({ product_id: product.id, quantity: 1 })` (chặn event bubbling để không nhảy link chi tiết sản phẩm).
     * Khi đang chờ API: Khóa nút tạm thời (tránh double-click cộng dồn nhầm).
     * Khi thành công: Đổi màu nút sang `emerald-600` với chữ `"✓ Đã thêm"` trong 2 giây và cập nhật badge Navbar.
     * Khi gặp `INSUFFICIENT_STOCK`: Hiển thị Toast thông báo số lượng tối đa còn lại trong kho.
2. **Trên trang Chi tiết sản phẩm (`app/products/[slug]/page.tsx`):**
   * **Bộ chọn kích cỡ (`Size Picker`):** Cho phép chọn size (ví dụ `S`, `M`, `L`, `XL`, `Freesize` hoặc để trống nếu phụ kiện không phân size).
   * **Bộ chọn số lượng (`Quantity Stepper`):**
     * Nút `-` khóa khi `quantity <= 1`.
     * Nút `+` khóa khi `quantity >= Math.min(product.stock, 99)`.
     * Hiển thị dòng gợi ý tồn kho: `"{product.stock} sản phẩm có sẵn trong kho"`.
   * **Nút CTA `"🛒 Thêm Vào Giỏ Hàng"`:** Gọi `POST /api/v1/cart/items` với `{ product_id, quantity, size }` thay vì chỉ điều hướng tĩnh sang `/cart`. Sau khi thêm thành công, hiển thị Toast kèm nút nhanh `"Xem giỏ hàng"`.

### 5.3. Trang Giỏ Hàng (`app/cart/page.tsx`)

Bố cục Desktop 12 cột (`lg:grid-cols-12`, gap `8`/`12`), Mobile xếp dọc 1 cột:

#### A. Header & Thanh Thao Tác Nhanh
* Tiêu đề: `Giỏ Hàng Của Bạn ({total_items} sản phẩm)`.
* Thanh công cụ phía trên danh sách (chỉ hiện khi `items.length > 0`):
  * Checkbox **"Chọn tất cả ({availableItems.length})"** để chọn/bỏ chọn toàn bộ các dòng có `is_available === true`.
  * Nút **"Xóa toàn bộ giỏ hàng"**: Mở hộp thoại xác nhận trước khi gọi `DELETE /api/v1/cart/`.

#### B. Danh sách sản phẩm (`lg:col-span-8` — `CartItemRow`)
Mỗi thẻ dòng sản phẩm (`rounded-2xl border bg-white p-4 sm:p-5`) gồm các thành phần:
1. **Checkbox chọn thanh toán:**
   * Tick chọn để đưa `item.id` vào `selectedItemIds` (`item_ids` khi checkout).
   * Nếu `item.is_available === false`: Disable checkbox và tự loại khỏi `selectedItemIds`.
2. **Ảnh đại diện sản phẩm:**
   * Kích thước `80x96px` (mobile) / `96x112px` (desktop), `rounded-xl`, `object-cover`.
   * Dùng `getImageUrl(item.product.primary_image_url)` (hỗ trợ cả URL tuyệt đối và đường dẫn `/uploads/...` từ Backend), có ảnh fallback khi `null`.
3. **Thông tin sản phẩm & Phân loại (`size`):**
   * Tên sản phẩm: Link tới `/products/${item.product.slug}` (hover đổi màu `amber-800`).
   * Kích cỡ (`size`): Hiển thị nhãn `Size: {size || "Mặc định"}` và tùy chọn cho phép đổi nhanh qua Select/Popover gọi `PATCH /api/v1/cart/items/{id}` (khi đổi trùng size có sẵn, UI cập nhật theo `CartResponse` mới sau khi server tự gộp).
   * Đơn giá: `{formatVND(item.unit_price)}` (hiển thị ghi chú nếu sản phẩm sắp hết, ví dụ `stock <= 3`).
4. **Bộ điều chỉnh số lượng (`Quantity Stepper`):**
   * Nút `-`: Nếu `item.quantity > 1`, gọi `PATCH /api/v1/cart/items/{id}` với `{ quantity: item.quantity - 1 }`. (Không tự xóa khi bấm `-` ở `1`; muốn xóa dùng nút Thùng rác để tránh bấm nhầm).
   * Nút `+`: Disable nếu `item.quantity >= Math.min(item.product.stock, 99)` hoặc `!item.product.is_active`.
   * Khóa thao tác trong lúc dòng đó đang pending API (`updatingItemId === item.id`).
5. **Thành tiền dòng & Nút xóa:**
   * Thành tiền dòng: `formatVND(item.subtotal)`.
   * Nút xóa (icon thùng rác, `aria-label="Xóa sản phẩm"`): Gọi `DELETE /api/v1/cart/items/{id}`.
6. **Hiển thị cảnh báo khi `item.is_available === false`:**
   * Viền thẻ chuyển `border-amber-300 bg-amber-50/40` (hoặc `border-rose-300 bg-rose-50/40`).
   * Badge cảnh báo hiển thị trực tiếp `item.unavailable_reason` (ví dụ: *"Sản phẩm hiện tạm ngừng kinh doanh."* hoặc *"Chỉ còn 2 sản phẩm trong kho."*).
   * Gợi ý thao tác trực tiếp: Nếu lý do là vượt tồn kho (`stock > 0`), cho phép giảm số lượng về `<= product.stock`; nếu sản phẩm ẩn hoặc `stock === 0`, làm nổi bật nút xóa.

#### C. Trạng thái Giỏ hàng trống (Empty State)
* Hiển thị khi `items.length === 0` (sau khi loading xong):
  * Icon giỏ hàng + tiêu đề *"Giỏ hàng của bạn đang trống"*.
  * Mô tả ngắn giới thiệu sản phẩm thủ công H'Mông.
  * Nút CTA `"Khám phá sản phẩm"` điều hướng `/products`.

#### D. Khối Tóm Tắt Đơn Hàng & Đặt Hàng (`lg:col-span-4` — `CartSummary`)
Sticky panel bên phải (`lg:sticky lg:top-24`):
1. **Chi tiết tính tiền:**
   * Số sản phẩm đã chọn: `{selectedTotalQty} sản phẩm ({selectedItems.length} mục)`.
   * **Tạm tính:** Tổng `subtotal` của các dòng trong `selectedItemIds` (không cộng các dòng không được chọn).
   * **Phí vận chuyển:** Hiển thị chính sách miễn phí vận chuyển / thỏa thuận.
   * **Tổng thanh toán:** Nổi bật màu `amber-800` / `rose-600`.
2. **Thông tin nhận hàng (Checkout Form):**
   * `customer_name` (Họ và tên người nhận)
   * `customer_phone` (Số điện thoại liên hệ)
   * `shipping_address` (Địa chỉ giao hàng chi tiết)
   * *Tự động điền (Pre-fill):* Nếu người dùng đã đăng nhập (`AuthContext.user`), tự điền sẵn từ `user.profile?.full_name || user.username`, `user.phone`, `user.profile?.address` và vẫn cho phép chỉnh sửa cho đơn hàng này. Nếu là khách vãng lai (`!user`), bắt buộc nhập đủ cả 3 trường trên trước khi submit.
3. **Phương thức thanh toán (`payment_method`):**
   * `COD`: Thanh toán khi nhận hàng (mặc định).
   * `BANK_TRANSFER`: Chuyển khoản ngân hàng.
   * `VNPAY`: Thanh toán trực tuyến VNPay.
4. **Ghi chú đơn hàng (`notes`):** Textarea tùy chọn (ví dụ: *"Giao giờ hành chính, gọi trước 30 phút"*).
5. **Nút `"Tiến Hành Đặt Hàng"`:**
   * Disable khi `selectedItemIds.length === 0`, hoặc có item được chọn bị `!is_available`, hoặc đang gửi request (`isCheckingOut`).
   * Gửi `POST /api/v1/cart/checkout` với `item_ids: selectedItemIds` (nếu chọn tất cả có thể gửi `selectedItemIds` hoặc bỏ trống).

#### E. Màn hình / Modal Đặt Hàng Thành Công
* Khi `POST /api/v1/cart/checkout` trả về `201 Created` (`OrderResponse`):
  * Làm mới lại `CartContext` (các mục chưa chọn vẫn còn trong giỏ, mục đã đặt đã biến mất).
  * Hiển thị thẻ/Modal xác nhận đơn hàng:
    * Mã đơn hàng nổi bật: **`{order.order_code}`** (`HMOOB-YYYYMMDD-XXXXXX`) kèm nút **Sao chép mã**.
    * Danh sách mặt hàng đã đặt (`order.items`: tên, size, số lượng, đơn giá, thành tiền).
    * Tổng thanh toán (`order.total_amount`), phương thức thanh toán, thông tin người nhận.
    * Nút điều hướng:
      * **"Tra cứu đơn hàng"** $\rightarrow$ `/tracking` (hoặc `/tracking?code=${order.order_code}`)
      * **"Xem đơn hàng của tôi"** (hiện khi đã đăng nhập) $\rightarrow$ `/orders?tab=buy`
      * **"Tiếp tục mua sắm"** $\rightarrow$ `/products`

---

## 6. BẢNG MÃ LỖI NGHIỆP VỤ & XỬ LÝ TRÊN FRONTEND

| Mã lỗi (`error_code`) | HTTP | Ngữ cảnh phát sinh | Hành động xử lý trên Frontend |
| :--- | :---: | :--- | :--- |
| `CART_IDENTITY_REQUIRED` | 401 | Gọi `GET`/`PATCH`/`DELETE`/`checkout` khi không có cả Bearer Token lẫn `X-Cart-Token` | Không auto-fetch khi chưa có token; nếu gặp lỗi, reset token local và hiển thị giỏ trống |
| `CART_ITEM_NOT_FOUND` | 404 | Sửa/xóa/checkout `item_id` không tồn tại hoặc không thuộc giỏ hiện tại | Thông báo *"Sản phẩm không còn trong giỏ hàng"* và gọi lại `GET /api/v1/cart/` để đồng bộ |
| `CART_EMPTY` | 400 | Checkout khi giỏ trống hoặc `item_ids` rỗng `[]` | Khóa nút đặt hàng, hiển thị nhắc *"Vui lòng chọn ít nhất một sản phẩm"* |
| `PRODUCT_NOT_FOUND` | 404 | Thêm `product_id` không tồn tại | Toast báo lỗi và làm mới danh sách sản phẩm |
| `PRODUCT_INACTIVE` | 400 | Thêm hoặc checkout sản phẩm đã bị ẩn (`is_active = false`) | Hiển thị cảnh báo, refresh `GET /cart/` để hiện `is_available: false` và yêu cầu xóa |
| `PRODUCT_OUT_OF_STOCK` | 400 | Thêm hoặc checkout sản phẩm có `stock <= 0` | Khóa nút thêm vào giỏ / hiển thị badge *"Hết hàng"* |
| `INSUFFICIENT_STOCK` | 400 | Cộng dồn hoặc cập nhật/checkout vượt quá `product.stock` | Hiển thị `error.response.data.message` (nêu rõ số lượng còn lại trong kho) và sync lại giỏ |
| `MISSING_CONTACT_INFO` | 400 | Checkout thiếu `customer_name`, `customer_phone` hoặc `shipping_address` | Highlight các ô nhập thông tin nhận hàng bị thiếu và focus vào ô đầu tiên |
| `INVALID_PAYMENT_METHOD` | 400 | Truyền giá trị ngoài `COD`, `BANK_TRANSFER`, `VNPAY` | Chỉ cho chọn qua danh sách enum cố định trên UI |
| `VALIDATION_ERROR` | 422 | `quantity < 1` hoặc `> 99`, `size > 50` ký tự, sai kiểu dữ liệu | Duyệt mảng `details` để hiển thị lỗi dưới field tương ứng |

---

## 7. GỢI Ý KIẾN TRÚC CODE FRONTEND (`hmong-fashion`)

```text
hmong-fashion/
├── types/
│   ├── cart.ts                        # CartResponse, CartItemResponse, Payloads
│   └── order.ts                       # Bổ sung OrderItemResponse & items[] vào OrderResponse
├── services/
│   └── cart.service.ts                # Dùng apiClient (kèm header X-Cart-Token & lưu hmong_cart_token)
├── contexts/
│   ├── auth-context.tsx               # Sau login/register gọi callback hoặc sự kiện merge giỏ hàng
│   └── cart-context.tsx               # CartProvider: state cart, totalItems, addItem, updateItem, removeItem, clearCart, mergeCart, checkout
├── components/
│   ├── common/
│   │   └── Navbar.tsx                 # Đọc totalItems từ useCart() để hiển thị badge
│   └── features/
│       ├── ProductCard.tsx            # Gắn addItem() thật vào nút "Thêm vào giỏ"
│       └── cart/
│           ├── CartItemRow.tsx        # Dòng sản phẩm, checkbox, đổi size/qty, cảnh báo unavailable
│           ├── CartSummary.tsx        # Tạm tính các mục đã chọn, form nhận hàng, nút checkout
│           ├── CartEmptyState.tsx     # Giao diện khi giỏ trống
│           └── CheckoutSuccessModal.tsx # Popup/view xác nhận mã đơn HMOOB-...
└── app/
    ├── cart/
    │   └── page.tsx                   # Trang giỏ hàng chính sử dụng CartContext
    └── products/[slug]/
        └── page.tsx                   # Cho phép chọn size, quantity và gọi addItem()
```

### Lưu ý kỹ thuật khi viết `services/cart.service.ts` với `lib/api-client.ts`:
* Dự án `hmong-fashion` sử dụng `lib/api-client.ts` (wrapper trên `fetch` tự động gắn `Authorization: Bearer <access_token>` và tự động silent-refresh khi gặp `401` nếu có `refresh_token`).
* Khi không có `access_token` (khách vãng lai), `cart.service.ts` cần tự đọc `localStorage.getItem("hmong_cart_token")` để gắn thêm header `X-Cart-Token` vào request, và lưu lại `res.data.guest_token` (hoặc header `X-Cart-Token`) mỗi khi nhận phản hồi thành công.
* Không gắn `X-Cart-Token` thay thế cho `Authorization` khi đang gọi `POST /api/v1/cart/merge`; lúc merge cần có `Authorization: Bearer <access_token>` (đã đăng nhập) và truyền `guest_token` trong body `{ guest_token }`.

---

## 8. CHECKLIST NGHIỆM THU UI/UX CHO FRONTEND

- [ ] Khách chưa đăng nhập thêm sản phẩm vào giỏ -> lưu `hmong_cart_token` -> F5 tải lại trang vẫn giữ nguyên giỏ hàng.
- [ ] Khách thêm cùng sản phẩm + cùng `size` -> số lượng tự cộng dồn, không tạo 2 dòng trùng.
- [ ] Khách thêm cùng sản phẩm + khác `size` -> hiển thị thành 2 dòng riêng; khi đổi size trùng với dòng sẵn có -> tự gộp thành 1 dòng.
- [ ] Đăng nhập hoặc đăng ký tài khoản mới khi đang có giỏ tạm -> tự động gọi `/cart/merge`, số lượng trên Navbar cập nhật đúng và xóa `hmong_cart_token`.
- [ ] Khi Admin ẩn sản phẩm hoặc giảm `stock` nhỏ hơn số lượng trong giỏ -> trang `/cart` hiển thị cảnh báo `unavailable_reason`, khóa checkout dòng đó nhưng vẫn cho phép xóa/giảm số lượng.
- [ ] Khi người dùng chỉ tick 1 vài sản phẩm (`item_ids`) để đặt hàng -> chỉ các sản phẩm được chọn tạo thành đơn hàng `HMOOB-...`, các sản phẩm còn lại vẫn giữ nguyên trong giỏ.
- [ ] Khi đã đăng nhập, form đặt hàng tự điền sẵn Họ tên, SĐT, Địa chỉ từ hồ sơ tài khoản (`GET /api/v1/auth/me`).
- [ ] Giao diện hiển thị tốt trên cả Mobile (nút thao tác dễ chạm, tổng tiền dễ nhìn) và Desktop (bố cục 8/4 có sticky summary).
