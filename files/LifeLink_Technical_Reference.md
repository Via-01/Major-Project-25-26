# LifeLink — Technical Reference Documentation

---

## Table of Contents

1. [System Architecture](#1-system-architecture)
2. [Database Schema](#2-database-schema)
3. [Enumerations and Constants](#3-enumerations-and-constants)
4. [Module Reference](#4-module-reference)
   - 4.1 [databases.py](#41-databasespy)
   - 4.2 [models.py](#42-modelspy)
   - 4.3 [auth.py](#43-authpy)
   - 4.4 [utils.py](#44-utilspy)
   - 4.5 [donor_func.py](#45-donor_funcpy)
   - 4.6 [services.py](#46-servicespy)
   - 4.7 [main_routes.py](#47-main_routespy)
   - 4.8 [staff_routes.py](#48-staff_routespy)
   - 4.9 [hospital_routes.py](#49-hospital_routespy)
   - 4.10 [donor_routes.py](#410-donor_routespy)
   - 4.11 [app.py](#411-apppy)
5. [Authentication and Authorization](#5-authentication-and-authorization)
6. [Data Scoping Pattern](#6-data-scoping-pattern)
7. [Request Lifecycle](#7-request-lifecycle)
8. [Real-Time Polling Architecture](#8-real-time-polling-architecture)
9. [UML: Class Diagram (PlantUML)](#9-uml-class-diagram)
10. [UML: Workflow / Activity Diagrams (PlantUML)](#10-uml-workflow-diagrams)
    - 10.1 [Login and Session Flow](#101-login-and-session-flow)
    - 10.2 [Donor Registration and Eligibility Flow](#102-donor-registration-and-eligibility-flow)
    - 10.3 [Blood Request Fulfillment Flow (Two-Phase)](#103-blood-request-fulfillment-flow)
    - 10.4 [Recommendation Engine Flow](#104-recommendation-engine-flow)
    - 10.5 [Inventory Update Flow](#105-inventory-update-flow)

---

## 1. System Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         Browser Client                          │
│  HTML/CSS/JS  │  Jinja2 rendered pages  │  Fetch API (polling) │
└───────────────────────────┬─────────────────────────────────────┘
                            │ HTTP
┌───────────────────────────▼─────────────────────────────────────┐
│                        Flask WSGI App (app.py)                  │
│                                                                 │
│  ┌─────────────┐  ┌─────────────┐  ┌───────────────┐           │
│  │  main_bp    │  │  staff_bp   │  │  hospital_bp  │           │
│  │  /          │  │  /staff/*   │  │  /hospital/*  │           │
│  └──────┬──────┘  └──────┬──────┘  └───────┬───────┘           │
│         │                │                  │                   │
│  ┌──────▼──────────────────────────────────▼──────────────────┐ │
│  │              auth.py  (decorators + write_audit)            │ │
│  └──────────────────────────┬───────────────────────────────── ┘ │
│                             │                                   │
│  ┌──────────────────────────▼──────────────────────────────────┐ │
│  │                    services.py                              │ │
│  │  get_recommendations() │ fulfill_blood_request()            │ │
│  │  find_eligible_donors() │ _haversine()                      │ │
│  └──────────────────────────┬───────────────────────────────── ┘ │
│                             │                                   │
│  ┌──────────────────────────▼──────────────────────────────────┐ │
│  │              SQLAlchemy ORM  (models.py)                    │ │
│  └──────────────────────────┬───────────────────────────────── ┘ │
│                             │                                   │
│  ┌──────────────────────────▼──────────────────────────────────┐ │
│  │              SQLite  (lifelink.db)                          │ │
│  └─────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
```

### Layer Responsibilities

| Layer | Files | Responsibility |
|---|---|---|
| Application factory | `app.py` | Blueprint registration, session config, error handlers |
| Routing | `*_routes.py` | HTTP routing, request parsing, response generation |
| Auth | `auth.py` | Session validation, role enforcement, audit writing |
| Business logic | `services.py`, `donor_func.py` | Algorithms, multi-step operations |
| Utilities | `utils.py` | Shared helpers (ID generation) |
| ORM | `models.py` | Schema definition, relationships |
| DB access | `databases.py` | Engine, session factory, `get_db()` generator |

---

## 2. Database Schema

### 2.1 All Tables

| Table | Primary Key | Foreign Keys | Purpose |
|---|---|---|---|
| `addresses` | `addressId` | — | Geographic coordinates for hospitals and blood banks |
| `users` | `userId` | — | Base user table (polymorphic discriminator: `user_type`) |
| `donors` | `userId` | `users.userId` | Donor-specific fields; joined-table subtype of users |
| `blood_bank_staff` | `userId` | `users.userId`, `blood_bank_units.unitId` | Staff-specific fields; assigned unit |
| `hospital_admins` | `userId` | `users.userId` | Hospital admin; stores `hospitalInitId` |
| `admins` | `userId` | `users.userId` | Superadmin; no additional fields |
| `contact_info` | `contactId` | `users.userId` | Phone and email for any user |
| `blood_bank_units` | `unitId` | `addresses.addressId` | Physical blood bank locations |
| `hospital_units` | `unitId` | `addresses.addressId` | Hospital locations |
| `inventories` | `inventoryId` | `blood_bank_units.unitId` | Blood stock per blood type per unit |
| `blood_components` | `componentId` | `inventories.inventoryId` | Sub-components of an inventory entry |
| `donations` | `donationId` | `donors.userId` | Individual donation records |
| `blood_requests` | `requestId` | `hospital_units.unitId`, `blood_bank_units.unitId` | Hospital blood requests |
| `audit_logs` | `logId` | `users.userId` | Scoped action log |

### 2.2 Column Details

#### `users`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `userId` | String | PK | Sequential format: `U001`, `U002`, … |
| `username` | String | UNIQUE, NOT NULL | Login handle |
| `passwordHash` | String | NOT NULL | SHA-256 hex digest; `'donor-no-login'` sentinel for donors |
| `timestamp` | Date | | Account creation date |
| `user_type` | String | | Polymorphic discriminator: `user`, `donor`, `blood_bank_staff`, `hospital_admin`, `admin` |

#### `blood_bank_staff`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `userId` | String | PK, FK → users | Inherits from users |
| `unitId` | String | FK → blood_bank_units, NULLABLE | Assigned blood bank unit; `NULL` = unassigned |

#### `hospital_admins`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `userId` | String | PK, FK → users | Inherits from users |
| `hospitalInitId` | String | | Matches `hospital_units.unitId`; scopes data access |

#### `donors`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `userId` | String | PK, FK → users | Inherits from users |
| `bloodType` | Enum(BloodType) | NOT NULL | ABO/Rh blood type |
| `lastDonationDate` | Date | NULLABLE | Used to compute 56-day cooldown |
| `isEligible` | Boolean | DEFAULT True | Flag; checked before cooldown calculation |

#### `inventories`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `inventoryId` | String | PK | |
| `unitsAvailable` | Integer | CHECK >= 0 | Current stock in units (mL implied) |
| `lastUpdated` | Date | | Date of last stock change |
| `minOrderAmt` | Integer | | Minimum threshold; triggers low-stock alert |
| `maxStorage` | Float | | Maximum capacity in mL |
| `blood_type` | Enum(BloodType) | NOT NULL | |
| `component` | String | | `WHOLE_BLOOD`, `PLASMA`, or `PLATELETS` |
| `unitId` | String | FK → blood_bank_units | Owning blood bank |

#### `blood_requests`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `requestId` | String | PK | Format: `R` + 6 uppercase hex chars |
| `hospitalId` | String | FK → hospital_units | Requesting hospital |
| `targetBankId` | String | FK → blood_bank_units, NULLABLE | Preferred blood bank selected from recommendations |
| `requestedId` | String | | Patient or reference ID (free text) |
| `quantity` | Integer | | Units requested |
| `requestDate` | Date | | Date of submission |
| `isUrgent` | Boolean | NOT NULL, DEFAULT False | Priority flag |
| `status` | Enum(RequestStatus) | | State machine: PENDING → FULFILLED → VERIFIED or REJECTED |
| `blood_type` | Enum(BloodType) | | Type requested |

#### `audit_logs`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `logId` | String | PK | Full UUID4 string |
| `userId` | String | FK → users | Actor |
| `timestamp` | DateTime | DEFAULT utcnow | Second-precision timestamp |
| `type` | Enum(LogAction) | | Action type |
| `details` | String | | Human-readable description |
| `scope_type` | String | DEFAULT 'system' | `'blood_bank'` \| `'hospital'` \| `'system'` |
| `scope_id` | String | NULLABLE | Blood bank `unitId` or hospital `unitId`; NULL for system-scope |

### 2.3 User Inheritance (Joined-Table Pattern)

```
users (base table)
│  userId, username, passwordHash, timestamp, user_type
│
├── donors        (userId FK → users.userId)
│   bloodType, lastDonationDate, isEligible
│
├── blood_bank_staff  (userId FK → users.userId)
│   unitId FK → blood_bank_units
│
├── hospital_admins   (userId FK → users.userId)
│   hospitalInitId
│
└── admins        (userId FK → users.userId)
    [no additional columns]
```

SQLAlchemy resolves the correct subclass at query time using `polymorphic_on=user_type` on the base mapper. Querying `db.query(User)` returns mixed instances of all subtypes. Querying `db.query(BloodBankStaff)` returns only staff records with their `unitId` populated.

---

## 3. Enumerations and Constants

### `BloodType`
```python
O_POSITIVE, O_NEGATIVE, A_POSITIVE, A_NEGATIVE,
B_POSITIVE, B_NEGATIVE, AB_POSITIVE, AB_NEGATIVE
```
Values are stored as strings in SQLite (e.g., `"O_POSITIVE"`).

### `RequestStatus`
```python
PENDING    # submitted, awaiting blood bank action
ACCEPTED   # legacy value; preserved for backward compatibility with seeded data
FULFILLED  # blood dispatched; inventory deducted
VERIFIED   # hospital confirmed receipt
REJECTED   # blood bank declined
```
State transitions enforced at application layer:
- `PENDING → FULFILLED` via `fulfill_blood_request()` in `services.py`
- `PENDING → REJECTED` via `handle_reject_request()` in `staff_routes.py`
- `FULFILLED → VERIFIED` via `verify_request()` in `hospital_routes.py`

### `DonationStatus`
```python
COMPLETE           # valid donation; inventory incremented
SCREENING_FAILED   # donation rejected at screening; no inventory effect
```

### `LogAction`
```python
CREATE, UPDATE, DELETE, LOGIN, LOGOUT, FULFILL, VERIFY, REJECT
```

### Scope Constants (`models.py`)
```python
SCOPE_BLOODBANK = "blood_bank"   # audit entries for blood bank operations
SCOPE_HOSPITAL  = "hospital"     # audit entries for hospital operations
SCOPE_SYSTEM    = "system"       # login, logout, global events
```

---

## 4. Module Reference

### 4.1 `databases.py`

**Purpose:** Database engine creation, session factory, schema initialisation.

```python
DATABASE_URL = "sqlite:///./lifelink.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
```

`check_same_thread=False` is required for SQLite when multiple threads (Flask's development server) share the same connection.

#### `get_db() -> Generator`
```
Yields a SessionLocal instance.
The finally block ensures db.close() always runs, even on exception.
Usage: db = next(get_db())
```
Every route opens a session at entry and closes it in a `finally` block. The session is never reused across requests.

#### `init_db() -> None`
```
Calls Base.metadata.create_all(bind=engine).
Creates all tables defined in models.py if they do not exist.
Called once at application startup from app.py.
Does NOT drop or migrate existing tables.
```

---

### 4.2 `models.py`

**Purpose:** Full SQLAlchemy ORM schema — 14 tables, 4 Python enums, 3 scope constants.

Key design decisions:

**Joined-table inheritance for users:**
```python
class User(Base):
    __mapper_args__ = {
        'polymorphic_identity': 'user',
        'polymorphic_on': user_type      # discriminator column
    }

class BloodBankStaff(User):
    __mapper_args__ = {'polymorphic_identity': 'blood_bank_staff'}
    unitId = Column(String, ForeignKey('blood_bank_units.unitId'), nullable=True)
```
When SQLAlchemy reads a row with `user_type='blood_bank_staff'`, it automatically instantiates a `BloodBankStaff` object with access to both the `users` columns and the `blood_bank_staff` columns.

**CheckConstraint on inventory:**
```python
__table_args__ = (
    CheckConstraint('unitsAvailable >= 0', name='ck_inventory_units_nonneg'),
)
```
Enforced at the SQLite level; the application layer also validates before committing.

**Nullable `targetBankId` on `BloodRequest`:**
```python
targetBankId = Column(String, ForeignKey('blood_bank_units.unitId'), nullable=True)
```
`NULL` means the hospital did not select a specific bank; fulfillment falls back to system-wide greedy search.

---

### 4.3 `auth.py`

**Purpose:** Password hashing, session validation, role enforcement, audit writing.

#### `hash_password(plain: str) -> str`
```
Input:  plain text password string
Output: 64-character hex string (SHA-256 digest)
Method: hashlib.sha256(plain.encode()).hexdigest()
```

#### `verify_password(plain: str, hashed: str) -> bool`
```
Recomputes SHA-256 of plain and compares to stored hash.
Constant-time comparison is not used (acceptable for project scope;
production would use bcrypt.checkpw which is constant-time).
```

#### `get_current_user() -> User | None`
```
Reads session['user_id'].
Opens a new DB session, queries users table, closes session.
Returns the User ORM object or None if not authenticated.
Used in routes that need the full user object beyond what's in session.
```

#### `write_audit(db, action: LogAction, details: str, scope_type: str, scope_id: str | None) -> None`
```
Parameters:
  db         — active SQLAlchemy session (caller owns commit)
  action     — LogAction enum value
  details    — human-readable string description
  scope_type — SCOPE_BLOODBANK | SCOPE_HOSPITAL | SCOPE_SYSTEM
  scope_id   — blood bank unitId, hospital unitId, or None

Behaviour:
  Reads session['user_id'] to get actor.
  If no user in session, returns silently (no-op).
  Appends AuditLog row with UTC timestamp and UUID primary key.
  Does NOT commit — caller's transaction includes the audit write.
  Wrapped in try/except so audit failure never breaks the main operation.
```

#### `login_required` (decorator)
```
Checks session['user_id'] exists.
If missing: flashes warning, redirects to /login with ?next=<current_path>.
If present: calls wrapped function.
```

#### `role_required(*allowed_roles)` (decorator factory)
```
Parameters: one or more role strings ('blood_bank_staff', 'hospital_admin')

Algorithm:
  1. Check session['user_id'] — redirect to login if missing.
  2. Read session['user_type'].
  3. If user_type == 'admin': bypass all checks, call wrapped function.
  4. If user_type not in allowed_roles: flash error, redirect to home_dashboard.
  5. Otherwise: call wrapped function.

Admin bypass is unconditional — admin can access any route.
```

---

### 4.4 `utils.py`

**Purpose:** Shared sequential ID generators used by all donor registration paths.

#### `generate_uid(db) -> str`
```
Algorithm:
  1. Query all userId values from users table.
  2. Filter: keep only IDs that start with 'U' and have an all-digit suffix.
     (This skips ADMIN001, STAFF001, HOSP001 which have non-digit suffixes.)
  3. Find the maximum integer value among those suffixes.
  4. Return f"U{max+1:03d}" — padded to 3 digits minimum.

Example: if max existing U-ID is U199, returns U200.
         if no U-IDs exist, returns U001.
         if max is U999, returns U1000 (4 digits, valid as string PK).

Thread safety: safe for SQLite single-writer mode.
               A production multi-writer DB requires a DB-level sequence.
```

#### `generate_cid(db) -> str`
```
Same algorithm as generate_uid but for ContactInfo.contactId.
Filters for IDs starting with 'C' with all-digit suffix.
Skips CA001, CS001, CH001 (named account contacts with letter suffixes).
```

---

### 4.5 `donor_func.py`

**Purpose:** Donor eligibility business logic, isolated from routing code.

#### `check_donor_eligibility(donor: Donor) -> bool`
```
Algorithm:
  1. If donor.isEligible is False → return False immediately.
     (Flag can be set False by failed screening or manual override.)
  2. If donor.lastDonationDate is not None:
       next_eligible = lastDonationDate + timedelta(days=56)
       If today < next_eligible → return False (in cooldown).
  3. Return True.

The isEligible flag is checked FIRST, before the date check.
This means a manual override that sets isEligible=True will make
the donor appear eligible even if they donated recently.
This is intentional — manual override bypasses the cooldown.
```

#### `update_health_metrics(db: Session, donor_id_input: str, failed_screening: bool) -> tuple[bool, str]`
```
Parameters:
  db               — active session (caller owns commit)
  donor_id_input   — prefix-matched against Donor.userId
  failed_screening — True = mark ineligible; False = recalculate

Returns: (success: bool, message: str)

Does NOT call db.commit(). The caller must commit so that
the health update and audit log write are in the same transaction.
```

---

### 4.6 `services.py`

**Purpose:** Core business logic — all functions that involve multi-table operations or non-trivial algorithms.

#### `get_compatible_donor_types(recipient: BloodType) -> List[BloodType]`
```
Scans COMPATIBILITY_MAP to find all donor types whose compatible
recipient set includes the given recipient type.
Places the exact-match type first in the returned list.

Example: get_compatible_donor_types(BloodType.A_POSITIVE)
Returns: [A_POSITIVE, A_NEGATIVE, O_POSITIVE, O_NEGATIVE]
         (exact match first, then compatible donors)

Used by: get_recommendations(), fulfill_blood_request(), find_eligible_donors()
```

#### `_haversine(lat1, lon1, lat2, lon2) -> float`
```
Private function. Computes great-circle distance in km.

Formula:
  a = sin²(Δφ/2) + cos(φ₁)·cos(φ₂)·sin²(Δλ/2)
  d = 2R·arctan2(√a, √(1−a))
  where R = 6371.0 km (Earth mean radius)

All lat/lon values converted to radians before computation.
Returns a float representing kilometres.
```

#### `get_recommendations(db, requested_type, quantity, hospital_id=None) -> List[dict]`
```
Purpose: Rank all blood bank units that can supply compatible blood,
         returning the top 3 for the hospital to choose from.

Algorithm:
  1. Fetch hospital lat/lon from HospitalUnit.address.
     (If hospital has no address, distance scores are None → ranked last.)

  2. For each compatible blood type (exact match first):
     - Query Inventory rows with unitsAvailable > 0.
     - For each inventory row's blood bank unit:
       * If bank not yet seen: fetch BloodBankUnit, compute Haversine distance.
       * Accumulate total_units across all rows for this bank.
       * Flag exact_match = True if this blood type is an exact match.
       * Flag has_enough = True if a single exact-match row has >= quantity units.

  3. Sort all banks by score_key tuple:
     (exact_score, enough_score, dist_score, stock_score)
     where lower is better:
       exact_score  = 0 if exact_match else 1
       enough_score = 0 if has_enough else 1
       dist_score   = distance_km (or 99999 if unknown)
       stock_score  = -total_units  (negative so more stock = lower = better)

  4. Return top 3 as dicts with keys:
     unitId, name, total_units, has_enough, exact_match, distance, blood_types, note

Time complexity: O(B × I) where B = blood types, I = inventory rows.
```

#### `fulfill_blood_request(db, request_id) -> tuple[bool, str]`
```
Purpose: Deduct inventory and mark request FULFILLED atomically.

Pre-conditions:
  - Request must exist.
  - Request.status must be PENDING.

Algorithm:
  1. Load BloodRequest by requestId.
  2. Get compatible blood types (exact match first).
  3. Greedy multi-bank deduction:
     For each compatible blood type:
       Build inventory query filtered to unitsAvailable > 0.
       If targetBankId set: prioritise rows from that bank first,
         append rows from other banks after.
       Otherwise: order all rows by unitsAvailable DESC.
       For each inventory row: take min(remaining, row.unitsAvailable).
       Accumulate in units_to_take dict: {Inventory object → amount}.
       Decrement remaining counter.
       Stop when remaining == 0.

  4. If remaining > 0 after all compatible types exhausted:
     Return (False, "Insufficient stock...") — request stays PENDING.

  5. Apply deductions:
     For each (inv, amount) in units_to_take:
       inv.unitsAvailable -= amount
       inv.lastUpdated = today

  6. Set request.status = FULFILLED.
  7. Return (True, success message).

IMPORTANT: Does NOT call db.commit().
The caller (handle_fulfill_request in staff_routes.py) commits,
so the inventory deduction and audit log write are in the same transaction.

Post-condition invariant: unitsAvailable >= 0 for all touched rows
(enforced by the greedy algorithm: take = min(remaining, available)).
```

#### `find_eligible_donors(db, requested_type) -> List[dict]`
```
Algorithm:
  1. Get compatible blood types.
  2. Query donors with isEligible=True whose bloodType is in compatible list.
  3. Sort by compatibility priority (exact match first).
  4. For each candidate: run check_donor_eligibility() (flag + cooldown check).
     Skip if not eligible.
  5. Load ContactInfo for phone/email.
  6. Return list of dicts with username, userId (truncated), blood_type,
     phone, email, compatible (bool: True if exact match).
```

---

### 4.7 `main_routes.py`

Blueprint: `main_bp`, prefix: `/`

#### `GET /login`
```
If session has user_id → redirect to home_dashboard.
Otherwise render login.html with list of blood type names.
```

#### `POST /login` — action=`login`
```
1. Read username, password from form.
2. Query User by username.
3. If user_type == 'donor': flash warning, re-render (donors cannot log in).
4. verify_password(password, user.passwordHash).
5. On success:
   session.clear()
   session.permanent = True    ← enables 60-minute timeout
   session['user_id'] = user.userId
   session['username'] = user.username
   session['user_type'] = user.user_type
   write_audit(db, LOGIN, ..., SCOPE_SYSTEM, None)
   db.commit()
   redirect to ?next= param or home_dashboard.
6. On failure: flash "Invalid username or password."
```

#### `POST /login` — action=`donor_register`
```
1. Read dr_username, dr_blood_type, dr_email, dr_phone from form.
2. Validate all fields present.
3. generate_uid(db), generate_cid(db).
4. Create Donor with passwordHash='donor-no-login'.
5. db.flush() to get PK, then create ContactInfo.
6. db.commit().
7. Flash success with assigned ID. Re-render login page.
Exceptions handled: KeyError (bad blood type), IntegrityError (duplicate username).
```

#### `GET /logout`
```
write_audit(db, LOGOUT, ..., SCOPE_SYSTEM, None)
db.commit()
session.clear()
Redirect to /login.
```

#### `GET /`
```
Role-based redirect:
  blood_bank_staff or admin → /staff/dashboard
  hospital_admin            → /hospital/dashboard
  else                      → /login
```

---

### 4.8 `staff_routes.py`

Blueprint: `staff_bp`, prefix: `/staff`  
All routes protected by `@role_required('blood_bank_staff')` (admin bypasses automatically).

#### Internal helpers

**`_get_my_unit_id(db) -> str | None`**
```
if session user_type == 'admin': return None   (signals "all units")
else: query BloodBankStaff.unitId for current user.
      Fallback: return first blood bank unit in DB if staff has no assigned unit.
```

**`_inventory_query(db, unit_id) -> Query`**
```
Returns an aggregated SQLAlchemy query:
  SELECT blood_type, unitId,
         SUM(unitsAvailable) AS total_units,
         MIN(minOrderAmt)    AS min_order,
         MAX(lastUpdated)    AS last_updated,
         MIN(inventoryId)    AS inv_id
  FROM inventories
  [WHERE unitId = unit_id]
  GROUP BY blood_type, unitId
  ORDER BY blood_type, unitId

Aggregation ensures each (blood_type, unit) pair appears exactly once,
even if multiple inventory rows exist for the same combination (as created by seed).
MIN(inventoryId) gives a stable PK for the adjust endpoint.
```

**`_audit_query(db, unit_id) -> Query`**
```
Filters audit_logs WHERE scope_type = 'blood_bank'.
If unit_id provided: also filter WHERE scope_id = unit_id.
Orders by timestamp DESC.
```

#### Routes

**`GET /staff/dashboard`**
```
Loads:
  - Total stock (SUM unitsAvailable filtered to my_unit)
  - Count of PENDING requests (all hospitals)
  - Count of urgent PENDING requests
  - Count of FULFILLED requests (awaiting hospital verification)
  - Total donor count
  - Recent PENDING requests (top 8, urgent first, oldest first)
  - All FULFILLED requests (for the live panel)
Passes: pending, urgent, total_units, donor_count, fulfilled_waiting,
        recent[], fulfilled_list[], my_unit, unit_name
```

**`GET /staff/api/fulfilled` → JSON**
```
Returns list of all BloodRequest rows with status=FULFILLED.
Each entry serialised by _ser_req() with status included.
Polled every 10 seconds by the dashboard's Awaiting Verification panel.
```

**`GET /staff/donors`**
```
Queries all Donor rows with joinedload(contactInfo).
Serialises to list of dicts: userId, username, bloodType, email, phone,
lastDonation, isEligible.
```

**`POST /staff/donors/register`**
```
1. Validate username, blood_type, email, phone all present.
2. generate_uid(db), generate_cid(db).
3. Create Donor and ContactInfo.
4. write_audit(CREATE, ..., SCOPE_BLOODBANK, my_unit).
5. db.commit().
```

**`POST /staff/donors/update_health`**
```
Reads: donor_id, last_donation_date, manual_override (checkbox), set_ineligible (checkbox)

Priority:
  manual_override=on  → donor.isEligible = True  (bypasses cooldown)
  set_ineligible=on   → donor.isEligible = False  (bypasses cooldown)
  neither             → donor.isEligible = check_donor_eligibility(donor)

Updates lastDonationDate if provided.
Writes scoped audit log then commits.
```

**`GET|POST /staff/donation/new`**
```
GET: renders form. Staff sees only their own unit in the unit dropdown.
     Admin sees all units.

POST:
  1. Lookup donor by userId prefix match.
  2. Create Donation record.
  3. If status == COMPLETE:
       donor.lastDonationDate = today
       donor.isEligible = False
       Find Inventory row for (unit_id, blood_type).
         If exists: unitsAvailable += quantity, lastUpdated = today.
         If not:    create new Inventory row.
  4. write_audit(CREATE, ..., SCOPE_BLOODBANK, my_unit).
  5. db.commit().

Unit restriction: if staff (not admin) submits a unit_id != their assigned unit,
it is silently corrected to their assigned unit.
```

**`GET /staff/requests`**
```
Accepts ?status= query param (default: PENDING).
If status == 'ALL': no status filter applied.
Orders by: status ASC, isUrgent DESC, requestDate ASC.
```

**`GET /staff/request/fulfill/<req_id>`**
```
Calls fulfill_blood_request(db, req_id) from services.py.
If success: write_audit(FULFILL, ..., SCOPE_BLOODBANK, my_unit), db.commit().
If failure: flash error message, no commit.
```

**`GET /staff/request/reject/<req_id>`**
```
Validates request exists and status == PENDING.
Sets status = REJECTED.
write_audit(REJECT, ..., SCOPE_BLOODBANK, my_unit).
db.commit().
```

**`GET /staff/request/find_donors/<req_id>`**
```
Calls find_eligible_donors(db, req.blood_type) from services.py.
write_audit(UPDATE, "Donor search for request...", SCOPE_BLOODBANK, my_unit).
Renders staff/find_donors.html with results.
```

**`GET /staff/inventory`**
```
Staff view: _inventory_query(db, my_unit).all() → aggregated rows.
Admin view: same query but unit_id=None (all units).
            Additionally builds all_units list for accordion:
              For each BloodBankUnit: run _inventory_query(db, u.unitId),
              compute total, pass rows to template.
Also loads FULFILLED requests for the "awaiting verification" banner.
```

**`POST /staff/inventory/update` → JSON**
```
Input form fields: inventory_id, delta (signed integer)

1. Load Inventory row by inventory_id (the MIN(inventoryId) representative).
2. Enforce unit restriction: if my_unit and item.unitId != my_unit → 403.
3. Compute aggregated current total:
   SELECT SUM(unitsAvailable) FROM inventories
   WHERE unitId = item.unitId AND blood_type = item.blood_type
4. Check agg + delta >= 0.
5. Apply delta to representative row only.
6. write_audit(UPDATE, ..., SCOPE_BLOODBANK, my_unit or item.unitId).
7. db.commit().
8. Return JSON: {ok: true, new_val: <aggregated total>, msg: ..., inv_id: ...}

The JS on the inventory page updates the displayed quantity cell in-place
using the new_val from this response.
```

**`GET /staff/api/inventory` → JSON**
```
Returns _inventory_query(db, my_unit).all() serialised as list of dicts.
Polled every 10 seconds by the inventory page to refresh displayed quantities.
```

**`GET /staff/api/audit` → JSON**
```
Returns _audit_query(db, unit_id).limit(150) serialised as list of dicts.
unit_id from ?unit= param (admin) or session-derived my_unit (staff).
Polled every 15 seconds by the audit log page.
```

**`GET /staff/audit`**
```
Admin: accepts ?unit= filter param. Passes all_bank_units list for toggle buttons.
Staff: unit fixed to my_unit.
Renders initial page; JS polling refreshes the table body client-side.
```

**`GET /staff/report`**
```
Admin: accepts ?unit= param. all_bank_units for toggle buttons.
Staff: filter_unit = my_unit.

Queries (all scoped by filter_unit if set):
  - Inventory aggregated by blood_type (for stock chart)
  - Donations in last 30 days: count and quantity by blood_type (COMPLETE only)
  - Donation status breakdown (last 30 days, all statuses)
  - Total donors, eligible donors counts
```

**`GET /staff/summary`**
```
Text-only summary. Admin supports ?unit= toggle.
Queries: total stock, pending request count, fulfilled-waiting count,
         total donors, eligible donors, low-stock inventory rows.
```

---

### 4.9 `hospital_routes.py`

Blueprint: `hospital_bp`, prefix: `/hospital`  
All routes protected by `@role_required('hospital_admin')` (admin bypasses).

#### Internal helpers

**`_get_my_hospital_id(db) -> str | None`**
```
if session user_type == 'admin': return None   (all hospitals)
else: query HospitalAdmin.hospitalInitId for current user.
```

**`_requests_query(db, hospital_id) -> Query`**
```
Base: db.query(BloodRequest)
If hospital_id provided: filter WHERE hospitalId = hospital_id.
Returns unfiltered query object for caller to add further filters.
```

**`_audit_query(db, hospital_id) -> Query`**
```
Filters audit_logs WHERE scope_type = 'hospital'.
If hospital_id: also filter WHERE scope_id = hospital_id.
Orders by timestamp DESC.
```

#### Routes

**`GET /hospital/dashboard`**
```
Counts by status (PENDING, FULFILLED, VERIFIED, REJECTED) — all scoped to h_id.
Recent 8 requests ordered by status then requestDate DESC.
Passes fulfilled count for the "Action needed" banner.
```

**`GET|POST /hospital/request/new`**
```
GET:
  Hospital admin sees only their own hospital in the dropdown (filtered by h_id).
  Admin sees all hospitals.

POST:
  hospital_id: forced to h_id for non-admin; admin can choose any.
  target_bank_id: from the recommendation Select button (or empty = system chooses).

  1. Validate quantity > 0 and blood_type valid.
  2. Call get_recommendations(db, bt, quantity, hospital_id).
     (Computes Haversine distances and returns top 3 ranked banks.)
  3. Create BloodRequest with status=PENDING, targetBankId=target_bank_id.
  4. write_audit(CREATE, ..., SCOPE_HOSPITAL, h_id or hospital_id).
  5. db.commit().
  6. Re-render page with recommendations visible (submitted=True).
```

**`GET /hospital/requests`**
```
Accepts ?status= and (for admin) ?hospital= filter params.
Fetches requests scoped to filter_hosp.
Python-level sort by status priority:
  PENDING:0, FULFILLED:1, VERIFIED:2, ACCEPTED:3, REJECTED:4
  Within same status: urgent requests first.
Passes all_hospitals list (admin only) for toggle buttons.
```

**`GET /hospital/request/verify/<req_id>`**
```
1. Load BloodRequest by req_id.
2. Ownership check: if h_id and item.hospitalId != h_id → flash error.
3. If status == FULFILLED:
     status = VERIFIED
     write_audit(VERIFY, ..., SCOPE_HOSPITAL, h_id or item.hospitalId)
     db.commit()
4. If status == VERIFIED: flash "already verified."
5. Otherwise: flash "cannot verify yet."

No inventory change occurs here — inventory was deducted at FULFILL time.
```

**`GET /hospital/stock`**
```
Aggregates inventory across all blood bank units:
  SELECT blood_type, SUM(unitsAvailable), MAX(lastUpdated)
  FROM inventories GROUP BY blood_type
Read-only for hospitals — no unit breakdown shown.
```

**`GET /hospital/audit`**
```
Admin supports ?hospital= toggle. Passes all_hospitals for buttons.
Hospital admin: fixed to h_id.
```

**`GET /hospital/api/audit` → JSON**
```
Same scoping as audit_log but returns JSON for 15-second polling.
Admin: respects ?hospital= param.
```

**`GET /hospital/report`**
```
All request queries scoped to filter_hosp.
Computes:
  - by_status: GROUP BY status → count
  - fulfillment_rate = (FULFILLED + VERIFIED) / (FULFILLED + VERIFIED + REJECTED)
  - by_urgency: GROUP BY isUrgent → count
  - by_blood: GROUP BY blood_type → count, ORDER BY count DESC
Admin: ?hospital= toggle and all_hospitals list.
```

**`GET /hospital/summary`**
```
Text-only. Admin supports ?hospital= toggle.
Counts by status, total, fulfilled (for the "needs verification" callout).
```

---

### 4.10 `donor_routes.py`

Blueprint: `donor_bp`, prefix: `/donor`  
Protected by `@role_required('blood_bank_staff')`.

**`GET|POST /donor/register`**
```
Backup registration for walk-in donors.
Identical logic to the donor_register path in main_routes.login(),
but accessible only by logged-in staff.
Resolves staff's unitId for audit scope.
Uses generate_uid(db) and generate_cid(db) from utils.py.
```

---

### 4.11 `app.py`

```python
app = Flask(__name__)

# SECRET_KEY from environment; warns to console if default is used
_secret = os.environ.get("SECRET_KEY", "change-me-in-production")
if _secret == "change-me-in-production":
    warnings.warn("SECRET_KEY is using the default insecure value...")

app.secret_key = _secret
app.permanent_session_lifetime = timedelta(minutes=60)
# session.permanent must be set to True at login for this to take effect.

init_db()   # creates tables if they don't exist

# Blueprint registration
app.register_blueprint(main_bp)                          # /
app.register_blueprint(donor_bp,    url_prefix="/donor") # /donor/*
app.register_blueprint(staff_bp,    url_prefix="/staff") # /staff/*
app.register_blueprint(hospital_bp, url_prefix="/hospital") # /hospital/*

# Jinja2 global: expose Python's enumerate() for template use
app.jinja_env.globals['enumerate'] = enumerate

@app.errorhandler(404) → renders 404.html
@app.errorhandler(500) → renders 500.html
```

---

## 5. Authentication and Authorization

### Session Structure
```python
session = {
    'user_id':   'U001',              # userId PK
    'username':  'staffdemo',         # display name
    'user_type': 'blood_bank_staff',  # role discriminator
}
```

`session.permanent = True` is set at login so Flask respects `permanent_session_lifetime = timedelta(minutes=60)`. Without this flag, sessions expire when the browser closes regardless of the timeout configuration.

### Role Bypass Logic
```
Admin bypass check happens BEFORE the allowed_roles check.
Order in role_required decorator:
  1. Is user logged in? → No: redirect to login.
  2. Is user_type == 'admin'? → Yes: call function immediately.
  3. Is user_type in allowed_roles? → No: flash error, redirect to dashboard.
  4. Call function.

Result: admin can access every route in every blueprint.
```

### Donor Login Block
```
Donors have passwordHash = 'donor-no-login'.
SHA-256('donor-no-login') is a valid hash string but never matches
any real password a user would type.
Additionally, the login route explicitly checks user_type == 'donor'
and rejects the attempt before even verifying the password,
showing a clear "use the registration panel" message.
```

---

## 6. Data Scoping Pattern

The same pattern is used in both `staff_routes.py` and `hospital_routes.py`:

```python
def _get_my_unit_id(db):
    if session.get('user_type') == 'admin':
        return None          # None = unfiltered = all units
    uid   = session.get('user_id')
    staff = db.query(BloodBankStaff).filter(BloodBankStaff.userId == uid).first()
    return staff.unitId if (staff and staff.unitId) else fallback

# In every scoped query:
unit = _get_my_unit_id(db)
q = db.query(SomeModel)
if unit:                     # None means admin → no filter applied
    q = q.filter(SomeModel.unitId == unit)
```

The same pattern for audit logs adds the scope_type filter:
```python
q = db.query(AuditLog).filter(AuditLog.scope_type == SCOPE_BLOODBANK)
if unit_id:
    q = q.filter(AuditLog.scope_id == unit_id)
```

Admin's report and summary pages accept a `?unit=` (or `?hospital=`) query parameter to let the admin view individual units while still having "All" as the default.

---

## 7. Request Lifecycle

Every HTTP request through a protected route follows this exact path:

```
1. Browser sends HTTP request
2. Flask router matches URL to blueprint endpoint
3. role_required decorator runs:
   a. session['user_id'] present? No → 302 to /login
   b. user_type == 'admin'? Yes → skip role check
   c. user_type in allowed_roles? No → 302 to dashboard
4. Route function begins:
   db = next(get_db())   ← opens SQLAlchemy session
   try:
     my_unit = _get_my_unit_id(db)   ← scope resolver
     [query DB via ORM]
     [call service functions if needed]
     write_audit(db, ...)   ← appended to session, not yet committed
     db.commit()   ← single atomic commit for all changes + audit
     return render_template(...) or redirect(...)
   except Exception:
     db.rollback()
     flash error
   finally:
     db.close()   ← ALWAYS runs, even on exception or return
5. Jinja2 renders HTML from template
6. Flask sends HTTP response
```

---

## 8. Real-Time Polling Architecture

Four JavaScript polling loops run independently on different pages:

```javascript
// Pattern used for all four pollers:
function poll() {
    fetch('<endpoint_url>')
        .then(r => r.json())
        .then(data => {
            // Update DOM elements with fresh data
        })
        .catch(() => {
            // Show offline indicator badge
        });
}
setInterval(poll, interval_ms);
```

| Page | Endpoint | Interval | DOM Update |
|---|---|---|---|
| Staff dashboard | `/staff/api/fulfilled` | 10,000 ms | Rebuilds `#flist` tbody HTML from JSON |
| Staff inventory | `/staff/api/inventory` | 10,000 ms | Updates each `#qty-{inventoryId}` cell text |
| Staff audit log | `/staff/api/audit` | 15,000 ms | Rebuilds `#log-body` tbody HTML from JSON |
| Hospital audit log | `/hospital/api/audit` | 15,000 ms | Rebuilds `#log-body` tbody HTML from JSON |

The inventory page also has a **synchronous adjust** path using fetch:

```javascript
function applyDelta(invId) {
    const fd = new FormData();
    fd.append('inventory_id', invId);
    fd.append('delta', deltaValue);

    fetch('/staff/inventory/update', { method: 'POST', body: fd })
        .then(r => r.json())
        .then(data => {
            if (data.ok) {
                document.getElementById('qty-' + invId).textContent = data.new_val;
                // Show success message, clear input
            } else {
                // Show error message from data.msg
            }
        });
}
```

This replaces the standard form submit — the page never reloads on inventory adjustments.

---

## 9. UML: Class Diagram

Paste this code into [PlantUML Online](https://www.plantuml.com/plantuml/uml/) or any PlantUML renderer.

```plantuml
@startuml LifeLink_ClassDiagram

skinparam classAttributeIconSize 0
skinparam classFontSize 13
skinparam ArrowColor #444444
skinparam ClassBorderColor #0D1B2A
skinparam ClassBackgroundColor #FAFAFA
skinparam ClassHeaderBackgroundColor #0D1B2A
skinparam ClassHeaderFontColor #FFFFFF
skinparam NoteBackgroundColor #FFF9C4
skinparam NoteBorderColor #CCAA00

' ── Enumerations ─────────────────────────────────────────────

enum BloodType {
  O_POSITIVE
  O_NEGATIVE
  A_POSITIVE
  A_NEGATIVE
  B_POSITIVE
  B_NEGATIVE
  AB_POSITIVE
  AB_NEGATIVE
}

enum RequestStatus {
  PENDING
  ACCEPTED
  FULFILLED
  VERIFIED
  REJECTED
}

enum DonationStatus {
  COMPLETE
  SCREENING_FAILED
}

enum LogAction {
  CREATE
  UPDATE
  DELETE
  LOGIN
  LOGOUT
  FULFILL
  VERIFY
  REJECT
}

' ── Address ──────────────────────────────────────────────────

class Address {
  +addressId : String <<PK>>
  +street : String
  +city : String
  +state : String
  +zipCode : String
  +latitude : Float
  +longitude : Float
}

' ── User hierarchy (joined-table inheritance) ─────────────────

abstract class User {
  +userId : String <<PK>>
  +username : String <<UNIQUE>>
  +passwordHash : String
  +timestamp : Date
  +user_type : String <<discriminator>>
}

class Donor {
  +userId : String <<PK, FK>>
  +bloodType : BloodType
  +lastDonationDate : Date
  +isEligible : Boolean
}

class BloodBankStaff {
  +userId : String <<PK, FK>>
  +unitId : String <<FK, nullable>>
}

class HospitalAdmin {
  +userId : String <<PK, FK>>
  +hospitalInitId : String
}

class Admin {
  +userId : String <<PK, FK>>
}

User <|-- Donor
User <|-- BloodBankStaff
User <|-- HospitalAdmin
User <|-- Admin

note right of Admin
  Unconditional bypass of
  role_required() checks.
  Can access all routes.
end note

' ── Contact ───────────────────────────────────────────────────

class ContactInfo {
  +contactId : String <<PK>>
  +phone : String
  +email : String
  +user_fk : String <<FK>>
}

User "1" --> "0..1" ContactInfo : has

' ── Blood Bank ────────────────────────────────────────────────

class BloodBankUnit {
  +unitId : String <<PK>>
  +name : String
  +contactNumber : String
  +addressId : String <<FK, nullable>>
}

class Inventory {
  +inventoryId : String <<PK>>
  +unitsAvailable : Integer <<CHECK >= 0>>
  +lastUpdated : Date
  +minOrderAmt : Integer
  +maxStorage : Float
  +blood_type : BloodType
  +component : String
  +unitId : String <<FK>>
}

class BloodComponent {
  +componentId : String <<PK>>
  +name : String
  +storageConditions : String
  +inventory_fk : String <<FK>>
}

BloodBankUnit "1" --> "0..*" Inventory : holds
BloodBankUnit "1" --> "0..1" Address : located at
Inventory "1" --> "0..*" BloodComponent : contains
BloodBankStaff "many" --> "1" BloodBankUnit : assigned to

' ── Hospital ──────────────────────────────────────────────────

class HospitalUnit {
  +unitId : String <<PK>>
  +name : String
  +contactNumber : String
  +addressId : String <<FK>>
}

HospitalUnit "1" --> "1" Address : located at
HospitalAdmin "many" --> "1" HospitalUnit : manages

' ── Donation ──────────────────────────────────────────────────

class Donation {
  +donationId : String <<PK>>
  +donorId : String <<FK>>
  +date : Date
  +quantity : Integer
  +status : DonationStatus
  +blood_type : BloodType
}

Donor "1" --> "0..*" Donation : makes

' ── Blood Request ─────────────────────────────────────────────

class BloodRequest {
  +requestId : String <<PK>>
  +hospitalId : String <<FK>>
  +targetBankId : String <<FK, nullable>>
  +requestedId : String
  +quantity : Integer
  +requestDate : Date
  +isUrgent : Boolean
  +status : RequestStatus
  +blood_type : BloodType
}

HospitalUnit "1" --> "0..*" BloodRequest : submits
BloodBankUnit "0..1" --> "0..*" BloodRequest : targeted by

note bottom of BloodRequest
  targetBankId: optional preference
  set by hospital from recommendations.
  NULL = system chooses best available.
end note

' ── Audit Log ─────────────────────────────────────────────────

class AuditLog {
  +logId : String <<PK, UUID>>
  +userId : String <<FK>>
  +timestamp : DateTime
  +type : LogAction
  +details : String
  +scope_type : String
  +scope_id : String <<nullable>>
}

User "1" --> "0..*" AuditLog : generates

note right of AuditLog
  scope_type: 'blood_bank' | 'hospital' | 'system'
  scope_id: unitId or hospitalInitId or NULL
  Filters applied at query time for data isolation.
end note

' ── Services (not ORM, but shown for architecture) ────────────

class "services.py" as Services <<module>> {
  +get_compatible_donor_types(recipient) : List[BloodType]
  +_haversine(lat1,lon1,lat2,lon2) : float
  +get_recommendations(db,type,qty,hosp_id) : List[dict]
  +fulfill_blood_request(db, request_id) : Tuple[bool,str]
  +find_eligible_donors(db, requested_type) : List[dict]
}

class "auth.py" as Auth <<module>> {
  +hash_password(plain) : str
  +verify_password(plain,hashed) : bool
  +write_audit(db,action,details,scope_type,scope_id) : None
  +login_required : decorator
  +role_required(*roles) : decorator
}

class "donor_func.py" as DonorFunc <<module>> {
  +check_donor_eligibility(donor) : bool
  +update_health_metrics(db,donor_id,failed) : Tuple[bool,str]
}

Services ..> Inventory : queries
Services ..> BloodRequest : modifies
Services ..> Donor : queries
Services ..> HospitalUnit : queries
Services ..> BloodBankUnit : queries
Auth ..> AuditLog : writes
Auth ..> User : queries
DonorFunc ..> Donor : reads/writes

@enduml
```

---

## 10. UML: Workflow Diagrams

### 10.1 Login and Session Flow

```plantuml
@startuml LoginFlow

skinparam ActivityBackgroundColor #FAFAFA
skinparam ActivityBorderColor #0D1B2A
skinparam ArrowColor #444444
skinparam ActivityDiamondBackgroundColor #FFF3E0
skinparam ActivityStartColor #C0392B
skinparam ActivityEndColor #C0392B

title Login and Session Flow

start

:Browser GET /login;

if (session has user_id?) then (yes)
  :Redirect to home_dashboard;
  stop
else (no)
  :Render login.html;
endif

:User submits form;

if (action == 'donor_register'?) then (yes)
  :Read dr_username, dr_blood_type, dr_email, dr_phone;
  if (any field empty?) then (yes)
    :Flash error;
    :Re-render with donor form open;
    stop
  endif
  :generate_uid(db), generate_cid(db);
  :Create Donor (passwordHash='donor-no-login');
  :Create ContactInfo;
  :db.commit();
  :Flash success with assigned ID;
  stop
else (no — login action)
  :Read username, password;
  if (fields empty?) then (yes)
    :Flash error;
    stop
  endif
  :Query User by username;
  if (user not found?) then (yes)
    :Flash "Invalid credentials";
    stop
  endif
  if (user_type == 'donor'?) then (yes)
    :Flash "Donors cannot log in";
    stop
  endif
  if (verify_password(password, user.passwordHash)?) then (no)
    :Flash "Invalid credentials";
    stop
  else (yes)
    :session.clear();
    :session.permanent = True;
    :session[user_id] = user.userId;
    :session[username] = user.username;
    :session[user_type] = user.user_type;
    :write_audit(LOGIN, SCOPE_SYSTEM, None);
    :db.commit();
    if (user_type in [blood_bank_staff, admin]?) then (yes)
      :Redirect to /staff/dashboard;
    else (hospital_admin)
      :Redirect to /hospital/dashboard;
    endif
  endif
endif

stop

@enduml
```

---

### 10.2 Donor Registration and Eligibility Flow

```plantuml
@startuml DonorEligibilityFlow

skinparam ActivityBackgroundColor #FAFAFA
skinparam ActivityBorderColor #0D1B2A
skinparam ArrowColor #444444
skinparam ActivityDiamondBackgroundColor #FFF3E0
skinparam ActivityStartColor #C0392B
skinparam ActivityEndColor #C0392B

title Donor Registration and Eligibility Check Flow

start

partition "Registration (self or staff)" {
  :Collect username, blood_type, email, phone;
  :generate_uid(db), generate_cid(db);
  :Create Donor\n  isEligible = True\n  lastDonationDate = NULL\n  passwordHash = 'donor-no-login';
  :Create ContactInfo;
  :db.commit();
}

partition "Donation Recording (staff)" {
  :Staff selects donor and records donation;
  if (status == COMPLETE?) then (yes)
    :donor.lastDonationDate = today;
    :donor.isEligible = False;
    :Inventory.unitsAvailable += quantity;
    :db.commit();
  else (SCREENING_FAILED)
    :Donation logged only\n(no inventory or date change);
    :db.commit();
  endif
}

partition "Eligibility Check (check_donor_eligibility)" {
  :Read donor.isEligible flag;
  if (isEligible == False?) then (yes)
    :Return False\n(ineligible or in cooldown);
    stop
  endif
  if (lastDonationDate is not None?) then (yes)
    :next_eligible = lastDonationDate + 56 days;
    if (today < next_eligible?) then (yes)
      :Return False\n(still in cooldown);
      stop
    endif
  endif
  :Return True\n(eligible to donate);
  stop
}

partition "Manual Override (staff)" {
  if (manual_override checkbox checked?) then (yes — set ELIGIBLE)
    :donor.isEligible = True;
    note right: Bypasses cooldown entirely
    :write_audit(UPDATE, "Manual override ELIGIBLE");
    :db.commit();
  else if (set_ineligible checkbox checked?) then (yes — set INELIGIBLE)
    :donor.isEligible = False;
    :write_audit(UPDATE, "Manual override INELIGIBLE");
    :db.commit();
  else (neither — auto)
    :donor.isEligible = check_donor_eligibility(donor);
    :write_audit(UPDATE, "Health updated");
    :db.commit();
  endif
  stop
}

@enduml
```

---

### 10.3 Blood Request Fulfillment Flow

```plantuml
@startuml BloodRequestFlow

skinparam ActivityBackgroundColor #FAFAFA
skinparam ActivityBorderColor #0D1B2A
skinparam ArrowColor #444444
skinparam ActivityDiamondBackgroundColor #FFF3E0
skinparam ActivityStartColor #C0392B
skinparam ActivityEndColor #C0392B

title Blood Request Two-Phase Fulfillment Flow

start

partition "Hospital: Submit Request" {
  :Hospital admin fills new request form\n(blood_type, quantity, urgent flag);
  :System calls get_recommendations()\n→ returns top 3 ranked blood banks;
  :Hospital optionally selects a target bank\n(sets targetBankId on request);
  :BloodRequest created with status=PENDING;
  :write_audit(CREATE, SCOPE_HOSPITAL);
  :db.commit();
}

partition "Blood Bank: Review" {
  :Staff views PENDING requests on dashboard;
  fork
    :Staff clicks FULFIL;
  fork again
    :Staff clicks REJECT;
  end fork
}

partition "Fulfillment (fulfill_blood_request)" {
  :Load BloodRequest by requestId;
  if (status != PENDING?) then (yes)
    :Return (False, "Already {status}");
    stop
  endif
  :Get compatible blood types\n(exact match first via COMPATIBILITY_MAP);
  :remaining = quantity;
  repeat
    :For each compatible blood type:;
    if (targetBankId set?) then (yes)
      :Query inventory from target bank first\nthen other banks;
    else (no)
      :Query all banks ordered by\nunitsAvailable DESC;
    endif
    :For each row: take = min(remaining, row.unitsAvailable);
    :Accumulate in units_to_take dict;
    :remaining -= take;
  repeat while (remaining > 0 AND types remain)
  if (remaining > 0?) then (yes)
    :Return (False, "Insufficient stock");
    :Request stays PENDING;
    stop
  else (no)
    :Apply deductions:\n  FOR each (inv, amount):\n    inv.unitsAvailable -= amount\n    inv.lastUpdated = today;
    :request.status = FULFILLED;
    :Return (True, success message);
  endif
}

partition "After Fulfillment (staff_routes)" {
  :write_audit(FULFILL, SCOPE_BLOODBANK);
  :db.commit();
  note right
    Inventory deduction and audit log
    committed in single transaction.
  end note
  :Flash success to staff;
}

partition "Hospital: Verify Delivery" {
  :Hospital admin sees FULFILLED request\n(blue badge, "Verify" button);
  :Hospital admin clicks Verify;
  :Ownership check: item.hospitalId == h_id;
  if (ownership valid?) then (yes)
    :request.status = VERIFIED;
    :write_audit(VERIFY, SCOPE_HOSPITAL);
    :db.commit();
    note right
      NO inventory change.
      Inventory was already deducted at FULFILLED.
    end note
  else (no — wrong hospital)
    :Flash "You can only verify your own requests";
  endif
}

partition "Rejection Path" {
  :request.status = REJECTED;
  :write_audit(REJECT, SCOPE_BLOODBANK);
  :db.commit();
  note right: No inventory change on rejection.
}

stop

@enduml
```

---

### 10.4 Recommendation Engine Flow

```plantuml
@startuml RecommendationFlow

skinparam ActivityBackgroundColor #FAFAFA
skinparam ActivityBorderColor #0D1B2A
skinparam ArrowColor #444444
skinparam ActivityDiamondBackgroundColor #FFF3E0
skinparam ActivityStartColor #C0392B
skinparam ActivityEndColor #C0392B

title get_recommendations() — Haversine Ranking Algorithm

start

:Input: requested_type, quantity, hospital_id;

:Fetch hospital lat/lon from HospitalUnit.address;
note right: If hospital has no address,\nhosp_lat = hosp_lon = None\n(distance scored as 99999 km)

:compatible_types = get_compatible_donor_types(requested_type)\n[exact match first, then substitutes];

:bank_scores = {}   (empty dict);

repeat
  :Next compatible blood type bt;
  :exact = (bt == requested_type);
  :Query Inventory WHERE blood_type=bt AND unitsAvailable>0;
  repeat
    :Next inventory row inv;
    :uid = inv.unitId;
    if (uid not yet in bank_scores?) then (yes)
      :Fetch BloodBankUnit for uid;
      if (hospital has lat/lon AND bank has address?) then (yes)
        :dist = _haversine(\n  hosp_lat, hosp_lon,\n  bank.lat, bank.lon\n);
      else (no)
        :dist = None;
      endif
      :bank_scores[uid] = {\n  total_units: 0,\n  exact_match: False,\n  has_enough: False,\n  distance_km: dist\n};
    endif
    :bank_scores[uid].total_units += inv.unitsAvailable;
    if (exact?) then (yes)
      :bank_scores[uid].exact_match = True;
      if (inv.unitsAvailable >= quantity?) then (yes)
        :bank_scores[uid].has_enough = True;
      endif
    endif
  repeat while (more inventory rows)
repeat while (more compatible types)

:Sort bank_scores by score_key tuple:\n  (exact_score, enough_score, dist_score, stock_score)\n  where:\n    exact_score  = 0 if exact_match else 1\n    enough_score = 0 if has_enough else 1\n    dist_score   = distance_km (or 99999)\n    stock_score  = -total_units;

:Take top 3 from sorted list;

:Return list of 3 dicts with:\n  unitId, name, total_units, has_enough,\n  exact_match, distance (formatted string),\n  blood_types (CSV), note;

stop

@enduml
```

---

### 10.5 Inventory Update Flow

```plantuml
@startuml InventoryUpdateFlow

skinparam ActivityBackgroundColor #FAFAFA
skinparam ActivityBorderColor #0D1B2A
skinparam ArrowColor #444444
skinparam ActivityDiamondBackgroundColor #FFF3E0
skinparam ActivityStartColor #C0392B
skinparam ActivityEndColor #C0392B

title Real-Time Inventory Adjustment (POST /staff/inventory/update)

start

:Staff enters delta value (e.g. +50 or -20)\nand clicks Apply button;

partition "JavaScript (client side)" {
  :Fetch POST /staff/inventory/update\nwith {inventory_id, delta};
  :Update msg cell: "Saving...";
}

partition "Flask route (update_inventory)" {
  :Parse inventory_id, delta from form;
  if (delta is not a valid integer?) then (yes)
    :Return JSON {ok:false, msg:"Invalid number"} 400;
    stop
  endif
  :Load Inventory row by inventory_id\n(the MIN(inventoryId) representative row);
  if (row not found?) then (yes)
    :Return JSON {ok:false, msg:"Record not found"} 404;
    stop
  endif
  :my_unit = _get_my_unit_id(db);
  if (my_unit set AND row.unitId != my_unit?) then (yes)
    :Return JSON {ok:false, msg:"Not your unit"} 403;
    stop
  endif
  :agg = SELECT SUM(unitsAvailable)\n       FROM inventories\n       WHERE unitId=row.unitId\n       AND blood_type=row.blood_type;
  if (agg + delta < 0?) then (yes)
    :Return JSON {ok:false,\n  msg:"Cannot subtract N — only M available"} 400;
    stop
  endif
  :row.unitsAvailable += delta;
  :row.lastUpdated = today;
  :new_agg = agg + delta;
  :write_audit(UPDATE, ..., SCOPE_BLOODBANK, my_unit);
  :db.commit();
  :Return JSON {ok:true, new_val:new_agg, inv_id:inventory_id};
}

partition "JavaScript (client side)" {
  if (data.ok?) then (yes)
    :Update qty cell text → data.new_val;
    :Clear delta input;
    :Show green "✓ Updated to N units" for 3s;
  else (no)
    :Show red error message from data.msg;
  endif
}

:Background poll (/staff/api/inventory)\nruns every 10s and refreshes ALL qty cells;

stop

@enduml
```
