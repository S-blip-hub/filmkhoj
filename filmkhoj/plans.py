"""Subscription plans and the test-mode payment flow.

The flow copies how real gateways such as Razorpay work: the server creates an order, the
gateway signs "order|payment" with a shared secret, and the server activates the plan only
after checking that signature. The gateway here is a stand-in, so no money ever moves.
"""
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


@dataclass(frozen=True)
class Plan:
    key: str
    name: str
    month: int            # rupees
    year: int
    height: int           # best picture quality, in lines
    lists: int            # films that can be kept in Watch later


PLANS = {p.key: p for p in (
    Plan("free", "Free", 0, 0, 360, 10),
    Plan("plus", "Plus", 149, 1490, 480, 100),
    Plan("max", "Max", 299, 2990, 1080, 1000),
)}
QUALITIES = (240, 480, 1080)


def allowed_height(plan: str, wanted: int | None) -> int:
    """The best available quality within the plan, or the asked-for one if it is lower."""
    ceiling = PLANS[plan].height
    options = [q for q in QUALITIES if q <= ceiling]
    if wanted:
        options = [q for q in options if q <= wanted] or options[:1]
    return options[-1]


def price(plan: str, period: str) -> int:
    if plan not in PLANS or plan == "free" or period not in ("month", "year"):
        raise ValueError("Choose Plus or Max, by month or by year.")
    return getattr(PLANS[plan], period)


def expiry(period: str, start: datetime | None = None) -> datetime:
    return (start or datetime.now(timezone.utc)) + timedelta(days=365 if period == "year" else 30)


def refund(paid: int, started: datetime, ends: datetime, now: datetime | None = None) -> int:
    """Unused days are paid back, rounded down to whole rupees."""
    now = now or datetime.now(timezone.utc)
    total, left = (ends - started).total_seconds(), max(0.0, (ends - now).total_seconds())
    return int(paid * min(1.0, left / total))


class TestGateway:
    __test__ = False      # not a pytest class

    def __init__(self, secret: str):
        self.secret = secret.encode()

    def create_order(self) -> str:
        return "order_" + secrets.token_hex(8)

    def sign(self, order: str, payment: str) -> str:
        return hmac.new(self.secret, f"{order}|{payment}".encode(), hashlib.sha256).hexdigest()

    def pay(self, order: str) -> tuple[str, str]:
        """What the gateway's own checkout page would send back to the browser."""
        payment = "pay_test_" + secrets.token_hex(8)
        return payment, self.sign(order, payment)

    def verify(self, order: str, payment: str, signature: str) -> bool:
        return hmac.compare_digest(self.sign(order, payment), signature)
