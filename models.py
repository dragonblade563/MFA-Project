"""
Database models for the Adaptive MFA system.

Tables:
    User            - registered accounts (hashed password + TOTP secret)
    LoginAttempt    - full audit log of every login attempt and the risk
                      decision that was made for it
    TrustedDevice   - devices that have completed step-up verification and
                      are remembered to reduce friction on future logins
"""
from datetime import datetime
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    totp_secret = db.Column(db.String(64), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    login_attempts = db.relationship("LoginAttempt", backref="user", lazy="dynamic")
    trusted_devices = db.relationship("TrustedDevice", backref="user", lazy="dynamic")


class LoginAttempt(db.Model):
    __tablename__ = "login_attempts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    username_attempted = db.Column(db.String(64), nullable=False)

    ip_address = db.Column(db.String(64), nullable=False)
    user_agent = db.Column(db.String(255), nullable=False)
    device_fingerprint = db.Column(db.String(64), nullable=False)

    # Geolocation of the source IP at the time of the attempt (may be NULL)
    geo_city = db.Column(db.String(64), nullable=True)
    geo_country = db.Column(db.String(8), nullable=True)
    geo_lat = db.Column(db.Float, nullable=True)
    geo_lon = db.Column(db.Float, nullable=True)

    timestamp = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    password_ok = db.Column(db.Boolean, default=False)

    risk_score = db.Column(db.Integer, default=0)
    decision = db.Column(db.String(16), default="allow")   # allow | mfa_required | blocked
    signals_json = db.Column(db.Text, default="{}")         # human-readable reasons

    mfa_required = db.Column(db.Boolean, default=False)
    mfa_passed = db.Column(db.Boolean, nullable=True)        # None if MFA wasn't required

    final_outcome = db.Column(db.String(16), default="pending")  # success | failed | blocked


class TrustedDevice(db.Model):
    __tablename__ = "trusted_devices"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    device_fingerprint = db.Column(db.String(64), nullable=False, index=True)
    first_seen = db.Column(db.DateTime, default=datetime.utcnow)
    trusted_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint("user_id", "device_fingerprint", name="uq_user_device"),
    )
