# FindPartner — College Mini Project (Submission Edition)

## Quick start (Windows PowerShell)
1. Extract the ZIP and open the FindPartner folder in VS Code.
2. Run `py -m venv .venv` and `.\.venv\Scripts\Activate.ps1` (or use Command Prompt and `.venv\Scripts\activate.bat`).
3. Run `pip install -r requirements.txt`.
4. Run `Copy-Item .env.example .env` (do not overwrite your existing MySQL configuration). Edit SECRET_KEY to a long random value. Set `ADMIN_EMAILS=fresh.demo01@example.com` for the fictional demo admin only.
5. For a fresh disposable demo database only, run `python seed_fresh.py --reset --yes`. This deletes ALL application data in the configured database; never run it on a database you want to preserve.
6. Run `python app.py` and open http://127.0.0.1:5000.

SQLite is the default for a portable demonstration. For MySQL, create a new empty database in Workbench and set `DATABASE_URL=mysql+pymysql://YOUR_USER:YOUR_PASSWORD@localhost/YOUR_DATABASE` in `.env`. URL-encode special characters in credentials. SQLAlchemy creates tables at startup. For an existing older database, back it up and follow the original migration instructions in README.md and README_NEW_FEATURES.md; create_all does not alter existing columns. The new saved_homes table is created automatically.

## Demo accounts (fictional)
- Admin / property owner: fresh.demo01@example.com (admin only when configured above)
- Another owner: fresh.demo02@example.com
- Confirmed resident with expenses: fresh.demo11@example.com
- All demo passwords: DemoPass123!

## Features and demonstration sequence
1. Browse 36 fictional properties, search by keyword, filter and sort by rent or available spaces.
2. Log in as a demo user; save a property, view the shortlist and remove it.
3. Complete/update the lifestyle quiz and explain the compatibility formula: 100 × (1 − sum of absolute answer differences / maximum possible difference).
4. Use two accounts in separate browser profiles to demonstrate visit request, owner approval, final offer and resident confirmation. The request page displays the four stages.
5. Show the property owner's editing, occupancy and amenities controls. Request verification, then approve from the configured admin dashboard.
6. Open Expenses as demo11, enter a bill, inspect the recorded shares and export CSV. The app records expenses, not real transfers.
7. Show profile editing, access-controlled agreements and the user guide.

## Architecture
Browser (HTML/CSS/JavaScript) → Flask routes and JSON API → Flask-SQLAlchemy ORM → SQLite or MySQL. Passwords are hashed with Werkzeug. Session cookies identify users; write requests require a CSRF token. Admin access is restricted by configured email allowlist. Real identity verification, payments and email delivery are not provided by default. SMTP reminders need configuration and scheduling. Map display needs internet if coordinates are provided.

## Testing status
Python compilation, JavaScript syntax and Jinja template parsing were checked. Full runtime and MySQL testing could not be performed in the packaging environment because Flask/SQLAlchemy were unavailable and dependency installation had no network access. Run `python -m unittest discover -s tests -v` locally after installing dependencies. Use the demo sequence before submitting.
