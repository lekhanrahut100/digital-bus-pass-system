"""Landing page, contact form and public pass verification."""
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for

from models import BusPass, BusRoute, ContactMessage, Payment, db
from payments import mark_failed, mark_paid, payments_enabled, verify_webhook_signature
from utils import EMAIL_RE

bp = Blueprint("public", __name__)


@bp.route("/")
def index():
    routes = BusRoute.query.filter_by(is_active=True).order_by(BusRoute.route_number).limit(6).all()
    return render_template("index.html", routes=routes)


@bp.route("/contact", methods=["POST"])
def contact():
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    subject = request.form.get("subject", "").strip()
    message = request.form.get("message", "").strip()
    if not name or not message or not EMAIL_RE.match(email):
        flash("Please enter your name, a valid email address and a message.", "danger")
    elif len(message) > 3000:
        flash("Your message is too long (3000 characters max).", "danger")
    else:
        db.session.add(ContactMessage(name=name[:120], email=email[:150],
                                      subject=subject[:200], message=message))
        db.session.commit()
        flash("Thanks! Your message has been sent. We'll get back to you soon.", "success")
    return redirect(url_for("public.index") + "#contact")


@bp.route("/verify/<token>")
def verify(token):
    bus_pass = BusPass.query.filter_by(verify_token=token).first()
    return render_template("verify.html", bus_pass=bus_pass)


@bp.route("/verify", methods=["GET"])
def verify_lookup():
    code = request.args.get("code", "").strip().upper()
    if code:
        bus_pass = BusPass.query.filter_by(pass_code=code).first()
        if bus_pass:
            return redirect(url_for("public.verify", token=bus_pass.verify_token))
        flash(f"No pass found with ID {code}.", "danger")
    return render_template("verify.html", bus_pass=None, lookup=True)


@bp.route("/payments/razorpay/webhook", methods=["POST"])
@payments_enabled
def razorpay_webhook():
    """Server-to-server confirmation from Razorpay (configure it in the Razorpay dashboard).

    Catches payments where the student closed the browser before returning to the site.
    """
    body = request.get_data()
    if not verify_webhook_signature(body, request.headers.get("X-Razorpay-Signature")):
        abort(400)
    event = request.get_json(silent=True) or {}
    entity = event.get("payload", {}).get("payment", {}).get("entity", {})
    order_id = entity.get("order_id")
    payment = Payment.query.filter_by(provider_order_id=order_id, provider="razorpay").first() if order_id else None
    if payment:
        if event.get("event") in ("payment.captured", "order.paid"):
            mark_paid(payment, entity.get("id"), entity.get("method"))
        elif event.get("event") == "payment.failed":
            mark_failed(payment, entity.get("error_description"))
    else:
        current_app.logger.info("Webhook for unknown order %s ignored", order_id)
    return {"status": "ok"}
