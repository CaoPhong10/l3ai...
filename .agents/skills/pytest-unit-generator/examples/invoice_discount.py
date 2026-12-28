"""Target business-logic module for S06 (`pytest-unit-generator`) evaluation.

Implements deterministic B2B invoice discount & loyalty cap calculations with
strict `Decimal` types, keyword-only arguments, and domain-specific exceptions.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP


class PricingDomainError(ValueError):
    """Base error for invoice pricing violations."""


class NegativeSubtotalError(PricingDomainError):
    """Raised when subtotal is negative."""


class InvalidTierError(PricingDomainError):
    """Raised when customer tier is unknown."""


class InvalidCouponRateError(PricingDomainError):
    """Raised when coupon_pct is outside [0, 50]."""


TIER_BASE_DISCOUNTS: dict[str, Decimal] = {
    "standard": Decimal("0.00"),
    "silver": Decimal("0.05"),
    "gold": Decimal("0.10"),
    "enterprise": Decimal("0.18"),
}

MAX_COMBINED_DISCOUNT_RATE = Decimal("0.30")  # Hard 30% margin-protection cap


def calculate_net_invoice(
    *,
    subtotal: Decimal,
    tier: str,
    coupon_pct: Decimal = Decimal("0"),
) -> dict[str, Decimal]:
    """Compute final payable invoice breakdown using HALF_UP cent rounding.

    Contract notes:
    - All arguments are keyword-only.
    - `subtotal` and `coupon_pct` MUST be `Decimal` (rejects `float` to prevent IEEE-754 drift).
    - `coupon_pct` is expressed in percentage points (e.g., `Decimal("15")` = 15%), allowed `[0, 50]`.
    - Combined discount rate (`tier_rate + coupon_pct/100`) is capped at `0.30` (30%).
    """
    if isinstance(subtotal, float) or isinstance(coupon_pct, float):
        raise TypeError("Money and percentage inputs must be Decimal, not float.")
    if not isinstance(subtotal, Decimal) or not isinstance(coupon_pct, Decimal):
        raise TypeError("subtotal and coupon_pct must be Decimal instances.")

    if subtotal < Decimal("0"):
        raise NegativeSubtotalError(f"Subtotal cannot be negative: {subtotal}")

    norm_tier = tier.strip().lower()
    if norm_tier not in TIER_BASE_DISCOUNTS:
        raise InvalidTierError(f"Unsupported tier '{tier}'. Allowed: {sorted(TIER_BASE_DISCOUNTS)}")

    if coupon_pct < Decimal("0") or coupon_pct > Decimal("50"):
        raise InvalidCouponRateError(f"coupon_pct must be between 0 and 50; got {coupon_pct}")

    tier_rate = TIER_BASE_DISCOUNTS[norm_tier]
    coupon_rate = coupon_pct / Decimal("100")
    effective_rate = min(tier_rate + coupon_rate, MAX_COMBINED_DISCOUNT_RATE)

    quant = Decimal("0.01")
    gross = subtotal.quantize(quant, rounding=ROUND_HALF_UP)
    discount_amount = (gross * effective_rate).quantize(quant, rounding=ROUND_HALF_UP)
    net_payable = gross - discount_amount

    return {
        "gross": gross,
        "effective_rate": effective_rate.quantize(Decimal("0.0001")),
        "discount_amount": discount_amount,
        "net_payable": net_payable,
    }
