# H'Mông Fashion - Tài liệu Giao tiếp API dành cho Frontend (FE Integration Guide)

Tài liệu này được thiết kế làm **cầu nối chuẩn hóa giữa Backend (FastAPI) và Frontend (Next.js / React / Vue / Mobile)**, cung cấp đầy đủ thông số Endpoint, Header, Request/Response mẫu, TypeScript Interfaces, Bảng mã lỗi và Luồng xử lý nghiệp vụ thực tế (đặc biệt là May đo Tailors, Thuê đồ Rentals, Đơn hàng Orders).

---

## 📌 Mục lục

1. [Cấu hình chung & Môi trường](#1-cấu-hình-chung--môi-trường)
2. [Quy chuẩn Request, Response & Xử lý lỗi](#2-quy-chuẩn-request-response--xử-lý-lỗi)
3. [TypeScript Interfaces chuẩn (Copy-paste cho FE)](#3-typescript-interfaces-chuẩn)
4. [Axios API Client mẫu (Tự động gắn Token & Refresh Token)](#4-axios-api-client-mẫu)
5. [Chi tiết API theo Nghiệp vụ](#5-chi-tiết-api-theo-nghiệp-vụ)
   - [5.1. Xác thực & Tài khoản (Auth)](#51-xác-thực--tài-khoản-auth)
   - [5.2. May đo theo yêu cầu (Tailors)](#52-may-đo-theo-yêu-cầu-tailors)
   - [5.3. Cho thuê trang phục (Rentals)](#53-cho-thuê-trang-phục-rentals)
   - [5.4. Đơn hàng & Thanh toán (Orders)](#54-đơn-hàng--thanh-toán-orders)
   - [5.5. Sản phẩm & Phụ kiện (Products)](#55-sản-phẩm--phụ-kiện-products)
   - [5.6. Quản lý Tệp Media & Upload](#56-quản-lý-tệp-media--upload)
6. [Bảng tra cứu Mã lỗi định danh (Error Codes)](#6-bảng-tra-cứu-mã-lỗi-định-danh-error-codes)

---

## 1. Cấu hình chung & Môi trường

| Mục | Giá trị Development | Ghi chú |
| :--- | :--- | :--- |
| **Base API URL** | `http://127.0.0.1:8000/api/v1` | Tiền tố cho toàn bộ REST API |
| **Swagger UI Docs** | `http://127.0.0.1:8000/docs` | Tài liệu API tương tác trực tiếp |
| **Static Uploads URL** | `http://127.0.0.1:8000/uploads/{path}` | Xem/tải ảnh tĩnh (vd: `/uploads/tailors/abc.jpg`) |
| **Health Check** | `GET /api/v1/health` | Kiểm tra tình trạng server |

### Headers mặc định
```http
Content-Type: application/json
Accept: application/json
Authorization: Bearer <access_token>   # Bắt buộc với các API yêu cầu đăng nhập
```

---

## 2. Quy chuẩn Request, Response & Xử lý lỗi

### 2.1. Phản hồi thành công
- Các API trả dữ liệu dạng JSON Object hoặc JSON Array trực tiếp theo HTTP status `200 OK` hoặc `201 CREATED`.

### 2.2. Phản hồi lỗi chuẩn hóa (Standard ErrorResponse)
Tất cả các lỗi (400, 401, 403, 404, 409, 422, 500) từ server luôn trả về một cấu trúc thống nhất:

```json
{
  "success": false,
  "status_code": 400,
  "error_code": "MISSING_CONTACT_INFO",
  "message": "Vui lòng cung cấp họ tên và số điện thoại để nhân viên liên hệ tư vấn và xác nhận cọc may đo.",
  "detail": "Vui lòng cung cấp họ tên và số điện thoại...",
  "details": [
    {
      "field": "customer_phone",
      "location": "body",
      "message": "Trường 'customer_phone' là bắt buộc.",
      "type": "missing"
    }
  ],
  "timestamp": "2026-11-10T08:30:00.000000Z",
  "path": "/api/v1/tailors/"
}
```

> **Gợi ý cho FE:** Khi bắt lỗi bằng `axios` / `fetch`, hãy ưu tiên đọc `err.response?.data?.message` để hiển thị Toast thông báo tiếng Việt thân thiện, và kiểm tra `err.response?.data?.error_code` để xử lý logic rẽ nhánh.

---

## 3. TypeScript Interfaces chuẩn

FE có thể copy trực tiếp vào file `types/api.d.ts` hoặc `types/index.ts`:

```typescript
// ==========================================
// 1. CẤU TRÚC LỖI
// ==========================================
export interface ErrorDetail {
  field?: string;
  location?: string;
  message: string;
  type?: string;
}

export interface ApiErrorResponse {
  success: boolean;
  status_code: number;
  error_code: string;
  message: string;
  detail?: string;
  details?: ErrorDetail[];
  timestamp: string;
  path: string;
}

// ==========================================
// 2. AUTH & USER
// ==========================================
export interface CustomerProfile {
  id: number;
  full_name: string;
  avatar_url?: string;
  gender?: string;
  date_of_birth?: string;
  address?: string;
}

export interface UserMe {
  id: number;
  username: string;
  email: string;
  phone: string;
  status: 'ACTIVE' | 'INACTIVE' | 'SUSPENDED';
  roles: string[];           // vd: ['ROLE_CUSTOMER'], ['ROLE_STAFF'], ['ROLE_ADMIN']
  permissions: string[];
  profile?: CustomerProfile;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: 'bearer';
  expires_in: number;
}

// ==========================================
// 3. TAILORS (MAY ĐO THEO YÊU CẦU)
// ==========================================
export interface MeasurementDetail {
  height?: number;           // Chiều cao (cm)
  weight?: number;           // Cân nặng (kg)
  bust?: number;             // Vòng 1 (cm)
  waist?: number;            // Vòng 2 (cm)
  hips?: number;             // Vòng 3 (cm)
  shoulder_width?: number;   // Rộng vai (cm)
  arm_length?: number;       // Dài tay (cm)
  dress_length?: number;     // Dài áo/váy (cm)
  extra_notes?: string;      // Dáng người
}

export interface TailorOrderCreateRequest {
  customer_name?: string;     // Để trống nếu đã đăng nhập
  customer_phone?: string;    // Để trống nếu đã đăng nhập
  customer_address?: string;  // Để trống nếu đã đăng nhập
  height?: number;            // Có thể truyền ở ngoài hoặc trong measurements
  weight?: number;
  design_code: string;        // Bắt buộc: Mã mẫu thiết kế
  design_image_url?: string;  // Link ảnh tải lên từ /media/upload
  measurements?: MeasurementDetail;
  notes?: string;             // Yêu cầu vải, hoạ tiết thổ cẩm
}

export interface TailorOrder {
  id: number;
  order_code: string;         // Mã định dạng TAILOR-YYYYMMDD-XXXX
  user_id?: number | null;
  customer_name: string;
  customer_phone: string;
  customer_address?: string;
  design_code: string;
  design_image_url?: string;
  measurements: MeasurementDetail;
  notes?: string;
  estimated_price: number;    // Giá chốt sau khi nhân viên gọi điện
  deposit_amount: number;     // Tiền cọc đã lấy
  deposit_status: 'PENDING_DEPOSIT' | 'DEPOSITED' | 'REFUNDED';
  status: 
    | 'PENDING_CONFIRMATION'  // Đang chờ nhân viên gọi điện xác nhận & lấy cọc
    | 'CONFIRMED'             // Đã xác nhận & nhận cọc
    | 'MEASURING'             // Đang lấy số đo / cắt vải
    | 'IN_PROGRESS'           // Đang may
    | 'READY'                 // Đã may xong, chuẩn bị giao
    | 'DELIVERED'             // Đã giao cho khách
    | 'CANCELLED';            // Đã hủy
  staff_notes?: string;       // Ghi chú của nhân viên sau khi gọi điện thoại
  created_at: string;
  updated_at?: string;
}

// ==========================================
// 4. RENTALS (CHO THUÊ TRANG PHỤC)
// ==========================================
export interface RentalAvailabilityCheck {
  product_id: number;
  start_date: string;         // Format: YYYY-MM-DD
  end_date: string;
}

export interface RentalBookingCreateRequest {
  product_id: number;
  customer_name?: string;
  customer_phone?: string;
  start_date: string;
  end_date: string;
  total_price?: number;       // Để 0 để server tự tính
  deposit_amount?: number;
}

export interface RentalBooking {
  id: number;
  booking_code?: string;      // Mã định dạng RENT-YYYYMMDD-XXXX
  user_id?: number | null;
  product_id: number;
  customer_name: string;
  customer_phone: string;
  start_date: string;
  end_date: string;
  total_price: number;
  deposit_amount: number;
  deposit_status: 'PENDING_DEPOSIT' | 'DEPOSITED' | 'REFUNDED';
  status: 'PENDING' | 'CONFIRMED' | 'ACTIVE' | 'RETURNED' | 'CANCELLED';
  staff_notes?: string;
  created_at: string;
  updated_at?: string;
}

// ==========================================
// 5. ORDERS (ĐƠN HÀNG)
// ==========================================
export interface OrderCreateRequest {
  customer_name?: string;
  customer_phone?: string;
  shipping_address?: string;
  order_type: 'BUY' | 'RENT' | 'TAILOR';
  total_amount: number;
  payment_method: 'COD' | 'BANK_TRANSFER' | 'VNPAY';
  notes?: string;
}

export interface Order {
  id: number;
  order_code: string;         // Mã định dạng HMOOB-YYYYMMDD-XXXX
  user_id?: number | null;
  customer_name: string;
  customer_phone: string;
  shipping_address: string;
  order_type: 'BUY' | 'RENT' | 'TAILOR';
  total_amount: number;
  payment_method: string;
  payment_status: 'PENDING' | 'PAID' | 'FAILED' | 'REFUNDED';
  status: 'PENDING' | 'CONFIRMED' | 'PROCESSING' | 'SHIPPED' | 'COMPLETED' | 'CANCELLED';
  notes?: string;
  created_at: string;
}

// ==========================================
// 6. PRODUCTS (SẢN PHẨM)
// ==========================================
export interface ProductImage {
  id: number;
  media_id?: number;
  image_url: string;
  display_order: number;
  is_primary: boolean;
}

export interface Product {
  id: number;
  name: string;
  slug: string;
  description?: string;
  price: number;
  rental_price_per_day: number;
  stock: number;
  category: 'TRADITIONAL' | 'MODERN' | 'ACCESSORIES' | string;
  primary_image_url?: string;
  is_active: boolean;
  created_at: string;
  images: ProductImage[];
}

// ==========================================
// 7. MEDIA FILE
// ==========================================
export interface MediaFile {
  id: number;
  filename: string;
  url: string;                // URL tương đối: /uploads/tailors/xxx.jpg
  folder: string;
  media_type: 'IMAGE' | 'VIDEO';
  file_type: string;
  file_size: number;
  alt_text?: string;
  created_at: string;
}
```

---

## 4. Axios API Client mẫu

FE có thể lưu vào `lib/api-client.ts`:

```typescript
import axios from 'axios';

export const apiClient = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000/api/v1',
  headers: {
    'Content-Type': 'application/json',
  },
});

// Interceptor: Gắn Bearer Token tự động
apiClient.interceptors.request.use((config) => {
  if (typeof window !== 'undefined') {
    const token = localStorage.getItem('access_token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
  }
  return config;
});

// Interceptor: Tự động Refresh Token khi gặp lỗi 401
apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;
    if (error.response?.status === 401 && !originalRequest._retry) {
      originalRequest._retry = true;
      try {
        const refreshToken = localStorage.getItem('refresh_token');
        if (!refreshToken) throw new Error('No refresh token');

        const { data } = await axios.post(
          `${apiClient.defaults.baseURL}/auth/refresh-token`,
          { refresh_token: refreshToken }
        );

        localStorage.setItem('access_token', data.access_token);
        localStorage.setItem('refresh_token', data.refresh_token);

        originalRequest.headers.Authorization = `Bearer ${data.access_token}`;
        return apiClient(originalRequest);
      } catch (refreshErr) {
        localStorage.removeItem('access_token');
        localStorage.removeItem('refresh_token');
        if (typeof window !== 'undefined') {
          window.location.href = '/login';
        }
      }
    }
    return Promise.reject(error);
  }
);
```

---

## 5. Chi tiết API theo Nghiệp vụ

### 5.1. Xác thực & Tài khoản (Auth)

#### 1. Đăng ký tài khoản
- **Method & Path:** `POST /auth/register`
- **Body:**
```json
{
  "username": "hoangmai",
  "email": "hoangmai@example.com",
  "phone": "0987111222",
  "password": "Password@123",
  "full_name": "Hoàng Thị Mai",
  "address": "Bắc Hà, Lào Cai"
}
```
- **Response 201:** `UserMe`

#### 2. Đăng nhập (Hỗ trợ JSON body cho FE)
- **Method & Path:** `POST /auth/login`
- **Body:**
```json
{
  "username_or_email": "hoangmai",
  "password": "Password@123",
  "device_info": "Next.js Web Client"
}
```
- **Response 200:**
```json
{
  "access_token": "eyJhbGciOi...",
  "refresh_token": "8f8b8...",
  "token_type": "bearer",
  "expires_in": 1800
}
```

#### 3. Cấp lại Token (Refresh Token)
- **Method & Path:** `POST /auth/refresh-token`
- **Body:** `{"refresh_token": "8f8b8..."}`
- **Response 200:** `TokenResponse`

#### 4. Xem thông tin tài khoản hiện tại
- **Method & Path:** `GET /auth/me`
- **Headers:** `Authorization: Bearer <token>`
- **Response 200:** `UserMe`

#### 5. Cập nhật hồ sơ cá nhân / Đổi mật khẩu
- **Method & Path:** `PUT /auth/me/profile`
- **Body:**
```json
{
  "full_name": "Hoàng Thị Mai (Cập nhật)",
  "address": "Sa Pa, Lào Cai",
  "avatar_url": "/uploads/avatars/abc.png",
  "current_password": "Password@123",  // Bắt buộc nếu muốn đổi username, sđt hoặc password mới
  "new_password": "NewPassword@456"
}
```

---

### 5.2. May đo theo yêu cầu (Tailors)

Nghiệp vụ cốt lõi: Khách điền thông tin cá nhân, số đo chiều cao/cân nặng + chọn mẫu muốn may (mã mẫu hoặc tải ảnh mẫu). Đơn được lưu ở trạng thái `PENDING_CONFIRMATION` để nhân viên xưởng gọi điện thoại tư vấn chốt giá & lấy tiền cọc.

#### 1. Gửi yêu cầu đặt may đo trang phục (Khách vãng lai HOẶC đã đăng nhập)
- **Method & Path:** `POST /tailors/`
- **Quyền hạn:** Công khai / Đăng nhập tùy chọn (Nếu đã đăng nhập, tự động điền họ tên & SĐT từ hồ sơ)
- **Headers:** `Authorization: Bearer <token>` (tùy chọn)
- **Body:**
```json
{
  "customer_name": "Sùng Thị Mỷ",
  "customer_phone": "0987654321",
  "customer_address": "Xã Pả Vi, Huyện Mèo Vạc, Hà Giang",
  "height": 162.0,
  "weight": 52.0,
  "design_code": "VAY-HMOOB-HOA-02",
  "design_image_url": "/uploads/tailors/mau-thiet-ke-rieng.jpg",
  "measurements": {
    "bust": 88.0,
    "waist": 68.0,
    "hips": 92.0,
    "shoulder_width": 38.0,
    "arm_length": 56.0,
    "dress_length": 115.0,
    "extra_notes": "Eo thon, thích mặc ôm phần ngực và xòe rộng ở chân váy"
  },
  "notes": "Chất liệu vải lanh nhuộm chàm tự nhiên, viền cổ áo thêu chỉ hoa văn con ốc ngũ sắc."
}
```
- **Response 201:** `TailorOrder` (kèm mã `order_code` dạng `TAILOR-YYYYMMDD-XXXX`, `status: "PENDING_CONFIRMATION"`, `deposit_status: "PENDING_DEPOSIT"`).

#### 2. Tra cứu tiến độ may đo công khai bằng mã đơn (Public Tracking)
- **Method & Path:** `GET /tailors/code/{order_code}`
- **Quyền hạn:** Công khai (Khách không cần đăng nhập vẫn tra cứu được)
- **Ví dụ:** `GET /tailors/code/TAILOR-20261110-88F9A1`
- **Response 200:** `TailorOrder`

#### 3. Danh sách đơn may đo của khách
- **Method & Path:** `GET /tailors/`
- **Quyền hạn:** Bắt buộc đăng nhập (`ROLE_CUSTOMER` chỉ thấy đơn của mình, `ROLE_STAFF`/`ROLE_ADMIN` xem được tất cả).
- **Query params:** `order_status`, `skip=0`, `limit=20`
- **Response 200:** `TailorOrder[]`

#### 4. Xem chi tiết đơn may đo theo ID
- **Method & Path:** `GET /tailors/{order_id}`
- **Quyền hạn:** Chủ đơn hàng hoặc Staff/Admin.
- **Response 200:** `TailorOrder`

#### 5. Khách hàng tự hủy đơn may đo
- **Method & Path:** `POST /tailors/{order_id}/cancel`
- **Quyền hạn:** Bắt buộc đăng nhập (chỉ được hủy khi trạng thái còn `PENDING_CONFIRMATION`).
- **Response 200:** `TailorOrder` (status chuyển thành `CANCELLED`).

#### 6. [Staff/Admin] Xác nhận đơn, cập nhật tiền cọc & tiến độ may
- **Method & Path:** `PATCH /tailors/{order_id}/status`
- **Quyền hạn:** `ROLE_STAFF`, `ROLE_ADMIN`
- **Body:**
```json
{
  "status": "CONFIRMED",
  "estimated_price": 2800000.0,
  "deposit_amount": 1000000.0,
  "deposit_status": "DEPOSITED",
  "staff_notes": "Đã gọi điện lúc 14:00 xác nhận xong mẫu hoa đào và vải chàm. Khách đã chuyển khoản 1.000.000 VNĐ tiền cọc."
}
```
- **Response 200:** `TailorOrder`

---

### 5.3. Cho thuê trang phục (Rentals)

#### 1. Kiểm tra lịch trống thuê đồ (Check Availability)
- **Method & Path:** `POST /rentals/check-availability`
- **Quyền hạn:** Công khai
- **Body:**
```json
{
  "product_id": 5,
  "start_date": "2026-12-01",
  "end_date": "2026-12-04"
}
```
- **Response 200:**
```json
{
  "product_id": 5,
  "is_available": true,
  "message": "Lịch thuê còn trống, có thể đặt lịch."
}
```

#### 2. Tạo đơn đặt thuê trang phục
- **Method & Path:** `POST /rentals/`
- **Quyền hạn:** Công khai hoặc Đăng nhập (tự động tính tổng tiền theo `số ngày * giá thuê/ngày`)
- **Body:**
```json
{
  "product_id": 5,
  "customer_name": "Lê Văn Tùng",
  "customer_phone": "0912345678",
  "start_date": "2026-12-01",
  "end_date": "2026-12-04",
  "deposit_amount": 300000.0
}
```
- **Response 201:** `RentalBooking` (mã `booking_code` dạng `RENT-YYYYMMDD-XXXX`).

#### 3. Tra cứu đơn thuê công khai theo mã đơn
- **Method & Path:** `GET /rentals/code/{booking_code}`
- **Ví dụ:** `GET /rentals/code/RENT-20261110-B14C5D`
- **Response 200:** `RentalBooking`

#### 4. Khách hàng xem danh sách đơn thuê của mình
- **Method & Path:** `GET /rentals/`
- **Quyền hạn:** Đăng nhập (`ROLE_CUSTOMER` chỉ thấy đơn của mình, `ROLE_STAFF`/`ROLE_ADMIN` xem được tất cả).
- **Response 200:** `RentalBooking[]`

#### 5. Khách tự hủy đơn thuê đang chờ
- **Method & Path:** `POST /rentals/{booking_id}/cancel`
- **Quyền hạn:** Đăng nhập (khi trạng thái còn `PENDING`).

#### 6. [Staff/Admin] Cập nhật trạng thái đồ thuê & tiền cọc
- **Method & Path:** `PATCH /rentals/{booking_id}/status`
- **Quyền hạn:** `ROLE_STAFF`, `ROLE_ADMIN`
- **Body:**
```json
{
  "status": "CONFIRMED",
  "deposit_amount": 300000.0,
  "deposit_status": "DEPOSITED",
  "staff_notes": "Đã nhận cọc giữ đồ ngày 1/12"
}
```

---

### 5.4. Đơn hàng & Thanh toán (Orders)

#### 1. Tạo đơn mua / may / thuê chung
- **Method & Path:** `POST /orders/`
- **Quyền hạn:** Công khai / Đăng nhập
- **Body:**
```json
{
  "customer_name": "Trần Thị Lan",
  "customer_phone": "0909123456",
  "shipping_address": "Số 12 ngõ 45 đường Điện Biên Phủ, TP. Hà Giang",
  "order_type": "BUY",
  "total_amount": 1500000.0,
  "payment_method": "COD",
  "notes": "Giao hàng bọc chống sốc cẩn thận"
}
```
- **Response 201:** `Order` (mã `order_code` dạng `HMOOB-YYYYMMDD-XXXX`).

#### 2. Tra cứu công khai theo mã đơn hàng
- **Method & Path:** `GET /orders/code/{order_code}`
- **Response 200:** `Order`

#### 3. Danh sách đơn hàng
- **Method & Path:** `GET /orders/`
- **Quyền hạn:** Đăng nhập (`ROLE_CUSTOMER` xem đơn của mình, Staff/Admin xem tất cả).
- **Response 200:** `Order[]`

#### 4. Khách hủy đơn hàng khi còn `PENDING`
- **Method & Path:** `POST /orders/{order_id}/cancel`
- **Response 200:** `Order` (chuyển sang `CANCELLED`).

---

### 5.5. Sản phẩm & Phụ kiện (Products)

- **Danh sách sản phẩm:** `GET /products/?category=TRADITIONAL&search=Váy&skip=0&limit=20` (Công khai)
- **Chi tiết sản phẩm:** `GET /products/{id}` (Công khai)
- **Tạo mới sản phẩm:** `POST /products/` (Yêu cầu `ROLE_ADMIN`, `ROLE_STAFF`)
- **Cập nhật sản phẩm:** `PUT /products/{id}` (Yêu cầu `ROLE_ADMIN`, `ROLE_STAFF`)
- **Xóa mềm sản phẩm:** `DELETE /products/{id}` (Yêu cầu `ROLE_ADMIN`, `ROLE_STAFF`)
- **Xóa vĩnh viễn:** `DELETE /products/{id}/hard` (Yêu cầu `ROLE_ADMIN`)

---

### 5.6. Quản lý Tệp Media & Upload

#### Upload tệp hình ảnh/video (`multipart/form-data`)
- **Method & Path:** `POST /media/upload`
- **Content-Type:** `multipart/form-data`
- **Form Fields:**
  - `file`: Tệp nhị phân (ảnh `.jpg, .png, .webp...` tối đa 15MB; video tối đa 100MB).
  - `folder`: Thư mục lưu trữ:
    - `tailors`: **Công khai cho khách** tải ảnh mẫu may đo riêng.
    - `avatars`: **Yêu cầu đăng nhập** tải ảnh đại diện.
    - `products/originals`, `banners`, `videos/products`: **Yêu cầu `ROLE_ADMIN` / `ROLE_STAFF`**.
  - `alt_text`: (Tùy chọn) Mô tả văn bản ảnh.
- **Response 201:**
```json
{
  "id": 14,
  "filename": "mau_vay_hmong.jpg",
  "url": "/uploads/tailors/98a7c29be6084ec4a2ef69a71db7583a.jpg",
  "folder": "tailors",
  "media_type": "IMAGE",
  "file_type": "image/jpeg",
  "file_size": 154200,
  "alt_text": "Mẫu váy thiết kế riêng của khách",
  "created_at": "2026-11-10T08:35:00.000000Z"
}
```

> **Cách hiển thị ảnh trên FE:** Nối Base URL với trường `url`, ví dụ:
> `<img src={"http://127.0.0.1:8000" + media.url} alt={media.alt_text} />`

---

## 6. Bảng tra cứu Mã lỗi định danh (Error Codes)

FE có thể dùng bảng mã lỗi này để bắt và hiển thị thông báo chính xác theo từng ngữ cảnh:

| `error_code` | HTTP Status | Ý nghĩa & Hướng dẫn xử lý trên FE |
| :--- | :---: | :--- |
| `MISSING_CONTACT_INFO` | 400 | Khách quên điền họ tên hoặc số điện thoại. Focus vào input SĐT/Họ tên. |
| `MISSING_MEASUREMENTS` | 400 | Khách chưa nhập chiều cao hoặc bất kỳ số đo nào khi đặt may đo. |
| `INVALID_STATUS` | 400 | Trạng thái cập nhật không nằm trong danh mục cho phép. |
| `INVALID_DEPOSIT_STATUS`| 400 | Trạng thái cọc sai (`PENDING_DEPOSIT`, `DEPOSITED`, `REFUNDED`). |
| `INVALID_ORDER_TYPE` | 400 | Sai loại đơn (`BUY`, `RENT`, `TAILOR`). |
| `INVALID_PAYMENT_METHOD`| 400 | Sai phương thức thanh toán (`COD`, `BANK_TRANSFER`, `VNPAY`). |
| `TAILOR_ORDER_CANNOT_BE_CANCELLED` | 400 | Đơn may đo đã được xác nhận hoặc đang may, không cho hủy tự động. Hiển thị hotline hỗ trợ. |
| `RENTAL_CANNOT_BE_CANCELLED` | 400 | Đơn thuê đã được duyệt, không thể tự hủy. |
| `ORDER_CANNOT_BE_CANCELLED` | 400 | Đơn hàng đã xử lý, không thể tự hủy. |
| `UNAUTHORIZED` | 401 | Chưa đăng nhập hoặc Access Token đã hết hạn. Chuyển sang gọi `/auth/refresh-token` hoặc điều hướng sang `/login`. |
| `INSUFFICIENT_ROLE` | 403 | Tài khoản khách không có quyền thao tác (chỉ dành cho Admin/Staff). |
| `INSUFFICIENT_PERMISSIONS` | 403 | Khách cố tình xem hoặc hủy đơn hàng của người khác. |
| `ACCOUNT_INACTIVE` | 403 | Tài khoản đã bị khóa hoặc chưa kích hoạt. |
| `TAILOR_ORDER_NOT_FOUND`| 404 | Không tìm thấy mã đơn may đo. Hiển thị "Mã đơn không tồn tại". |
| `RENTAL_NOT_FOUND` | 404 | Không tìm thấy lịch thuê. |
| `ORDER_NOT_FOUND` | 404 | Không tìm thấy đơn hàng. |
| `PRODUCT_NOT_FOUND` | 404 | Sản phẩm không tồn tại. |
| `PRODUCT_NOT_FOR_RENT` | 400 | Sản phẩm này chỉ bán, không hỗ trợ cho thuê. |
| `RENTAL_SCHEDULE_CONFLICT` | 409 | Khung ngày đã bị khách khác thuê trùng lịch. Yêu cầu chọn ngày khác. |
| `RENTAL_SLOT_LOCKED` | 429 | Đang có người giữ chỗ khung giờ này qua Redis Lock. Vui lòng thử lại sau 3-5 phút. |
| `VALIDATION_ERROR` | 422 | Lỗi validate dữ liệu đầu vào từ Pydantic (sai định dạng email, số đo âm...). Đọc mảng `details`. |

---

> 💡 **Liên hệ hỗ trợ Backend:** Bất kỳ thắc mắc nào khi tích hợp API, FE có thể kiểm tra trực tiếp qua Interactive Swagger UI tại: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).
