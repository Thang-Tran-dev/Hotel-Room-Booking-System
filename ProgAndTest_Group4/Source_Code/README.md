# Hotel Booking – HTML + CSS + Python only (Flask + SQLite)

## Run
```
pip install -r requirements.txt
python app.py                  # REAL start: a random admin password is printed ONCE in the console (copy it), no demo data
DEMO=1 python app.py           # DEMO start (presentations): demo accounts + sample rooms     (Windows PowerShell:  $env:DEMO=1; python app.py)
```
Open http://localhost:5000.  Demo accounts (only with `DEMO=1`, first start): admin `admin@hotel.com` / `Admin@123` · customer `andrew@gmail.com` / `Andrew@123`.
The accounts are created when `hotel.db` is created: to start again, stop the app and delete `hotel.db`.

| Environment variable | Meaning |
|---|---|
| `ADMIN_PASSWORD` | password of the first admin (must be strong); if missing a random one is generated and printed once |
| `SECRET` | key that signs the login cookies; if missing a random key is created once in `secret.key` – never share or upload that file |
| `DEMO=1` | also create the demo customer + sample rooms/services/vouchers on the first start |
| `HOTEL_DB`, `MAIL_LOG` | where the database / the simulated e-mails are written (default: next to `app.py`) |

Tests: `pip install pytest && pytest -v`  (one person only: `pytest tests/test_p3_booking.py -v`)   ·   E-mails are written to `emails.log` (simulated: the "Forgot password" link is in there).
Safety rules built in: CSRF token on every form · 5 wrong passwords lock an account for 15 minutes · password reset by one-time link (30 min) · unpaid holds are cancelled after 15 min (no double booking) ·
check-in only from the first day of the stay · ID card (CCCD) must agree with date of birth / sex and cannot be changed during an open booking · phone / e-mail stored in one spelling and never shared by two accounts.

```
hotel/
├── app.py                      START HERE – builds the app, connects everything
├── config.py                   settings (VAT, deposit %, ApiError)
├── rules.py                    form rules with guiding messages (password, phone, ID card, age 18+, unique phone/ID)
│
├── templates/                  VIEW  (HTML, Jinja)
│   ├── base.html               navbar + frame of every page
│   ├── auth/  profile.html  password.html             ← Person 1
│   ├── home.html  rooms.html  room_detail.html        ← Person 2
│   ├── booking.html  payment.html  success.html       ← Person 3
│   ├── my_bookings.html  cancel.html  add_service.html  review.html   ← Person 4
│   └── admin/  (_layout, bookings, revenue, users, user_new ← 5 · rooms, vouchers, services ← 6)
├── static/css/                 CSS: base · auth · rooms · booking · after_booking · admin
├── static/images/              photos           static/uploads/  pictures uploaded by users
│
├── controllers/                CONTROLLER – one function per page (form → model → template)
│   ├── blueprints.py  helpers.py                      shared (Person 6)
│   ├── auth.py  account.py                            Person 1
│   ├── rooms.py                                       Person 2
│   ├── booking.py                                     Person 3
│   ├── my_bookings.py                                 Person 4
│   ├── admin_operations.py                            Person 5
│   └── admin_catalog.py                               Person 6
├── services/                   business rules: auth_service · room_service · pricing_service · booking_service
│                               · after_booking_service (4) · admin_booking_service (5)
├── models/                     MODEL – class-diagram classes + SQL
│   ├── base.py                 Entity, Repository
│   ├── account.py  room.py  booking.py  review.py     entities + repositories of each area
│   ├── database.py  mailer.py  tables / sample data / e-mail
│   └── actors/                 Guest, Customer, Admin (assembled from small files)
├── tests/                      test_p1_… to test_p6_… : one file per person · test_p7_hardening.py : security + data rules
```
How one click flows:  **template (form)** → **controller** → **actor method** (`Customer.pay`) → **service** → **repository (SQL)** → back to a **template**.

