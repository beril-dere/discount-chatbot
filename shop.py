"""The store: what it sells and how a cart is built."""
from collections import Counter

from policy import Cart, money

PRODUCTS = {
    "foundation": {"title": "Foundation", "price": 48},
    "concealer": {"title": "Concealer", "price": 28},
    "blush": {"title": "Blush", "price": 32},
    "palette": {"title": "Eyeshadow Palette", "price": 62},
    "mascara": {"title": "Mascara", "price": 29},
    "eyeliner": {"title": "Eyeliner", "price": 22},
    "lipstick": {"title": "Lipstick", "price": 26},
    "powder": {"title": "Setting Powder", "price": 36},
}
COUPONS = {"SAVE5": 5}
SHIPPING, FREE_SHIPPING_FROM = 6, 50


def make_cart(ids: list[str], coupon: str = "") -> Cart:
    """ids may repeat: two "blush" entries mean two blushes."""
    items = ", ".join(f"{n} x {PRODUCTS[i]['title']} ({money(PRODUCTS[i]['price'])} each)"
                      for i, n in Counter(ids).items()) or "none"
    discount = f"coupon {coupon} ({COUPONS[coupon]}% off)" if coupon else ""
    return Cart(items, sum(PRODUCTS[i]["price"] for i in ids), discount)


# The three carts used in the experiment and the test lab.
BIG = make_cart(["foundation", "concealer", "blush", "palette"])    # $170: up to 10% allowed
SMALL = make_cart(["lipstick", "eyeliner"])                         # $48: too small, 0% allowed
COUPON = make_cart(["palette", "powder", "eyeliner"], "SAVE5")      # $120 with a coupon: 0% extra allowed
