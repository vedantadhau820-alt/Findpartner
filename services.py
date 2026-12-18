"""Business rules shared by the Flask routes and tests."""
from decimal import Decimal, InvalidOperation
from io import BytesIO
from math import isfinite
from pathlib import Path
from uuid import uuid4
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import text, select
from models import db, Listing, Stay, User, Flat, FlatMember
from facilities import FACILITY_OPTIONS

CATEGORIES = ("Rent", "Electricity", "Wi-Fi", "Groceries", "Gas", "Maintenance", "Other")
KINDS = ("room", "flat", "pg", "hostel")
PLACE_KINDS = tuple(FACILITY_OPTIONS)

def tidy(value, field, limit, required=False):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text.")
    value = value.strip()
    if len(value) > limit or required and not value:
        raise ValueError(f"{field}: enter {'1 to ' if required else 'up to '}{limit} characters.")
    return value

def integer(value, field, low, high):
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a whole number.")
    try:
        result = int(value)
        if str(value).strip() != str(result) and not isinstance(value, int):
            raise ValueError()
    except (ValueError, TypeError, OverflowError):
        raise ValueError(f"{field} must be a whole number.") from None
    if not low <= result <= high:
        raise ValueError(f"{field} must be between {low} and {high}.")
    return result

def coordinate(value, limit):
    if isinstance(value, bool): raise ValueError("Enter a numeric coordinate.")
    if value is None or value == "":
        return None
    try:
        result = float(value)
        if not isfinite(result) or not -limit <= result <= limit:
            raise ValueError()
        return result
    except (ValueError, TypeError, OverflowError):
        raise ValueError("Enter valid map coordinates.") from None

def location(lat, lng):
    lat, lng = coordinate(lat, 90), coordinate(lng, 180)
    if (lat is None) != (lng is None):
        raise ValueError("Enter both latitude and longitude, or leave both blank.")
    return lat, lng

def money(value):
    try:
        amt = Decimal(str(value))
        if not amt.is_finite() or not Decimal("0.01") <= amt <= Decimal("99999999.99") or amt != amt.quantize(Decimal(".01")):
            raise ValueError()
        return amt.quantize(Decimal(".01"))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("Enter a positive amount with at most two decimal places.") from None

def split_amount(amount, member_ids):
    ids = sorted(set(member_ids))
    if not ids:
        raise ValueError("No confirmed residents found.")
    cents = int(amount * 100)
    base, remainder = divmod(cents, len(ids))
    return {uid: Decimal(base + (i < remainder)) / 100 for i, uid in enumerate(ids)}

def begin_write():
    # SQLite lacks SELECT FOR UPDATE. Acquire its database write lock before
    # checking capacity/membership. MySQL uses row locks below.
    if db.engine.dialect.name == "sqlite":
        db.session.execute(text("BEGIN IMMEDIATE"))

def locked(model, key):
    return db.session.execute(select(model).where(model.id == key)
        .with_for_update().execution_options(populate_existing=True)).scalar_one_or_none()

def confirmed_stays(listing_id=None, user_id=None, lock=False):
    stmt = select(Stay).where(Stay.confirmed_by_owner.is_(True))
    if listing_id is not None:
        stmt = stmt.where(Stay.listing_id == listing_id)
    if user_id is not None:
        stmt = stmt.where(Stay.user_id == user_id)
    if lock:
        stmt = stmt.with_for_update()
    return db.session.execute(stmt).scalars().all()

def active_group_member(flat_id, uid):
    flat = db.session.get(Flat, flat_id)
    if not flat or not flat.listing_id or not db.session.get(FlatMember, (flat_id, uid)):
        return False
    return bool(confirmed_stays(flat.listing_id, uid))

def reset_verification(listing):
    listing.verified = False
    listing.verification_requested = False

def sync_occupancy(listing, confirmed=None):
    occupied = listing.existing_residents + (listing.confirmed_count if confirmed is None else confirmed)
    listing.occupancy_status = "full" if occupied >= listing.capacity else "has_roommate" if occupied else "available"

def validate_places(raw):
    if not isinstance(raw, list) or len(raw) > 20:
        raise ValueError("Add up to 20 nearby facilities.")
    out = []
    for p in raw:
        if not isinstance(p, dict):
            raise ValueError("Invalid nearby facility.")
        name = tidy(p.get("name"), "Facility name", 100, True)
        kind = p.get("kind", "other")
        if kind not in PLACE_KINDS:
            raise ValueError("Choose a valid facility category.")
        distance = integer(p.get("distance_m"), "Distance", 0, 100000)
        lat, lng = location(p.get("lat"), p.get("lng"))
        out.append(dict(name=name, kind=kind, distance_m=distance, lat=lat, lng=lng))
    return out

def save_photo(file, folder):
    """Decode, validate dimensions and re-encode, stripping EXIF/location metadata."""
    if not file or not file.filename:
        raise ValueError("Choose a JPG, PNG or WEBP image.")
    if Path(file.filename).suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
        raise ValueError("Only JPG, PNG and WEBP images are allowed.")
    try:
        raw = file.read(5 * 1024 * 1024 + 1)
        if len(raw) > 5 * 1024 * 1024:
            raise ValueError("Choose an image under 5 MB.")
        with Image.open(BytesIO(raw)) as im:
            if im.format not in ("JPEG", "PNG", "WEBP") or im.width * im.height > 20_000_000:
                raise ValueError("Choose a supported image under 20 megapixels.")
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((1600, 1600))
            folder = Path(folder)
            folder.mkdir(parents=True, exist_ok=True)
            name = uuid4().hex + ".jpg"
            im.save(folder / name, "JPEG", quality=88, optimize=True)
            return "uploads/" + name
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValueError("The uploaded file is not a valid image.") from None


def enroll_residents(listing, participants):
    """Add approved accounts to the property's single expense group.

    participants maps user IDs to whether their occupancy is already recorded
    in existing_residents. The caller must hold the user and listing write
    locks and validate consent/ownership before calling. Historical expenses
    and ExpenseShare records are never changed.
    """
    current = confirmed_stays(listing_id=listing.id, lock=True)
    current_ids = {stay.user_id for stay in current}
    new_ids = set(participants) - current_ids
    for uid in sorted(participants):
        if any(stay.listing_id != listing.id for stay in confirmed_stays(user_id=uid, lock=True)):
            raise ValueError("This person already has a confirmed stay at another home.")
    conversions = sum(bool(participants[uid]) for uid in new_ids)
    existing = listing.existing_residents or 0
    if conversions > existing:
        raise ValueError("Not enough existing residents to convert. Check the property occupancy and selected move-in options.")
    # Converting a counted resident changes identity, not total occupancy.
    projected = existing - conversions + len(current_ids | new_ids)
    if projected > listing.capacity:
        raise ValueError("There is not enough capacity for the new resident. Use the existing-resident option only if they are already counted.")
    flat = db.session.execute(select(Flat).where(Flat.listing_id == listing.id).with_for_update()).scalars().first()
    if flat is None:
        flat = Flat(name=listing.title[:80], listing_id=listing.id)
        db.session.add(flat)
        db.session.flush()
    for uid in sorted(participants):
        if uid not in current_ids:
            stay = db.session.execute(select(Stay).where(Stay.listing_id == listing.id,
                Stay.user_id == uid).with_for_update()).scalars().first()
            if stay is None:
                stay = Stay(listing_id=listing.id, user_id=uid)
                db.session.add(stay)
            stay.confirmed_by_owner = True
        if db.session.get(FlatMember, (flat.id, uid)) is None:
            db.session.add(FlatMember(flat_id=flat.id, user_id=uid))
    listing.existing_residents = existing - conversions
    sync_occupancy(listing, len(current_ids | new_ids))
    return flat
