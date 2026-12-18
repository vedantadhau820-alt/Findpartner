import os
from http.client import HTTPException
from urllib.error import HTTPError, URLError
import re
import json
import sqlite3
import secrets
import hmac
import csv
import io
from pathlib import Path
from uuid import uuid4
from werkzeug.utils import secure_filename
from decimal import Decimal
from datetime import date, timedelta, datetime
import smtplib
from email.message import EmailMessage
from functools import wraps

import click
from dotenv import load_dotenv
from flask import (Flask, abort, jsonify, redirect, render_template, request,
                   session, url_for, flash, Response)
from sqlalchemy import exists, event
from sqlalchemy.orm import selectinload
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, OperationalError
from services import (CATEGORIES, KINDS, tidy, integer, location, money, split_amount, begin_write, locked, confirmed_stays, active_group_member, reset_verification, sync_occupancy, validate_places, save_photo, enroll_residents)

from facilities import FACILITY_OPTIONS
from chat import register_chat, accepted_chat_connection, unread_count

from models import (Agreement, Expense, ExpenseShare, Flat, FlatMember, Listing, Place,
                    QuizAnswer, Review, Signature, Stay, User, RequestToConnect, SavedHome, db)

load_dotenv()

@event.listens_for(Engine, "connect")
def sqlite_foreign_keys(connection, _):
    if isinstance(connection, sqlite3.Connection):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=15000")

def payload():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}

def login_session(u):
    session.clear()
    session["uid"] = u.id
    session["csrf"] = secrets.token_urlsafe(32)
    session.permanent = True

def normalize_answers(answers):
    # Preserve legacy answer key, but new quiz describes household rules.
    data = dict(answers or {})
    if "rules" not in data and "smoking" in data:
        data["rules"] = data["smoking"]
    return data


# key, question, three answers (stored as 0, 1, 2), label used on a clash note
AMENITIES = {
    "wifi": ("📶", "Wi-Fi"), "ac": ("❄️", "Air conditioning"),
    "water": ("💧", "24/7 water"), "parking": ("🚗", "Parking"),
    "bathroom": ("🚿", "Attached bathroom"), "furnished": ("🛏️", "Furnished"),
    "kitchen": ("🍳", "Kitchen"), "laundry": ("🧺", "Washing machine"),
    "backup": ("⚡", "Power backup"), "security": ("🛡️", "Security / CCTV"),
    "lift": ("🛗", "Lift"), "cleaning": ("🧹", "Cleaning service")
}

QUESTIONS = [
    ("sleep", "When do you usually sleep?", ["Before 11 pm", "Around midnight", "After 2 am"], "Sleep time"),
    ("guests", "Friends staying over at night?", ["Rarely or never", "Sometimes, with a heads-up", "Often"], "Guests at night"),
    ("cleaning", "Dishes and cleaning?", ["Same day", "Within a day or two", "When I get time"], "Dishes and cleaning"),
    ("noise", "Music and phone calls?", ["Headphones always", "Low volume is fine", "Speaker is okay"], "Loud music"),
    ("cooking", "Kitchen life?", ["I cook most meals", "Sometimes", "Mess or ordering in"], "Cooking"),
    ("alarm", "Morning alarms?", ["One alarm, I wake up", "Two or three snoozes", "Several alarms"], "Early alarms"),
    ("rules", "How should household rules be managed?", ["Clear shared rules", "Discuss issues as needed", "Flexible arrangements"], "Household rules"),
    ("budget", "Splitting costs?", ["Exact to the rupee", "Roughly fair", "Flexible as needed"], "Spending habits"),
]
KEYS = [q[0] for q in QUESTIONS]
CLASH_LABEL = {q[0]: q[3] for q in QUESTIONS}

DEFAULT_CLAUSES = [
    {"before": "Rent is paid by the", "value": "5th", "after": "of every month."},
    {"before": "Dishes are washed within", "value": "24 hrs", "after": ". Not 3 days."},
    {"before": "Overnight guests: max", "value": "2 per month", "after": ", with a heads-up."},
    {"before": "Quiet hours start at", "value": "11:00 pm", "after": "."},
]


def me():
    uid = session.get("uid")
    return db.session.get(User, uid) if uid else None


def api_login(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not me():
            return jsonify(error="Log in first."), 401
        return fn(*a, **kw)
    return wrapper


def page_login(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not me():
            return redirect(url_for("login_page", next=request.path))
        if request.endpoint != "quiz_page" and db.session.get(QuizAnswer, me().id) is None:
            return redirect(url_for("quiz_page"))
        return fn(*a, **kw)
    return wrapper


def bad(msg, code=400):
    return jsonify(error=msg), code


def ival(args, key):
    try:
        return int(args.get(key, ""))
    except (ValueError, TypeError):
        return None


def filter_listings(a):
    q = Listing.query.options(selectinload(Listing.places))
    if a.get("kind") in ("room", "flat", "pg", "hostel"):
        q = q.filter(Listing.kind == a["kind"])
    if a.get("seeking_roommate") == "1":
        q = q.filter(Listing.seeking_roommate.is_(True))
    if a.get("private_room") == "1":
        q = q.filter(Listing.private_room.is_(True))
    if a.get("area"):
        q = q.filter(Listing.college.ilike(f"%{a['area'].strip()}%"))
    if ival(a, "max_rent") is not None and ival(a, "max_rent") >= 0:
        q = q.filter(Listing.rent <= ival(a, "max_rent"))
    if ival(a, "min_rent") is not None and ival(a, "min_rent") >= 0:
        q = q.filter(Listing.rent >= ival(a, "min_rent"))
    if a.get("sharing") == "shared":
        q = q.filter(Listing.private_room.is_(False))
    for flag in ("women_only", "men_only", "verified", "curfew_free", "mess"):
        if a.get(flag) in ("1", "true", "on"):
            q = q.filter(getattr(Listing, flag).is_(True))
    if ival(a, "pharmacy_within"):
        q = q.filter(exists().where((Place.listing_id == Listing.id) & (Place.kind == "pharmacy")
                                    & (Place.distance_m <= ival(a, "pharmacy_within"))))
    if a.get("q"):
        term = f"%{a['q'].strip()[:140]}%"
        q = q.filter(db.or_(Listing.title.ilike(term), Listing.college.ilike(term), Listing.description.ilike(term)))
    order = {"rent_low": Listing.rent.asc(), "rent_high": Listing.rent.desc()}.get(a.get("sort"), Listing.created_at.desc())
    results = q.order_by(order, Listing.id.desc()).all()
    if a.get("sort") == "convenience":
        rated = [(l, l.convenience) for l in results]
        # Complete reports ahead of partial reports, unknowns last. Score breaks ties.
        results = [l for l, rating in sorted(rated, key=lambda pair: (
            pair[1]["covered"] == 3, pair[1]["score"] is not None,
            pair[1]["score"] or 0, pair[1]["covered"], pair[0].id), reverse=True)]
    mode = a.get("availability", "available")
    if mode == "all": return results
    if mode == "full": return [l for l in results if l.vacancies == 0]
    return [l for l in results if l.vacancies > 0]


def compare(a, b):
    a, b = normalize_answers(a), normalize_answers(b)
    diffs = {k: abs(a.get(k, 1) - b.get(k, 1)) for k in KEYS}
    score = round(100 * (1 - sum(diffs.values()) / (2 * len(KEYS))))
    return score, [CLASH_LABEL[k] for k, d in diffs.items() if d == 2]


def compute_matches(user):
    mine = db.session.get(QuizAnswer, user.id)
    if not mine:
        return None
    out = []
    for other in QuizAnswer.query.filter(QuizAnswer.user_id != user.id).all():
        if other.user_id == user.id:
            continue
        u = db.session.get(User, other.user_id)
        score, clashes = compare(mine.answers, other.answers)
        out.append({"user": u, "score": score, "clashes": clashes})
    return sorted(out, key=lambda m: -m["score"])[:20]


def compute_ledger(flat, expenses=None):
    expenses = list(flat.expenses if expenses is None else expenses)
    total = sum((e.amount for e in expenses), Decimal("0"))
    paid = {m.user_id: Decimal("0") for m in flat.members}
    owed = {m.user_id: Decimal("0") for m in flat.members}
    for e in expenses:
        paid[e.payer_id] = paid.get(e.payer_id, Decimal("0")) + e.amount
        if e.shares:
            for share in e.shares:
                owed[share.user_id] = owed.get(share.user_id, Decimal("0")) + share.amount
        # Legacy missing snapshots must be recovered explicitly via migration.
    ids = sorted(set(paid) | set(owed))
    balances = [{"id": uid, "user": db.session.get(User, uid).name, "paid": paid.get(uid, Decimal(0)),
                 "share": owed.get(uid, Decimal(0)), "net": paid.get(uid, Decimal(0)) - owed.get(uid, Decimal(0))}
                for uid in ids if db.session.get(User, uid)]
    return total, total / Decimal(len(flat.members) or 1), balances


def my_flat():
    # Only a linked group with a confirmed stay unlocks the expense tools.
    for fm in FlatMember.query.filter_by(user_id=me().id).all():
        if active_group_member(fm.flat_id, me().id):
            return db.session.get(Flat, fm.flat_id)
    return None


def create_app(config=None):
    app = Flask(__name__)
    secret = os.environ.get("SECRET_KEY")
    if not secret and not (config or {}).get("SECRET_KEY"):
        raise RuntimeError("SECRET_KEY is missing. Copy .env.example to .env and fill it in.")
    app.config.update(
        SECRET_KEY=secret,
        SQLALCHEMY_DATABASE_URI=os.environ.get("DATABASE_URL") or "sqlite:///" + str(Path(__file__).resolve().parent / "findpartner.db"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "false").lower() == "true",
        PERMANENT_SESSION_LIFETIME=timedelta(days=7),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
    )
    app.config["MAX_CONTENT_LENGTH"] = 6 * 1024 * 1024
    if config:
        app.config.update(config)
    db.init_app(app)
    with app.app_context():
        db.create_all()

    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return session["csrf"]

    @app.before_request
    def protect_writes():
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
            expected = session.get("csrf", "")
            if not expected or not hmac.compare_digest(expected, supplied):
                return bad("Session expired. Refresh the page and try again.", 403) if request.path.startswith("/api/") else ("Session expired. Refresh and try again.", 403)

    def admin_allowed():
        return bool(me() and me().is_admin)

    def agreement_allowed(l):
        return me() and (me().id == l.owner_id or Stay.query.filter_by(listing_id=l.id, user_id=me().id, confirmed_by_owner=True).first())

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        if session.get("uid") or request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(IntegrityError)
    def constraint_error(e):
        db.session.rollback()
        return friendly_error(__import__("werkzeug.exceptions", fromlist=["Conflict"]).Conflict("The record changed or already exists. Refresh and try again."))

    @app.errorhandler(OperationalError)
    def database_error(e):
        db.session.rollback()
        app.logger.error("Database operation failed: %s", type(e).__name__)
        return ("Database operation failed. Please retry or check setup.", 503) if not request.path.startswith("/api/") else bad("Database operation failed. Please retry.", 503)

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(409)
    @app.errorhandler(413)
    def friendly_error(e):
        if request.path.startswith("/api/"):
            return bad(e.description, e.code)
        return render_template("error.html", error=e), e.code

    @app.get("/saved")
    @page_login
    def saved_page():
        rows = SavedHome.query.filter_by(user_id=me().id).order_by(SavedHome.created_at.desc()).all()
        return render_template("saved.html", rows=rows)

    @app.post("/saved/<int:lid>")
    @page_login
    def toggle_saved(lid):
        db.get_or_404(Listing, lid)
        row = db.session.get(SavedHome, (me().id, lid))
        if row:
            db.session.delete(row)
            flash("Home removed from your shortlist.")
        else:
            db.session.add(SavedHome(user_id=me().id, listing_id=lid))
            flash("Home saved to your shortlist.")
        db.session.commit()
        return redirect(url_for("board") if request.form.get("from_board") else url_for("saved_page") if request.form.get("from_saved") else url_for("detail", lid=lid))

    @app.route("/listings/<int:lid>/edit", methods=["GET", "POST"])
    @page_login
    def edit_listing(lid):
        if request.method == "POST":
            begin_write()
            l = locked(Listing, lid)
            if not l: abort(404)
        else:
            l = db.get_or_404(Listing, lid)
        if l.owner_id != me().id: abort(403)
        if request.method == "POST":
            f = request.form
            try:
                title = tidy(f.get("title"), "Title", 140, True)
                area = tidy(f.get("area"), "Area", 120, True)
                kind = f.get("kind")
                if kind not in KINDS: raise ValueError("Choose a valid property type.")
                rent = integer(f.get("rent"), "Rent", 1, 10000000)
                deposit = integer(f.get("deposit", "0"), "Deposit", 0, 10000000)
                desc = tidy(f.get("description"), "Description", 4000)
                cap = integer(f.get("capacity", str(l.capacity)), "Capacity", 1, 100)
                count = len(confirmed_stays(lid, lock=True))
                existing = integer(f.get("existing_residents", str(l.existing_residents)), "Existing residents", 0, cap)
                if existing + count > cap: raise ValueError("Capacity must accommodate all confirmed residents.")
                lat, lng = location(f.get("lat", l.lat), f.get("lng", l.lng))
                flags = ("women_only", "men_only", "curfew_free", "mess", "private_room", "seeking_roommate")
                settings = {k: k in f for k in flags} if f.get("complete_form") else {k:getattr(l,k) for k in flags}
                settings["private_room"] = "private_room" in f
                if settings["women_only"] and settings["men_only"]: raise ValueError("Choose only one occupancy restriction.")
                raw_places = []
                names, kinds, distances = f.getlist("place_name"), f.getlist("place_kind"), f.getlist("place_distance")
                if not (len(names)==len(kinds)==len(distances)): raise ValueError("Invalid facility rows.")
                for name, pkind, distance in zip(names, kinds, distances):
                    if not name.strip() and not distance.strip(): continue
                    raw_places.append({"name":name,"kind":pkind,"distance_m":distance})
                places = validate_places(raw_places)
                photo = request.files.get("photo")
                image_path = save_photo(photo, Path(app.static_folder)/"uploads") if photo and photo.filename else l.image_path
            except ValueError as e:
                return render_template("edit.html", l=l, amenities=AMENITIES, form_error=str(e)), 400
            l.title, l.college, l.kind, l.rent, l.deposit, l.description = title, area, kind, rent, deposit, desc
            l.capacity, l.existing_residents, l.lat, l.lng, l.image_path = cap, existing, lat, lng, image_path
            for k,v in settings.items(): setattr(l,k,v)
            if f.get("complete_form"):
                l.amenities = {k: f.get("amenity_"+k) == "on" for k in AMENITIES}
                # Preserve coordinates of unchanged existing facilities.
                prior = {(p.name,p.kind,p.distance_m):(p.lat,p.lng) for p in l.places}
                for place in places:
                    place["lat"],place["lng"] = prior.get((place["name"],place["kind"],place["distance_m"]),(None,None))
                l.places = [Place(**item) for item in places]
            sync_occupancy(l, count)
            reset_verification(l)
            db.session.commit()
            flash("Property updated. Request verification again if needed.")
            return redirect(url_for("dashboard"))
        return render_template("edit.html", l=l, amenities=AMENITIES)

    @app.route("/profile/edit", methods=["GET", "POST"])
    @page_login
    def edit_profile():
        if request.method == "POST":
            name, area = request.form.get("name", "").strip(), request.form.get("area", "").strip()
            if not name or len(name)>80 or len(area)>120:
                abort(400, "Check your name and area.")
            me().name, me().college = name, area
            me().reminders_enabled = "reminders_enabled" in request.form
            db.session.commit()
            flash("Profile updated.")
            return redirect(url_for("dashboard"))
        return render_template("profile_edit.html")

    @app.get("/admin")
    @page_login
    def admin_page():
        if not admin_allowed(): abort(403)
        return render_template("admin.html", listings=Listing.query.filter_by(verification_requested=True, verified=False).all(), counts=[User.query.count(), Listing.query.count(), RequestToConnect.query.count(), Stay.query.filter_by(confirmed_by_owner=True).count(), Listing.query.filter_by(verification_requested=True, verified=False).count()])

    @app.post("/admin/listings/<int:lid>")
    @page_login
    def admin_review(lid):
        if not admin_allowed(): abort(403)
        l = db.get_or_404(Listing, lid)
        if not l.verification_requested or l.verified: abort(409)
        action = request.form.get("action")
        if action not in ("approve", "reject"): abort(400)
        l.verified = action == "approve"
        l.verification_requested = False
        db.session.commit()
        flash("Verification decision saved.")
        return redirect(url_for("admin_page"))

    @app.get("/guide")
    def guide():
        return render_template("guide.html")

    @app.get("/flat/export")
    @page_login
    def export_expenses():
        flat = my_flat()
        if not flat: abort(403)
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["Date", "Category", "Expense", "Paid by", "Amount (INR)", "Due date", "Member", "Member share (INR)"])
        def cell(v):
            v = str(v or "")
            return "'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v
        for e in flat.expenses:
            for share in e.shares:
                writer.writerow([e.spent_on, cell(e.category), cell(e.label), cell(e.payer.name), e.amount, e.due_date or "", cell(share.user.name), share.amount])
            if not e.shares:
                writer.writerow([e.spent_on, cell(e.category), cell(e.label), cell(e.payer.name), e.amount, e.due_date or "", "Missing snapshot", ""])
        return Response(out.getvalue(), mimetype="text/csv", headers={"Content-Disposition":"attachment; filename=findpartner-expenses.csv"})

    @app.template_filter("dist")
    def dist(m):
        return f"{m} m" if m < 1000 else f"{m / 1000:.1f} km"

    @app.template_filter("inr")
    def inr(v):
        return f"₹{Decimal(str(v or 0)):,.2f}".removesuffix(".00")

    @app.context_processor
    def inject():
        u = me()
        return {"user": u, "today": date.today().isoformat(), "csrf_token": csrf_token(),
                "is_admin": admin_allowed(), "facility_options": FACILITY_OPTIONS, "chat_unread": unread_count(u.id) if u else 0, "saved_ids": {r.listing_id for r in SavedHome.query.filter_by(user_id=u.id)} if u else set(),
                "pending_count": (RequestToConnect.query.filter_by(recipient_id=u.id, status="pending").count()
                    + RequestToConnect.query.filter_by(kind="move_in", status="accepted", booking_status="none").join(
                        Listing, RequestToConnect.listing_id == Listing.id).filter(Listing.owner_id == u.id).count()) if u else 0}

    # ================= pages =================
    @app.get("/")
    @page_login
    def board():
        return render_template("board.html", listings=filter_listings(request.args), args=request.args, roommate_matches=(compute_matches(me()) or [])[:4] if me() else None)

    @app.get("/listing/<int:lid>")
    @page_login
    def detail(lid):
        l = db.get_or_404(Listing, lid)
        places = sorted(l.places, key=lambda p: p.distance_m)
        owner_quiz = db.session.get(QuizAnswer, l.owner_id)
        viewer_quiz = db.session.get(QuizAnswer, me().id) if me() else None
        compatibility = compare(viewer_quiz.answers, owner_quiz.answers)[0] if viewer_quiz and owner_quiz and me().id != l.owner_id else None
        return render_template("detail.html", amenities=AMENITIES, l=l, places=places, places_json=[p.to_dict() for p in places], compatibility=compatibility, owner=db.session.get(User, l.owner_id), today=date.today().isoformat(), can_agree=agreement_allowed(l), can_chat=accepted_chat_connection(me().id, l.owner_id))

    @app.get("/login")
    def login_page():
        if me(): return redirect(url_for("board"))
        return render_template("auth.html", mode="login")

    @app.get("/signup")
    def signup_page():
        if me(): return redirect(url_for("board"))
        return render_template("auth.html", mode="signup")

    @app.post("/logout")
    def logout_page():
        session.clear()
        return redirect(url_for("board"))

    @app.get("/quiz")
    @page_login
    def quiz_page():
        saved = db.session.get(QuizAnswer, me().id)
        return render_template("quiz.html", questions=QUESTIONS, saved={"answers": normalize_answers(saved.answers)} if saved else None)

    def available_homes(owner_ids):
        """Only published, available homes; no private user address lookup."""
        result = {uid: [] for uid in owner_ids}
        if not owner_ids:
            return result
        for listing in Listing.query.filter(Listing.owner_id.in_(owner_ids)).order_by(Listing.created_at.desc(), Listing.id.desc()).all():
            if listing.vacancies > 0:
                result[listing.owner_id].append(listing)
        return result

    def accepted_connections(uid):
        rows = RequestToConnect.query.filter_by(kind="roommate", status="accepted").filter(
            db.or_(RequestToConnect.sender_id == uid, RequestToConnect.recipient_id == uid)
        ).order_by(RequestToConnect.created_at.desc(), RequestToConnect.id.desc()).all()
        unique = {}
        for row in rows:
            other = row.recipient_id if row.sender_id == uid else row.sender_id
            unique.setdefault(other, row)
        return unique

    def eligible_move_in_homes(uid):
        resident_ids = db.select(Stay.listing_id).where(Stay.user_id == uid, Stay.confirmed_by_owner.is_(True))
        return Listing.query.filter(db.or_(Listing.owner_id == uid, Listing.id.in_(resident_ids))).order_by(Listing.title).all()

    @app.get("/matches")
    @page_login
    def matches_page():
        matches = compute_matches(me())
        uid = me().id
        connections = RequestToConnect.query.filter(
            RequestToConnect.kind == "roommate",
            RequestToConnect.status.in_(("pending", "accepted")),
            db.or_(RequestToConnect.sender_id == uid, RequestToConnect.recipient_id == uid),
        ).order_by(RequestToConnect.created_at.desc(), RequestToConnect.id.desc()).all()
        by_person = {}
        for connection in connections:
            other = connection.sender_id if connection.recipient_id == uid else connection.recipient_id
            previous = by_person.get(other)
            # Prefer an actionable incoming request, then an accepted connection.
            priority = lambda r: 2 if r.status == "pending" and r.recipient_id == uid else 1 if r.status == "accepted" else 0
            if previous is None or priority(connection) > priority(previous):
                by_person[other] = connection
        return render_template("matches.html", matches=matches, connections=by_person,
                               homes_by_owner=available_homes([m["user"].id for m in matches or []]), move_in_homes=eligible_move_in_homes(uid))

    @app.get("/pin")
    @page_login
    def pin_page():
        return render_template("pin.html", amenities=AMENITIES)

    @app.get("/listing/<int:lid>/agreement")
    @page_login
    def agreement_page(lid):
        l = db.get_or_404(Listing, lid)
        if not agreement_allowed(l): abort(403)
        ag = Agreement.query.filter_by(listing_id=lid).order_by(Agreement.id.desc()).first()
        if request.args.get("version"):
            ag = db.session.get(Agreement, ival(request.args,"version")) if ival(request.args,"version") else None
            if not ag or ag.listing_id != lid: abort(404)
        signed = {s.user_id: s for s in ag.signatures} if ag else {}
        participant_ids = {l.owner_id} | {s.user_id for s in confirmed_stays(l.id)}
        participants = User.query.filter(User.id.in_(participant_ids)).order_by(User.id).all()
        history = Agreement.query.filter_by(listing_id=lid).order_by(Agreement.id.desc()).all()
        return render_template("agreement.html", l=l, ag=ag if request.args.get("draft") != "1" else None, defaults=DEFAULT_CLAUSES, signed=signed, participants=participants, history=history,
                               names={u.id: u.name for u in User.query.filter(User.id.in_(list(signed))).all()} if signed else {})

    @app.get("/flat")
    @page_login
    def flat_page():
        flat = my_flat()
        booked = Stay.query.filter_by(user_id=me().id, confirmed_by_owner=True).first()
        ledger = compute_ledger(flat) if flat else None
        reminders = [e for e in flat.expenses if e.due_date == date.today() + timedelta(days=1)] if flat else []
        monthly_expenses = [e for e in flat.expenses if e.spent_on and e.spent_on.month == date.today().month and e.spent_on.year == date.today().year] if flat else []
        month_total = sum((e.amount for e in monthly_expenses), Decimal("0"))
        month_share = sum((s.amount for e in monthly_expenses for s in e.shares if s.user_id == me().id), Decimal("0.00"))
        monthly_balances = compute_ledger(flat, monthly_expenses)[2] if flat else []
        invite_choices = []
        active_members = []
        if flat:
            active_ids = {stay.user_id for stay in confirmed_stays(listing_id=flat.listing_id)}
            active_members = [m for m in flat.members if m.user_id in active_ids]
            members = {m.user_id for m in active_members}
            for person_id, connection in accepted_connections(me().id).items():
                if person_id not in members:
                    invite_choices.append({"connection": connection, "person": connection.recipient if connection.sender_id == me().id else connection.sender})
        return render_template("splitter.html", flat=flat, booked=bool(booked), ledger=ledger, reminders=reminders, month_total=month_total, month_share=month_share, monthly_balances=monthly_balances, invite_choices=invite_choices, active_members=active_members)

    @app.get("/dashboard")
    @page_login
    def dashboard():
        mine = Listing.query.filter_by(owner_id=me().id).order_by(Listing.created_at.desc()).all()
        matches = compute_matches(me())
        return render_template("dashboard.html", amenities=AMENITIES, mine=mine, match_count=None if matches is None else len(matches),
                               flat=my_flat(), sent=RequestToConnect.query.filter_by(sender_id=me().id).count(),
                               received=RequestToConnect.query.filter_by(recipient_id=me().id).count())

    @app.get("/requests")
    @page_login
    def requests_page():
        uid = me().id
        incoming = RequestToConnect.query.filter_by(recipient_id=uid).filter(RequestToConnect.kind != "move_in").order_by(RequestToConnect.created_at.desc()).all()
        outgoing = RequestToConnect.query.filter_by(sender_id=uid).filter(RequestToConnect.kind != "move_in").order_by(RequestToConnect.created_at.desc()).all()
        move_ins = RequestToConnect.query.filter_by(kind="move_in").join(Listing, RequestToConnect.listing_id == Listing.id).filter(
            db.or_(RequestToConnect.sender_id == uid, RequestToConnect.recipient_id == uid,
                   db.and_(Listing.owner_id == uid, RequestToConnect.status == "accepted"))
        ).order_by(RequestToConnect.created_at.desc(), RequestToConnect.id.desc()).all()
        other_ids = {r.sender_id for r in incoming if r.kind == "roommate" and r.status == "accepted"}
        other_ids.update(r.recipient_id for r in outgoing if r.kind == "roommate" and r.status == "accepted")
        return render_template("requests.html", incoming=incoming, outgoing=outgoing,
                               homes_by_owner=available_homes(other_ids), move_ins=move_ins,
                               move_in_homes=eligible_move_in_homes(uid),
                               active_home_ids={stay.listing_id for stay in confirmed_stays(user_id=uid)})

    @app.post("/requests/roommate-move-in")
    @page_login
    def invite_roommate_move_in():
        uid = me().id
        try:
            cid = int(request.form.get("connection_id", ""))
            lid = int(request.form.get("listing_id", ""))
        except (TypeError, ValueError):
            abort(400, "Choose a roommate and property.")
        begin_write()
        connection = locked(RequestToConnect, cid)
        if connection is None:
            abort(404)
        if connection.kind != "roommate" or connection.status != "accepted" or uid not in (connection.sender_id, connection.recipient_id):
            abort(403, "Only accepted roommate connections may be invited.")
        target = connection.recipient_id if connection.sender_id == uid else connection.sender_id
        if target == uid:
            abort(400, "Choose a different person.")
        for person in sorted((uid, target)):
            if not locked(User, person):
                abort(404)
        listing = locked(Listing, lid)
        if not listing:
            abort(404)
        if uid != listing.owner_id and not confirmed_stays(listing_id=lid, user_id=uid, lock=True):
            abort(403, "Only the property owner or a confirmed resident can invite a roommate to this home.")
        target_stays = confirmed_stays(user_id=target, lock=True)
        if any(stay.listing_id != lid for stay in target_stays):
            abort(409, "This roommate already has a confirmed stay at another home.")
        existing_group = db.session.execute(db.select(Flat).where(Flat.listing_id == lid)).scalars().first()
        if target_stays and existing_group and db.session.get(FlatMember, (existing_group.id, target)):
            abort(409, "This roommate is already in the shared expense group.")
        if not target_stays and listing.vacancies < 1 and listing.existing_residents < 1:
            abort(409, "This home has no vacancy or existing resident to confirm.")
        duplicate = db.session.execute(db.select(RequestToConnect).where(
            RequestToConnect.kind == "move_in", RequestToConnect.listing_id == lid,
            RequestToConnect.recipient_id == target, RequestToConnect.status.in_(("pending", "accepted"))
        ).with_for_update()).scalars().first()
        if duplicate:
            db.session.rollback()
            flash("An active move-in invitation already exists for this roommate and home.")
        else:
            db.session.add(RequestToConnect(kind="move_in", listing_id=lid, sender_id=uid,
                recipient_id=target, message="Invitation to confirm shared residence and join the expense group.",
                status="pending", booking_status="none"))
            db.session.commit()
            flash("Move-in invitation sent. The roommate must accept it before the property owner confirms residence.")
        return redirect(url_for("requests_page"))

    @app.post("/requests/<int:rid>/move-in")
    @page_login
    def approve_move_in(rid):
        uid = me().id
        begin_write()
        invitation = locked(RequestToConnect, rid)
        if not invitation:
            abort(404)
        if invitation.kind != "move_in" or not invitation.listing_id:
            abort(400, "Not a move-in invitation.")
        listing = db.session.get(Listing, invitation.listing_id)
        if not listing or listing.owner_id != uid:
            abort(403, "Only the property owner can confirm residence.")
        if invitation.status != "accepted" or invitation.booking_status == "confirmed":
            abort(409, "The roommate must accept the invitation; confirmed invitations cannot be repeated.")
        action = request.form.get("action")
        if action not in ("confirm", "decline"):
            abort(400, "Choose confirm or decline.")
        if action == "decline":
            invitation.status, invitation.booking_status = "declined", "none"
            db.session.commit()
            flash("Move-in invitation declined.")
            return redirect(url_for("requests_page"))
        resident_id = invitation.recipient_id
        # The owner can opt in only for their own genuinely existing residence.
        include_owner = request.form.get("owner_already_resident") == "1"
        if include_owner and uid == resident_id:
            abort(400, "Choose the invited resident's occupancy option instead.")
        for person in sorted({resident_id, uid, invitation.sender_id}):
            if not locked(User, person):
                abort(404)
        listing = locked(Listing, invitation.listing_id)
        if listing.owner_id != uid:
            abort(403)
        if invitation.sender_id != uid and not confirmed_stays(listing_id=listing.id, user_id=invitation.sender_id, lock=True):
            abort(409, "The inviter is no longer a confirmed resident of this home.")
        mode = request.form.get("occupancy_mode")
        if mode not in ("new", "existing"):
            abort(400, "Choose whether the roommate is a new or already counted resident.")
        participants = {resident_id: mode == "existing"}
        if include_owner:
            participants[uid] = True
        try:
            enroll_residents(listing, participants)
        except ValueError as e:
            abort(409, str(e))
        invitation.booking_status = "confirmed"
        db.session.commit()
        flash("Residence confirmed. The roommate has joined the shared expense group. Previous bills are unchanged.")
        return redirect(url_for("requests_page"))

    @app.post("/requests/send")
    @page_login
    def send_request():
        kind = request.form.get("kind")
        try:
            target = int(request.form.get("target_id", ""))
        except ValueError:
            abort(400)
        if kind not in ("room", "roommate") or target == me().id:
            abort(400)
        recipient = db.session.get(User, target)
        if not recipient:
            abort(404)
        listing_id = None
        if kind == "room":
            try: listing_id = int(request.form.get("listing_id", ""))
            except ValueError: abort(400)
            listing = db.get_or_404(Listing, listing_id)
            if listing.owner_id != target:
                abort(400)
            if listing.vacancies < 1:
                abort(409, "No vacancies remain.")
            if Stay.query.filter_by(user_id=me().id, confirmed_by_owner=True).first():
                abort(409, "You already have a confirmed booking.")
        msg = (request.form.get("message") or "Hi, I am interested. Can we discuss?").strip()[:500]
        if not msg: abort(400)
        move_in = None
        if kind == "room" and request.form.get("move_in_date"):
            try: move_in = date.fromisoformat(request.form["move_in_date"])
            except ValueError: abort(400)
            if move_in < date.today(): abort(400)
        begin_write()
        # Serialize both sides of direct connections in a consistent lock order.
        if kind == "roommate":
            for uid in sorted((me().id, target)):
                locked(User, uid)
        else:
            locked(User, me().id)
        if listing_id:
            listing = locked(Listing, listing_id)
            if not listing or listing.capacity <= listing.existing_residents + len(confirmed_stays(listing_id, lock=True)):
                abort(409, "No vacancies remain.")
            if confirmed_stays(user_id=me().id, lock=True):
                abort(409, "You already have a confirmed booking.")
        participants = db.and_(RequestToConnect.sender_id == me().id, RequestToConnect.recipient_id == target)
        if kind == "roommate":
            participants = db.or_(participants, db.and_(RequestToConnect.sender_id == target, RequestToConnect.recipient_id == me().id))
        duplicate = db.session.execute(db.select(RequestToConnect).where(
            participants, RequestToConnect.kind == kind, RequestToConnect.listing_id == listing_id,
            RequestToConnect.status.in_(("pending", "accepted"))).with_for_update()).scalars().first()
        if not duplicate:
            db.session.add(RequestToConnect(sender_id=me().id, recipient_id=target, listing_id=listing_id,
                                            kind=kind, message=msg, move_in_date=move_in))
            db.session.commit()
            flash("Roommate request sent. The recipient can accept or decline it." if kind == "roommate" else "Visit request sent to the owner.")
        else:
            db.session.rollback()
            flash("You already have an active request for this listing or person. Check Received and Sent requests.")
        return redirect(url_for("requests_page"))

    @app.post("/requests/<int:rid>/status")
    @page_login
    def update_request(rid):
        begin_write()
        r = locked(RequestToConnect, rid)
        if not r: abort(404)
        action = request.form.get("action")
        uid = me().id
        if uid not in (r.sender_id, r.recipient_id): abort(403)
        if r.booking_status == "confirmed": abort(409, "Confirmed bookings cannot be cancelled here.")
        if uid == r.recipient_id and r.status == "pending" and action in ("accepted", "declined"):
            r.status = action
        elif uid == r.sender_id and action == "cancelled" and r.status in ("pending", "accepted"):
            r.status, r.booking_status = "cancelled", "none"
        elif uid == r.recipient_id and action == "declined" and r.status == "accepted":
            r.status, r.booking_status = "declined", "none"
        else:
            abort(400, "This action is no longer available.")
        db.session.commit()
        if r.kind == "move_in" and action == "accepted":
            flash("Move-in invitation accepted. Awaiting property owner confirmation.")
        elif r.kind == "roommate" and action == "accepted":
            flash("Roommate connection accepted. You can request a visit or invite them to a home you own or live in.")
        else:
            flash("Request updated.")
        return redirect(url_for("matches_page") if request.form.get("return_to") == "matches" else url_for("requests_page"))

    @app.post("/requests/<int:rid>/booking")
    @page_login
    def booking_action(rid):
        begin_write()
        r = locked(RequestToConnect, rid)
        if not r: abort(404)
        uid = me().id
        if uid not in (r.sender_id, r.recipient_id): abort(403)
        action = request.form.get("action")
        if r.kind != "room" or r.status != "accepted" or not r.listing_id:
            abort(400, "A visit must be accepted before a booking offer.")
        locked(User, r.sender_id)
        listing = locked(Listing, r.listing_id)
        if not listing or listing.owner_id != r.recipient_id: abort(409)
        occupied = listing.existing_residents + len(confirmed_stays(listing.id, lock=True))
        if action == "offer" and r.recipient_id == uid and r.booking_status in ("none", "declined"):
            if occupied >= listing.capacity: abort(409, "This property is full.")
            if confirmed_stays(user_id=r.sender_id, lock=True): abort(409, "This user already has a booking.")
            r.booking_status = "offered"
        elif action in ("confirm", "decline") and r.sender_id == uid and r.booking_status == "offered":
            if action == "decline":
                r.booking_status = "declined"
            else:
                if confirmed_stays(user_id=uid, lock=True): abort(409, "You already have a confirmed booking.")
                if occupied >= listing.capacity: abort(409, "This property is now full.")
                try:
                    enroll_residents(listing, {uid: False})
                except ValueError as e:
                    abort(409, str(e))
                r.booking_status = "confirmed"
        else:
            abort(403, "This booking action is not available to you.")
        db.session.commit()
        flash("Booking status updated.")
        return redirect(url_for("requests_page"))

    @app.post("/listings/<int:lid>/residents")
    @page_login
    def update_residents(lid):
        begin_write()
        l = locked(Listing, lid)
        if not l: abort(404)
        if l.owner_id != me().id:
            abort(403)
        try:
            capacity = int(request.form.get("capacity", ""))
            residents = int(request.form.get("existing_residents", ""))
        except ValueError:
            abort(400)
        count = len(confirmed_stays(lid, lock=True))
        if not 1 <= capacity <= 100 or not 0 <= residents <= capacity - count:
            abort(400, "Capacity must include all confirmed residents.")
        l.capacity, l.existing_residents = capacity, residents
        sync_occupancy(l, count)
        reset_verification(l)
        db.session.commit()
        return redirect(url_for("dashboard"))

    @app.post("/listings/<int:lid>/amenities")
    @page_login
    def update_amenities(lid):
        l = db.get_or_404(Listing, lid)
        if l.owner_id != me().id:
            abort(403)
        l.amenities = {key: request.form.get(key) == "available" for key in AMENITIES}
        reset_verification(l)
        db.session.commit()
        return redirect(url_for("dashboard"))

    # ================= JSON API =================
    @app.post("/api/signup")
    def signup():
        d = payload()
        try:
            name = tidy(d.get("name"), "Name", 80, True)
            email = tidy(d.get("email"), "Email", 120, True).lower()
            pw = d.get("password")
            area = tidy(d.get("area", d.get("college")), "Area", 120)
            if not any(ch.isalpha() for ch in name):
                raise ValueError("Enter a name containing letters.")
            local, _, domain = email.partition("@")
            labels = domain.split(".")
            if (len(local) > 64 or not re.fullmatch(r"[a-z0-9!#$%&'*+/=?^_`{|}~.-]+", local)
                    or local.startswith(".") or local.endswith(".") or ".." in local
                    or len(labels) < 2 or not re.fullmatch(r"[a-z]{2,63}", labels[-1])
                    or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in labels)):
                raise ValueError("Use an email like name@example.com.")
            if not isinstance(pw, str) or not 8 <= len(pw) <= 128:
                raise ValueError("Use a password of 8 to 128 characters.")
            if not pw.isprintable() or any(ch.isspace() for ch in pw):
                raise ValueError("Passwords cannot contain spaces or hidden characters.")
            if not (any(ch.isalpha() for ch in pw) and re.search(r"[0-9]", pw)
                    and any(not ch.isalnum() for ch in pw)):
                raise ValueError("Include a letter, a digit and a special character.")
            if "confirm_password" in d and d["confirm_password"] != pw:
                raise ValueError("Passwords do not match.")
        except ValueError as e: return bad(str(e))
        if User.query.filter(db.func.lower(User.email)==email).first():
            return bad("That email already has an account.", 409)
        gender = d.get("gender")
        if gender not in ("male", "female", "other", "", None): return bad("Invalid profile option.")
        u = User(name=name, email=email, gender=gender or None, college=area or None)
        u.set_password(pw)
        db.session.add(u)
        db.session.commit()
        login_session(u)
        return jsonify(u.to_dict()), 201

    @app.post("/api/login")
    def login():
        d = payload()
        email, pw = d.get("email"), d.get("password")
        if not isinstance(email, str) or not isinstance(pw, str) or len(pw)>128 or len(email)>120:
            return bad("Wrong email or password.", 401)
        u = User.query.filter(db.func.lower(User.email)==email.strip().lower()).first()
        if not u or not u.check_password(pw):
            return bad("Wrong email or password.", 401)
        login_session(u)
        return jsonify(u.to_dict())

    @app.post("/api/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)

    @app.get("/api/me")
    @api_login
    def whoami():
        return jsonify(me().to_dict())

    @app.post("/api/listing-location")
    @api_login
    def listing_location():
        from listing_location import lookup
        try:
            query = tidy(payload().get("query"), "Public address", 120, True)
            if len(query) < 3 or not query.isprintable():
                raise ValueError("Enter an area or public landmark and city.")
        except ValueError as e:
            return bad(str(e))
        try:
            matches = lookup(query)
        except (OSError, ValueError, HTTPException) as exc:
            # Avoid logging the query, coordinates, endpoint or response body.
            app.logger.warning("Location lookup failed: %s HTTP %s",
                               type(exc).__name__, getattr(exc, "code", "-"))
            if isinstance(exc, TimeoutError) or (isinstance(exc, URLError) and isinstance(exc.reason, TimeoutError)):
                return bad("Address lookup timed out.", 503)
            if isinstance(exc, HTTPError) and exc.code == 429:
                return bad("The map provider is busy. Try again later.", 429)
            if not os.getenv("PHOTON_URL", "https://photon.komoot.io/api/").strip().startswith("https://"):
                return bad("Address search is disabled on this server.", 503)
            return bad("The address service could not return a result.", 503)
        if matches is None:
            return bad("Please wait a moment before searching again.", 429)
        return jsonify(results=matches)

    @app.get("/api/listings")
    @api_login
    def listings_api():
        return jsonify([l.to_dict() for l in filter_listings(request.args)])

    @app.get("/api/listings/<int:lid>")
    @api_login
    def listing_api(lid):
        return jsonify(db.get_or_404(Listing, lid).to_dict(full=True))

    @app.post("/api/listings")
    @api_login
    def pin_room():
        # Multipart sends photo and listing in a single transaction; JSON API remains compatible.
        try:
            d = json.loads(request.form.get("listing", "{}")) if request.mimetype == "multipart/form-data" else payload()
            if not isinstance(d, dict): raise ValueError("Invalid listing.")
            title = tidy(d.get("title"), "Title", 140, True)
            area = tidy(d.get("area"), "Area", 120, True)
            desc = tidy(d.get("description"), "Description", 4000)
            kind = d.get("kind", "pg")
            if kind not in KINDS: raise ValueError("Select a valid property type.")
            rent = integer(d.get("rent"), "Rent", 1, 10000000)
            deposit = integer(d.get("deposit", 0), "Deposit", 0, 10000000)
            cap = integer(d.get("capacity", 1), "Capacity", 1, 100)
            existing = integer(d.get("existing_residents", 0), "Existing residents", 0, cap)
            lat, lng = location(d.get("lat"), d.get("lng"))
            raw = d.get("amenities", {})
            if not isinstance(raw, dict): raise ValueError("Invalid amenities.")
            flags = ("women_only", "men_only", "curfew_free", "mess", "private_room", "seeking_roommate")
            if any(k in d and type(d[k]) is not bool for k in flags): raise ValueError("Invalid property options.")
            if d.get("women_only") and d.get("men_only"): raise ValueError("Choose only one occupancy restriction.")
            places = validate_places(d.get("places", []))
            photo = request.files.get("photo")
            image_path = save_photo(photo, Path(app.static_folder)/"uploads") if photo and photo.filename else None
        except (ValueError, TypeError) as e: return bad(str(e))
        l = Listing(owner_id=me().id, title=title, college=area, kind=kind, rent=rent, deposit=deposit,
                    description=desc, capacity=cap, existing_residents=existing, lat=lat,lng=lng,
                    image_path=image_path, amenities={k: raw.get(k) is True for k in AMENITIES},
                    **{k: d.get(k, False) for k in flags})
        sync_occupancy(l, 0)
        l.places = [Place(**p) for p in places]
        db.session.add(l)
        db.session.commit()
        return jsonify(l.to_dict(full=True)), 201

    @app.post("/listings/<int:lid>/delete")
    @page_login
    def delete_listing(lid):
        begin_write()
        listing = locked(Listing, lid)
        if not listing: abort(404)
        if listing.owner_id != me().id:
            abort(403)
        if confirmed_stays(lid, lock=True) or Flat.query.filter_by(listing_id=lid).first():
            abort(409, "A property with confirmed bookings or expense history cannot be deleted.")
        SavedHome.query.filter_by(listing_id=lid).delete()
        # Remove dependent booking and agreement records.
        for connection in RequestToConnect.query.filter_by(listing_id=lid).all():
            db.session.delete(connection)
        for agreement in Agreement.query.filter_by(listing_id=lid).all():
            db.session.delete(agreement)
        for stay in Stay.query.filter_by(listing_id=lid).all():
            db.session.delete(stay)
        db.session.delete(listing)
        db.session.commit()
        return redirect(url_for("dashboard"))

    @app.post("/listings/<int:lid>/request-verification")
    @page_login
    def request_verification(lid):
        listing = db.get_or_404(Listing, lid)
        if listing.owner_id != me().id:
            abort(403)
        if not listing.verified:
            listing.verification_requested = True
            db.session.commit()
        return redirect(url_for("dashboard"))

    @app.post("/api/listings/<int:lid>/photo")
    @api_login
    def upload_listing_photo(lid):
        listing = db.get_or_404(Listing, lid)
        if listing.owner_id != me().id: return bad("You can only edit your own listing.", 403)
        try:
            listing.image_path = save_photo(request.files.get("photo"), Path(app.static_folder)/"uploads")
        except ValueError as e: return bad(str(e))
        reset_verification(listing)
        db.session.commit()
        return jsonify(ok=True, image=url_for("static", filename=listing.image_path))

    @app.post("/api/listings/<int:lid>/reviews")
    @api_login
    def add_review(lid):
        listing = db.get_or_404(Listing, lid)
        if listing.owner_id == me().id:
            return bad("You cannot review your own listing.", 403)
        try: body = tidy(payload().get("body"), "Review", 2000, True)
        except ValueError as e: return bad(str(e))
        if len(body) < 10 or len(body)>2000:
            return bad("Say a bit more. 10 characters at least.")
        if Review.query.filter_by(listing_id=lid, user_id=me().id).first():
            return bad("You already reviewed this place.", 409)
        stayed = Stay.query.filter_by(listing_id=lid, user_id=me().id, confirmed_by_owner=True).first() is not None
        r = Review(listing_id=lid, user_id=me().id, body=body, verified_tenant=stayed)
        db.session.add(r)
        db.session.commit()
        return jsonify(r.to_dict()), 201

    @app.put("/api/quiz")
    @api_login
    def save_quiz():
        ans = payload().get("answers", {})
        if not isinstance(ans, dict) or set(ans) != set(KEYS) or any(type(v) is not int or v not in (0, 1, 2) for v in ans.values()):
            return bad(f"Answer all {len(KEYS)} questions.")
        row = db.session.get(QuizAnswer, me().id)
        if row:
            row.answers = ans
        else:
            row = QuizAnswer(user_id=me().id, answers=ans)
            db.session.add(row)
        db.session.commit()
        return jsonify(ok=True)

    @app.get("/api/matches")
    @api_login
    def matches_api():
        m = compute_matches(me())
        if m is None:
            return bad("Take the quiz first. It takes 2 mins.", 409)
        return jsonify([{"user": {"id": x["user"].id, "name": x["user"].name, "area": x["user"].college},
                         "score": x["score"], "clashes": x["clashes"]} for x in m])

    @app.post("/api/listings/<int:lid>/agreement")
    @api_login
    def make_agreement(lid):
        l = db.get_or_404(Listing, lid)
        if not agreement_allowed(l): return bad("Only the owner and confirmed residents can access agreements.", 403)
        clauses = payload().get("clauses")
        if not isinstance(clauses, list) or not 1 <= len(clauses) <= 20 or any(not isinstance(c, dict) or any(not isinstance(c.get(k), str) or len(c[k]) > 300 for k in ("before", "value", "after")) for c in clauses):
            return bad("Add at least one clause.")
        ag = Agreement(listing_id=lid, clauses=clauses, created_by=me().id)
        db.session.add(ag)
        db.session.commit()
        return jsonify(id=ag.id), 201

    @app.post("/api/agreements/<int:aid>/sign")
    @api_login
    def sign(aid):
        ag = db.get_or_404(Agreement, aid)
        if not agreement_allowed(db.get_or_404(Listing, ag.listing_id)): return bad("Not your agreement.", 403)
        if Signature.query.filter_by(agreement_id=aid, user_id=me().id).first():
            return bad("Already signed.", 409)
        db.session.add(Signature(agreement_id=aid, user_id=me().id))
        db.session.commit()
        return jsonify(ok=True)

    @app.post("/api/flats")
    @api_login
    def new_flat():
        return bad("Expense groups are created automatically after a confirmed booking or owner-confirmed roommate move-in. Visit My Requests.", 409)

    @app.post("/api/flats/<int:fid>/expenses")
    @api_login
    def add_expense(fid):
        begin_write()
        flat = db.session.get(Flat, fid)
        if not flat or not flat.listing_id: return bad("Not your expense group.", 403)
        locked(Listing, flat.listing_id)
        if not active_group_member(fid, me().id): return bad("Not your confirmed expense group.", 403)
        d = payload()
        try:
            amt = money(d.get("amount"))
            label = tidy(d.get("label"), "Expense name", 100, True)
            category = d.get("category", "Other")
            if category not in CATEGORIES: raise ValueError("Choose a valid expense category.")
            due = date.fromisoformat(d["due_date"]) if d.get("due_date") else None
            spent = date.fromisoformat(d["spent_on"]) if d.get("spent_on") else date.today()
            if spent > date.today(): raise ValueError("Expense date cannot be in the future.")
        except (ValueError, TypeError) as e: return bad(str(e))
        members = db.session.execute(db.select(FlatMember).where(FlatMember.flat_id==fid).with_for_update()).scalars().all()
        confirmed = {s.user_id for s in confirmed_stays(flat.listing_id, lock=True)}
        shares = split_amount(amt, [m.user_id for m in members if m.user_id in confirmed])
        expense = Expense(flat_id=fid, payer_id=me().id, label=label, amount=amt, category=category, due_date=due, spent_on=spent)
        db.session.add(expense)
        db.session.flush()
        for uid, share in shares.items():
            db.session.add(ExpenseShare(expense_id=expense.id, user_id=uid, amount=share))
        db.session.commit()
        return jsonify(ok=True, shares={str(k):f"{v:.2f}" for k,v in shares.items()}), 201

    @app.get("/api/flats/<int:fid>/ledger")
    @api_login
    def ledger_api(fid):
        if not active_group_member(fid, me().id):
            return bad("Not your confirmed expense group.", 403)
        total, share, balances = compute_ledger(db.get_or_404(Flat, fid))
        return jsonify(total=f"{total:.2f}", balances=[{**b, **{k:f"{b[k]:.2f}" for k in ("paid","share","net")}} for b in balances])

    @app.cli.command("send-payment-reminders")
    @click.option("--dry-run", is_flag=True, help="Count eligible reminders without connecting to SMTP.")
    def send_payment_reminders(dry_run):
        """Send opt-in reminders for stored shares due tomorrow; schedule daily."""
        pending = ExpenseShare.query.join(Expense).join(User, ExpenseShare.user_id==User.id).filter(
            Expense.due_date==date.today()+timedelta(days=1), ExpenseShare.reminded_at.is_(None),
            User.reminders_enabled.is_(True)).all()
        pending = [s for s in pending if active_group_member(s.expense.flat_id, s.user_id)]
        if dry_run:
            click.echo(f"{len(pending)} eligible reminders; nothing sent.")
            return
        host, sender = os.getenv("SMTP_HOST"), os.getenv("SMTP_FROM")
        if not host or not sender: raise click.ClickException("Configure SMTP_HOST and SMTP_FROM first.")
        with smtplib.SMTP(host, int(os.getenv("SMTP_PORT","587")), timeout=20) as smtp:
            if os.getenv("SMTP_STARTTLS","true").lower()=="true": smtp.starttls()
            if os.getenv("SMTP_USER"): smtp.login(os.environ["SMTP_USER"], os.getenv("SMTP_PASSWORD",""))
            for share in pending:
                msg = EmailMessage()
                msg["From"], msg["To"], msg["Subject"] = sender, share.user.email, "FindPartner expense reminder"
                msg.set_content(f"Hello {share.user.name},\nYour recorded share of {share.expense.label} is INR {share.amount:.2f}, due {share.expense.due_date}. Open FindPartner to review it. No payment is collected by FindPartner.")
                smtp.send_message(msg)
                share.reminded_at = datetime.utcnow()
                db.session.commit()
        click.echo(f"Sent {len(pending)} reminders.")

    @app.cli.command("grant-admin")
    @click.argument("email")
    @click.option("--revoke", is_flag=True)
    def grant_admin(email, revoke):
        """Grant or revoke administrator access from the trusted server console."""
        u = User.query.filter(db.func.lower(User.email)==email.strip().lower()).first()
        if not u: raise click.ClickException("No such registered user.")
        u.is_admin = not revoke
        db.session.commit()
        click.echo("Administrator privilege updated.")

    @app.cli.command("verify-listing")
    @click.argument("listing_id", type=int)
    def verify_listing(listing_id):
        """Review a pending listing from the trusted server console."""
        l = db.session.get(Listing, listing_id)
        if not l or not l.verification_requested: raise click.ClickException("No pending verification request.")
        l.verified, l.verification_requested = True, False
        db.session.commit()
        click.echo("Manual listing review recorded.")

    @app.cli.command("confirm-stay")
    @click.argument("listing_id", type=int)
    @click.argument("email")
    def confirm_stay(listing_id, email):
        """Legacy command retained as a guard against bypassing the booking workflow."""
        raise click.ClickException("Use the four-stage booking workflow; direct confirmation is no longer permitted.")


    register_chat(app, page_login, api_login, me)
    return app


if __name__ == "__main__":
    create_app().run(debug=os.getenv("FLASK_DEBUG") == "1")
