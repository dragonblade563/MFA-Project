"""
Adaptive Risk-Based MFA System — main Flask application (Report 3 version).

Routes:
    GET/POST  /register     create account (provisions TOTP)
    GET/POST  /login        step 1: password -> risk decision
    GET/POST  /verify-mfa   step 2: TOTP (only if risk engine required it)
    GET       /dashboard    logged-in user's home
    GET       /admin        audit log + charts (ADMIN ONLY)
    POST      /logout      (POST + CSRF token: prevents logout-CSRF)

Configuration (environment variables):
    SECRET_KEY         session signing key (random per start if unset)
    DATABASE_URL       SQLAlchemy URL (default: sqlite file next to app.py)
    ADMIN_USERNAME     the one username allowed to open /admin (default: admin)
    TRUST_XFF          "1" to trust X-Forwarded-For (ONLY behind a trusted proxy;
                       also used by the local attack simulator)
    SESSION_COOKIE_SECURE  "1" to mark cookies Secure (when serving over HTTPS)
    HOST / PORT        bind address (default 127.0.0.1) and port (default 5000)
"""
import hmac
import json
import os
import secrets
from collections import Counter
from datetime import datetime, timedelta
from functools import wraps

from flask import (Flask, abort, flash, redirect, render_template, request,
                   session, url_for)

import geo
import models as models_module
from auth_utils import (burn_dummy_verify, device_fingerprint,
                        generate_totp_secret, get_totp_uri, hash_password,
                        verify_password, verify_totp_code)
from models import LoginAttempt, TrustedDevice, User, db
from ratelimit import SlidingWindowLimiter
from risk_engine import compute_risk

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
    SQLALCHEMY_DATABASE_URI=os.environ.get(
        "DATABASE_URL", f"sqlite:///{os.path.join(BASE_DIR, 'mfa_demo.db')}"),
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    # --- session / cookie hardening ---
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(minutes=15),
    # --- abuse controls ---
    LOGIN_RATE_LIMIT=20,          # POST /login per IP ...
    LOGIN_RATE_WINDOW=60,         # ... per this many seconds
    MFA_MAX_ATTEMPTS=5,           # wrong TOTP codes allowed per pending login
    ADMIN_USERNAME=os.environ.get("ADMIN_USERNAME", "admin"),
    TRUST_XFF=os.environ.get("TRUST_XFF") == "1",
)
db.init_app(app)
limiter = SlidingWindowLimiter()


# ------------------------------------------------------------------ helpers
def client_ip():
    """X-Forwarded-For is attacker-controlled unless a trusted proxy sets it,
    so it is ignored unless TRUST_XFF is explicitly enabled."""
    if app.config["TRUST_XFF"]:
        xff = request.headers.get("X-Forwarded-For", "")
        if xff:
            return xff.split(",")[0].strip()
    return request.remote_addr or "0.0.0.0"


def client_ua():
    return request.headers.get("User-Agent", "unknown")[:255]


# --------------------------------------------------------------------- CSRF
def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_urlsafe(32)
    return session["_csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


@app.before_request
def csrf_protect():
    if request.method == "POST":
        sent = request.form.get("csrf_token", "")
        expected = session.get("_csrf", "")
        if not expected or not hmac.compare_digest(sent, expected):
            abort(400, description="CSRF token missing or invalid.")


@app.after_request
def security_headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; frame-ancestors 'none'; form-action 'self'")
    return resp


def is_admin():
    return bool(session.get("user_id")) and session.get("username") == app.config["ADMIN_USERNAME"]


def admin_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if not session.get("user_id"):
            return redirect(url_for("login"))
        if not is_admin():
            abort(403)
        return f(*a, **kw)
    return wrapper


app.jinja_env.globals["is_admin"] = is_admin


def start_session(user):
    """Fresh session on login (prevents session fixation) with a timeout."""
    session.clear()
    session.permanent = True
    session["user_id"] = user.id
    session["username"] = user.username


# ------------------------------------------------------------------- routes
@app.route("/")
def index():
    return redirect(url_for("dashboard" if session.get("user_id") else "login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not username or len(username) > 64:
            flash("Username is required (max 64 characters).", "error")
            return render_template("register.html")
        if len(password) < 10:
            flash("Password must be at least 10 characters.", "error")
            return render_template("register.html")
        if User.query.filter_by(username=username).first():
            flash("That username is already taken.", "error")
            return render_template("register.html")

        secret = generate_totp_secret()
        db.session.add(User(username=username, password_hash=hash_password(password),
                            totp_secret=secret))
        db.session.commit()
        return render_template("register_success.html", username=username,
                               secret=secret, uri=get_totp_uri(secret, username))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html")

    ip = client_ip()
    if not limiter.allow(f"login:{ip}", app.config["LOGIN_RATE_LIMIT"],
                         app.config["LOGIN_RATE_WINDOW"]):
        flash("Too many login attempts from your network. Wait a minute and try again.", "error")
        return render_template("login.html"), 429

    username = request.form.get("username", "").strip()[:64]
    password = request.form.get("password", "")
    ua = client_ua()
    fp = device_fingerprint(ua, request.form.get("client_fp", "")[:256])
    location = geo.lookup(ip)

    user = User.query.filter_by(username=username).first()
    if user:
        password_ok = verify_password(password, user.password_hash)
    else:
        burn_dummy_verify(password)      # equalize timing with real accounts
        password_ok = False

    score, decision, signals = compute_risk(models_module, user, ip, fp, location)

    attempt = LoginAttempt(
        user_id=user.id if user else None,
        username_attempted=username, ip_address=ip, user_agent=ua,
        device_fingerprint=fp, password_ok=password_ok,
        geo_city=location["city"] if location else None,
        geo_country=location["country"] if location else None,
        geo_lat=location["lat"] if location else None,
        geo_lon=location["lon"] if location else None,
        risk_score=score, decision=decision,
        signals_json=json.dumps({k: v[1] for k, v in signals.items() if v[0]}),
        mfa_required=(decision == "mfa_required"),
    )

    if not password_ok:
        attempt.final_outcome = "failed"
        db.session.add(attempt)
        db.session.commit()
        flash("Invalid username or password.", "error")
        return render_template("login.html")

    if decision == "blocked":
        attempt.final_outcome = "blocked"
        db.session.add(attempt)
        db.session.commit()
        flash("This login was blocked due to high risk. Contact an administrator "
              "if this was you.", "error")      # score intentionally not revealed
        return render_template("login.html")

    db.session.add(attempt)
    db.session.commit()

    if decision == "mfa_required":
        session.clear()
        session["pending_user_id"] = user.id
        session["pending_attempt_id"] = attempt.id
        session["pending_fp"] = fp
        session["mfa_failures"] = 0
        flash("Additional verification required. Enter your authenticator code.", "info")
        return redirect(url_for("verify_mfa"))

    attempt.final_outcome = "success"
    db.session.commit()
    start_session(user)
    flash(f"Welcome back, {user.username}! No step-up was required.", "success")
    return redirect(url_for("dashboard"))


@app.route("/verify-mfa", methods=["GET", "POST"])
def verify_mfa():
    uid = session.get("pending_user_id")
    if not uid:
        return redirect(url_for("login"))
    user = db.session.get(User, uid)
    attempt = db.session.get(LoginAttempt, session.get("pending_attempt_id"))

    if request.method == "POST":
        if session.get("mfa_failures", 0) >= app.config["MFA_MAX_ATTEMPTS"]:
            attempt.mfa_passed = False
            attempt.final_outcome = "failed"
            db.session.commit()
            session.clear()
            flash("Too many incorrect codes. Please log in again.", "error")
            return redirect(url_for("login"))

        code = request.form.get("code", "").strip()
        if verify_totp_code(user.totp_secret, code):
            attempt.mfa_passed = True
            attempt.final_outcome = "success"
            if request.form.get("trust_device"):
                fp = session.get("pending_fp")
                if not TrustedDevice.query.filter_by(user_id=user.id, device_fingerprint=fp).first():
                    db.session.add(TrustedDevice(user_id=user.id, device_fingerprint=fp))
            db.session.commit()
            start_session(user)
            flash("Step-up verification successful.", "success")
            return redirect(url_for("dashboard"))

        session["mfa_failures"] = session.get("mfa_failures", 0) + 1
        attempt.mfa_passed = False
        db.session.commit()
        flash("Invalid or expired code.", "error")

    return render_template("mfa.html", username=user.username)


@app.route("/dashboard")
def dashboard():
    if not session.get("user_id"):
        return redirect(url_for("login"))
    user = db.session.get(User, session["user_id"])
    recent = (LoginAttempt.query.filter_by(user_id=user.id)
              .order_by(LoginAttempt.timestamp.desc()).limit(10).all())
    trusted = TrustedDevice.query.filter_by(user_id=user.id).all()
    return render_template("dashboard.html", user=user, recent=recent, trusted=trusted)


@app.route("/admin")
@admin_required
def admin_dashboard():
    attempts = LoginAttempt.query.order_by(LoginAttempt.timestamp.desc()).limit(100).all()
    decisions = Counter(a.decision for a in attempts)
    outcomes = Counter(a.final_outcome for a in attempts)
    signal_counts = Counter()
    for a in attempts:
        for name in json.loads(a.signals_json or "{}"):
            signal_counts[name] += 1
    trend = [a.risk_score for a in reversed(attempts[:30])]
    return render_template("admin.html", attempts=attempts, decisions=decisions,
                           outcomes=outcomes, signal_counts=signal_counts.most_common(),
                           trend=trend, total=len(attempts))


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("Logged out.", "info")
    return redirect(url_for("login"))


if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    # HOST defaults to localhost only. Use HOST=0.0.0.0 ONLY on an isolated lab network/VM.
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "5000")), debug=False)
