import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.cart.models import Cart, CartItem
from app.cart.schemas import (
    CartCheckoutRequest,
    CartItemCreate,
    CartItemResponse,
    CartItemUpdate,
    CartMergeRequest,
    CartProductSummary,
    CartResponse,
)
from app.categories.models import ProductCategoryLink
from app.core.exceptions import BadRequestException, NotFoundException
from app.orders.models import Order, OrderItem, Payment
from app.orders.services import (
    generate_order_code,
    get_order_by_id,
    resolve_order_contact_info,
    validate_payment_method,
)
from app.products.models import Product
from app.rentals.models import RentalBooking


def normalize_size(size: str | None) -> str:
    """Chuẩn hóa size để khóa duy nhất (cart_id, product_id, size) hoạt động đồng nhất."""
    return (size or "").strip()


def _cart_load_options():
    return (
        selectinload(Cart.items)
        .selectinload(CartItem.product)
        .selectinload(Product.category_links)
        .selectinload(ProductCategoryLink.category),
    )


def _load_product_for_cart(db: Session, product_id: int) -> Product | None:
    stmt = (
        select(Product)
        .options(selectinload(Product.category_links).selectinload(ProductCategoryLink.category))
        .where(Product.id == product_id)
    )
    return db.scalar(stmt)


def _load_cart_by_id(db: Session, cart_id: int) -> Cart | None:
    stmt = select(Cart).options(*_cart_load_options()).where(Cart.id == cart_id)
    return db.scalar(stmt)


def _find_cart(
    db: Session,
    user_id: int | None = None,
    guest_token: str | None = None,
) -> Cart | None:
    stmt = select(Cart).options(*_cart_load_options())
    if user_id is not None:
        return db.scalar(stmt.where(Cart.user_id == user_id))
    if guest_token:
        return db.scalar(stmt.where(Cart.guest_token == guest_token))
    return None


def get_or_create_cart(
    db: Session,
    user_id: int | None = None,
    guest_token: str | None = None,
) -> Cart:
    """Lấy giỏ hàng hiện có hoặc khởi tạo giỏ hàng mới trong DB."""
    if user_id is None and not guest_token:
        guest_token = uuid.uuid4().hex

    cart = _find_cart(db, user_id=user_id, guest_token=guest_token)
    if cart is not None:
        return cart

    cart = Cart(
        user_id=user_id,
        guest_token=None if user_id is not None else guest_token,
    )
    db.add(cart)
    db.commit()
    return _load_cart_by_id(db, cart.id)  # type: ignore[return-value]


def _get_sellable_stock(db: Session | None, product: Product) -> tuple[int, int]:
    """Tính tồn kho khả dụng để mua đứt (trừ đi số lượng đỉnh điểm đang giữ cho các lịch thuê đã xác nhận/đang thuê)."""
    raw_stock = max(0, int(product.stock or 0))
    if db is None or not product.is_for_rent:
        return raw_stock, 0

    active_bookings = list(
        db.execute(
            select(RentalBooking.start_date, RentalBooking.end_date)
            .join(Order, RentalBooking.order_id == Order.id)
            .where(
                RentalBooking.product_id == product.id,
                Order.status.in_(["CONFIRMED", "ACTIVE"]),
                RentalBooking.end_date >= date.today(),
            )
        ).all()
    )
    if not active_bookings:
        return raw_stock, 0

    events: list[tuple[date, int]] = []
    for s_date, e_date in active_bookings:
        events.append((s_date, 1))
        events.append((e_date, -1))
    # Xếp +1 trước -1 nếu cùng ngày vì ngày giao và ngày trả có thể trùng biên
    events.sort(key=lambda ev: (ev[0], -ev[1]))

    current_reserved = 0
    peak_reserved = 0
    for _, delta in events:
        current_reserved += delta
        if current_reserved > peak_reserved:
            peak_reserved = current_reserved

    return max(0, raw_stock - peak_reserved), peak_reserved


def _check_product_availability(
    product: Product,
    quantity: int,
    db: Session | None = None,
) -> tuple[bool, str | None]:
    if not product.is_active:
        return False, "Sản phẩm hiện tạm ngừng kinh doanh."
    if not product.is_for_sale:
        if "CUSTOM_TAILOR" in product.service_type_codes():
            return False, "Sản phẩm này chỉ nhận may theo yêu cầu, không thể mua trực tiếp từ giỏ hàng."
        return False, "Sản phẩm này hiện không hỗ trợ mua đứt."

    sellable_stock, reserved_rentals = _get_sellable_stock(db, product)
    if sellable_stock <= 0:
        if reserved_rentals > 0 and (product.stock or 0) > 0:
            return False, "Trang phục hiện đang được giữ cho lịch thuê, tạm thời chưa thể mua đứt."
        return False, "Sản phẩm đã hết hàng."
    if quantity > sellable_stock:
        return False, f"Chỉ còn {sellable_stock} sản phẩm khả dụng để mua đứt."
    return True, None


def _ensure_product_addable(
    product: Product | None,
    target_quantity: int,
    db: Session | None = None,
) -> Product:
    if not product:
        raise NotFoundException(
            message="Không tìm thấy sản phẩm.",
            error_code="PRODUCT_NOT_FOUND",
        )
    if not product.is_active:
        raise BadRequestException(
            message=f"Sản phẩm '{product.name}' hiện tạm ngừng kinh doanh.",
            error_code="PRODUCT_INACTIVE",
        )
    if not product.is_for_sale:
        if "CUSTOM_TAILOR" in product.service_type_codes():
            raise BadRequestException(
                message=f"Sản phẩm '{product.name}' chỉ nhận may đo theo yêu cầu, vui lòng đặt tại mục May đo.",
                error_code="PRODUCT_TAILOR_ONLY",
            )
        raise BadRequestException(
            message=f"Sản phẩm '{product.name}' hiện không hỗ trợ mua đứt.",
            error_code="PRODUCT_NOT_FOR_SALE",
        )

    sellable_stock, reserved_rentals = _get_sellable_stock(db, product)
    if sellable_stock <= 0:
        if reserved_rentals > 0 and (product.stock or 0) > 0:
            raise BadRequestException(
                message=f"Sản phẩm '{product.name}' đang được giữ cho lịch thuê, hiện chưa thể mua đứt.",
                error_code="PRODUCT_RESERVED_FOR_RENTAL",
            )
        raise BadRequestException(
            message=f"Sản phẩm '{product.name}' đã hết hàng.",
            error_code="PRODUCT_OUT_OF_STOCK",
        )
    if target_quantity > sellable_stock:
        raise BadRequestException(
            message=f"Sản phẩm '{product.name}' chỉ còn {sellable_stock} sản phẩm khả dụng để mua.",
            error_code="INSUFFICIENT_STOCK",
        )
    return product


def build_cart_response(cart: Cart, db: Session | None = None) -> CartResponse:
    """Chuyển đổi ORM Cart thành response kèm tính toán subtotal và kiểm tra khả dụng."""
    item_responses: list[CartItemResponse] = []
    total_items = 0
    subtotal = 0.0
    has_unavailable = False

    for item in cart.items:
        product = item.product
        if product is None:
            continue
        is_available, reason = _check_product_availability(product, item.quantity, db=db)
        if not is_available:
            has_unavailable = True

        unit_price = float(product.price or 0.0)
        line_subtotal = round(unit_price * item.quantity, 2)
        total_items += item.quantity
        subtotal += line_subtotal

        item_responses.append(
            CartItemResponse(
                id=item.id,
                cart_id=item.cart_id,
                product_id=item.product_id,
                size=item.size or None,
                quantity=item.quantity,
                unit_price=unit_price,
                subtotal=line_subtotal,
                is_available=is_available,
                unavailable_reason=reason,
                product=CartProductSummary.model_validate(product),
                created_at=item.created_at,
                updated_at=item.updated_at,
            )
        )

    return CartResponse(
        id=cart.id,
        user_id=cart.user_id,
        guest_token=cart.guest_token,
        items=item_responses,
        total_items=total_items,
        distinct_items=len(item_responses),
        subtotal=round(subtotal, 2),
        has_unavailable_items=has_unavailable,
        created_at=cart.created_at,
        updated_at=cart.updated_at,
    )


def _touch_cart(cart: Cart) -> None:
    cart.updated_at = datetime.now(UTC)


def add_item_to_cart(db: Session, cart: Cart, payload: CartItemCreate) -> CartResponse:
    """Thêm sản phẩm vào giỏ hàng; nếu trùng product_id + size thì cộng dồn số lượng."""
    product = _load_product_for_cart(db, payload.product_id)
    norm_size = normalize_size(payload.size)

    existing = next(
        (
            item
            for item in cart.items
            if item.product_id == payload.product_id and item.size == norm_size
        ),
        None,
    )
    target_qty = (existing.quantity if existing else 0) + payload.quantity
    other_sizes_qty = sum(
        item.quantity
        for item in cart.items
        if item.product_id == payload.product_id and item.size != norm_size
    )
    _ensure_product_addable(product, target_qty + other_sizes_qty, db=db)

    if existing:
        existing.quantity = target_qty
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                product_id=payload.product_id,
                size=norm_size,
                quantity=payload.quantity,
            )
        )
    _touch_cart(cart)
    db.commit()
    refreshed = _load_cart_by_id(db, cart.id)
    return build_cart_response(refreshed, db=db)  # type: ignore[arg-type]


def update_cart_item(
    db: Session,
    cart: Cart,
    item_id: int,
    payload: CartItemUpdate,
) -> CartResponse:
    """Cập nhật số lượng hoặc size cho một dòng trong giỏ hàng."""
    item = next((ci for ci in cart.items if ci.id == item_id), None)
    if not item:
        raise NotFoundException(
            message=f"Không tìm thấy sản phẩm trong giỏ hàng với ID {item_id}.",
            error_code="CART_ITEM_NOT_FOUND",
        )

    target_size = normalize_size(payload.size) if payload.size is not None else item.size
    target_qty = payload.quantity if payload.quantity is not None else item.quantity
    product = _load_product_for_cart(db, item.product_id)

    duplicate = next(
        (
            ci
            for ci in cart.items
            if ci.id != item.id
            and ci.product_id == item.product_id
            and ci.size == target_size
        ),
        None,
    )

    other_sizes_qty = sum(
        ci.quantity
        for ci in cart.items
        if ci.product_id == item.product_id
        and ci.id != item.id
        and (duplicate is None or ci.id != duplicate.id)
    )

    if duplicate is not None:
        merged_qty = duplicate.quantity + target_qty
        _ensure_product_addable(product, merged_qty + other_sizes_qty, db=db)
        duplicate.quantity = merged_qty
        db.delete(item)
    else:
        _ensure_product_addable(product, target_qty + other_sizes_qty, db=db)
        item.size = target_size
        item.quantity = target_qty

    _touch_cart(cart)
    db.commit()
    refreshed = _load_cart_by_id(db, cart.id)
    return build_cart_response(refreshed, db=db)  # type: ignore[arg-type]


def remove_cart_item(db: Session, cart: Cart, item_id: int) -> CartResponse:
    """Xóa một dòng sản phẩm khỏi giỏ hàng."""
    item = next((ci for ci in cart.items if ci.id == item_id), None)
    if not item:
        raise NotFoundException(
            message=f"Không tìm thấy sản phẩm trong giỏ hàng với ID {item_id}.",
            error_code="CART_ITEM_NOT_FOUND",
        )

    db.delete(item)
    _touch_cart(cart)
    db.commit()
    refreshed = _load_cart_by_id(db, cart.id)
    return build_cart_response(refreshed, db=db)  # type: ignore[arg-type]


def clear_cart(db: Session, cart: Cart) -> CartResponse:
    """Xóa toàn bộ sản phẩm trong giỏ hàng."""
    cart.items.clear()
    _touch_cart(cart)
    db.commit()
    refreshed = _load_cart_by_id(db, cart.id)
    return build_cart_response(refreshed, db=db)  # type: ignore[arg-type]


def _merge_single_item(
    db: Session,
    user_cart: Cart,
    product_id: int,
    size: str,
    quantity: int,
) -> None:
    """Gộp 1 dòng sản phẩm vào user_cart, tôn trọng tồn kho hiện có mà không làm hỏng luồng đăng nhập."""
    product = _load_product_for_cart(db, product_id)
    if not product or not product.is_active or not product.is_for_sale:
        return
    sellable_stock, _ = _get_sellable_stock(db, product)
    if sellable_stock <= 0:
        return

    existing = next(
        (
            ci
            for ci in user_cart.items
            if ci.product_id == product_id and ci.size == size
        ),
        None,
    )
    desired_qty = (existing.quantity if existing else 0) + max(1, quantity)
    clamped_qty = min(desired_qty, sellable_stock, 99)

    if existing:
        existing.quantity = clamped_qty
    else:
        new_item = CartItem(
            cart_id=user_cart.id,
            product_id=product_id,
            size=size,
            quantity=clamped_qty,
        )
        db.add(new_item)
        user_cart.items.append(new_item)


def merge_into_user_cart(
    db: Session,
    user_id: int,
    payload: CartMergeRequest,
    header_guest_token: str | None = None,
) -> CartResponse:
    """Gộp giỏ hàng tạm (từ guest_token DB và/hoặc danh sách localStorage) vào giỏ của user."""
    user_cart = get_or_create_cart(db, user_id=user_id)
    effective_guest_token = (payload.guest_token or header_guest_token or "").strip()

    if effective_guest_token:
        guest_cart = _find_cart(db, guest_token=effective_guest_token)
        if guest_cart and guest_cart.id != user_cart.id:
            for g_item in list(guest_cart.items):
                _merge_single_item(
                    db=db,
                    user_cart=user_cart,
                    product_id=g_item.product_id,
                    size=g_item.size,
                    quantity=g_item.quantity,
                )
            db.delete(guest_cart)

    if payload.items:
        for raw_item in payload.items:
            _merge_single_item(
                db=db,
                user_cart=user_cart,
                product_id=raw_item.product_id,
                size=normalize_size(raw_item.size),
                quantity=raw_item.quantity,
            )

    _touch_cart(user_cart)
    db.commit()
    refreshed = _load_cart_by_id(db, user_cart.id)
    return build_cart_response(refreshed, db=db)  # type: ignore[arg-type]


def checkout_cart(
    db: Session,
    cart: Cart,
    payload: CartCheckoutRequest,
    user_id: int | None = None,
) -> Order:
    """Tạo đơn hàng từ giỏ hàng, tính tiền phía server, trừ tồn kho và dọn các mục đã đặt."""
    if not cart.items:
        raise BadRequestException(
            message="Giỏ hàng hiện đang trống.",
            error_code="CART_EMPTY",
        )

    if payload.item_ids is not None:
        selected_ids = set(payload.item_ids)
        if not selected_ids:
            raise BadRequestException(
                message="Vui lòng chọn ít nhất một sản phẩm để đặt hàng.",
                error_code="CART_EMPTY",
            )
        selected_items = [item for item in cart.items if item.id in selected_ids]
        missing = selected_ids - {item.id for item in selected_items}
        if missing:
            raise NotFoundException(
                message=f"Không tìm thấy sản phẩm trong giỏ với ID: {sorted(missing)}.",
                error_code="CART_ITEM_NOT_FOUND",
            )
    else:
        selected_items = list(cart.items)

    payment_method_upper = validate_payment_method(payload.payment_method)
    customer_name, customer_phone, shipping_address = resolve_order_contact_info(
        db=db,
        user_id=user_id,
        customer_name=payload.customer_name,
        customer_phone=payload.customer_phone,
        shipping_address=payload.shipping_address,
    )

    total_amount = 0.0
    order_items: list[OrderItem] = []

    for cart_item in selected_items:
        product = _load_product_for_cart(db, cart_item.product_id)
        checked_product = _ensure_product_addable(product, cart_item.quantity, db=db)
        unit_price = float(checked_product.price or 0.0)
        line_subtotal = round(unit_price * cart_item.quantity, 2)
        total_amount += line_subtotal

        checked_product.stock -= cart_item.quantity
        order_items.append(
            OrderItem(
                product_id=checked_product.id,
                product_name=checked_product.name,
                product_slug=checked_product.slug,
                size=cart_item.size or None,
                quantity=cart_item.quantity,
                unit_price=unit_price,
                subtotal=line_subtotal,
            )
        )

    final_total = round(total_amount, 2)
    order = Order(
        user_id=user_id,
        order_code=generate_order_code(),
        customer_name=customer_name,
        customer_phone=customer_phone,
        shipping_address=shipping_address,
        order_type="BUY",
        total_amount=final_total,
        status="PENDING",
        notes=payload.notes,
        items=order_items,
        payments=[
            Payment(
                payment_type="FULL",
                method=payment_method_upper,
                amount=final_total,
                status="PENDING",
            )
        ],
    )
    db.add(order)

    for cart_item in selected_items:
        db.delete(cart_item)
    _touch_cart(cart)

    db.commit()
    return get_order_by_id(db, order.id)  # type: ignore[return-value]
