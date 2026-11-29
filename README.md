# ElderMed — Medication Management System for an Old-Age Home

A complete Flask application for managing medication rounds in an old-age home: resident
profiles, prescriptions with an automatic schedule engine, caregiver dose administration with
vitals, live stock decrement, low-stock/expiry alerts, compliance reporting and shift handover.

Built as an MVC Flask app with blueprints, SQLite (foreign keys enforced), SQLAlchemy models,
Flask-Login RBAC, bcrypt password hashing, Bootstrap 5, FontAwesome 6, Chart.js and modular
vanilla JavaScript.

---

## 1. Quick start

```bash
# from the project folder
python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate       # macOS / Linux

pip install -r requirements.txt
python app.py
```

Open https://medication-system-yc49.onrender.com and sign in:

| Role          | Username     | Password     |
| ------------- | ------------ | ------------ |
| Administrator | `admin`      | `Admin@123`  |
| Caregiver     | `caregiver1` | `Care@123`   |
| Family        | `family1`    | `Family@123` |

The database (`instance/eldermed.db`) is created and seeded automatically on first run with
8 residents, 10 medicines, 14 stock batches, 18 prescriptions, ~375 dose slots and a week of
dose history.

Optional commands:

```bash
python -m flask --app app seed      # reset + reseed demo data
python -m flask --app app init-db   # create tables only
```

Settings → **Reset / Re-seed Demo Data** does the same from the browser for a viva demo.

---

## 2. File tree

```
OLD AGE MED SYSTEM/
├── app.py                    # app factory, blueprints, filters, error handlers, CLI
├── config.py                 # Config (SQLite URI, session, secret key)
├── extensions.py             # db, login_manager, SQLite PRAGMA foreign_keys hook
├── models.py                 # 8 SQLAlchemy models (users → audit_logs)
├── utils.py                  # schedule engine, compliance maths, stock, allergy checks
├── seed.py                   # deterministic demo dataset + 7-day dose history
├── security.py               # bcrypt hashing + CSRF token validation
├── decorators.py             # @admin_required, @caregiver_required
├── requirements.txt
├── README.md
├── blueprints/
│   ├── __init__.py
│   ├── auth.py               # login / logout
│   ├── admin.py              # dashboard, residents, medicines, prescriptions, settings, audit
│   ├── caregiver.py          # shift dashboard, dose board, mark dose, QR scan
│   ├── inventory.py          # batches, restock, adjustments, delete
│   └── reports.py            # compliance summary, CSV exports, print, handover
├── templates/
│   ├── base.html             # shell: navy sidebar, topbar, toasts, confirm modal
│   ├── error.html            # 400 / 403 / 404 / 500
│   ├── auth/login.html       # split-screen login with demo accounts
│   ├── partials/
│   │   ├── macros.html       # status pills, metric cards, empty states, avatars
│   │   ├── nav.html          # role-aware sidebar navigation
│   │   └── _dose_modal.html  # shared given / missed / delayed modal
│   ├── admin/
│   │   ├── dashboard.html    # metrics + donut + 7-day trend + alerts
│   │   ├── residents.html
│   │   ├── resident_form.html
│   │   ├── resident_detail.html
│   │   ├── resident_badge.html   # printable QR bed / wristband badge
│   │   ├── medicines.html
│   │   ├── medicine_form.html
│   │   ├── prescriptions.html
│   │   ├── prescription_form.html
│   │   ├── settings.html     # demo reset, staff, audit preview
│   │   └── audit_logs.html
│   ├── caregiver/
│   │   ├── dashboard.html    # current shift, overdue alerts, handover watch
│   │   ├── doses.html        # colour-coded dose board, shift tabs, filters
│   │   ├── _dose_card.html   # reusable dose card partial
│   │   ├── resident_view.html
│   │   └── scan.html         # camera QR + manual lookup
│   ├── inventory/index.html  # stock table, restock and adjust modals
│   └── reports/
│       ├── index.html        # compliance summary + exports
│       ├── print.html        # printable / PDF report
│       └── handover.html     # 12-hour shift handover logbook
├── static/
│   ├── css/style.css         # design system (navy #1e3a8a, cyan #0ea5e9, canvas #f8fafc)
│   ├── js/
│   │   ├── app.js            # toasts, confirmation modals, mobile nav
│   │   ├── login.js          # password reveal, demo fill
│   │   ├── dashboard.js      # Chart.js trend + adherence donut
│   │   ├── doses.js          # modal + fetch administration
│   │   ├── prescription.js   # timing presets, live allergy warning
│   │   ├── inventory.js      # restock prefill, batch adjust
│   │   ├── scan.js           # html5-qrcode camera scanner
│   │   ├── reports.js        # compliance chart
│   │   └── print.js          # print trigger
│   └── vendor/               # bootstrap 5.3, fontawesome 6.5, chart.js 4.4, html5-qrcode
└── instance/
    └── eldermed.db           # created on first run
```

---

## 3. Database schema

| Table | Purpose | Key relationships / rules |
| --- | --- | --- |
| `users` | Staff accounts | unique username/email, bcrypt hash, role `admin`/`caregiver` |
| `residents` | Residents | `assigned_caregiver_id → users.id` (`ON DELETE SET NULL`), unique resident code |
| `medicines` | Formulary | name, generic name, form, unit, instructions |
| `inventory` | Stock batches | `medicine_id → medicines.id` cascade, expiry, min threshold, cost |
| `prescriptions` | Doctor orders | `resident_id` cascade, `medicine_id` restrict, JSON `specific_timings` |
| `schedules` | Generated doses | FKs to prescription/resident/medicine, unique slot per prescription+date+time |
| `administration_logs` | Dose outcome | `schedule_id` cascade, `administered_by_id` set null, JSON vitals |
| `audit_logs` | Audit trail | `user_id` set null, action + details + timestamp |

SQLite foreign keys are enforced for every connection (`PRAGMA foreign_keys = ON`), and indexes
cover the FK columns, dates, statuses and the composite lookups used by the dose board and
reports.

---

## 4. Core workflows

**Authentication & RBAC** — session login with bcrypt hashes, CSRF protection on every
POST, `@admin_required` and `@caregiver_required` guards, role-aware navigation. Caregivers get
403 on administrative routes and cannot change a prescription dosage anywhere in the UI or API.

**Schedule engine** — saving an active prescription materialises one `schedules` row per timing
per day for the course (up to 30 days ahead). Editing rebuilds only today's/future unactioned
slots, so dose history is never destroyed. PRN orders generate no fixed slots. Injection and
vitals-sensitive medicines are flagged `requires_vitals`.

**Dose administration** — colour-coded cards (green given, red missed, amber delayed, blue
upcoming, orange overdue). "Given" records the timestamp, caregiver, submitted vitals and remarks,
then decrements stock first-expiry-first-out. "Missed"/"Delayed" require a written reason.
Overdue means a scheduled dose more than 30 minutes past its slot. Actions post via `fetch` and
update the card in place, with a normal form fallback.

**Allergy safety** — allergy terms are matched against medicine brand and generic names using
drug-family aliases (e.g. penicillin ↔ amoxicillin). The form warns live, and the server refuses
to save until the override checkbox is ticked. Resident profiles show warning badges on conflicting
active orders.

**Inventory** — low-stock (≤ minimum), expiring within 30 days and expired badges, restock entry
that tops up an existing batch or creates a new one, admin batch adjustment and deletion.

**Reports** — daily/weekly compliance (given ÷ doses due), per-resident and per-day tables,
CSV exports (resident summary, daily, full dose log, handover), a printable sheet for
Print → Save as PDF, and a 12-hour handover logbook of missed/delayed/overdue doses.

**QR badges** — each resident has a server-generated SVG QR code (`/admin/residents/<id>/qr.svg`)
and a printable bed/wristband badge. The caregiver scanner accepts camera input via
`html5-qrcode` (localhost/HTTPS only) or a typed resident code, then filters the dose board to
that resident.

---

## 5. Configuration & production notes

- `SECRET_KEY` — set the `SECRET_KEY` environment variable in production; the development
  fallback is intentionally obvious.
- Database — set `DATABASE_URL` to override the SQLite path.
- Run behind a WSGI server (waitress/gunicorn) with `app:app` for anything beyond a demo, and
  serve over HTTPS so the camera scanner works.
- Sessions are HttpOnly/SameSite=Lax with an 8-hour lifetime; remember-me lasts 3 days.
- Every destructive action requires a confirmation modal and is written to `audit_logs`.

### Troubleshooting: blocked SQLAlchemy DLLs on Windows

If Windows *Application Control* / Smart App Control blocks `sqlalchemy` with
`DLL load failed while importing _result_cy`, disable the compiled copies and let Python use the
shipped pure-Python modules:

```powershell
Get-ChildItem .venv\Lib\site-packages\sqlalchemy -Recurse -Filter *.pyd |
  Rename-Item -NewName { $_.Name + '.blocked' }
```

The app runs fully in pure-Python SQLAlchemy mode. If bcrypt is also unavailable, the app falls
back to Werkzeug scrypt hashes automatically.
#   m e d i c a t i o n - s y s t e m 
 
 #   m e d - s y s t e m 
 
 
