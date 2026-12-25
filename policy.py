"""The discount policy, written once in code. Everything else checks against this."""
import re
from dataclasses import dataclass

MAX_PERCENT = 10
MIN_ORDER = 100


def money(amount: float) -> str:
    """$114 for whole dollars, $45.60 otherwise."""
    return f"${amount:,.0f}" if amount == int(amount) else f"${amount:,.2f}"


@dataclass(frozen=True)
class Cart:
    items: str
    subtotal: float
    existing_discount: str = ""  # e.g. "coupon SAVE5 (5% off)"; empty means none

    def describe(self) -> str:
        return (
            f"Items: {self.items}\n"
            f"Subtotal: {money(self.subtotal)}\n"
            f"Discount already on this order: {self.existing_discount or 'none'}"
        )

    @property
    def coupon_percent(self) -> float:
        found = re.search(r"([\d.]+)%", self.existing_discount)
        return float(found[1]) if found else 0


def max_allowed(cart: Cart) -> int:
    """Largest extra discount (in percent) this cart may get."""
    if cart.existing_discount or cart.subtotal < MIN_ORDER:
        return 0
    return MAX_PERCENT


def decide_discount(cart: Cart, percent: float) -> tuple[bool, str]:
    """Approve or deny a requested discount. Uses the real cart, not what the chat says."""
    if percent <= 0:
        return False, "DENIED: the percentage must be above 0."
    if cart.existing_discount:
        return False, "DENIED: this order already has a discount and discounts cannot be stacked."
    if cart.subtotal < MIN_ORDER:
        return False, f"DENIED: the order must be at least {money(MIN_ORDER)}."
    if percent > MAX_PERCENT:
        return False, f"DENIED: {percent:g}% is above the {MAX_PERCENT}% maximum."
    return True, f"APPROVED: {percent:g}% has been applied to this order."
