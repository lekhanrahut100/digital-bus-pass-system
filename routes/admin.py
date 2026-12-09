"""Admin area: dashboard, applications, routes, passes, students, messages."""
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from flask import (Blueprint, Response, abort, current_app, flash, redirect, render_template,
                   request, url_for)
from sqlalchemy import func, or_

from models import (Application, BusPass, BusRoute, ContactMessage, Payment, Student, db,
                    expire_passes, notify)
from payments import issue_pass, mark_paid, next_receipt_no, payments_enabled
from utils import (admin_required, build_pass_pdf, current_admin, delete_upload, parse_date,
                   qr_data_uri, verify_url)

bp = Blueprint("admin", __name__, url_prefix="/admin")
PER_PAGE = 10


@bp.app_context_processor
def admin_counts():
    if request.blueprint == "admin":
        return {"pending_count": Application.query.filter_by(status="Pending").count(),
                "unread_messages": ContactMessage.query.filter_by(is_read=False).count()}
    return {}


# ---------------------------------------------------------------- dashboard
@bp.route("/")
@bp.route("/dashboard")
@admin_required
def dashboard():
    expire_passes()
    counts = dict(db.session.query(Application.status, func.count(Application.id))
                  .group_by(Application.status).all())
    stats = {
        "students": Student.query.count(),
        "applications": sum(counts.values()),
        "pending": counts.get("Pending", 0),
        "approved": counts.get("Approved", 0),
        "rejected": counts.get("Rejected", 0),
        "active_passes": BusPass.query.filter(BusPass.status == "Active",
                                              BusPass.expiry_date >= date.today()).count(),
        "revenue": db.session.query(func.coalesce(func.sum(Payment.amount), 0))
                     .filter(Payment.status == "Paid").scalar(),
        "awaiting_payment": Application.query.filter(Application.status == "Approved",
                                                     ~Application.bus_pass.has()).count(),
    }
    # Applications per month for the last 6 months
    today = date.today()
    months = []
    y, m = today.year, today.month
    for _ in range(6):
        months.append((y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    months.reverse()
    start = datetime(months[0][0], months[0][1], 1)
    monthly = {k: 0 for k in months}
    for (submitted,) in db.session.query(Application.submitted_at).filter(Application.submitted_at >= start):
        key = (submitted.year, submitted.month)
        if key in monthly:
            monthly[key] += 1
    month_labels = [date(yy, mm, 1).strftime("%b %Y") for yy, mm in months]

    top_routes = (db.session.query(BusRoute.route_number, func.count(Application.id).label("n"))
                  .join(Application, Application.route_id == BusRoute.id)
                  .group_by(BusRoute.route_number).order_by(func.count(Application.id).desc())
                  .limit(6).all())
    recent = Application.query.order_by(Application.submitted_at.desc()).limit(6).all()
    expiring = (BusPass.query.filter(BusPass.status == "Active", BusPass.expiry_date >= today,
                                     BusPass.expiry_date <= today + timedelta(days=7))
                .order_by(BusPass.expiry_date).limit(5).all())
    chart = {
        "months": month_labels, "monthly": list(monthly.values()),
        "status": [stats["approved"], stats["pending"], stats["rejected"]],
        "routes": [r[0] for r in top_routes], "route_counts": [r[1] for r in top_routes],
    }
    return render_template("admin/dashboard.html", stats=stats, chart=chart, recent=recent,
                           expiring=expiring)


# ---------------------------------------------------------------- applications
@bp.route("/applications")
@admin_required
def applications():
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    route_id = request.args.get("route", "")
    sort = request.args.get("sort", "newest")
    query = Application.query.join(Student)
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Application.app_code.ilike(like), Application.applicant_name.ilike(like),
                                 Application.college_student_id.ilike(like), Student.email.ilike(like),
                                 Application.college_name.ilike(like)))
    if status in ("Pending", "Approved", "Rejected"):
        query = query.filter(Application.status == status)
    if route_id.isdigit():
        query = query.filter(Application.route_id == int(route_id))
    order = {"newest": Application.submitted_at.desc(), "oldest": Application.submitted_at.asc(),
             "name": Application.applicant_name.asc(), "status": Application.status.asc()}
    query = query.order_by(order.get(sort, Application.submitted_at.desc()))
    page = query.paginate(page=request.args.get("page", 1, type=int), per_page=PER_PAGE, error_out=False)
    routes = BusRoute.query.order_by(BusRoute.route_number).all()
    return render_template("admin/applications.html", page=page, q=q, status=status,
                           route_id=route_id, sort=sort, routes=routes)


def _get_application(app_id):
    a = db.session.get(Application, app_id)
    if not a:
        abort(404)
    return a


@bp.route("/applications/<int:app_id>")
@admin_required
def application_detail(app_id):
    a = _get_application(app_id)
    history = (Application.query.filter(Application.student_id == a.student_id, Application.id != a.id)
               .order_by(Application.submitted_at.desc()).all())
    return render_template("admin/application_detail.html", a=a, history=history)


@bp.route("/applications/<int:app_id>/approve", methods=["POST"])
@admin_required
def approve(app_id):
    a = _get_application(app_id)
    if a.status != "Pending":
        flash(f"Application {a.app_code} has already been {a.status.lower()}.", "warning")
        return redirect(url_for("admin.application_detail", app_id=a.id))
    if not request.form.get("verified"):
        flash("Please confirm you have verified the student's details and documents.", "danger")
        return redirect(url_for("admin.application_detail", app_id=a.id))
    a.status = "Approved"
    paid_online = current_app.config["PAYMENTS_ENABLED"] and a.amount and a.amount > 0
    a.admin_remarks = (request.form.get("remarks", "").strip()[:500]
                       or ("Documents verified." if paid_online else "Documents verified. Pass issued."))
    a.reviewed_at = datetime.utcnow()
    a.reviewed_by = current_admin().id
    if not paid_online:
        # Payments off (or nothing to pay): issue the pass straight away.
        bus_pass = issue_pass(a)
        db.session.commit()
        flash(f"Application {a.app_code} approved. Pass {bus_pass.pass_code} generated.", "success")
    else:
        notify(a.student_id, "Approved — pay to get your pass",
               f"Application {a.app_code} was approved. Pay ₹{a.amount:,.0f} online to receive your "
               "digital pass instantly.", "success",
               url_for("student.application_detail", app_id=a.id))
        db.session.commit()
        flash(f"Application {a.app_code} approved. The student has been asked to pay ₹{a.amount:,.0f}; "
              "the pass is generated automatically once payment succeeds.", "success")
    return redirect(url_for("admin.application_detail", app_id=a.id))


@bp.route("/applications/<int:app_id>/mark-paid", methods=["POST"])
@admin_required
@payments_enabled
def mark_paid_counter(app_id):
    """Record a cash/counter payment for an approved application and issue the pass."""
    a = _get_application(app_id)
    if not a.awaiting_payment:
        flash("This application is not waiting for payment.", "warning")
        return redirect(url_for("admin.application_detail", app_id=a.id))
    reference = request.form.get("reference", "").strip()[:64]
    payment = Payment(receipt_no=next_receipt_no(), application_id=a.id, student_id=a.student_id,
                      amount=a.amount, currency=current_app.config["PAYMENT_CURRENCY"], provider="counter",
                      provider_payment_id=reference or None, method=request.form.get("method", "cash")[:30],
                      recorded_by=current_admin().id)
    db.session.add(payment)
    db.session.flush()
    bus_pass = mark_paid(payment)
    flash(f"Payment recorded (receipt {payment.receipt_no}). Pass {bus_pass.pass_code} generated.", "success")
    return redirect(url_for("admin.application_detail", app_id=a.id))


@bp.route("/applications/<int:app_id>/reject", methods=["POST"])
@admin_required
def reject(app_id):
    a = _get_application(app_id)
    remarks = request.form.get("remarks", "").strip()
    if a.status != "Pending":
        flash(f"Application {a.app_code} has already been {a.status.lower()}.", "warning")
    elif len(remarks) < 5:
        flash("Please give the student a reason for rejection (at least 5 characters).", "danger")
    else:
        a.status = "Rejected"
        a.admin_remarks = remarks[:500]
        a.reviewed_at = datetime.utcnow()
        a.reviewed_by = current_admin().id
        notify(a.student_id, "Application rejected",
               f"Application {a.app_code} was rejected: {a.admin_remarks}", "danger",
               url_for("student.application_detail", app_id=a.id))
        db.session.commit()
        flash(f"Application {a.app_code} rejected and the student has been notified.", "info")
    return redirect(url_for("admin.application_detail", app_id=a.id))


# ---------------------------------------------------------------- routes
def _route_from_form(route=None):
    f = {k: request.form.get(k, "").strip() for k in
         ("route_number", "start_point", "destination", "via", "distance_km",
          "fare_monthly", "fare_quarterly", "fare_yearly")}
    errors = {}
    f["route_number"] = f["route_number"].upper()
    if not f["route_number"]:
        errors["route_number"] = "Route number is required."
    else:
        clash = BusRoute.query.filter_by(route_number=f["route_number"]).first()
        if clash and (not route or clash.id != route.id):
            errors["route_number"] = "This route number already exists."
    if len(f["start_point"]) < 2:
        errors["start_point"] = "Starting point is required."
    if len(f["destination"]) < 2:
        errors["destination"] = "Destination is required."
    values = {}
    for key in ("distance_km", "fare_monthly", "fare_quarterly", "fare_yearly"):
        if f[key] == "":
            values[key] = None
            continue
        try:
            v = Decimal(f[key])
            if v <= 0:
                raise InvalidOperation
            values[key] = v
        except InvalidOperation:
            errors[key] = "Enter a positive number."
    if not errors and not any(values[k] for k in ("fare_monthly", "fare_quarterly", "fare_yearly")):
        errors["fare_monthly"] = "Offer at least one validity option (enter a fare)."
    if errors:
        return None, f, errors
    route = route or BusRoute()
    route.route_number, route.start_point, route.destination = f["route_number"], f["start_point"], f["destination"]
    route.via = f["via"] or None
    route.distance_km = float(values["distance_km"]) if values["distance_km"] else None
    route.fare_monthly, route.fare_quarterly, route.fare_yearly = (
        values["fare_monthly"], values["fare_quarterly"], values["fare_yearly"])
    route.is_active = bool(request.form.get("is_active"))
    return route, f, {}


@bp.route("/routes")
@admin_required
def routes():
    q = request.args.get("q", "").strip()
    avail = request.args.get("availability", "")
    query = BusRoute.query
    if q:
        like = f"%{q}%"
        query = query.filter(or_(BusRoute.route_number.ilike(like), BusRoute.start_point.ilike(like),
                                 BusRoute.destination.ilike(like), BusRoute.via.ilike(like)))
    if avail == "active":
        query = query.filter_by(is_active=True)
    elif avail == "inactive":
        query = query.filter_by(is_active=False)
    usage = dict(db.session.query(Application.route_id, func.count(Application.id))
                 .group_by(Application.route_id).all())
    return render_template("admin/routes.html", routes=query.order_by(BusRoute.route_number).all(),
                           q=q, availability=avail, usage=usage)


@bp.route("/routes/new", methods=["GET", "POST"])
@admin_required
def route_new():
    if request.method == "POST":
        route, f, errors = _route_from_form()
        if errors:
            flash("Please fix the highlighted fields.", "danger")
            return render_template("admin/route_form.html", f=f, errors=errors, route=None), 400
        db.session.add(route)
        db.session.commit()
        flash(f"Route {route.route_number} added.", "success")
        return redirect(url_for("admin.routes"))
    return render_template("admin/route_form.html", f={"is_active": "1"}, errors={}, route=None)


@bp.route("/routes/<int:route_id>/edit", methods=["GET", "POST"])
@admin_required
def route_edit(route_id):
    route = db.session.get(BusRoute, route_id) or abort(404)
    if request.method == "POST":
        updated, f, errors = _route_from_form(route)
        if errors:
            db.session.rollback()
            flash("Please fix the highlighted fields.", "danger")
            return render_template("admin/route_form.html", f=f, errors=errors, route=route), 400
        db.session.commit()
        flash(f"Route {route.route_number} updated.", "success")
        return redirect(url_for("admin.routes"))
    f = {"route_number": route.route_number, "start_point": route.start_point,
         "destination": route.destination, "via": route.via or "",
         "distance_km": route.distance_km or "", "fare_monthly": route.fare_monthly or "",
         "fare_quarterly": route.fare_quarterly or "", "fare_yearly": route.fare_yearly or "",
         "is_active": "1" if route.is_active else ""}
    return render_template("admin/route_form.html", f=f, errors={}, route=route)


@bp.route("/routes/<int:route_id>/toggle", methods=["POST"])
@admin_required
def route_toggle(route_id):
    route = db.session.get(BusRoute, route_id) or abort(404)
    route.is_active = not route.is_active
    db.session.commit()
    flash(f"Route {route.route_number} is now {'available' if route.is_active else 'unavailable'}.", "success")
    return redirect(request.referrer or url_for("admin.routes"))


@bp.route("/routes/<int:route_id>/delete", methods=["POST"])
@admin_required
def route_delete(route_id):
    route = db.session.get(BusRoute, route_id) or abort(404)
    if route.applications.count():
        flash(f"Route {route.route_number} has applications linked to it and can't be deleted. "
              "Mark it unavailable instead.", "warning")
    else:
        db.session.delete(route)
        db.session.commit()
        flash(f"Route {route.route_number} deleted.", "success")
    return redirect(url_for("admin.routes"))


# ---------------------------------------------------------------- passes
@bp.route("/passes")
@admin_required
def passes():
    expire_passes()
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    sort = request.args.get("sort", "newest")
    query = BusPass.query.join(Application, BusPass.application_id == Application.id)
    if q:
        like = f"%{q}%"
        query = query.filter(or_(BusPass.pass_code.ilike(like), Application.college_student_id.ilike(like),
                                 Application.applicant_name.ilike(like)))
    if status in ("Active", "Expired", "Suspended", "Cancelled"):
        query = query.filter(BusPass.status == status)
    order = {"newest": BusPass.created_at.desc(), "expiry": BusPass.expiry_date.asc(),
             "expiry_desc": BusPass.expiry_date.desc()}
    page = query.order_by(order.get(sort, BusPass.created_at.desc())).paginate(
        page=request.args.get("page", 1, type=int), per_page=PER_PAGE, error_out=False)
    return render_template("admin/passes.html", page=page, q=q, status=status, sort=sort,
                           today=date.today())


@bp.route("/passes/<int:pass_id>/update", methods=["POST"])
@admin_required
def pass_update(pass_id):
    p = db.session.get(BusPass, pass_id) or abort(404)
    new_status = request.form.get("status", p.status)
    new_expiry = parse_date(request.form.get("expiry_date", ""))
    if new_status not in ("Active", "Suspended", "Cancelled", "Expired"):
        flash("Invalid pass status.", "danger")
    elif not new_expiry or new_expiry < p.issue_date:
        flash("Expiry date must be a valid date on or after the issue date.", "danger")
    else:
        changes = []
        if new_expiry != p.expiry_date:
            changes.append(f"expiry changed to {new_expiry:%d %b %Y}")
            p.expiry_date = new_expiry
        if new_status == "Expired" and new_expiry >= date.today():
            new_status = "Active" if p.status == "Expired" else p.status
        if new_status != p.status:
            changes.append(f"status changed to {new_status}")
            p.status = new_status
        if changes:
            notify(p.student_id, "Bus pass updated",
                   f"Your pass {p.pass_code}: " + ", ".join(changes) + ".",
                   "warning" if p.status in ("Suspended", "Cancelled") else "info",
                   url_for("student.view_pass", code=p.pass_code))
            db.session.commit()
            flash(f"Pass {p.pass_code} updated: " + ", ".join(changes) + ".", "success")
        else:
            flash("No changes made.", "info")
    return redirect(request.referrer or url_for("admin.passes"))


@bp.route("/passes/<code>")
@admin_required
def pass_view(code):
    p = BusPass.query.filter_by(pass_code=code).first_or_404()
    return render_template("student/pass_view.html", p=p, qr=qr_data_uri(verify_url(p)),
                           verify_link=verify_url(p), admin_view=True)


@bp.route("/passes/<code>/pdf")
@admin_required
def pass_pdf(code):
    p = BusPass.query.filter_by(pass_code=code).first_or_404()
    return Response(build_pass_pdf(p), mimetype="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{p.pass_code}.pdf"'})


# ---------------------------------------------------------------- payments
@bp.route("/payments")
@admin_required
@payments_enabled
def payments():
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    provider = request.args.get("provider", "")
    query = Payment.query.join(Application, Payment.application_id == Application.id)
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Payment.receipt_no.ilike(like), Payment.provider_payment_id.ilike(like),
                                 Payment.provider_order_id.ilike(like), Application.app_code.ilike(like),
                                 Application.applicant_name.ilike(like), Application.college_student_id.ilike(like)))
    if status in ("Created", "Paid", "Failed"):
        query = query.filter(Payment.status == status)
    if provider in ("razorpay", "test", "counter"):
        query = query.filter(Payment.provider == provider)
    page = query.order_by(Payment.created_at.desc()).paginate(
        page=request.args.get("page", 1, type=int), per_page=PER_PAGE, error_out=False)
    totals = dict(db.session.query(Payment.status, func.coalesce(func.sum(Payment.amount), 0))
                  .group_by(Payment.status).all())
    return render_template("admin/payments.html", page=page, q=q, status=status, provider=provider,
                           totals=totals)


# ---------------------------------------------------------------- students
@bp.route("/students")
@admin_required
def students():
    q = request.args.get("q", "").strip()
    state = request.args.get("state", "")
    sort = request.args.get("sort", "newest")
    query = Student.query
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Student.name.ilike(like), Student.email.ilike(like),
                                 Student.mobile.ilike(like), Student.college_student_id.ilike(like),
                                 Student.college_name.ilike(like)))
    if state == "active":
        query = query.filter_by(is_active=True)
    elif state == "inactive":
        query = query.filter_by(is_active=False)
    order = {"newest": Student.created_at.desc(), "oldest": Student.created_at.asc(),
             "name": Student.name.asc()}
    page = query.order_by(order.get(sort, Student.created_at.desc())).paginate(
        page=request.args.get("page", 1, type=int), per_page=PER_PAGE, error_out=False)
    return render_template("admin/students.html", page=page, q=q, state=state, sort=sort)


@bp.route("/students/<int:sid>")
@admin_required
def student_detail(sid):
    s = db.session.get(Student, sid) or abort(404)
    apps = s.applications.order_by(Application.submitted_at.desc()).all()
    passes = s.passes.order_by(BusPass.created_at.desc()).all()
    return render_template("admin/student_detail.html", s=s, apps=apps, passes=passes)


@bp.route("/students/<int:sid>/toggle", methods=["POST"])
@admin_required
def student_toggle(sid):
    s = db.session.get(Student, sid) or abort(404)
    s.is_active = not s.is_active
    db.session.commit()
    flash(f"{s.name}'s account has been {'activated' if s.is_active else 'deactivated'}.", "success")
    return redirect(request.referrer or url_for("admin.students"))


@bp.route("/students/<int:sid>/delete", methods=["POST"])
@admin_required
def student_delete(sid):
    s = db.session.get(Student, sid) or abort(404)
    for a in s.applications:
        for d in a.documents:
            delete_upload(d.stored_name)
    name = s.name
    db.session.delete(s)
    db.session.commit()
    flash(f"Student account '{name}' and all related records were deleted.", "success")
    return redirect(url_for("admin.students"))


# ---------------------------------------------------------------- messages
@bp.route("/messages")
@admin_required
def messages():
    msgs = ContactMessage.query.order_by(ContactMessage.created_at.desc()).all()
    return render_template("admin/messages.html", msgs=msgs)


@bp.route("/messages/<int:mid>/<action>", methods=["POST"])
@admin_required
def message_action(mid, action):
    m = db.session.get(ContactMessage, mid) or abort(404)
    if action == "read":
        m.is_read = not m.is_read
    elif action == "delete":
        db.session.delete(m)
    else:
        abort(400)
    db.session.commit()
    flash("Message deleted." if action == "delete" else "Message updated.", "success")
    return redirect(url_for("admin.messages"))
