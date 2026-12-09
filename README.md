# Digital Bus Pass System

A web application for applying for, approving and verifying student bus passes online.
Students register, choose a route and validity, upload documents and track their application.
Administrators verify documents, approve or reject applications, and the system generates a
digital pass with a QR code that anyone can scan to check whether the pass is valid.

**Stack:** Python · Flask · SQLAlchemy · SQLite (default) or MySQL · Bootstrap 5 · Three.js · Chart.js · ReportLab (PDF) · qrcode

---

## 1. Setup and run (Windows)

You need **Python 3.10 or newer**.

```bash
cd shweta2
python -m venv venv
venv\Scripts\activate          # Linux/macOS: source venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open **http://127.0.0.1:5000**.

The first start creates the database (`instance/buspass.db`) and adds sample data:

| Account | Login | Password |
|---|---|---|
| Admin (local development) | `admin` | `Admin@123` |
| Demo student | `student@demo.com` | `Student@123` |

It also adds six sample Belagavi bus routes.

> Change the admin password before you put the system anywhere other than your own computer.

To run with auto-reload while developing: `set FLASK_DEBUG=1` then `python app.py`.
To wipe and recreate the database: `flask --app app reset-db`.

### Using MySQL instead of SQLite

1. Create the database: `CREATE DATABASE digital_bus_pass CHARACTER SET utf8mb4;`
   (or run `database/schema.sql`, which creates every table).
2. Point the app at it before starting:
   ```bash
   set DATABASE_URL=mysql+pymysql://root:yourpassword@localhost:3306/digital_bus_pass
   python app.py
   ```
   Tables and sample data are created automatically if they don't exist.

### Optional environment variables

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Database connection string (default: SQLite in `instance/`) |
| `SECRET_KEY` | Session signing key (default: random key saved to `instance/secret.key`) |
| `FLASK_DEBUG` | `1` to enable debug mode |
| `PAYMENTS_ENABLED` | `1` to turn on online fare payment (off by default) |
| `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET` | Razorpay API keys (unset = test-mode checkout) |
| `RAZORPAY_WEBHOOK_SECRET` | Secret for the optional Razorpay webhook |

---

## 2. Try the whole flow in 2 minutes

1. **Register** a student account from the home page (or log in as the demo student).
2. **My Profile:** add college name and student ID. These auto-fill applications.
3. **Apply for Pass:** pick a route (start/destination and fares fill in), choose validity and type,
   upload a college ID, an identity proof (PDF/JPG/PNG) and a photo (JPG/PNG), then submit.
4. Log out and open **Admin Login**: `admin` / `Admin@123`.
5. **Applications → Review:** view the documents, tick "I have verified…", then **Approve & Generate Pass**
   (or reject with remarks).
6. Log back in as the student: a notification is waiting, and **My Bus Passes** shows the digital pass
   with its QR code. **Download as PDF** or **Print**.
7. Scan the QR code (or open the verification link) to see the public **verification page**.
   Suspend the pass as admin and the same page shows **Not Valid**.

---

## 3. Online payment (Razorpay): currently switched OFF

Online payment is built in but **disabled**. Approving an application issues the pass immediately, the fare
is collected at the transport office, and no payment pages or menu items are shown.

To switch it back on, set `PAYMENTS_ENABLED = True` in `config.py`, or start the app with:
```powershell
$env:PAYMENTS_ENABLED = "1"
.\venv\Scripts\python app.py
```
Everything below applies once it is switched on.

Flow: **Apply → Admin approves → Student pays online → Pass generated automatically.**
Students can pay with UPI, cards, net banking or wallets. If a student pays at the office instead, the admin
can click **Mark as paid at counter** on the application to record it and issue the pass.

### Test mode (default, no setup)
With no Razorpay keys configured, the app shows a clearly labelled **TEST MODE** checkout with
"Simulate successful / failed payment" buttons. No money is involved. Use this for demos and viva.

### Real Razorpay checkout
1. Create a free account at https://dashboard.razorpay.com and switch to **Test Mode** (toggle at the top).
2. Go to **Account & Settings → API Keys → Generate Test Key**. Copy the Key ID and Key Secret.
3. Start the app with the keys (PowerShell):
   ```powershell
   $env:RAZORPAY_KEY_ID = "rzp_test_xxxxxxxxxxxx"
   $env:RAZORPAY_KEY_SECRET = "your_key_secret"
   .\venv\Scripts\python app.py
   ```
4. Pay Now now opens Razorpay's real checkout. In test mode, use Razorpay's test details, e.g. UPI ID
   `success@razorpay`, or card `4111 1111 1111 1111` with any future expiry and any CVV.
   Test payments are listed in your Razorpay dashboard.

For live payments you must complete Razorpay's KYC and use **live** keys (`rzp_live_...`). Never put the
Key Secret in code or commit it; keep it in environment variables.

**How a payment is verified:** the server creates a Razorpay order for the exact fare, and after checkout it
checks Razorpay's HMAC-SHA256 signature with your Key Secret before marking it paid. A tampered or fake
"success" is rejected, and the pass is issued only after a verified payment.

**Optional webhook** (confirms payments even if the student closes the browser right after paying):
in the Razorpay dashboard go to **Settings → Webhooks → Add**, set the URL to
`https://<your-domain>/payments/razorpay/webhook`, choose a secret, and select the events `payment.captured`
and `payment.failed`. Then also set `$env:RAZORPAY_WEBHOOK_SECRET = "that_secret"`. Webhooks need a public
URL, so they won't reach `127.0.0.1`; use a deployed site or a tunnel such as ngrok.

---

## 4. Features

**Public site:** landing page with a Three.js hero, about, features, how it works, benefits, contact form
(messages go to the admin inbox), and a public pass verification page.

**Student**
- Registration and login with validation and password-strength meter; passwords hashed (Werkzeug PBKDF2/scrypt)
- Dashboard: welcome, stats (total / approved / pending / active passes), active pass, status tracker, profile, notifications
- Profile and college details, password change
- Routes and fares browser
- Application form with live route/validity/fare selection and drag-and-drop uploads with previews
- Application status (Pending / Approved / Rejected) with admin remarks, filter by status, withdraw a pending application
- Digital pass with photo, details and QR code: view, print, download PDF, copy verification link
- Pass management: active passes with days remaining, previous/expired passes, apply again
- Online payment of the fare (Razorpay; switched off by default, see section 3)
- Notifications for submission, approval, rejection, pass changes and expiry

**Admin**
- Dashboard: registered students, total / pending / approved / rejected applications, active passes,
  monthly applications chart, outcome breakdown, top routes, recent applications, passes expiring this week
- Applications: search, filter by status/route, sort, paginate; full review page with inline document viewer;
  approve (generates the pass automatically) or reject with required remarks
- Routes: add / edit / delete, toggle availability, per-route fares (an empty fare = option not offered)
- Passes: search by pass ID / student ID / name, filter, sort by expiry, change status (Active / Suspended / Cancelled), change the expiry date
- Students: search, filter, sort, view profile with all applications and passes, activate/deactivate, delete
- Payments (when switched on): all transactions with search/filters and totals; record counter (cash) payments
- Contact messages inbox

**Security**
- Role-based access (separate student and admin sessions and decorators)
- CSRF token on every form; HTTP-only, SameSite session cookies
- Uploads checked by extension, size (5 MB) and file signature; stored outside `static/` with random names
  and served only to the owning student or an admin
- Pass QR codes contain an unguessable verification token, not database IDs
- Passes past their expiry date are marked Expired automatically

---

## 5. Project structure

```
shweta2/
├── app.py                 # App factory, file serving, error pages, CLI
├── config.py              # Settings (DB URL, upload limits, validity days)
├── models.py              # SQLAlchemy models + seed data
├── utils.py               # Auth decorators, CSRF, upload checks, QR + PDF generation
├── payments.py            # Razorpay orders, signature checks, pass issuing
├── routes/
│   ├── public.py          # Landing, contact, pass verification
│   ├── auth.py            # Register, student/admin login, logout
│   ├── student.py         # Student dashboard, profile, apply, status, passes
│   └── admin.py           # Admin dashboard, applications, routes, passes, students
├── templates/
│   ├── base.html  shell.html  _macros.html  index.html  verify.html  error.html
│   ├── auth/  student/  admin/
├── static/
│   ├── css/style.css      # Design system (glassmorphism, 3D cards, responsive)
│   └── js/main.js  hero3d.js
├── database/schema.sql    # MySQL schema (reference / manual setup)
├── instance/              # Created at runtime: SQLite DB, secret key, uploads (git-ignored)
└── requirements.txt
```

## 6. Database design

| Table | Key columns | Relationships |
|---|---|---|
| `students` | id (PK), email (unique), password_hash, college details | 1 → many applications, passes, notifications |
| `admins` | id (PK), username (unique), password_hash | reviews applications |
| `bus_routes` | id (PK), route_number (unique), start/destination, fares | 1 → many applications, passes |
| `applications` | id (PK), app_code (unique), student_id (FK), route_id (FK), validity, status, admin_remarks, reviewed_by (FK) | 1 → many documents; 1 → 1 bus pass |
| `documents` | id (PK), application_id (FK), doc_type, stored_name | belongs to an application |
| `bus_passes` | id (PK), pass_code (unique), application_id (FK, unique), student_id (FK), route_id (FK), issue/expiry dates, status, verify_token | belongs to an application |
| `notifications` | id (PK), student_id (FK), title, message, is_read | belongs to a student |
| `payments` | id (PK), receipt_no (unique), application_id (FK), student_id (FK), amount, provider, provider_order_id, provider_payment_id, status | belongs to an application; pass issued when Paid |
| `contact_messages` | id (PK), name, email, message | (extra) contact form |

Deleting a student cascades to their applications, documents, passes and notifications.
A route that has applications cannot be deleted; mark it unavailable instead.

## 7. Notes

- The page styles and scripts load Bootstrap, Bootstrap Icons, Google Fonts, Three.js and Chart.js from
  CDNs, so the browser needs an internet connection for full styling. The app itself runs offline.
- For QR codes scanned from a phone to open the verification page, run the server on your LAN address
  (`flask --app app run --host 0.0.0.0`) and open the site through that IP, so the QR codes contain a reachable URL.

## 8. Troubleshooting

| Problem | Fix |
|---|---|
| `python` is not recognized | Re-run the Python installer, choose **Modify**, and tick "Add Python to environment variables" (or use `py` instead of `python`). |
| "running scripts is disabled" | Don't run `venv\Scripts\activate`; use `.\venv\Scripts\python app.py` directly. |
| Error ending in `from ._collections_cy import IdentitySet` | SQLAlchemy 2.1 got installed (from an older `requirements.txt`). Run `.\venv\Scripts\python -m pip install "SQLAlchemy>=2.0.30,<2.1"` and start again. |
| `ImportError: DLL load failed ... Application Control policy has blocked this file` | Windows **Smart App Control** is blocking Python libraries. Turn it off in **Windows Security → App & browser control → Smart App Control**, or use a computer where it is off. |
| Port 5000 already in use | `.\venv\Scripts\flask --app app run --port 5001` and open http://127.0.0.1:5001 |
