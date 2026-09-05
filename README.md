# LifeLink — Blood Bank Management System
## Full Project Documentation

---

## 1. Project Overview

LifeLink is a full-stack web application for managing blood bank operations across multiple institutions. It connects three types of actors — blood bank staff, hospital administrators, and a system administrator — through a shared data layer, with each actor seeing only the information relevant to their role.

Built with: Python 3, Flask, SQLAlchemy, SQLite, Jinja2, vanilla JavaScript, Chart.js.

---

## 2. Main Features

### 2.1 Role-Based Access Control (RBAC)

Four distinct user roles exist in the system, each with different permissions and data visibility:

| Role | Access |
|---|---|
| `admin` | Full access to every function and every record across all blood banks and hospitals |
| `blood_bank_staff` | Their own blood bank unit only — inventory, donations, donor list, requests |
| `hospital_admin` | Their own hospital only — blood requests, delivery verification, stock view |
| `donor` | No system login. Registration only via the login page |

The `role_required` decorator in `auth.py` enforces this on every route. Admin bypasses all role checks with a single `if user_type == 'admin'` guard, so adding or removing permissions for any other role never touches admin access.

---

### 2.2 Authentication & Session Management

- Login and logout for staff, hospital admins, and the superadmin
- Session stored server-side in Flask's signed cookie (60-minute timeout, enforced via `session.permanent = True`)
- Passwords stored as SHA-256 hashes (adequate for a controlled project environment)
- Donors are explicitly blocked from logging in — attempting to do so shows a clear message redirecting to the registration panel
- Unauthenticated access to any protected route redirects to `/login` with the intended destination preserved in the `next` parameter

---

### 2.3 Donor Self-Registration

Donors register directly on the login page without needing a system account. The registration panel captures name, blood type, email, phone, and optional address. This creates a `Donor` record with `passwordHash = 'donor-no-login'` — a sentinel value that ensures they can never authenticate even if the login form is submitted with their username.

A separate **staff backup registration** route (`/donor/register`) exists for walk-in donors who cannot register online.

---

### 2.4 Donor Management (Blood Bank Staff)

- View full donor list with blood type, contact info, last donation date, and eligibility status
- Register new donors from within the staff portal
- Update donor health status with three modes:
  - **Automatic**: recalculates eligibility based on the 56-day post-donation cooldown
  - **Manual override → ELIGIBLE**: overrides the cooldown and immediately marks the donor eligible (e.g. after a missed screening was rectified)
  - **Manual override → INELIGIBLE**: immediately marks the donor ineligible regardless of cooldown (e.g. after a failed health screening)
- Donor ID shown in full with a click-to-copy button in the donor table

---

### 2.5 Donation Recording

Staff record each donation with:
- Donor ID (prefix match supported for lookup convenience)
- Blood type, quantity (mL), and donation status (COMPLETE or SCREENING_FAILED)
- Blood bank unit (locked to the staff member's own unit; admin can choose any unit)

On `COMPLETE` status:
- Inventory is incremented automatically for the matching blood type and unit
- Donor's `lastDonationDate` is updated and `isEligible` is set to `False` (cooldown begins)
- If no inventory row exists for that blood type at that unit, a new row is created automatically

---

### 2.6 Blood Inventory Management

- Per-unit inventory view for staff (only their assigned unit)
- Admin sees an accordion-grouped view with all blood bank units, each collapsible
- Real-time quantity adjustment: clicking "Apply" sends a `fetch()` POST and updates the cell in-place without a page reload
- Inventory levels poll the `/staff/api/inventory` endpoint every 10 seconds to stay current across browser tabs
- Low-stock alert shown in the Quick Summary when any blood type falls below its minimum order threshold
- Non-negative constraint enforced at both the application layer and the database (`CheckConstraint`)

---

### 2.7 Blood Request Lifecycle (Two-Phase Model)

This is the core workflow and its design mirrors real blood bank operations:

```
Hospital submits request (PENDING)
    ↓
Blood bank staff fulfills request (PENDING → FULFILLED)
    Inventory is deducted immediately at this point
    ↓
Hospital confirms delivery (FULFILLED → VERIFIED)
    Status updated — no further inventory change
```

**Why two phases?** Deducting at FULFILLED and requiring VERIFIED confirmation means the blood bank's inventory reflects dispatched units immediately (preventing double-fulfillment from another request), while the hospital's confirmation closes the loop for audit purposes. Rejected requests never touch inventory.

Staff can also reject a PENDING request outright (`PENDING → REJECTED`), which also leaves inventory untouched.

---

### 2.8 Blood Bank Recommendation Engine

When a hospital submits a new request, the system presents the top 3 recommended blood bank units, ranked by a four-level scoring function:

1. **Exact blood type match** preferred over compatible substitutes
2. **Sufficient quantity** (stock ≥ requested units) preferred over partial stock
3. **Shortest Haversine distance** from the requesting hospital's coordinates
4. **Most total units** available as a final tie-breaker

The Haversine formula calculates great-circle distance in kilometres between two lat/lon coordinate pairs — the same formula used in mapping applications. This works because both `HospitalUnit` and `BloodBankUnit` store addresses with latitude and longitude.

The hospital can select one of the three recommendations, which sets `BloodRequest.targetBankId`. When the blood bank staff fulfills the request, inventory is drawn from the target bank first before falling back to other banks if stock is insufficient.

---

### 2.9 Eligible Donor Matching

For any pending blood request, staff can trigger a donor search that:
- Finds all donors whose blood type is compatible with the requested type (using the same `COMPATIBILITY_MAP` as the fulfillment engine)
- Applies the full eligibility check (flag + 56-day cooldown)
- Ranks results with exact-type donors first, compatible substitutes after
- Shows name, blood type, phone, and email for each match

---

### 2.10 Real-Time Updates (No Page Reload)

Three live-update mechanisms run in the browser using `setInterval` + `fetch()`:

| Panel | Endpoint | Interval | What updates |
|---|---|---|---|
| Staff dashboard — Awaiting Verification | `/staff/api/fulfilled` | 10 s | Table of fulfilled requests waiting for hospital confirmation |
| Inventory page — quantities | `/staff/api/inventory` | 10 s | Unit counts across all rows |
| Blood bank audit log | `/staff/api/audit` | 15 s | Entire log table re-rendered |
| Hospital audit log | `/hospital/api/audit` | 15 s | Entire log table re-rendered |

Each polling endpoint returns JSON. The JS renders the response directly into the DOM. An offline indicator badge turns red if the fetch fails.

---

### 2.11 Scoped Audit Logging

Every state-changing action is logged to `audit_logs` with three pieces of scope information:

- `scope_type`: one of `'blood_bank'`, `'hospital'`, or `'system'`
- `scope_id`: the specific `unitId` or `hospitalInitId`, or `NULL` for system-level events
- `userId`: who performed the action
- `timestamp`: DateTime (to the second, not just the date)

This scoping means:
- Blood bank staff only see audit entries for their own unit
- Hospital admins only see audit entries for their own hospital
- Admin sees everything, with toggle buttons to filter by any unit or hospital
- Login and logout events carry `scope_type = 'system'` and appear only in the admin view

Logged actions: CREATE, UPDATE, DELETE, LOGIN, LOGOUT, FULFILL, VERIFY, REJECT

---

### 2.12 Analytics & Reports

**Blood Bank Report** (per unit, or all units for admin):
- Stock by blood type — bar chart
- Donation status breakdown (last 30 days) — doughnut chart
- Inventory breakdown table with percentage share
- Donation volume table with mL collected
- Donor count and eligible donor count

**Hospital Report** (per hospital, or all hospitals for admin):
- Request fulfilment rate (% of closed requests that were FULFILLED or VERIFIED)
- Requests by status — doughnut chart
- Most requested blood types — bar chart
- Status breakdown table

**Quick Summary** (text-only, for both portals):
- Designed for a fast operational check without loading charts
- Shows stock, pending/fulfilled/waiting counts, donor eligibility, and low-stock alerts

Admin can toggle all reports and summaries between individual units/hospitals and the aggregate view using a row of filter buttons at the top of each page.

---

### 2.13 Hospital Stock View

Read-only view of total blood stock aggregated across all blood bank units, grouped by blood type. Hospitals cannot see per-unit breakdowns — only the system-wide total available. Low-stock visual indicator appears when units fall below 20.

---

### 2.14 Superadmin Access

The `admin` user type has full access to:
- All blood bank staff functions (all units, all donors, all inventory, all requests)
- All hospital functions (all hospitals, all requests, verify any request)
- All reports, summaries, and audit logs — with per-unit and per-hospital filter toggles
- The sidebar shows both the blood bank section and the hospital section simultaneously

---

## 3. System Architecture

### 3.1 Technology Stack

| Layer | Technology |
|---|---|
| Language | Python 3.10+ |
| Web framework | Flask 3.x |
| ORM | SQLAlchemy 2.x |
| Database | SQLite (file-based, `lifelink.db`) |
| Templating | Jinja2 (bundled with Flask) |
| Frontend | Vanilla HTML/CSS/JavaScript |
| Charts | Chart.js 4.4.1 (CDN) |
| Fonts | Google Fonts — DM Sans, Fraunces (CDN) |

---

### 3.2 Directory Structure

```
lifelink/
│
├── app.py               # Flask application factory — registers all blueprints
├── models.py            # SQLAlchemy ORM models — all 14 DB tables
├── databases.py         # Engine setup, SessionLocal, get_db(), init_db()
├── auth.py              # Password hashing, session decorators, write_audit()
├── utils.py             # Shared ID generation helpers (generate_uid, generate_cid)
├── donor_func.py        # Donor eligibility logic (check_donor_eligibility)
├── services.py          # Business logic — recommendations, fulfillment, donor matching
│
├── main_routes.py       # Blueprint: login, logout, root redirect
├── staff_routes.py      # Blueprint: /staff/* — all blood bank staff routes + JSON APIs
├── hospital_routes.py   # Blueprint: /hospital/* — all hospital routes + JSON APIs
├── donor_routes.py      # Blueprint: /donor/* — staff backup donor registration
│
├── seed.py              # Database seeder — ~1100 test rows
├── requirements.txt     # Python package dependencies  ← place here, in the root
│
└── templates/
    ├── base.html            # Shared layout — sidebar, topbar, flash messages
    ├── login.html           # Two-panel login + donor self-registration
    ├── 404.html
    ├── 500.html
    ├── donor_register.html  # Staff backup donor registration form
    │
    ├── staff/
    │   ├── dashboard.html
    │   ├── donors.html
    │   ├── record_donation.html
    │   ├── requests.html
    │   ├── find_donors.html
    │   ├── inventory.html
    │   ├── audit.html
    │   ├── report.html
    │   └── summary.html
    │
    └── hospital/
        ├── dashboard.html
        ├── new_request.html
        ├── my_requests.html
        ├── stock.html
        ├── audit.html
        ├── report.html
        └── summary.html
```

---

### 3.3 Database Schema — 14 Tables

The schema uses **joined-table inheritance** for the user hierarchy. Each user subtype has its own table with a FK back to `users`, and SQLAlchemy resolves the correct subclass automatically via the `polymorphic_on` / `polymorphic_identity` mapper args.

```
users (base)
├── donors              (user_type = 'donor')
├── blood_bank_staff    (user_type = 'blood_bank_staff')
├── hospital_admins     (user_type = 'hospital_admin')
└── admins              (user_type = 'admin')

addresses
├── hospital_units      (FK → addresses)
└── blood_bank_units    (FK → addresses)

inventories             (FK → blood_bank_units)
blood_components        (FK → inventories)
donations               (FK → donors)
blood_requests          (FK → hospital_units, FK → blood_bank_units [targetBankId])
contact_info            (FK → users)
audit_logs              (FK → users)
```

---

### 3.4 Request Flow — How a Page is Served

```
Browser → Flask router
    → role_required decorator checks session['user_type']
        → Admin: bypass, proceed
        → Correct role: proceed
        → Wrong role: flash error, redirect to dashboard
    → Route function:
        → db = next(get_db())          # open SQLAlchemy session
        → query DB via ORM
        → call service functions if business logic needed
        → write_audit(db, ...)         # append to audit_logs
        → db.commit()                  # single atomic commit
        → db.close() in finally block  # always released
    → render_template(...)
        → Jinja2 renders HTML with data
        → base.html provides sidebar (role-aware nav links)
Browser ← HTML response
```

---

### 3.5 Blueprint Organisation

Flask Blueprints are used to separate routes by domain:

| Blueprint | Prefix | Responsibility |
|---|---|---|
| `main_bp` | `/` | Login, logout, root redirect |
| `staff_bp` | `/staff` | Blood bank operations + JSON poll APIs |
| `hospital_bp` | `/hospital` | Hospital operations + JSON poll APIs |
| `donor_bp` | `/donor` | Staff backup donor registration |

The admin uses both `staff_bp` and `hospital_bp` routes. No separate admin blueprint is needed because `role_required` already contains the admin bypass, and `_get_my_unit_id()` / `_get_my_hospital_id()` return `None` for admin, which signals "show all data" in every scoped query.

---

### 3.6 Service Layer

`services.py` contains the non-trivial business logic that would otherwise clutter route handlers:

- `get_recommendations()` — Haversine-based blood bank ranking
- `fulfill_blood_request()` — greedy multi-bank inventory deduction with target-bank preference
- `find_eligible_donors()` — compatibility-ranked donor search
- `get_compatible_donor_types()` — blood type compatibility lookup table

These functions take a `db` session and return plain Python dicts/lists. They do not commit — the calling route owns the transaction, so the audit log write and the data change are always in the same commit.

---

### 3.7 Data Scoping Pattern

Every scoped query follows the same pattern throughout the codebase:

```python
def _get_my_unit_id(db):
    if session.get('user_type') == 'admin':
        return None          # None = show everything
    # ... look up staff's assigned unit
    return staff.unitId      # string = filter to this unit

# In the route:
unit = _get_my_unit_id(db)
q = db.query(Inventory)
if unit:                     # Only filter if not admin
    q = q.filter(Inventory.unitId == unit)
```

This means adding a new "admin sees all, others see their scope" query is a one-liner change. The same pattern is used for audit logs, blood requests, inventory, reports, and summaries.

---

## 4. Trade-offs and Design Decisions

### 4.1 SQLite vs a Production Database

**Choice made:** SQLite file database (`lifelink.db`)

**Why:** Zero configuration, no separate database server process to manage, and the entire database is a single portable file. Ideal for a project demo environment.

**Trade-off:** SQLite has a single writer at a time. Under concurrent writes (two staff members adjusting inventory simultaneously), the second write would be serialised. In a real hospital system with hundreds of concurrent users, this would be replaced with PostgreSQL with connection pooling (e.g. via `psycopg2` and `SQLAlchemy` connection pools). The ORM layer (`models.py`) is database-agnostic, so changing the database URL in `databases.py` is the only change needed to migrate.

---

### 4.2 SHA-256 Password Hashing

**Choice made:** `hashlib.sha256` without a salt

**Why:** Simple to implement with Python's standard library, no additional dependencies.

**Trade-off:** SHA-256 without salt is vulnerable to rainbow table attacks — an attacker with the database could use precomputed hash tables to crack common passwords. Production systems use adaptive hash functions (`bcrypt`, `argon2-id`) that are deliberately slow and include a random salt. The fix would be replacing two lines in `auth.py` with `bcrypt.hashpw` and `bcrypt.checkpw`. Acceptable for a project environment where there is no real user data at risk.

---

### 4.3 Sequential String Primary Keys vs UUID vs Auto-Increment

**Choice made:** Sequential string IDs (U001, U002 … for users; R001, R002 … for requests; full UUID strings for audit logs)

**Why:** Sequential IDs are human-readable and easy to reference in demos and testing. UUIDs for audit logs mean no risk of collision when generating many log entries quickly.

**Trade-off:** Sequential ID generation (reading max, incrementing by 1) has a race condition under concurrent registrations — two simultaneous registrations could both read the same max and generate the same ID. For a single-user demo this never triggers. In production, the correct fix is a database-level auto-increment sequence or UUID primary keys throughout.

---

### 4.4 Server-Side Session vs JWT

**Choice made:** Flask's default server-side session stored in a signed client-side cookie

**Why:** No extra infrastructure. Sessions are managed by Flask and expire automatically after 60 minutes.

**Trade-off:** Sessions are not stateless. They cannot be easily shared across multiple server instances (not horizontally scalable without a shared session store like Redis). JWT (JSON Web Tokens) would allow stateless auth and work across multiple servers, but adds complexity. For a single-server project, Flask sessions are the correct choice.

---

### 4.5 Polling vs WebSockets for Real-Time Updates

**Choice made:** `setInterval` + `fetch()` polling every 10–15 seconds

**Why:** Requires no additional infrastructure — no WebSocket server, no message broker. Works over plain HTTP with existing Flask routes.

**Trade-off:** Polling creates periodic server load even when nothing has changed. True WebSockets (using `Flask-SocketIO`) push data only when it changes, which is more efficient. The latency difference (up to 15 seconds of delay before an update appears) is acceptable for audit logs and inventory displays in a hospital context — these are not millisecond-critical.

---

### 4.6 Haversine Distance for Recommendations

**Choice made:** Haversine great-circle distance formula using stored lat/lon coordinates

**Why:** Gives a real geographically meaningful distance between hospitals and blood banks. Works with any lat/lon data and requires no external API.

**Trade-off:** Haversine gives straight-line distance ("as the crow flies"), not driving distance. A blood bank 5 km away across a river might take 30 minutes to reach, while one 8 km away on the same road takes 10 minutes. Real-world logistics systems use routing APIs (Google Maps, OSRM) for actual travel time. For this project, Haversine is a solid approximation and demonstrates the spatial reasoning concept correctly.

---

### 4.7 Monolithic Flask App vs Microservices

**Choice made:** Single Flask application with Blueprint-based module separation

**Why:** A single codebase is far easier to develop, debug, and deploy for a project of this scope. Blueprints provide logical separation without the operational overhead of microservices.

**Trade-off:** All concerns share a single process and database connection pool. A true microservices architecture would have the blood bank service, hospital service, and auth service as separate deployable units. This adds significant complexity (inter-service communication, distributed transactions, separate databases) that provides no benefit at this scale.

---

## 5. `requirements.txt`

### Where to place it

Put `requirements.txt` in the **project root directory**, at the same level as `app.py`:

```
lifelink/
├── app.py
├── requirements.txt    ← here
├── models.py
├── ...
```

### Contents

```
Flask==3.1.0
SQLAlchemy==2.0.36
```

That is genuinely all this project requires. Flask bundles Jinja2, Werkzeug, Click, and ItsDangerous. SQLAlchemy provides the ORM. Chart.js and Google Fonts are loaded from CDN at runtime, so they are not Python dependencies.

### How to install

```bash
pip install -r requirements.txt
```

### How to run from scratch

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Seed the database (creates lifelink.db with ~1100 test rows)
python seed.py

# 3. Run the application
python app.py

# 4. Open in browser
# http://127.0.0.1:5000/login
```

### Test credentials

| Role | Username | Password | Scope |
|---|---|---|---|
| Admin | `superadmin` | `admin123` | All units, all hospitals |
| Blood bank staff | `staffdemo` | `staff123` | Unit BBU000 only |
| Hospital admin | `hospitaldemo` | `hospital123` | Hospital HU000 only |
| (Any seeded user) | `donor0` … `staff149` etc. | `password123` | Their assigned scope |

---

## 6. What the Project Demonstrates

For evaluation as a full-stack CSE project, the key technical contributions are:

- **Layered architecture**: models → services → routes → templates, each with a clear responsibility
- **ORM with polymorphic inheritance**: correctly models four user subtypes without duplication
- **Role-based access control**: enforced consistently via a decorator pattern
- **Spatial algorithm**: Haversine distance implemented from first principles for recommendation ranking
- **Two-phase transaction model**: fulfillment and verification as separate steps with inventory deducted only once
- **Scoped audit trail**: a non-trivial database design decision that makes multi-tenant logging work cleanly
- **Real-time UI without a framework**: polling-based live updates using the Fetch API with graceful offline handling
- **Data visualisation**: Chart.js bar and doughnut charts rendered from server-computed aggregates

## 7. License

This project is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)**.

You are free to use, modify, and distribute this code, but any modified version — including one deployed as a network service — must also be released under AGPL-3.0 with its source made available.

See the [LICENSE](./LICENSE) file for the full license text.