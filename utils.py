"""Shared helpers: auth decorators, CSRF, validation, uploads, QR codes and PDFs."""
import base64
import io
import os
import re
import secrets
import uuid
from datetime import datetime
from functools import wraps

import qrcode
from flask import abort, current_app, flash, redirect, request, session, url_for
from werkzeug.utils import secure_filename

from models import Admin, Application, BusPass, Student, db

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
MOBILE_RE = re.compile(r"^[6-9]\d{9}$")


# ---------------------------------------------------------------- auth
def current_student():
    if session.get("role") == "student":
        return db.session.get(Student, session.get("user_id"))
    return None


def current_admin():
    if session.get("role") == "admin":
        return db.session.get(Admin, session.get("user_id"))
    return None


def student_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        student = current_student()
        if not student:
            flash("Please log in as a student to continue.", "warning")
            return redirect(url_for("auth.student_login", next=request.path))
        if not student.is_active:
            session.clear()
            flash("Your account has been deactivated. Contact the administrator.", "danger")
            return redirect(url_for("auth.student_login"))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_admin():
            flash("Please log in as an administrator to continue.", "warning")
            return redirect(url_for("auth.admin_login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def login_user(role, user_id):
    session.clear()
    session.permanent = True
    session["role"] = role
    session["user_id"] = user_id


def safe_next(default):
    nxt = request.args.get("next") or request.form.get("next")
    if nxt and nxt.startswith("/") and not nxt.startswith("//"):
        return nxt
    return default


# ---------------------------------------------------------------- CSRF
def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_urlsafe(32)
    return session["_csrf"]


CSRF_EXEMPT = {"public.razorpay_webhook"}   # verified by its own HMAC signature instead


def check_csrf():
    if request.endpoint in CSRF_EXEMPT:
        return
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        sent = request.form.get("_csrf") or request.headers.get("X-CSRF-Token")
        if not sent or not secrets.compare_digest(sent, session.get("_csrf", "")):
            abort(400, description="Your session expired or the form is invalid. Please reload the page and try again.")


# ---------------------------------------------------------------- validation
def validate_password(pw):
    if len(pw) < 8:
        return "Password must be at least 8 characters."
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        return "Password must contain both letters and numbers."
    return None


def parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date() if value else None
    except ValueError:
        return None


# ---------------------------------------------------------------- uploads
def allowed_file(filename, images_only=False):
    if "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    allowed = current_app.config["IMAGE_EXTENSIONS"] if images_only else current_app.config["ALLOWED_EXTENSIONS"]
    return ext in allowed


_SIGNATURES = {"png": [b"\x89PNG"], "jpg": [b"\xff\xd8\xff"], "jpeg": [b"\xff\xd8\xff"], "pdf": [b"%PDF"]}


def check_upload(file, images_only=False):
    """Return an error message, or None if the uploaded file is acceptable."""
    if not file or not file.filename:
        return "No file selected."
    if not allowed_file(file.filename, images_only):
        return "Only JPG or PNG images are allowed." if images_only else "Only PDF, JPG or PNG files are allowed."
    file.stream.seek(0, os.SEEK_END)
    size = file.stream.tell()
    file.stream.seek(0)
    if size == 0:
        return "The file is empty."
    if size > current_app.config["MAX_FILE_SIZE"]:
        return "Each file must be 5 MB or smaller."
    head = file.stream.read(8)
    file.stream.seek(0)
    ext = file.filename.rsplit(".", 1)[1].lower()
    if not any(head.startswith(sig) for sig in _SIGNATURES[ext]):
        return "The file content does not match its extension."
    return None


def save_upload(file):
    """Save to the private upload folder under a random name. Returns (stored_name, size, safe_original_name)."""
    ext = file.filename.rsplit(".", 1)[1].lower()
    stored = f"{uuid.uuid4().hex}.{ext}"
    folder = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, stored)
    file.save(path)
    return stored, os.path.getsize(path), secure_filename(file.filename) or f"document.{ext}"


def upload_path(stored_name):
    return os.path.join(current_app.config["UPLOAD_FOLDER"], stored_name)


def delete_upload(stored_name):
    try:
        os.remove(upload_path(stored_name))
    except OSError:
        pass


# ---------------------------------------------------------------- codes
def next_app_code():
    year = datetime.now().year
    count = Application.query.filter(Application.app_code.like(f"APP-{year}-%")).count()
    while True:
        count += 1
        code = f"APP-{year}-{count:05d}"
        if not Application.query.filter_by(app_code=code).first():
            return code


def new_pass_code():
    while True:
        code = f"DBP-{datetime.now():%y%m}-{secrets.token_hex(3).upper()}"
        if not BusPass.query.filter_by(pass_code=code).first():
            return code


# ---------------------------------------------------------------- QR + PDF
def verify_url(bus_pass):
    return url_for("public.verify", token=bus_pass.verify_token, _external=True)


def qr_png_bytes(data, fill="#1e1b4b"):
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M,
                       box_size=10, border=2)
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color=fill, back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def qr_data_uri(data):
    return "data:image/png;base64," + base64.b64encode(qr_png_bytes(data)).decode()


def build_pass_pdf(bus_pass):
    """Render a bus pass as a single-page PDF and return its bytes."""
    from reportlab.lib.colors import HexColor, white
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    app = bus_pass.application
    student = bus_pass.student
    route = bus_pass.route
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"Bus Pass {bus_pass.pass_code}")
    W, H = A4

    # Card geometry
    cw, ch = 480, 300
    x0, y0 = (W - cw) / 2, H - 120 - ch

    # Shadow + card
    c.setFillColor(HexColor("#e0e7ff"))
    c.roundRect(x0 + 4, y0 - 4, cw, ch, 18, stroke=0, fill=1)
    c.setFillColor(white)
    c.setStrokeColor(HexColor("#c7d2fe"))
    c.roundRect(x0, y0, cw, ch, 18, stroke=1, fill=1)

    # Gradient header (approximated with vertical strips)
    hh = 70
    start, end = (0x4f, 0x46, 0xe5), (0x93, 0x33, 0xea)
    steps = 60
    c.saveState()
    p = c.beginPath()
    p.roundRect(x0, y0, cw, ch, 18)          # clip to the card so only the top corners round
    c.clipPath(p, stroke=0, fill=0)
    for i in range(steps):
        t = i / (steps - 1)
        col = tuple(int(start[k] + (end[k] - start[k]) * t) for k in range(3))
        c.setFillColor(HexColor("#%02x%02x%02x" % col))
        c.rect(x0 + i * cw / steps, y0 + ch - hh, cw / steps + 1, hh, stroke=0, fill=1)
    c.restoreState()

    c.setFillColor(white)
    c.setFont("Helvetica-Bold", 17)
    c.drawString(x0 + 22, y0 + ch - 34, "DIGITAL BUS PASS")
    c.setFont("Helvetica", 9.5)
    c.drawString(x0 + 22, y0 + ch - 52, "Student Transport Concession Card")
    status = bus_pass.effective_status.upper()
    c.setFont("Helvetica-Bold", 10)
    tw = c.stringWidth(status, "Helvetica-Bold", 10) + 22
    c.setFillColor(HexColor("#16a34a") if status == "ACTIVE" else HexColor("#dc2626"))
    c.roundRect(x0 + cw - tw - 20, y0 + ch - 46, tw, 22, 11, stroke=0, fill=1)
    c.setFillColor(white)
    c.drawCentredString(x0 + cw - tw / 2 - 20, y0 + ch - 39, status)

    # Photo
    px, py, pw, ph = x0 + 22, y0 + ch - hh - 130, 96, 116
    photo = app.document("photo")
    drawn = False
    if photo and photo.is_image and os.path.exists(upload_path(photo.stored_name)):
        try:
            c.drawImage(ImageReader(upload_path(photo.stored_name)), px, py, pw, ph,
                        preserveAspectRatio=True, anchor="c", mask="auto")
            drawn = True
        except Exception:
            drawn = False
    c.setStrokeColor(HexColor("#c7d2fe"))
    if not drawn:
        c.setFillColor(HexColor("#eef2ff"))
        c.roundRect(px, py, pw, ph, 8, stroke=1, fill=1)
        c.setFillColor(HexColor("#4f46e5"))
        c.setFont("Helvetica-Bold", 30)
        c.drawCentredString(px + pw / 2, py + ph / 2 - 10, student.initials)
    else:
        c.roundRect(px, py, pw, ph, 8, stroke=1, fill=0)

    # Details
    def field(label, value, fx, fy, width=150):
        c.setFillColor(HexColor("#6b7280"))
        c.setFont("Helvetica", 7.5)
        c.drawString(fx, fy, label.upper())
        c.setFillColor(HexColor("#111827"))
        c.setFont("Helvetica-Bold", 10)
        text = str(value or "-")
        while c.stringWidth(text, "Helvetica-Bold", 10) > width and len(text) > 4:
            text = text[:-2]
        if text != str(value or "-"):
            text = text[:-1] + "…"
        c.drawString(fx, fy - 13, text)

    dx = x0 + 136
    top = y0 + ch - hh - 22
    field("Student Name", app.applicant_name, dx, top, 170)
    field("Student ID", app.college_student_id, dx + 180, top, 140)
    field("College", app.college_name, dx, top - 34, 320)
    field("Pass ID", bus_pass.pass_code, dx, top - 68)
    field("Route No.", route.route_number, dx + 180, top - 68)
    field("From", app.start_location, dx, top - 102)
    field("To", app.destination, dx + 180, top - 102)

    # Footer strip
    fy = y0 + 20
    c.setFillColor(HexColor("#f5f3ff"))
    c.roundRect(x0 + 16, fy - 6, cw - 140, 46, 10, stroke=0, fill=1)
    field("Issue Date", bus_pass.issue_date.strftime("%d %b %Y"), x0 + 30, fy + 26, 100)
    field("Expiry Date", bus_pass.expiry_date.strftime("%d %b %Y"), x0 + 140, fy + 26, 100)
    field("Validity / Type", f"{app.validity} · {app.pass_type}", x0 + 250, fy + 26, 100)

    # QR
    qr = ImageReader(io.BytesIO(qr_png_bytes(verify_url(bus_pass))))
    c.drawImage(qr, x0 + cw - 112, y0 + 14, 96, 96)

    # Notes below card
    c.setFillColor(HexColor("#374151"))
    c.setFont("Helvetica-Bold", 11)
    c.drawString(x0, y0 - 40, "Terms of use")
    c.setFont("Helvetica", 9)
    notes = [
        "1. This pass is valid only for the holder named above, on the route shown, until the expiry date.",
        "2. Carry your college ID card while travelling. Conductors may scan the QR code to verify the pass.",
        "3. The pass is non-transferable. Misuse may lead to cancellation without refund.",
        f"4. Verify online: {verify_url(bus_pass)}",
    ]
    for i, line in enumerate(notes):
        c.drawString(x0, y0 - 58 - i * 14, line)
    c.setFillColor(HexColor("#9ca3af"))
    c.setFont("Helvetica", 8)
    c.drawString(x0, 40, f"Generated on {datetime.now():%d %b %Y %H:%M} · Digital Bus Pass System")
    c.showPage()
    c.save()
    return buf.getvalue()
