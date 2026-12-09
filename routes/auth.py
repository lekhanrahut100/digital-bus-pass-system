"""Registration and login for students and admins."""
from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from models import Admin, Student, db, notify
from utils import (EMAIL_RE, MOBILE_RE, current_admin, current_student, login_user,
                   safe_next, validate_password)

bp = Blueprint("auth", __name__)


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_student():
        return redirect(url_for("student.dashboard"))
    form = {}
    if request.method == "POST":
        form = {k: request.form.get(k, "").strip() for k in ("name", "email", "mobile")}
        form["email"] = form["email"].lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        errors = {}
        if len(form["name"]) < 3:
            errors["name"] = "Please enter your full name (at least 3 characters)."
        if not EMAIL_RE.match(form["email"]):
            errors["email"] = "Please enter a valid email address."
        elif Student.query.filter_by(email=form["email"]).first():
            errors["email"] = "An account with this email already exists. Try logging in."
        if not MOBILE_RE.match(form["mobile"]):
            errors["mobile"] = "Enter a valid 10-digit mobile number starting with 6-9."
        pw_err = validate_password(password)
        if pw_err:
            errors["password"] = pw_err
        if password != confirm:
            errors["confirm_password"] = "Passwords do not match."
        if not request.form.get("terms"):
            errors["terms"] = "Please accept the terms to continue."
        if errors:
            flash("Please fix the highlighted fields.", "danger")
            return render_template("auth/register.html", form=form, errors=errors), 400
        student = Student(name=form["name"], email=form["email"], mobile=form["mobile"])
        student.set_password(password)
        db.session.add(student)
        db.session.flush()
        notify(student.id, "Welcome aboard!",
               "Your account is ready. Complete your profile, then apply for your bus pass.",
               "success", url_for("student.profile"))
        db.session.commit()
        login_user("student", student.id)
        flash(f"Welcome, {student.name.split()[0]}! Your account has been created.", "success")
        return redirect(url_for("student.dashboard"))
    return render_template("auth/register.html", form=form, errors={})


@bp.route("/login", methods=["GET", "POST"])
def student_login():
    if current_student():
        return redirect(url_for("student.dashboard"))
    email = ""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        student = Student.query.filter_by(email=email).first()
        if not student or not student.check_password(password):
            flash("Incorrect email or password.", "danger")
        elif not student.is_active:
            flash("Your account has been deactivated. Please contact the administrator.", "danger")
        else:
            login_user("student", student.id)
            flash(f"Welcome back, {student.name.split()[0]}!", "success")
            return redirect(safe_next(url_for("student.dashboard")))
    return render_template("auth/login.html", role="student", email=email)


@bp.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if current_admin():
        return redirect(url_for("admin.dashboard"))
    email = ""
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        admin = Admin.query.filter((Admin.username == email) | (Admin.email == email.lower())).first()
        if not admin or not admin.check_password(password):
            flash("Incorrect username or password.", "danger")
        else:
            login_user("admin", admin.id)
            flash(f"Signed in as {admin.name}.", "success")
            return redirect(safe_next(url_for("admin.dashboard")))
    return render_template("auth/login.html", role="admin", email=email)


@bp.route("/logout", methods=["POST"])
def logout():
    role = session.get("role")
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.admin_login" if role == "admin" else "public.index"))
