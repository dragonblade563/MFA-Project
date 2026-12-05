"""
Risk-scoring engine for adaptive authentication.

compute_risk() evaluates a login attempt against the user's history and
returns (score 0-100, decision, signals).

Decision thresholds (tunable):
    score <  30                -> allow (password only)
    30 <= score < 70            -> require TOTP step-up
    score >= 70                 -> block

Signals:
    new_device          fingerprint (UA + client signals) not trusted for user
    new_ip              IP never seen in a *successful* login for this user
    velocity            many failed attempts for this username recently
    unusual_hour        hour-of-day outside the user's established pattern
    ip_spray            many failed attempts from one IP across many usernames
    impossible_travel   implied speed between last successful login location
                        and this one exceeds what a plane can do

BASELINE RULE (fixed after Report 2): "history" used for new_ip,
unusual_hour and impossible_travel is built ONLY from attempts whose
final_outcome == "success" (password correct AND any required step-up
passed). In the first prototype it used password_ok, which let an attacker
who guessed the right password (but was blocked / failed MFA) pollute the
victim's baseline.
"""
from datetime import datetime, timedelta

import geo

# ---- tunable weights -------------------------------------------------
WEIGHT_NEW_DEVICE = 35
WEIGHT_NEW_IP = 25
WEIGHT_VELOCITY = 50
WEIGHT_UNUSUAL_HOUR = 15
WEIGHT_IMPOSSIBLE_TRAVEL = 45
WEIGHT_IP_SPRAY = 40

VELOCITY_WINDOW_MINUTES = 10
VELOCITY_FAILED_THRESHOLD = 4
IP_SPRAY_FAILED_THRESHOLD = 8        # failed attempts from ONE IP across ALL usernames

IMPOSSIBLE_TRAVEL_MIN_KM = 100       # ignore small moves (geo-IP is imprecise)
IMPOSSIBLE_TRAVEL_MAX_KMH = 900      # roughly commercial airliner speed

BLOCK_THRESHOLD = 70
MFA_THRESHOLD = 30


def compute_risk(models, user, ip_address, device_fp, location=None, now=None):
    now = now or datetime.utcnow()
    signals = {}
    score = 0

    LoginAttempt = models.LoginAttempt
    TrustedDevice = models.TrustedDevice

    # --- 1. new / untrusted device ------------------------------------
    trusted = user is not None and TrustedDevice.query.filter_by(
        user_id=user.id, device_fingerprint=device_fp).first() is not None
    if not trusted:
        score += WEIGHT_NEW_DEVICE
        signals["new_device"] = (True, "Device fingerprint not previously trusted for this account.")
    else:
        signals["new_device"] = (False, "Device recognized as previously trusted.")

    # --- 2. new IP (successful-login history only) --------------------
    seen_ip = user is not None and LoginAttempt.query.filter_by(
        user_id=user.id, ip_address=ip_address, final_outcome="success").first() is not None
    if not seen_ip:
        score += WEIGHT_NEW_IP
        signals["new_ip"] = (True, f"IP {ip_address} has no prior successful login for this account.")
    else:
        signals["new_ip"] = (False, f"IP {ip_address} used in a prior successful login.")

    # --- 3. velocity ----------------------------------------------------
    failed = 0
    if user is not None:
        failed = LoginAttempt.query.filter(
            LoginAttempt.username_attempted == user.username,
            LoginAttempt.timestamp >= now - timedelta(minutes=VELOCITY_WINDOW_MINUTES),
            LoginAttempt.password_ok == False,  # noqa: E712
        ).count()
    if failed >= VELOCITY_FAILED_THRESHOLD:
        score += WEIGHT_VELOCITY
        signals["velocity"] = (True, f"{failed} failed attempts in the last "
                                     f"{VELOCITY_WINDOW_MINUTES} min (possible credential stuffing).")
    else:
        signals["velocity"] = (False, f"{failed} recent failed attempts (below threshold).")

    # --- 3b. password spraying (per-IP, across usernames) ----------------
    ip_failed = LoginAttempt.query.filter(
        LoginAttempt.ip_address == ip_address,
        LoginAttempt.timestamp >= now - timedelta(minutes=VELOCITY_WINDOW_MINUTES),
        LoginAttempt.password_ok == False,  # noqa: E712
    ).count()
    if ip_failed >= IP_SPRAY_FAILED_THRESHOLD:
        score += WEIGHT_IP_SPRAY
        signals["ip_spray"] = (True, f"{ip_failed} failed attempts from this IP across accounts in the last "
                                     f"{VELOCITY_WINDOW_MINUTES} min (possible password spraying).")
    else:
        signals["ip_spray"] = (False, f"{ip_failed} recent failed attempts from this IP (below threshold).")

    # --- 4. unusual hour ------------------------------------------------
    hours = []
    if user is not None:
        hours = [a.timestamp.hour for a in LoginAttempt.query.filter_by(
            user_id=user.id, final_outcome="success").limit(200).all()]
    if len(hours) >= 3:
        window = set()
        for h in set(hours):
            window.update({(h - 1) % 24, h, (h + 1) % 24})
        if now.hour not in window:
            score += WEIGHT_UNUSUAL_HOUR
            signals["unusual_hour"] = (True, f"Hour {now.hour} UTC is outside this user's typical hours.")
        else:
            signals["unusual_hour"] = (False, "Login hour consistent with past behavior.")
    else:
        signals["unusual_hour"] = (False, "Not enough history for an hour-of-day baseline.")

    # --- 5. impossible travel -------------------------------------------
    travel = (False, "No usable location history to compare against.")
    if user is not None and location is not None:
        last = (LoginAttempt.query
                .filter(LoginAttempt.user_id == user.id,
                        LoginAttempt.final_outcome == "success",
                        LoginAttempt.geo_lat.isnot(None))
                .order_by(LoginAttempt.timestamp.desc()).first())
        if last is not None:
            km = geo.haversine_km(last.geo_lat, last.geo_lon, location["lat"], location["lon"])
            hours_elapsed = max((now - last.timestamp).total_seconds() / 3600.0, 1 / 3600)
            speed = km / hours_elapsed
            if km >= IMPOSSIBLE_TRAVEL_MIN_KM and speed > IMPOSSIBLE_TRAVEL_MAX_KMH:
                score += WEIGHT_IMPOSSIBLE_TRAVEL
                travel = (True, f"{last.geo_city} -> {location['city']}: {km:,.0f} km in "
                                f"{hours_elapsed:.2f} h (~{speed:,.0f} km/h) is physically implausible.")
            else:
                travel = (False, f"{last.geo_city} -> {location['city']}: {km:,.0f} km in "
                                 f"{hours_elapsed:.2f} h is plausible.")
    signals["impossible_travel"] = travel

    score = min(score, 100)
    if score >= BLOCK_THRESHOLD:
        decision = "blocked"
    elif score >= MFA_THRESHOLD:
        decision = "mfa_required"
    else:
        decision = "allow"
    return score, decision, signals
