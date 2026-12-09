"""Database models for the Digital Bus Pass System."""
import secrets
from datetime import datetime, date

from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()


class PasswordMixin:
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Student(PasswordMixin, db.Model):
    __tablename__ = "students"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False, index=True)
    mobile = db.Column(db.String(15), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    college_name = db.Column(db.String(200))
    college_student_id = db.Column(db.String(50))
    course = db.Column(db.String(100))
    year_of_study = db.Column(db.String(20))
    gender = db.Column(db.String(20))
    dob = db.Column(db.Date)
    address = db.Column(db.String(300))
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    applications = db.relationship("Application", backref="student", lazy="dynamic",
                                   cascade="all, delete-orphan")
    passes = db.relationship("BusPass", backref="student", lazy="dynamic",
                             cascade="all, delete-orphan")
    notifications = db.relationship("Notification", backref="student", lazy="dynamic",
                                    cascade="all, delete-orphan")

    @property
    def initials(self):
        parts = [p for p in self.name.split() if p]
        return "".join(p[0] for p in parts[:2]).upper() or "S"

    @property
    def profile_complete(self):
        return all([self.college_name, self.college_student_id, self.course])

    @property
    def unread_count(self):
        return self.notifications.filter_by(is_read=False).count()

    @property
    def latest_notifications(self):
        return self.notifications.order_by(Notification.created_at.desc()).limit(4).all()


class Admin(PasswordMixin, db.Model):
    __tablename__ = "admins"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(60), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class BusRoute(db.Model):
    __tablename__ = "bus_routes"
    id = db.Column(db.Integer, primary_key=True)
    route_number = db.Column(db.String(20), unique=True, nullable=False)
    start_point = db.Column(db.String(120), nullable=False)
    destination = db.Column(db.String(120), nullable=False)
    via = db.Column(db.String(300))
    distance_km = db.Column(db.Float)
    # A NULL fare means that validity option is not offered on this route.
    fare_monthly = db.Column(db.Numeric(10, 2))
    fare_quarterly = db.Column(db.Numeric(10, 2))
    fare_yearly = db.Column(db.Numeric(10, 2))
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    applications = db.relationship("Application", backref="route", lazy="dynamic")
    passes = db.relationship("BusPass", backref="route", lazy="dynamic")

    @property
    def label(self):
        return f"{self.route_number} · {self.start_point} → {self.destination}"

    def fares(self):
        """Ordered dict of validity -> fare for the options this route offers."""
        out = {}
        for key, val in (("Monthly", self.fare_monthly), ("Quarterly", self.fare_quarterly),
                         ("Yearly", self.fare_yearly)):
            if val is not None:
                out[key] = float(val)
        return out


class Application(db.Model):
    __tablename__ = "applications"
    id = db.Column(db.Integer, primary_key=True)
    app_code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    student_id = db.Column(db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"),
                           nullable=False, index=True)
    route_id = db.Column(db.Integer, db.ForeignKey("bus_routes.id"), nullable=False)
    applicant_name = db.Column(db.String(120), nullable=False)
    college_name = db.Column(db.String(200), nullable=False)
    college_student_id = db.Column(db.String(50), nullable=False)
    course = db.Column(db.String(100))
    year_of_study = db.Column(db.String(20))
    start_location = db.Column(db.String(120), nullable=False)
    destination = db.Column(db.String(120), nullable=False)
    validity = db.Column(db.String(20), nullable=False)      # Monthly/Quarterly/Yearly
    pass_type = db.Column(db.String(30), nullable=False)
    amount = db.Column(db.Numeric(10, 2))
    status = db.Column(db.String(20), default="Pending", nullable=False, index=True)
    admin_remarks = db.Column(db.String(500))
    submitted_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    reviewed_at = db.Column(db.DateTime)
    reviewed_by = db.Column(db.Integer, db.ForeignKey("admins.id"))

    reviewer = db.relationship("Admin")
    documents = db.relationship("Document", backref="application", lazy="select",
                                cascade="all, delete-orphan")
    bus_pass = db.relationship("BusPass", backref="application", uselist=False,
                               cascade="all, delete-orphan")

    payments = db.relationship("Payment", backref="application", lazy="select",
                               cascade="all, delete-orphan", order_by="Payment.created_at.desc()")

    def document(self, doc_type):
        return next((d for d in self.documents if d.doc_type == doc_type), None)

    @property
    def paid_payment(self):
        return next((p for p in self.payments if p.status == "Paid"), None)

    @property
    def awaiting_payment(self):
        """Approved by the admin, but the pass is waiting for the fare to be paid."""
        from flask import current_app
        return current_app.config.get("PAYMENTS_ENABLED", False) and self.status == "Approved" and self.bus_pass is None and not self.paid_payment

    @property
    def stage_label(self):
        if self.awaiting_payment:
            return "Payment Due"
        return self.status


class Document(db.Model):
    __tablename__ = "documents"
    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id", ondelete="CASCADE"),
                               nullable=False, index=True)
    doc_type = db.Column(db.String(30), nullable=False)   # college_id / identity_proof / photo / other
    original_name = db.Column(db.String(255), nullable=False)
    stored_name = db.Column(db.String(255), unique=True, nullable=False)
    mime_type = db.Column(db.String(100))
    size_bytes = db.Column(db.Integer)
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    LABELS = {"college_id": "College ID Card", "identity_proof": "Identity Proof (Aadhaar)",
              "photo": "Passport-size Photograph", "other": "Other Document"}

    @property
    def label(self):
        return self.LABELS.get(self.doc_type, self.doc_type)

    @property
    def is_image(self):
        return self.stored_name.rsplit(".", 1)[-1].lower() in {"png", "jpg", "jpeg"}

    @property
    def size_label(self):
        size = self.size_bytes or 0
        return f"{size / 1024:.0f} KB" if size < 1024 * 1024 else f"{size / 1048576:.1f} MB"


class BusPass(db.Model):
    __tablename__ = "bus_passes"
    id = db.Column(db.Integer, primary_key=True)
    pass_code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id", ondelete="CASCADE"),
                               unique=True, nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"),
                           nullable=False, index=True)
    route_id = db.Column(db.Integer, db.ForeignKey("bus_routes.id"), nullable=False)
    issue_date = db.Column(db.Date, nullable=False)
    expiry_date = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(20), default="Active", nullable=False)  # Active/Suspended/Cancelled/Expired
    verify_token = db.Column(db.String(64), unique=True, nullable=False,
                             default=lambda: secrets.token_urlsafe(24))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    @property
    def effective_status(self):
        if self.status == "Active" and self.expiry_date < date.today():
            return "Expired"
        return self.status

    @property
    def is_valid(self):
        return self.effective_status == "Active"

    @property
    def days_left(self):
        return (self.expiry_date - date.today()).days

    @property
    def progress_pct(self):
        total = max((self.expiry_date - self.issue_date).days, 1)
        used = (date.today() - self.issue_date).days
        return max(0, min(100, round(100 * (total - used) / total)))


class Notification(db.Model):
    __tablename__ = "notifications"
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"),
                           nullable=False, index=True)
    title = db.Column(db.String(150), nullable=False)
    message = db.Column(db.String(500), nullable=False)
    kind = db.Column(db.String(20), default="info")       # info / success / danger / warning
    link = db.Column(db.String(255))
    is_read = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class Payment(db.Model):
    """One attempt to pay the fare for an approved application."""
    __tablename__ = "payments"
    id = db.Column(db.Integer, primary_key=True)
    receipt_no = db.Column(db.String(30), unique=True, nullable=False, index=True)
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id", ondelete="CASCADE"),
                               nullable=False, index=True)
    student_id = db.Column(db.Integer, db.ForeignKey("students.id", ondelete="CASCADE"),
                           nullable=False, index=True)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    currency = db.Column(db.String(3), default="INR", nullable=False)
    provider = db.Column(db.String(20), nullable=False)      # razorpay / test / counter
    provider_order_id = db.Column(db.String(64), unique=True, index=True)
    provider_payment_id = db.Column(db.String(64))
    method = db.Column(db.String(30))                         # upi / card / netbanking / cash ...
    status = db.Column(db.String(20), default="Created", nullable=False)  # Created / Paid / Failed
    failure_reason = db.Column(db.String(300))
    recorded_by = db.Column(db.Integer, db.ForeignKey("admins.id"))     # for counter payments
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    paid_at = db.Column(db.DateTime)

    student = db.relationship("Student", backref=db.backref("payments", lazy="dynamic",
                                                            cascade="all, delete-orphan"))
    recorder = db.relationship("Admin")

    PROVIDER_LABELS = {"razorpay": "Razorpay", "test": "Test mode", "counter": "Paid at counter"}

    @property
    def provider_label(self):
        return self.PROVIDER_LABELS.get(self.provider, self.provider)


class ContactMessage(db.Model):
    __tablename__ = "contact_messages"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(150), nullable=False)
    subject = db.Column(db.String(200))
    message = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


def notify(student_id, title, message, kind="info", link=None):
    db.session.add(Notification(student_id=student_id, title=title, message=message,
                                kind=kind, link=link))


def expire_passes():
    """Mark passes past their expiry date as Expired and tell their owners once."""
    stale = BusPass.query.filter(BusPass.status == "Active", BusPass.expiry_date < date.today()).all()
    for p in stale:
        p.status = "Expired"
        notify(p.student_id, "Bus pass expired",
               f"Your pass {p.pass_code} expired on {p.expiry_date:%d %b %Y}. Apply for a new pass to keep travelling.",
               "warning")
    if stale:
        db.session.commit()


def seed_defaults():
    """Create the development admin, a demo student, and sample routes."""
    if not Admin.query.first():
        admin = Admin(username="admin", name="System Administrator", email="admin@buspass.local")
        admin.set_password("Admin@123")
        db.session.add(admin)
    if not Student.query.filter_by(email="student@demo.com").first() and not Student.query.first():
        s = Student(name="Demo Student", email="student@demo.com", mobile="9876543210",
                    college_name="Angadi Institute of Technology and Management",
                    college_student_id="2AG24BC000", course="BCA", year_of_study="2nd Year")
        s.set_password("Student@123")
        db.session.add(s)
    if not BusRoute.query.first():
        routes = [
            ("R-101", "Central Bus Stand", "AITM Campus, Savagaon", "RPD Cross, Tilakwadi, Udyambag", 14, 450, 1250, 4500),
            ("R-102", "Shahapur", "AITM Campus, Savagaon", "Khasbag, Angol, Bhagya Nagar", 11, 400, 1100, 4000),
            ("R-205", "Railway Station", "VTU Campus, Machhe", "Camp, Hindwadi, Piranwadi", 13, 420, 1150, 4200),
            ("R-310", "Hindalga", "Central Bus Stand", "Ganeshpur, Fort Road", 9, 350, 950, None),
            ("R-412", "Kanbargi", "Rani Channamma Circle", "Auto Nagar, Sangolli Rayanna Circle", 8, 300, 850, 3000),
            ("R-520", "Khanapur", "Central Bus Stand", "Piranwadi, Desur", 26, 750, 2100, 7800),
        ]
        for num, start, dest, via, dist, m, q, y in routes:
            db.session.add(BusRoute(route_number=num, start_point=start, destination=dest, via=via,
                                    distance_km=dist, fare_monthly=m, fare_quarterly=q, fare_yearly=y))
    db.session.commit()
