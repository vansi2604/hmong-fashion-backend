
from fastapi import APIRouter, Depends, Header, Response, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user, get_optional_current_user
from app.auth.models import User
from app.cart.schemas import (
    CartCheckoutRequest,
    CartItemCreate,
    CartItemUpdate,
    CartMergeRequest,
    CartResponse,
)
from app.cart.services import (
    add_item_to_cart,
    build_cart_response,
    checkout_cart,
    clear_cart,
    get_or_create_cart,
    merge_into_user_cart,
    remove_cart_item,
    update_cart_item,
)
from app.core.database import get_db
from app.core.exceptions import ErrorResponse, UnauthorizedException
from app.orders.schemas import OrderResponse

router = APIRouter(
    prefix="/cart",
    tags=["Cart - Giỏ hàng"],
    responses={
        400: {"model": ErrorResponse, "description": "Dữ liệu không hợp lệ hoặc hết tồn kho"},
        401: {"model": ErrorResponse, "description": "Thiếu token đăng nhập hoặc X-Cart-Token"},
        404: {"model": ErrorResponse, "description": "Không tìm thấy sản phẩm hoặc mục trong giỏ"},
        422: {"model": ErrorResponse, "description": "Lỗi xác thực dữ liệu đầu vào"},
        500: {"model": ErrorResponse, "description": "Lỗi máy chủ nội bộ"},
    },
)


def _resolve_cart_identity(
    current_user: User | None = Depends(get_optional_current_user),
    x_cart_token: str | None = Header(default=None, alias="X-Cart-Token", max_length=64),
) -> tuple[int | None, str | None]:
    if current_user is not None:
        return current_user.id, None

    cleaned_token = (x_cart_token or "").strip()
    if cleaned_token:
        return None, cleaned_token

    raise UnauthorizedException(
        message="Vui lòng đăng nhập hoặc cung cấp header X-Cart-Token để sử dụng giỏ hàng.",
        error_code="CART_IDENTITY_REQUIRED",
    )


@router.get(
    "/",
    response_model=CartResponse,
    summary="Lấy giỏ hàng hiện tại",
    description=(
        "Trả về toàn bộ sản phẩm trong giỏ hàng được lưu trong DB theo tài khoản đang đăng nhập "
        "hoặc theo header `X-Cart-Token` dành cho khách vãng lai."
    ),
)
def get_my_cart(
    response: Response,
    identity: tuple[int | None, str | None] = Depends(_resolve_cart_identity),
    db: Session = Depends(get_db),
):
    user_id, guest_token = identity
    cart = get_or_create_cart(db=db, user_id=user_id, guest_token=guest_token)
    if cart.guest_token:
        response.headers["X-Cart-Token"] = cart.guest_token
    return build_cart_response(cart, db=db)


@router.post(
    "/items",
    response_model=CartResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Thêm sản phẩm vào giỏ hàng",
    description=(
        "Thêm sản phẩm vào giỏ hàng (cộng dồn số lượng nếu trùng `product_id` và `size`). "
        "Nếu khách chưa đăng nhập và chưa có `X-Cart-Token`, server tự tạo `guest_token` và trả về trong response."
    ),
)
def add_cart_item(
    payload: CartItemCreate,
    response: Response,
    current_user: User | None = Depends(get_optional_current_user),
    x_cart_token: str | None = Header(default=None, alias="X-Cart-Token", max_length=64),
    db: Session = Depends(get_db),
):
    user_id = current_user.id if current_user is not None else None
    guest_token = None if user_id is not None else ((x_cart_token or "").strip() or None)
    cart = get_or_create_cart(db=db, user_id=user_id, guest_token=guest_token)
    result = add_item_to_cart(db=db, cart=cart, payload=payload)
    if result.guest_token:
        response.headers["X-Cart-Token"] = result.guest_token
    return result


@router.patch(
    "/items/{item_id}",
    response_model=CartResponse,
    summary="Cập nhật số lượng hoặc size sản phẩm trong giỏ",
)
def patch_cart_item(
    item_id: int,
    payload: CartItemUpdate,
    identity: tuple[int | None, str | None] = Depends(_resolve_cart_identity),
    db: Session = Depends(get_db),
):
    user_id, guest_token = identity
    cart = get_or_create_cart(db=db, user_id=user_id, guest_token=guest_token)
    return update_cart_item(db=db, cart=cart, item_id=item_id, payload=payload)


@router.delete(
    "/items/{item_id}",
    response_model=CartResponse,
    summary="Xóa một sản phẩm khỏi giỏ hàng",
)
def delete_cart_item(
    item_id: int,
    identity: tuple[int | None, str | None] = Depends(_resolve_cart_identity),
    db: Session = Depends(get_db),
):
    user_id, guest_token = identity
    cart = get_or_create_cart(db=db, user_id=user_id, guest_token=guest_token)
    return remove_cart_item(db=db, cart=cart, item_id=item_id)


@router.delete(
    "/",
    response_model=CartResponse,
    summary="Xóa toàn bộ sản phẩm trong giỏ hàng",
)
def clear_my_cart(
    identity: tuple[int | None, str | None] = Depends(_resolve_cart_identity),
    db: Session = Depends(get_db),
):
    user_id, guest_token = identity
    cart = get_or_create_cart(db=db, user_id=user_id, guest_token=guest_token)
    return clear_cart(db=db, cart=cart)


@router.post(
    "/merge",
    response_model=CartResponse,
    summary="[Tài khoản] Gộp giỏ hàng tạm vào giỏ tài khoản khi đăng nhập",
)
def merge_cart(
    payload: CartMergeRequest,
    current_user: User = Depends(get_current_user),
    x_cart_token: str | None = Header(default=None, alias="X-Cart-Token", max_length=64),
    db: Session = Depends(get_db),
):
    return merge_into_user_cart(
        db=db,
        user_id=current_user.id,
        payload=payload,
        header_guest_token=x_cart_token,
    )


@router.post(
    "/checkout",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Đặt hàng từ giỏ hàng",
    description=(
        "Tạo đơn hàng mua sắm (`order_type=BUY`) từ toàn bộ hoặc các mục được chọn trong giỏ hàng. "
        "Server tự tính tổng tiền, kiểm tra & trừ tồn kho, lưu chi tiết vào `order_items` và xóa các mục đã đặt khỏi giỏ."
    ),
)
def checkout_my_cart(
    payload: CartCheckoutRequest,
    identity: tuple[int | None, str | None] = Depends(_resolve_cart_identity),
    db: Session = Depends(get_db),
):
    user_id, guest_token = identity
    cart = get_or_create_cart(db=db, user_id=user_id, guest_token=guest_token)
    return checkout_cart(db=db, cart=cart, payload=payload, user_id=user_id)
