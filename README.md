# FindPartner — Roommate Discovery and Shared Accommodation Management System

An MCA mini project for discovering accommodation, comparing lifestyle preferences,
managing visit requests and final bookings, and tracking shared living expenses.
The application is a fictional college-demonstration platform. It does not collect payments,
certify identity, inspect properties, or produce legally certified rental contracts.

## 1. Run locally (Windows / VS Code)

Requirements: Python 3.10 or newer (tested on 3.12), pip, and a web browser.

Extract the ZIP, open the **FindPartner** folder in VS Code, then open the terminal:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

Paste the generated random string as `SECRET_KEY` in `.env`. Keep the default
`DATABASE_URL=sqlite:///findpartner.db` for the simplest demonstration. On Windows
Command Prompt instead of PowerShell, activate using `.venv\Scripts\activate.bat`.
On macOS/Linux, use `python3 -m venv .venv`, `source .venv/bin/activate` and
`cp .env.example .env`.

**Seed only an empty, disposable demonstration database** (the command refuses to
overwrite existing users/listings):

```powershell
python seed_fresh.py --demo-admin
python app.py
```

Visit **http://127.0.0.1:5000**. If you prefer to create your own accounts, skip the
seed step. SQLAlchemy creates the tables automatically on a fresh database.
SQLite's relative URI uses Flask's instance directory (`instance/findpartner.db`).
Do not commit the database, `.env`, or user-uploaded photos to Git.

### Demo login accounts

All accounts are fictional and use the example.com domain. Never use their passwords for real accounts.

| Role / demonstration | Email | Password |
|---|---|---|
| Demo admin + owner | fresh.demo01@example.com | DemoPass123! |
| Another owner | fresh.demo02@example.com | DemoPass123! |
| Booked resident with shared expenses | fresh.demo11@example.com | DemoPass123! |
| Resident in the same expense group | fresh.demo19@example.com | DemoPass123! |
| Newly searching user | fresh.demo20@example.com | DemoPass123! |

Seed creates 24 users, 36 example properties, 9 bookings, 16 additional visit requests, 4 roommate connections,
8 expense groups and 24 expense records. Photos are clearly labeled illustrative,
and their public-domain sources are in ASSET_CREDITS.md.

### Admin setup (without demo seed)

Register the intended administrator normally, then on the trusted server console:

```powershell
python -m flask --app app:create_app grant-admin admin@example.com
```

Use the actual registered email and complete the quiz. To revoke, append `--revoke`.
Email allowlists are no longer used; ordinary registration cannot set an admin role.
You must never grant administrative permission just because someone supplies a frontend value.

## Update: Roommate requests and convenience rating

- Upgrade from the immediately previous complete edition by extracting the new code and
  keeping your existing `.env`, database file / MySQL connection, and `static/uploads/`.
  This update introduces **no new database columns or tables**. Do not run the seed on
  your existing database; older demo listings without a hospital can be edited.
- A recipient can accept or decline a personal roommate request directly from Roommates
  or Requests. The sender sees the pending/accepted state. Accepted connections do not
  book a property or create an expense group.
- An available property published by a potential roommate has a Request visit option,
  opening the ordinary property visit form. If no home is available, the UI explains
  this rather than implying a personal meeting or confirmed booking.
- Each listing shows a convenience score out of 10 from the nearest reported pharmacy,
  hospital and public transport stop. Incomplete data is identified; no reported data
  means Not rated. Use **Best convenience** sorting under Filters.
- Demo account fresh.demo01@example.com has an incoming pending roommate request from
  fictional account fresh.demo20@example.com on a freshly seeded database.

## Update: Add confirmed roommates to shared expenses

- First accept a roommate connection. On Roommates, Requests or Expenses, use
  **Add roommate to home & expenses** to select a home you own or already live in.
- The invited roommate accepts the move-in request on Requests. The property owner
  then confirms their actual residence under Roommate move-ins.
- Choose **New resident** to consume one vacancy, or **Already living here** if
  that person is already included in the existing resident count. The latter
  converts one existing resident to a confirmed account without changing occupancy.
- An owner who already lives in the home and is counted in existing residents may
  opt in to the expense group at confirmation. A nonresident owner is not included.
- Confirmed roommates receive access to the same expense group. New expenses split
  among confirmed members; existing expense shares, balances and history are preserved.
  No actual payment is made.
- This update uses the existing database schema. Keep your existing database,
  .env and uploads. Do not reseed or delete user data. Extract the replacement
  files into the existing project and restart Flask.

## Update: Nearby facilities and private chat

**Upgrade from the roommate-expenses patch (no reset):**

1. Stop Flask. Back up the SQLite database file or make a MySQL backup.
2. Extract the patch files into the existing FindPartner folder. Keep your
   existing .env, DB connection, database and uploaded photos.
3. From the project folder, run `python migrate_chat.py` with the same .env and
   DATABASE_URL as the existing app (activate the same virtual environment).
4. Restart Flask as before. Do not run the seed on your existing database.

The migration adds only the `chat_messages` and `chat_blocks` tables. It is
idempotent and does not alter existing records. Starting Flask also creates
missing additive ORM tables if the configured database user has permission.

- Create or edit any property to select a wider facility catalog: railway,
  metro, bus, auto/taxi, pharmacy, clinic, hospital, grocery, supermarket,
  DMart, mall, market, restaurant, cafe, ATM, bank, gym, park, school,
  college, library, police station, post office, petrol pump, other.
  Existing facility values and distances are retained. The convenience rating
  still uses medical/pharmacy, hospital and public transport only, so shopping
  categories do not inflate the rating.
- Open **Chat** in the navigation, or **Chat with…** on an accepted request.
  The chat button also appears on accepted roommate matches and the relevant
  property detail once a connection is accepted. Pending/unrelated contacts
  cannot send private messages. The existing request message remains the
  initial enquiry; SMTP payment reminders are unchanged.
- Messages are plain text, stored in the database, with timestamps, unread
  counts and older-message navigation. An open conversation checks for new
  messages every four seconds. A user can block messages in both directions
  and later unblock their own block. If the connection is withdrawn, chat
  history remains readable but new messages are prohibited unless another
  accepted connection exists.
- Demo: on a disposable freshly seeded database, demo02 and demo21 already
  have an accepted roommate connection. Open Chat in both fictional accounts
  using separate browser profiles. For an existing database use your own
  accepted demo accounts; do not reseed.

This is a college demonstration, not a production messaging platform. Chat
does not support attachments, push notifications, end-to-end encryption or
moderation/reporting infrastructure. Do not use it to exchange sensitive
documents or personal information.

## 2. MySQL database (optional for submission)

1. Install/start MySQL Server, and log in to MySQL Workbench with a suitable admin account.
2. Create an empty database and an account with privileges restricted to that database.
   Example schema name: `findpartner`.
3. Edit `.env` to specify the connection:

```env
DATABASE_URL=mysql+pymysql://YOUR_USER:URL_ENCODED_PASSWORD@localhost/findpartner
```

URL-encode special characters in credentials. The database schema must already exist;
the ORM creates the tables. Run the seed only if this is a fresh demo schema.
Use InnoDB and enforce foreign keys. MySQL runtime testing must be done on your own
server; this package was tested using SQLite.

## 3. Preserve existing installations

For an upgrade from the earlier FindPartner Submission Edition:

1. Back up your SQLite database or export your MySQL database; copy `.env` and `static/uploads/`.
2. Extract this ZIP into a new folder. Copy your old `.env` and uploads into it. Use
   an absolute SQLite URI if you want to avoid accidentally targeting a different DB file.
3. Install requirements. **Do not run a seed or destructive SQL script on your existing data.**
4. Run `python migrate_v2.py` with the same database URL. It adds missing columns
   and indexes without deleting existing application rows. Run it again safely if needed.
5. Use `grant-admin` for the trusted admin account. Start `python app.py`.

Earlier prototype versions may contain legacy expense groups without a listing link
or an expense with no historical share snapshot. Such rows are preserved. The current
application does not grant access to unlinked or unconfirmed groups. Old expenses without
snapshots are reported by the migration; do not invent past members. If you have reviewed
the participants and know the current members accurately reflect the original bill,
`python migrate_v2.py --backfill-shares` can freeze missing shares. It never rewrites
existing shares. Otherwise keep the old records and reconcile manually. Review legacy
quiz responses: the old smoking key is retained in original data but the new household
rules response defaults to neutral during migration.

The v2 migration adds uniqueness indexes to older tables where possible, stops on
duplicates, and does not rebuild legacy tables merely to add optional foreign keys.
For very old schemas, audit legacy data and foreign keys on a backup first.
Original migration scripts are retained under `legacy/` for historical reference only.

## 4. Viva / live demo sequence

1. Log in and browse by category: rooms, flats, PGs and hostels. Search Pune, filter by
   maximum rent, single sharing, availability, verified listing, or roommate openings.
2. Save a home. Open it; show capacity, existing/confirmed residents, vacancies, amenities,
   nearby facilities, and reviews.
3. Open Roommates. Show compatible users and the eight-question lifestyle quiz.
4. Open separate browser profiles for searching and owning users. Send a visit request.
   Approve it as owner; show it has not created a booking yet. Send a final offer;
   confirm as the renter. When vacancies hit zero, the listing disappears from default discovery.
5. In Expenses, enter an expense and inspect stored shares and net balances. Download CSV.
   Log in as demo11 to see the seeded two-resident example.
6. List a fictional property, upload a photo, edit availability and amenities, request
   verification. Review the request using the administrator dashboard.
7. In a booked property, draft household rules, acknowledge them as another participant,
   and show signature timestamps. These are not certified contracts.

## 5. Email reminders

Optional: users enable reminders under Account → Edit profile. Configure SMTP values
in `.env` on your own controlled demonstration SMTP server (or mail sandbox). Never
send seed reminders to real people. The administrator can preview the number of eligible
reminders without sending:

```powershell
python -m flask --app app:create_app send-payment-reminders --dry-run
```

To send, run without `--dry-run` and configure Windows Task Scheduler or cron to run
once per day. The command sends to opted-in confirmed residents with stored shares due
tomorrow, and records successful sends. Live SMTP delivery was not tested here.

## 6. Run tests

```powershell
python -m unittest discover -s tests -v
```

Tests create and discard independent temporary SQLite databases. See TEST_REPORT.md.
Additional manual browser tests: sign up and finish quiz, search and save, create/edit
a property with a photo, and inspect requests/expenses on a narrow phone-sized viewport.
See FEATURE_DOCUMENTATION.md for system architecture, data model and limitations.

## 7. Deployment and scope

Run locally for viva; Flask's built-in server is a development server. For public deployment
use HTTPS, a proper WSGI server, secure cookies, a production database, email verification,
rate limiting, spam moderation, monitoring, backups, and a privacy policy. The system is
not production-hardened and real rental decisions require independent verification.
No actual rental, payment, identity-check or legal-signature service is integrated.
