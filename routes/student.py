"""Student area: dashboard, profile, applications, passes, notifications."""
from flask import (Blueprint, Response, abort, current_app, flash, redirect, render_template, request,
                   url_for)
from sqlalchemy import func

from models import (Application, BusPass, BusRoute, Document, Notification, Payment, db,
                    expire_passes, notify)
from payments import (PaymentError, fetch_payment_method, gateway_mode, mark_failed, mark_paid,
                      payments_enabled, start_payment, to_paise, verify_checkout_signature)
from utils import (MOBILE_RE, build_pass_pdf, check_upload, current_student, delete_upload,
                   next_app_code, parse_date, qr_data_uri, save_upload, student_required,
                   validate_password, verify_url)

bp = Blueprint("student", __name__, url_prefix="/student")

REQUIRED_DOCS = ("college_id", "identity_proof", "photo")


@bp.route("/dashboard")
@student_required
def dashboard():
    expire_passes()
    s = current_student()
    apps = s.applications
    stats = {
        "total": apps.count(),
        "approved": apps.filter_by(status="Approved").count(),
        "pending": apps.filter_by(status="Pending").count(),
        "active": sum(1 for p in s.passes if p.is_valid),
    }
    active_pass = next((p for p in s.passes.order_by(BusPass.expiry_date.desc()) if p.is_valid), None)
    latest_app = apps.order_by(Application.submitted_at.desc()).first()
    recent = apps.order_by(Application.submitted_at.desc()).limit(5).all()
    notes = s.notifications.order_by(Notification.created_at.desc()).limit(5).all()
    return render_template("student/dashboard.html", s=s, stats=stats, active_pass=active_pass,
                           latest_app=latest_app, recent=recent, notes=notes)


@bp.route("/profile", methods=["GET", "POST"])
@student_required
def profile():
    s = current_student()
    errors = {}
    if request.method == "POST":
        f = {k: request.form.get(k, "").strip() for k in
             ("name", "mobile", "college_name", "college_student_id", "course",
              "year_of_study", "gender", "dob", "address")}
        if len(f["name"]) < 3:
            errors["name"] = "Please enter your full name."
        if not MOBILE_RE.match(f["mobile"]):
            errors["mobile"] = "Enter a valid 10-digit mobile number."
        dob = parse_date(f["dob"])
        if f["dob"] and not dob:
            errors["dob"] = "Enter a valid date."
        if errors:
            flash("Please fix the highlighted fields.", "danger")
        else:
            s.name, s.mobile = f["name"], f["mobile"]
            s.college_name = f["college_name"] or None
            s.college_student_id = f["college_student_id"].upper() or None
            s.course = f["course"] or None
            s.year_of_study = f["year_of_study"] or None
            s.gender = f["gender"] or None
            s.dob = dob
            s.address = f["address"][:300] or None
            db.session.commit()
            flash("Profile updated successfully.", "success")
            return redirect(url_for("student.profile"))
    return render_template("student/profile.html", s=s, errors=errors)


@bp.route("/password", methods=["POST"])
@student_required
def change_password():
    s = current_student()
    current = request.form.get("current_password", "")
    new = request.form.get("new_password", "")
    confirm = request.form.get("confirm_password", "")
    if not s.check_password(current):
        flash("Your current password is incorrect.", "danger")
    elif (err := validate_password(new)):
        flash(err, "danger")
    elif new != confirm:
        flash("New passwords do not match.", "danger")
    else:
        s.set_password(new)
        db.session.commit()
        flash("Password changed successfully.", "success")
    return redirect(url_for("student.profile") + "#security")


@bp.route("/routes")
@student_required
def routes():
    q = request.args.get("q", "").strip()
    query = BusRoute.query.filter_by(is_active=True)
    if q:
        like = f"%{q}%"
        query = query.filter(BusRoute.route_number.ilike(like) | BusRoute.start_point.ilike(like)
                             | BusRoute.destination.ilike(like) | BusRoute.via.ilike(like))
    return render_template("student/routes.html", routes=query.order_by(BusRoute.route_number).all(), q=q)


@bp.route("/apply", methods=["GET", "POST"])
@student_required
def apply():
    s = current_student()
    routes = BusRoute.query.filter_by(is_active=True).order_by(BusRoute.route_number).all()
    pending = s.applications.filter_by(status="Pending").first()
    if pending:
        flash(f"You already have a pending application ({pending.app_code}). "
              "Please wait for it to be reviewed before applying again.", "warning")
        return redirect(url_for("student.application_detail", app_id=pending.id))

    form = {
        "applicant_name": s.name, "college_name": s.college_name or "",
        "college_student_id": s.college_student_id or "", "course": s.course or "",
        "year_of_study": s.year_of_study or "", "route_id": request.args.get("route", ""),
        "start_location": "", "destination": "", "validity": "", "pass_type": "Regular",
    }
    errors = {}
    if request.method == "POST":
        form = {k: request.form.get(k, "").strip() for k in form}
        route = db.session.get(BusRoute, int(form["route_id"])) if form["route_id"].isdigit() else None
        for key, msg in (("applicant_name", "Enter your full name."),
                         ("college_name", "Enter your college name."),
                         ("college_student_id", "Enter your college student ID."),
                         ("start_location", "Enter your starting location."),
                         ("destination", "Enter your destination.")):
            if len(form[key]) < 2:
                errors[key] = msg
        if not route or not route.is_active:
            errors["route_id"] = "Select an available bus route."
        elif form["validity"] not in route.fares():
            errors["validity"] = "Select a validity period offered on this route."
        if form["pass_type"] not in current_app.config["PASS_TYPES"]:
            errors["pass_type"] = "Select a pass type."
        if not request.form.get("declaration"):
            errors["declaration"] = "Please confirm the declaration."

        files = {t: request.files.get(t) for t in ("college_id", "identity_proof", "photo", "other")}
        for doc_type, file in files.items():
            if doc_type in REQUIRED_DOCS or (file and file.filename):
                err = check_upload(file, images_only=(doc_type == "photo"))
                if err:
                    errors[doc_type] = err

        if errors:
            flash("Please fix the highlighted fields and re-attach your documents.", "danger")
            return render_template("student/apply.html", routes=routes, form=form, errors=errors), 400

        application = Application(
            app_code=next_app_code(), student_id=s.id, route_id=route.id,
            applicant_name=form["applicant_name"], college_name=form["college_name"],
            college_student_id=form["college_student_id"].upper(), course=form["course"] or None,
            year_of_study=form["year_of_study"] or None, start_location=form["start_location"],
            destination=form["destination"], validity=form["validity"], pass_type=form["pass_type"],
            amount=route.fares()[form["validity"]],
        )
        db.session.add(application)
        db.session.flush()
        saved = []
        try:
            for doc_type, file in files.items():
                if file and file.filename:
                    stored, size, original = save_upload(file)
                    saved.append(stored)
                    db.session.add(Document(application_id=application.id, doc_type=doc_type,
                                            original_name=original, stored_name=stored,
                                            mime_type=file.mimetype, size_bytes=size))
            # Keep the profile in sync with what the student just entered.
            s.college_name = s.college_name or application.college_name
            s.college_student_id = s.college_student_id or application.college_student_id
            s.course = s.course or application.course
            s.year_of_study = s.year_of_study or application.year_of_study
            notify(s.id, "Application submitted",
                   f"Your application {application.app_code} for route {route.route_number} is under review.",
                   "info", url_for("student.application_detail", app_id=application.id))
            db.session.commit()
        except Exception:
            db.session.rollback()
            for name in saved:
                delete_upload(name)
            raise
        flash(f"Application {application.app_code} submitted successfully! "
              "You'll be notified once it is reviewed.", "success")
        return redirect(url_for("student.application_detail", app_id=application.id))
    return render_template("student/apply.html", routes=routes, form=form, errors=errors)


def _own_application(app_id):
    application = db.session.get(Application, app_id)
    if not application or application.student_id != current_student().id:
        abort(404)
    return application


@bp.route("/applications")
@student_required
def applications():
    s = current_student()
    status = request.args.get("status", "")
    query = s.applications
    if status in ("Pending", "Approved", "Rejected"):
        query = query.filter_by(status=status)
    counts = dict(db.session.query(Application.status, func.count(Application.id))
                  .filter(Application.student_id == s.id).group_by(Application.status).all())
    return render_template("student/applications.html",
                           apps=query.order_by(Application.submitted_at.desc()).all(),
                           status=status, counts=counts)


@bp.route("/applications/<int:app_id>")
@student_required
def application_detail(app_id):
    return render_template("student/application_detail.html", a=_own_application(app_id))


@bp.route("/applications/<int:app_id>/withdraw", methods=["POST"])
@student_required
def withdraw(app_id):
    a = _own_application(app_id)
    if a.status != "Pending":
        flash("Only pending applications can be withdrawn.", "warning")
        return redirect(url_for("student.application_detail", app_id=a.id))
    for d in a.documents:
        delete_upload(d.stored_name)
    code = a.app_code
    db.session.delete(a)
    db.session.commit()
    flash(f"Application {code} was withdrawn.", "info")
    return redirect(url_for("student.applications"))


@bp.route("/passes")
@student_required
def passes():
    expire_passes()
    s = current_student()
    all_passes = s.passes.order_by(BusPass.created_at.desc()).all()
    active = [p for p in all_passes if p.is_valid]
    previous = [p for p in all_passes if not p.is_valid]
    return render_template("student/passes.html", active=active, previous=previous)


def _own_pass(code):
    p = BusPass.query.filter_by(pass_code=code).first()
    if not p or p.student_id != current_student().id:
        abort(404)
    return p


@bp.route("/passes/<code>")
@student_required
def view_pass(code):
    p = _own_pass(code)
    return render_template("student/pass_view.html", p=p, qr=qr_data_uri(verify_url(p)),
                           verify_link=verify_url(p))


@bp.route("/passes/<code>/pdf")
@student_required
def pass_pdf(code):
    p = _own_pass(code)
    disposition = "inline" if request.args.get("view") else "attachment"
    return Response(build_pass_pdf(p), mimetype="application/pdf",
                    headers={"Content-Disposition": f'{disposition}; filename="{p.pass_code}.pdf"'})


@bp.route("/notifications")
@student_required
def notifications():
    s = current_student()
    notes = s.notifications.order_by(Notification.created_at.desc()).all()
    return render_template("student/notifications.html", notes=notes)


@bp.route("/notifications/read-all", methods=["POST"])
@student_required
def read_all():
    current_student().notifications.filter_by(is_read=False).update({"is_read": True})
    db.session.commit()
    flash("All notifications marked as read.", "success")
    return redirect(request.referrer or url_for("student.notifications"))


@bp.route("/notifications/<int:nid>/open")
@student_required
def open_notification(nid):
    n = db.session.get(Notification, nid)
    if not n or n.student_id != current_student().id:
        abort(404)
    n.is_read = True
    db.session.commit()
    return redirect(n.link or url_for("student.notifications"))


# ---------------------------------------------------------------- payments
def _own_payment(pid):
    payment = db.session.get(Payment, pid)
    if not payment or payment.student_id != current_student().id:
        abort(404)
    return payment


@bp.route("/applications/<int:app_id>/pay", methods=["POST"])
@student_required
@payments_enabled
def pay(app_id):
    """Create a gateway order and show the checkout page."""
    a = _own_application(app_id)
    if not a.awaiting_payment:
        flash("This application doesn't need a payment right now.", "info")
        return redirect(url_for("student.application_detail", app_id=a.id))
    try:
        payment = start_payment(a)
    except PaymentError as e:
        flash(str(e), "danger")
        return redirect(url_for("student.application_detail", app_id=a.id))
    return render_template("student/pay.html", a=a, payment=payment, mode=payment.provider,
                           amount_paise=to_paise(payment.amount),
                           key_id=current_app.config["RAZORPAY_KEY_ID"])


@bp.route("/payments/<int:pid>/verify", methods=["POST"])
@student_required
@payments_enabled
def verify_payment(pid):
    """Razorpay Checkout posts here after a successful payment."""
    payment = _own_payment(pid)
    if payment.status == "Paid":
        return redirect(url_for("student.payment_receipt", pid=payment.id))
    if payment.provider != "razorpay":
        abort(400)
    order_id = request.form.get("razorpay_order_id", "")
    payment_id = request.form.get("razorpay_payment_id", "")
    signature = request.form.get("razorpay_signature", "")
    if order_id != payment.provider_order_id or not verify_checkout_signature(order_id, payment_id, signature):
        current_app.logger.warning("Payment signature mismatch for payment %s", payment.id)
        mark_failed(payment, "Payment verification failed (signature mismatch).")
        flash("We couldn't verify this payment. If money was deducted, it will be confirmed automatically "
              "or refunded by the bank. Please contact the transport office with your receipt number "
              f"{payment.receipt_no}.", "danger")
        return redirect(url_for("student.application_detail", app_id=payment.application_id))
    bus_pass = mark_paid(payment, payment_id, fetch_payment_method(payment_id))
    flash(f"Payment successful! Your bus pass {bus_pass.pass_code} is ready.", "success")
    return redirect(url_for("student.payment_receipt", pid=payment.id, new=1))


@bp.route("/payments/<int:pid>/failed", methods=["POST"])
@student_required
@payments_enabled
def payment_failed(pid):
    """Checkout reports a failed or cancelled payment."""
    payment = _own_payment(pid)
    reason = request.form.get("reason", "").strip() or "Payment was cancelled."
    mark_failed(payment, reason)
    flash(f"Payment not completed: {payment.failure_reason} You can try again.", "warning")
    return redirect(url_for("student.application_detail", app_id=payment.application_id))


@bp.route("/payments/<int:pid>/test", methods=["POST"])
@student_required
@payments_enabled
def test_payment(pid):
    """Simulated checkout used when no Razorpay keys are configured."""
    payment = _own_payment(pid)
    if payment.provider != "test" or gateway_mode() != "test":
        abort(400)
    if payment.status == "Paid":
        return redirect(url_for("student.payment_receipt", pid=payment.id))
    if request.form.get("outcome") == "success":
        method = request.form.get("method", "upi")[:30]
        bus_pass = mark_paid(payment, "test_pay_" + payment.provider_order_id[-8:], method)
        flash(f"Test payment successful! Your bus pass {bus_pass.pass_code} is ready.", "success")
        return redirect(url_for("student.payment_receipt", pid=payment.id, new=1))
    mark_failed(payment, "Simulated failure: payment declined by the bank.")
    flash("Test payment failed (simulated). You can try again.", "warning")
    return redirect(url_for("student.application_detail", app_id=payment.application_id))


@bp.route("/payments/<int:pid>/receipt")
@student_required
@payments_enabled
def payment_receipt(pid):
    payment = _own_payment(pid)
    if payment.status != "Paid":
        abort(404)
    return render_template("student/receipt.html", payment=payment, a=payment.application)


@bp.route("/payments")
@student_required
@payments_enabled
def payments():
    rows = current_student().payments.order_by(Payment.created_at.desc()).all()
    return render_template("student/payments.html", payments=rows)
