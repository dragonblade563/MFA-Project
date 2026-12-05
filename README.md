# Risk-Based Adaptive MFA System

A Flask web app that scores every login attempt for risk and adaptively
requires TOTP step-up verification (or blocks the attempt) instead of applying
one static policy to every login.

## Setup & run

```bash
python3 -m venv venv && source venv/bin/activate     # Windows: venv\Scripts\activate
pip install -r requirements.txt
python app.py                                         # http://127.0.0.1:5000
```

Environment variables (all optional):

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Session signing key (random per start if unset) |
| `ADMIN_USERNAME` | The only account that may open `/admin` (default `admin`) |
| `TRUST_XFF=1` | Trust `X-Forwarded-For`. **Only** behind a trusted proxy, or for the local simulator |
| `SESSION_COOKIE_SECURE=1` | Mark cookies `Secure` (use when serving over HTTPS) |
| `DATABASE_URL` | SQLAlchemy URL (default: SQLite file next to `app.py`) |
| `GEOIP_DB_PATH` | Path to a MaxMind `GeoLite2-City.mmdb` (optional; a mock table is used otherwise) |

## Tests

```bash
python -m unittest discover -s tests -v      # 29 tests, ~20 s, no server needed
```

## Attack / behaviour simulator (needs a running server)

```bash
TRUST_XFF=1 python app.py                    # terminal 1
python scripts/simulate_logins.py --all      # terminal 2  (or --legit / --attack / --travel / --spray)
```

Register an account named `admin` (and complete its first-login step-up) to
view `/admin`: decision/signal charts, a risk-score trend and the full audit log.

## Risk signals

| Signal | Points | Meaning |
|---|---|---|
| new_device | 35 | device fingerprint (UA + client signals) not trusted for this user |
| new_ip | 25 | IP never used in a *successful* login |
| velocity | 50 | >= 4 failed attempts for the username in 10 min |
| unusual_hour | 15 | outside the user's established login hours |
| ip_spray | 40 | >= 8 failed attempts from one IP across *all* usernames in 10 min |
| impossible_travel | 45 | implied speed between last successful login and now > 900 km/h |

Score < 30 -> allow · 30-69 -> TOTP step-up · >= 70 -> block.

## Security controls

bcrypt password hashing · TOTP step-up with 5-attempt cap · CSRF tokens on all
POSTs · HttpOnly + SameSite=Lax cookies · 15-minute session lifetime · session
reset on login (anti-fixation) · POST-only logout · per-IP login rate limit · constant-ish-time
login for unknown usernames · generic failure messages · admin-only audit
dashboard · CSP / X-Frame-Options / nosniff / no-store headers.

## Known limitations

* Geolocation uses a small **mock table** unless a GeoLite2 DB is supplied.
* `client_fp` is client-controlled: a recognition aid, not an authentication factor.
* Rate limiter and sessions are single-process / in-memory.
* Velocity and spray counters use a 10-minute window; sufficiently slow spraying/guessing still evades them (step-up remains the backstop).
* Dev server only; run behind a real WSGI server + HTTPS for anything beyond a demo.

See **RUNBOOK.md** for the complete step-by-step guide (setup, VM options, demo script, troubleshooting).
