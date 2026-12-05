# RUNBOOK — Risk-Based Adaptive MFA System

Everything you need to install, run, test, demo, and troubleshoot the project.
Every command and expected output in this guide was run and checked.

**Contents**
1. [What you need (and do you need a VM?)](#1-what-you-need-and-do-you-need-a-vm)
2. [Install](#2-install-10-minutes)
3. [Run the automated tests](#3-run-the-automated-tests)
4. [Start the server](#4-start-the-server)
5. [Manual walkthrough in the browser (with your phone)](#5-manual-walkthrough-in-the-browser)
6. [Run the attack simulator](#6-run-the-attack-simulator)
7. [See the admin dashboard](#7-see-the-admin-dashboard)
8. [The live demo script (about 10 minutes)](#8-the-live-demo-script-about-10-minutes)
9. [Recording a backup demo video](#9-recording-a-backup-demo-video)
10. [Final report: what to include and which evidence to capture](#10-final-report-checklist)
11. [Troubleshooting](#11-troubleshooting)
12. [Cheat sheets](#12-cheat-sheets)

---

## 1. What you need (and do you need a VM?)

**Short answer: no VM is required.** The whole system is one Python web app plus
scripts. It runs on your normal Windows, macOS, or Linux machine, and the
required demo needs only that machine, a browser, and (optionally) a phone.

| Item | Required? | Notes |
|---|---|---|
| Python 3.10 or newer | **Yes** | Check with `python3 --version` (Windows: `py --version`) |
| A web browser | **Yes** | Chrome or Firefox |
| Authenticator app on your phone | Recommended | Google Authenticator, Microsoft Authenticator, Authy, 1Password... Without a phone you can use `scripts/totp_code.py` instead |
| ~100 MB disk, internet for `pip install` | **Yes** | Internet is only needed during install |
| Two terminal windows | **Yes** | One for the server, one for scripts |
| A Linux VM (VirtualBox / VMware / UTM) | **Optional** | For isolation, or for the "real two-machine attack" in section 8 |
| A MaxMind GeoLite2 database | **Optional** | Only for real IP geolocation, see section 9 |

**Why VMs are optional, honestly.** The default demo *simulates* attackers on one
machine by sending an `X-Forwarded-For` header (the simulator pretends to be in
London or Tokyo, which the app only believes when you start it with
`TRUST_XFF=1`). That is perfectly valid for demonstrating the risk engine, and
you should say so in your demo. A VM lab (section 8) makes the attacker
genuinely a different machine on a different IP, which is more convincing but
takes longer to set up. Pick one:

* **Path A (recommended, ~15 min total):** native install, simulator for attacks, phone for the real MFA step.
* **Path B (extra ~45 min):** Path A plus a two-VM lab for a "real attacker machine" segment.

---

## 2. Install (10 minutes)

Unzip the project, then open a terminal **in the project folder** (the one that
contains `app.py`).

### macOS / Linux
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### Windows (PowerShell)
```powershell
py -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
If PowerShell says *"running scripts is disabled"*, run this once and retry:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

### Windows (cmd.exe)
```bat
py -m venv venv
venv\Scripts\activate.bat
pip install -r requirements.txt
```

You should now see `(venv)` at the start of your prompt. **Every new terminal
needs the activate step again** (and needs to be in the project folder).

**Check it worked:**
```bash
python -c "import flask, flask_sqlalchemy, bcrypt, pyotp, requests; print('OK')"
```
Expected: `OK`.

> On Windows use `python` instead of `python3` once the venv is active.

---

## 3. Run the automated tests

```bash
python -m unittest discover -s tests -v
```

Expected ending (takes about 20 seconds, bcrypt is deliberately slow):
```
Ran 29 tests in ~20s

OK
```
A `DeprecationWarning` about `datetime.utcnow()` is harmless. If any test fails,
stop and see section 13 before doing anything else.

The tests do **not** need the server running and use a temporary database, so
they never touch your demo data.

---

## 4. Start the server

Terminal 1 (venv active, in the project folder):

### macOS / Linux
```bash
TRUST_XFF=1 ADMIN_USERNAME=admin python app.py
```
### Windows PowerShell
```powershell
$env:TRUST_XFF="1"; $env:ADMIN_USERNAME="admin"; python app.py
```
### Windows cmd.exe
```bat
set TRUST_XFF=1
set ADMIN_USERNAME=admin
python app.py
```

Expected:
```
 * Serving Flask app 'app'
 * Debug mode: off
 * Running on http://127.0.0.1:5000
```
Leave this terminal running. Open <http://127.0.0.1:5000> in your browser.

What the settings mean:

| Variable | Why |
|---|---|
| `TRUST_XFF=1` | Lets the *simulator* pretend to come from different IPs/cities. **Demo only**: in a real deployment this must stay off unless a trusted proxy sets the header (this was one of the vulnerabilities you found and fixed) |
| `ADMIN_USERNAME=admin` | The one account allowed to open `/admin` |

The database file `mfa_demo.db` is created next to `app.py` on first start.

**Start from a clean slate any time:** stop the server (Ctrl+C), run
`python scripts/reset_db.py`, start the server again.

---

## 5. Manual walkthrough in the browser

This is the "real user" part of the demo, using your phone as the second factor.

1. **Register.** Go to <http://127.0.0.1:5000/register>. Username `demo_user`,
   password at least 10 characters (e.g. `correct-horse-battery-staple`).
2. **Add the account to your phone.** The success page shows a *TOTP secret*.
   In your authenticator app choose **Add account → Enter a setup key**
   (or "manual entry"), type any account name, paste the secret, keep
   **Time-based**. The app now shows a 6-digit code that changes every 30 s.
   *(No phone? Skip this and use `python scripts/totp_code.py demo_user` in a
   second terminal whenever a code is needed.)*
3. **First login → step-up expected.** Log in at `/login`.
   You will be sent to *"Additional verification required"*.
   Why: brand-new device + brand-new IP = 35 + 25 = **score 60** (30–69 means step-up).
4. **Complete step-up.** Enter the 6-digit code, tick **Trust this device**, click Verify.
   You land on the dashboard. The table shows your attempt: score 60, `mfa_required`, `success`.
5. **Log out** (button on the dashboard).
6. **Log in again → no step-up.** You go straight to the dashboard:
   trusted device + known IP = **score 0**. This is the whole point of the project:
   friction only when risk is high.
7. **Optional:** log out, then log in with a deliberately wrong password a few
   times; check the dashboard shows the failed attempts.

> Code rejected? Phone and computer clocks must agree within ~30 s. Turn on
> automatic time on both.

---

## 6. Run the attack simulator

Terminal 2 (new terminal, activate the venv, same project folder). The server
from section 4 must still be running.

```bash
python scripts/simulate_logins.py --all
```
(`--legit`, `--attack`, `--travel`, `--spray` run one scenario at a time.)

**Expected output** (this is what you should see on screen):

```
== LEGIT: same person, same laptop ==
1st login (no history yet)        -> STEP-UP REQUIRED
   TOTP accepted + trust device   -> True
2nd login (trusted device)        -> ALLOWED (password only)

== ATTACK: credential stuffing from a new device/IP ==
bad guess #1..#5                  -> rejected (bad password)
attacker finally has CORRECT pw   -> BLOCKED
victim logs in afterwards         -> STEP-UP REQUIRED

== TRAVEL: trusted device appears in Tokyo seconds after Jacksonville ==
login from home (trusted)         -> ALLOWED (password only)
same device, Tokyo, seconds later -> BLOCKED

== SPRAY: one IP, one common password, many accounts ==
8 sprayed guesses at 8 accounts   -> all rejected
same IP now has victim's real pw  -> BLOCKED
victim, own device and IP         -> ALLOWED (password only)
```

How to explain each result (the "why" you should say out loud):

| Scenario | Score | Signals | Explanation |
|---|---|---|---|
| Legit, 1st login | 60 | new_device, new_ip | No history, so be cautious: ask for TOTP |
| Legit, 2nd login | 0 | none | Trusted device, known IP |
| Attacker w/ correct password | 100 | new_device, new_ip, velocity, impossible_travel | **Correct password alone is not enough**: behaviour says attack |
| Owner during the attack | 50 | velocity | Owner gets step-up, **not** a block (50 < 70), so an attacker can add friction but cannot lock the owner out |
| Tokyo after Jacksonville | 70 | new_ip, impossible_travel | ~10,900 km in seconds is physically impossible |
| Spray | 100 | new_device, new_ip, ip_spray | One IP failing across many accounts |

**Rate-limit gotcha.** The app allows 20 login POSTs per minute per IP. With
`TRUST_XFF=1` each simulated persona has its own IP so `--all` works. If you run
the simulator against a server started *without* `TRUST_XFF`, everything comes
from 127.0.0.1, you will see `HTTP 429` (the rate limiter doing its job). Wait
60 seconds or use `TRUST_XFF=1`. Also: without `TRUST_XFF`, `--travel` correctly
reports **ALLOWED**, because the app refuses to believe a spoofed location. That
is the X-Forwarded-For fix working, so don't treat it as a bug.

---

## 7. See the admin dashboard

1. In the browser, **log out**, then register a user named exactly `admin`
   (it must match `ADMIN_USERNAME`) and add its secret to your phone, or fetch codes with `python scripts/totp_code.py admin`.
2. Log in as `admin` (first login needs step-up as usual).
3. Open <http://127.0.0.1:5000/admin>. You'll see:
   * **Decisions** bar chart (allow / mfa_required / blocked)
   * **Most frequently triggered signals**
   * **Risk score trend** (dashed lines mark the 30 and 70 thresholds)
   * **Audit log** with every attempt: time, user, IP, city, score, decision, outcome, and the *reasons*

Check access control for the demo: a logged-out visitor to `/admin` is
redirected to login; a normal user gets **403 Forbidden**.

> Honest limitation to mention: any visitor could register the name `admin`
> first on a fresh system. Fine for a lab demo; a real system would seed the
> admin account out-of-band.

---


## 8. The live demo script (about 10 minutes)

### Before you start (5 minutes, do this *before* the class begins)
- [ ] `python -m unittest discover -s tests` → **OK** (29 tests)
- [ ] `python scripts/reset_db.py`
- [ ] Start server with `TRUST_XFF=1 ADMIN_USERNAME=admin`
- [ ] Two terminals visible: server (left) and scripts (right); browser open at `/login`
- [ ] Phone with authenticator app, screen brightness up, clock set to automatic
- [ ] Pre-register `admin` and `demo_user`? **No**: register `demo_user` live (Part A); pre-register `admin` only if time is tight
- [ ] Backup: demo video recorded (section 11) and the report open

### Part A: normal user, real phone (3 min)
Say: *"Most authentication systems treat every login the same. Mine decides how much proof to ask for based on risk."*
1. Register `demo_user`, add the secret to the phone.
2. Log in → **step-up appears**. Say: *"New device and new IP, so score 60, so it asks for the code."*
3. Enter the code, tick Trust → dashboard. Point at the row: **score 60, mfa_required**.
4. Log out, log in again → **straight in**. Say: *"Same device, same IP: score 0. No friction."*

### Part B: attackers (4 min)
In the scripts terminal: `python scripts/simulate_logins.py --attack`
- Narrate as it prints: *"Five wrong guesses. Now the attacker has the right password and is still blocked."*
- Key sentence: **"A correct password is no longer enough on its own."**
- Point out *"victim logs in afterwards → step-up, not blocked"*: *"The attacker can annoy the owner but not lock them out. That's a deliberate trade-off: velocity is worth 50 points, the block line is 70."*

Then `python scripts/simulate_logins.py --travel`
- *"Jacksonville, then Tokyo seconds later: about 10,900 km. Nobody flies that fast."*

Then `python scripts/simulate_logins.py --spray` (one sentence: *"one IP, many accounts: caught by a per-IP signal, which was a gap I found in my own design and then closed"*).

### Part C: visibility (2 min)
Log in as `admin` → `/admin`. Say: *"Every decision is logged with its reasons, so an administrator can see why someone was blocked."* Point at the charts and one audit row's signals.
Show `/admin` as `demo_user` → **403** (optional, 10 seconds).

### Part D: security posture (1 min)
Run `python -m unittest discover -s tests` (or show a screenshot). Say: *"29 automated tests. I also reviewed my own first version and found 8 vulnerabilities, including an unauthenticated admin page and unlimited TOTP guesses, and fixed them; I verified the tests catch the bugs by putting them back."*
Close with the limitations (section 14, question 1) so you say them before anyone else does.

**If something breaks live:** don't debug in front of the room. Say "let me show the recording" and play the backup video, then fix it afterwards.

---

## 9. Recording a backup demo video

* **Windows:** `Win + G` (Xbox Game Bar) → Record, or OBS Studio.
* **macOS:** `Cmd + Shift + 5` → *Record Selected Portion* (or QuickTime).
* **Linux:** OBS Studio or SimpleScreenRecorder.

Record Parts A–D in one take (about 8–10 min), narrate as you go, keep the
terminal font large (zoom in), export as MP4 and keep a copy on a USB stick or
cloud drive. Also record your phone screen showing the code if you want the
"real second factor" visible, or just narrate it.

---

## 10. Final report checklist

Suggested structure (adjust to your assignment's rubric):

1. **Introduction and problem**: static vs adaptive authentication; account takeover.
2. **Design**: architecture diagram (browser → Flask → risk engine → DB; TOTP step-up), the signal table, thresholds, decision flow.
3. **Implementation**: modules (`risk_engine.py`, `geo.py`, `auth_utils.py`, `app.py`), key security controls.
4. **Security review of the first prototype** (your strongest section): the 8 findings table and fixes (also the spray gap closed later).
5. **Evaluation**: test suite (29 tests), mutation check (3 flaws re-introduced and caught), simulation results table, scenario scores.
6. **Limitations and future work**: mock geolocation, client-controlled fingerprint, single-process limiter/sessions, fixed weights not learned from data, no backup codes, `admin` name convention, 10-minute windows evaded by very slow attacks, no HTTPS in the demo.
7. **Conclusion**.
8. **Appendix**: screenshots and the commands from this runbook.

**Evidence to capture (do these once the system is running):**
- [ ] Screenshot: passing tests (`Ran 29 tests ... OK`)
- [ ] Screenshot: the step-up page, and the dashboard showing score 60 then score 0
- [ ] Screenshot: simulator output (`--all`)
- [ ] Screenshot: `/admin` with charts and the audit log (clearly showing a blocked row and its signals)
- [ ] Screenshot: `/admin` as a normal user → 403
- [ ] Optional but strong: a table of detection results across your scenarios, and (if time) a small labelled synthetic set of logins with false-positive / false-negative counts for a few weight settings

**Be accurate about what you ran.** Describe geolocation as "mock table" unless you used GeoLite2, and test `static/fp.js` in a real browser before claiming it works (the automated tests cannot execute browser JavaScript).

---

## 11. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `ModuleNotFoundError: flask_sqlalchemy` (or flask, bcrypt, pyotp) | venv not active, or install skipped | Activate the venv in *this* terminal, then `pip install -r requirements.txt` |
| `python: command not found` | Python not installed or named differently | Use `python3` (mac/Linux) or `py` (Windows); install Python from python.org |
| PowerShell: *running scripts is disabled* | Execution policy | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| `Address already in use` / port 5000 busy | Old server running, or macOS AirPlay Receiver | Stop the old server, or `PORT=5001 python app.py` (then use `:5001` and set `MFA_BASE_URL=http://127.0.0.1:5001` for the simulator). On macOS you can also turn off *AirPlay Receiver* in System Settings |
| Browser shows **400 Bad Request: CSRF token missing or invalid** | Stale page, cookies blocked, or session expired (15 min) | Reload the form page and resubmit; keep cookies enabled; don't use two tabs with different logins in one browser profile |
| TOTP code always rejected | Clock drift, or the wrong secret | Set phone and PC time to automatic; confirm you added the secret shown for *this* account; or use `python scripts/totp_code.py <user>` |
| Redirected to login after ~15 minutes | Session lifetime is 15 min by design | Log in again |
| *"This login was blocked due to high risk"* for yourself | You tripped velocity or spray (several failures) | Wait 10 minutes, or stop the server, `python scripts/reset_db.py`, restart |
| Simulator prints `HTTP 429` | More than 20 login POSTs/min from one IP | Start server with `TRUST_XFF=1`, or wait 60 s |
| `--travel` says **ALLOWED** | Server not started with `TRUST_XFF=1` (so it ignores spoofed locations) | Restart with `TRUST_XFF=1` (expected, see section 6) |
| Simulator: `ConnectionError` | Server not running or wrong URL | Start the server; check `MFA_BASE_URL` |
| `/admin` → 403 | Logged in as a name different from `ADMIN_USERNAME` | Register/log in as exactly that name (case-sensitive) |
| `/admin` → redirect to login | Not logged in | Log in as the admin user |
| Registration says username taken after a reset | Old server still running with old DB | Stop *all* servers, reset, restart |
| `sqlite3.OperationalError: no such column ...` | Old `mfa_demo.db` from an earlier version | Stop server, delete `mfa_demo.db` (or `python scripts/reset_db.py`), restart |
| Tests fail with *database is locked* | Another process using the same DB | Tests use a temp DB; close stray Python processes and retry |
| VM can't reach the server VM | Wrong network mode, or app bound to localhost | Use Host-only adapter; start with `HOST=0.0.0.0`; check `ip -4 addr`; `sudo ufw allow 5000` if a firewall is on |
| Windows Firewall prompt on first run | Python wants network access | *Private networks only*, or Cancel (not needed for localhost) |

Useful one-liners:
```bash
python scripts/totp_code.py <username>     # current code for a user (reads the DB)
python scripts/reset_db.py                 # wipe all demo data (server stopped)
python -m unittest discover -s tests       # run all tests
```
Stop the server with **Ctrl+C** in its terminal.

---



## 14. Cheat sheets

### Signals and weights
| Signal | Points | Triggers when |
|---|---|---|
| new_device | 35 | fingerprint (User-Agent + client signals) not marked trusted |
| new_ip | 25 | IP never used in a *successful* login |
| velocity | 50 | 4+ failed attempts for the username in 10 min |
| ip_spray | 40 | 8+ failed attempts from one IP across all usernames in 10 min |
| impossible_travel | 45 | implied speed > 900 km/h over at least 100 km |
| unusual_hour | 15 | outside the user's usual login hours (needs 3+ prior successes) |

**Decision:** score < 30 → allow · 30–69 → TOTP step-up · 70+ → block (score capped at 100).

### Security controls in the code
bcrypt hashing · min 10-char password · TOTP with 5-attempt cap · CSRF tokens on every POST · POST-only logout · HttpOnly + SameSite=Lax cookies · 15-minute sessions · new session on login · per-IP rate limit (20/min) · constant-time-ish login for unknown users · generic error messages · risk score hidden from users · admin-only audit dashboard · CSP, X-Frame-Options, nosniff, no-store headers · X-Forwarded-For ignored by default.

### Files
```
app.py                  routes + web security controls
risk_engine.py          the scoring logic (the heart of the project)
geo.py                  IP location (GeoLite2 or mock table) + haversine distance
auth_utils.py           bcrypt, TOTP, device fingerprint, timing equalizer
models.py               User, LoginAttempt, TrustedDevice
ratelimit.py            sliding-window limiter
static/fp.js            client-side device signals
templates/              login, register, mfa, dashboard, admin
scripts/simulate_logins.py   attack/behaviour simulator (--legit --attack --travel --spray --all)
scripts/totp_code.py         print the current TOTP code for a user
scripts/reset_db.py          wipe demo data
tests/test_app.py       29 automated tests
RUNBOOK.md              this file
```

### Environment variables
| Variable | Default | Purpose |
|---|---|---|
| `TRUST_XFF` | off | Trust `X-Forwarded-For` (demo simulator / trusted proxy only) |
| `ADMIN_USERNAME` | `admin` | Account allowed to open `/admin` |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | Bind address and port (`HOST=0.0.0.0` only in an isolated lab) |
| `SECRET_KEY` | random each start | Session signing (sessions reset on restart if unset) |
| `SESSION_COOKIE_SECURE` | off | Set to `1` when serving over HTTPS |
| `DATABASE_URL` | local SQLite file | Alternate database |
| `GEOIP_DB_PATH` | `GeoLite2-City.mmdb` | Real geolocation database |
| `MFA_BASE_URL` | `http://127.0.0.1:5000` | Where the simulator sends its traffic |
