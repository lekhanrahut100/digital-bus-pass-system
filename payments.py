"""Payment gateway integration (Razorpay) and pass issuing.

Two modes:
  * razorpay - used when RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET are set. Orders are
               created through the Razorpay Orders API and every payment is verified
               with its HMAC-SHA256 signature before the pass is issued.
  * test     - used when no keys are configured. A clearly labelled simulated checkout
               lets you demo the full flow without any real money.

The Razorpay REST API is called with the standard library, so no extra package is needed.
"""
import base64
import hashlib
import hmac
import json
import secrets
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from decimal import Decimal

from functools import wraps

from flask import abort, current_app, url_for

from models import BusPass, Payment, db, notify
from utils import new_pass_code

RAZORPAY_API = "https://api.razorpay.com/v1"


def payments_enabled(view):
    """404 every payment page while online payment is switched off."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_app.config.get("PAYMENTS_ENABLED"):
            abort(404)
        return view(*args, **kwargs)
    return wrapped


class PaymentError(Exception):
    """Raised when the gateway rejects or cannot process a request."""


def gateway_mode():
    cfg = current_app.config
    return "razorpay" if cfg.get("RAZORPAY_KEY_ID") and cfg.get("RAZORPAY_KEY_SECRET") else "test"


def to_paise(amount):
    return int((Decimal(amount) * 100).quantize(Decimal("1")))


def next_receipt_no():
    year = datetime.now().year
    count = Payment.query.filter(Payment.receipt_no.like(f"RCPT-{year}-%")).count()
    while True:
        count += 1
        code = f"RCPT-{year}-{count:05d}"
        if not Payment.query.filter_by(receipt_no=code).first():
            return code


# ---------------------------------------------------------------- Razorpay API
def _razorpay_request(method, path, payload=None):
    cfg = current_app.config
    token = base64.b64encode(f"{cfg['RAZORPAY_KEY_ID']}:{cfg['RAZORPAY_KEY_SECRET']}".encode()).decode()
    req = urllib.request.Request(
        RAZORPAY_API + path, method=method,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Authorization": f"Basic {token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read().decode()).get("error", {}).get("description", "")
        except Exception:
            detail = ""
        current_app.logger.error("Razorpay %s %s failed: %s %s", method, path, e.code, detail)
        raise PaymentError(detail or "The payment gateway rejected the request.") from e
    except (urllib.error.URLError, TimeoutError) as e:
        current_app.logger.error("Razorpay unreachable: %s", e)
        raise PaymentError("Could not reach the payment gateway. Check your internet connection and try again.") from e


def start_payment(application):
    """Create a Payment row plus a gateway order for an application awaiting payment."""
    payment = Payment(receipt_no=next_receipt_no(), application_id=application.id,
                      student_id=application.student_id, amount=application.amount,
                      currency=current_app.config["PAYMENT_CURRENCY"], provider=gateway_mode())
    if payment.provider == "razorpay":
        order = _razorpay_request("POST", "/orders", {
            "amount": to_paise(application.amount),
            "currency": payment.currency,
            "receipt": payment.receipt_no,
            "notes": {"application": application.app_code, "route": application.route.route_number},
        })
        payment.provider_order_id = order["id"]
    else:
        payment.provider_order_id = "test_order_" + secrets.token_hex(8)
    db.session.add(payment)
    db.session.commit()
    return payment


def verify_checkout_signature(order_id, payment_id, signature):
    """Razorpay Checkout signature: HMAC_SHA256(order_id + "|" + payment_id, key_secret)."""
    secret = current_app.config["RAZORPAY_KEY_SECRET"].encode()
    expected = hmac.new(secret, f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


def verify_webhook_signature(body, signature):
    secret = current_app.config.get("RAZORPAY_WEBHOOK_SECRET")
    if not secret:
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


def fetch_payment_method(payment_id):
    """Best-effort lookup of how the student paid (upi/card/...); never blocks issuing."""
    try:
        return _razorpay_request("GET", f"/payments/{payment_id}").get("method")
    except PaymentError:
        return None


# ---------------------------------------------------------------- completing
def issue_pass(application):
    """Create the digital pass for an approved application and notify the student."""
    if application.bus_pass:
        return application.bus_pass
    today = date.today()
    days = current_app.config["VALIDITY_DAYS"].get(application.validity, 30)
    bus_pass = BusPass(pass_code=new_pass_code(), application_id=application.id,
                       student_id=application.student_id, route_id=application.route_id,
                       issue_date=today, expiry_date=today + timedelta(days=days - 1))
    db.session.add(bus_pass)
    db.session.flush()
    notify(application.student_id, "Your bus pass is ready! 🎉",
           f"Your digital pass {bus_pass.pass_code} for route {application.route.route_number} is valid until "
           f"{bus_pass.expiry_date:%d %b %Y}.", "success",
           url_for("student.view_pass", code=bus_pass.pass_code))
    return bus_pass


def mark_paid(payment, provider_payment_id=None, method=None):
    """Record a successful payment and issue the pass. Safe to call more than once."""
    if payment.status == "Paid":
        return payment.application.bus_pass
    payment.status = "Paid"
    payment.paid_at = datetime.utcnow()
    payment.failure_reason = None
    payment.provider_payment_id = provider_payment_id or payment.provider_payment_id
    payment.method = method or payment.method
    notify(payment.student_id, "Payment received",
           f"We received {payment.currency} {payment.amount:,.2f} for application {payment.application.app_code}. "
           f"Receipt {payment.receipt_no}.", "success",
           url_for("student.payment_receipt", pid=payment.id))
    bus_pass = issue_pass(payment.application)
    db.session.commit()
    return bus_pass


def mark_failed(payment, reason):
    if payment.status != "Paid":
        payment.status = "Failed"
        payment.failure_reason = (reason or "Payment was not completed.")[:300]
        db.session.commit()
