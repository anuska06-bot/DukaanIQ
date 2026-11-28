from decimal import Decimal, ROUND_HALF_UP
from typing import Union

PAISE_PER_RUPEE = Decimal("100")
ZERO_DECIMAL = Decimal("0")
QTY_QUANT = Decimal("0.001")
PAISE_QUANT = Decimal("1")


def to_decimal(value: Union[int, float, str, Decimal]) -> Decimal:
    """Convert numeric input safely to Decimal without float binary artifacts."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    return Decimal(str(value).strip())


def rupees_to_paise(amount: Union[int, float, str, Decimal]) -> int:
    """Convert a rupee amount to integer paise using half-up rounding."""
    dec = to_decimal(amount)
    paise = (dec * PAISE_PER_RUPEE).quantize(PAISE_QUANT, rounding=ROUND_HALF_UP)
    return int(paise)


def paise_to_rupees(paise: int) -> Decimal:
    """Convert integer paise to a Decimal rupee value with 2 decimal places."""
    return (Decimal(paise) / PAISE_PER_RUPEE).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def multiply_qty_paise(qty: Union[int, str, Decimal], unit_paise: int) -> int:
    """Multiply a Decimal quantity by integer paise and round half-up to integer paise."""
    dec_qty = to_decimal(qty)
    total = (dec_qty * Decimal(unit_paise)).quantize(PAISE_QUANT, rounding=ROUND_HALF_UP)
    return int(total)


def quantize_qty(qty: Union[int, float, str, Decimal]) -> Decimal:
    """Normalize quantity to 3 decimal places."""
    return to_decimal(qty).quantize(QTY_QUANT, rounding=ROUND_HALF_UP)


def format_inr(paise: int) -> str:
    """Format integer paise as an INR string (e.g. Rs 250.00)."""
    sign = "-" if paise < 0 else ""
    rupees = paise_to_rupees(abs(paise))
    return f"{sign}Rs {rupees:,.2f}"
