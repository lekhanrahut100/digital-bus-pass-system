"""Digital Bus Pass System - Flask application entry point.

Run:  python app.py      (then open http://127.0.0.1:5000)
"""
import os
from datetime import datetime

from flask import Flask, abort, render_template, request, send_file
from werkzeug.exceptions import HTTPException

from config import Config
from models import Document, db, seed_defaults
from utils import check_csrf, csrf_token, current_admin, current_student, upload_path


def create_app(config_class=Config):
    app = Flask(__name__, instance_path=os.path.join(os.path.dirname(os.path.abspath(__file__)), "instance"))
    app.config.from_object(config_class)
    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)

    from routes.admin import bp as admin_bp
    from routes.auth import bp as auth_bp
    from routes.public import bp as public_bp
    from routes.student import bp as student_bp
    for bp in (public_bp, auth_bp, student_bp, admin_bp):
        app.register_blueprint(bp)

    with app.app_context():
        db.create_all()
        seed_defaults()

    app.before_request(check_csrf)

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return resp

    @app.context_processor
    def inject_globals():
        return {"csrf_token": csrf_token, "me_student": current_student(),
                "me_admin": current_admin(), "now": datetime.now(),
                "PASS_TYPES": app.config["PASS_TYPES"],
                "PAYMENTS_ENABLED": app.config["PAYMENTS_ENABLED"]}

    # ------------------------------------------------------------ filters
    @app.template_filter("dt")
    def fmt_dt(value, fmt="%d %b %Y"):
        return value.strftime(fmt) if value else "—"

    @app.template_filter("money")
    def fmt_money(value):
        return "—" if value is None else f"₹{float(value):,.0f}"

    @app.template_filter("ago")
    def time_ago(value):
        if not value:
            return ""
        secs = int((datetime.utcnow() - value).total_seconds())
        for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
            if secs >= size:
                n = secs // size
                return f"{n} {unit}{'s' if n != 1 else ''} ago"
        return "just now"

    # ------------------------------------------------------------ private files
    @app.route("/files/<int:doc_id>")
    def serve_document(doc_id):
        doc = db.session.get(Document, doc_id)
        if not doc:
            abort(404)
        student = current_student()
        allowed = current_admin() or (student and doc.application.student_id == student.id)
        if not allowed:
            abort(403)
        path = upload_path(doc.stored_name)
        if not os.path.exists(path):
            abort(404)
        return send_file(path, mimetype=doc.mime_type, download_name=doc.original_name,
                         as_attachment=bool(request.args.get("download")))

    # ------------------------------------------------------------ errors
    @app.errorhandler(HTTPException)
    def http_error(err):
        titles = {400: "Bad request", 403: "Access denied", 404: "Page not found",
                  405: "Not allowed", 413: "File too large"}
        msgs = {404: "The page you're looking for doesn't exist or has moved.",
                403: "You don't have permission to view this page.",
                413: "Your upload is too large. Each file must be 5 MB or smaller (16 MB total)."}
        return render_template("error.html", code=err.code, title=titles.get(err.code, "Something went wrong"),
                               message=msgs.get(err.code, err.description)), err.code

    @app.errorhandler(Exception)
    def server_error(err):
        app.logger.exception(err)
        db.session.rollback()
        return render_template("error.html", code=500, title="Server error",
                               message="Something went wrong on our side. Please try again."), 500

    @app.cli.command("reset-db")
    def reset_db():
        """Drop and recreate all tables, then seed defaults."""
        db.drop_all()
        db.create_all()
        seed_defaults()
        print("Database reset and seeded.")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", host="127.0.0.1", port=5000)
