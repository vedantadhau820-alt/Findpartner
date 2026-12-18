from datetime import datetime, date
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from convenience import rate_convenience

db = SQLAlchemy()


class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    gender = db.Column(db.String(10))           # "female" / "male" / "other"
    college = db.Column(db.String(120))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_admin = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    reminders_enabled = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())

    def set_password(self, pw): self.password_hash = generate_password_hash(pw)
    def check_password(self, pw): return check_password_hash(self.password_hash, pw)
    def to_dict(self):
        quiz_completed = db.session.get(QuizAnswer, self.id) is not None
        return {"id": self.id, "name": self.name, "email": self.email, "gender": self.gender, "area": self.college, "quiz_completed": quiz_completed}


class Listing(db.Model):
    __tablename__ = "listings"
    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    title = db.Column(db.String(140), nullable=False)
    kind = db.Column(db.String(12), default="pg")        # pg / hostel / flat
    rent = db.Column(db.Integer, nullable=False)
    deposit = db.Column(db.Integer, default=0)
    image_path = db.Column(db.String(255))
    private_room = db.Column(db.Boolean, default=False)
    seeking_roommate = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    women_only = db.Column(db.Boolean, default=False)
    men_only = db.Column(db.Boolean, default=False)
    verification_requested = db.Column(db.Boolean, default=False)
    verified = db.Column(db.Boolean, default=False)     # set by admin, not by the owner
    curfew_free = db.Column(db.Boolean, default=False)
    mess = db.Column(db.Boolean, default=False)
    college = db.Column(db.String(120), index=True)
    campus_distance_m = db.Column(db.Integer)           # straight walking distance to campus
    lat = db.Column(db.Float)
    lng = db.Column(db.Float)
    description = db.Column(db.Text)
    occupancy_status = db.Column(db.String(20), default="available")  # available / has_roommate / full
    capacity = db.Column(db.Integer, nullable=False, default=1)
    existing_residents = db.Column(db.Integer, nullable=False, default=0)
    amenities = db.Column(db.JSON, default=dict)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    places = db.relationship("Place", backref="listing", cascade="all, delete-orphan")
    reviews = db.relationship("Review", backref="listing", cascade="all, delete-orphan")

    @property
    def confirmed_count(self):
        return Stay.query.filter_by(listing_id=self.id, confirmed_by_owner=True).count()

    @property
    def occupied(self):
        return (self.existing_residents or 0) + self.confirmed_count

    @property
    def vacancies(self):
        return max(0, (self.capacity or 1) - self.occupied)

    @property
    def convenience(self):
        return rate_convenience(self.places)

    def to_dict(self, full=False):
        d = {"id": self.id, "title": self.title, "kind": self.kind, "rent": self.rent, "deposit": self.deposit,
             "image_path": self.image_path, "private_room": self.private_room, "seeking_roommate": self.seeking_roommate,
             "women_only": self.women_only, "men_only": self.men_only, "verified": self.verified, "verification_requested": self.verification_requested,
             "curfew_free": self.curfew_free, "mess": self.mess, "area": self.college,
             "campus_distance_m": self.campus_distance_m,
             "walk_min": round(self.campus_distance_m / 80) if self.campus_distance_m else None,
             "lat": self.lat, "lng": self.lng, "occupancy_status": "full" if not self.vacancies else "has_roommate" if self.occupied else "available", "capacity": self.capacity, "occupied": self.occupied, "existing_residents": self.existing_residents, "confirmed_residents": self.confirmed_count, "vacancies": self.vacancies, "amenities": self.amenities or {}}
        d["convenience"] = self.convenience
        if full:
            d["description"] = self.description
            d["places"] = [p.to_dict() for p in sorted(self.places, key=lambda p: p.distance_m)]
            d["reviews"] = [r.to_dict() for r in self.reviews]
        return d


class Place(db.Model):                                  # shop-bill rows: pharmacy, hospital, kirana...
    __tablename__ = "places"
    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("listings.id"), nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    kind = db.Column(db.String(30), nullable=False)     # pharmacy / hospital / store / bus_stop
    distance_m = db.Column(db.Integer, nullable=False)
    lat = db.Column(db.Float)
    lng = db.Column(db.Float)

    def to_dict(self):
        return {"name": self.name, "kind": self.kind, "distance_m": self.distance_m, "lat": self.lat, "lng": self.lng}


class Review(db.Model):
    __tablename__ = "reviews"
    __table_args__ = (db.UniqueConstraint("listing_id", "user_id", name="one_review_per_user"),)
    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("listings.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    body = db.Column(db.Text, nullable=False)
    verified_tenant = db.Column(db.Boolean, default=False)   # true only if user has a Stay row for this listing
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship("User")

    def to_dict(self):
        return {"body": self.body, "by": self.user.name, "verified_tenant": self.verified_tenant,
                "created_at": self.created_at.isoformat()}


class Stay(db.Model):                                   # proof someone really lived there; unlocks verified reviews
    __tablename__ = "stays"
    __table_args__ = (db.UniqueConstraint("listing_id", "user_id", name="uq_stay_listing_user"),)
    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("listings.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    confirmed_by_owner = db.Column(db.Boolean, default=False)


class QuizAnswer(db.Model):
    __tablename__ = "quiz_answers"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)
    answers = db.Column(db.JSON, nullable=False)        # {"sleep": 0-2, "guests": 0-2, ...}
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Agreement(db.Model):
    __tablename__ = "agreements"
    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("listings.id"), nullable=False)
    clauses = db.Column(db.JSON, nullable=False)        # [{"text": "...", "value": "24 hrs"}]
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    signatures = db.relationship("Signature", backref="agreement", cascade="all, delete-orphan")


class Signature(db.Model):
    __tablename__ = "signatures"
    __table_args__ = (db.UniqueConstraint("agreement_id", "user_id", name="sign_once"),)
    id = db.Column(db.Integer, primary_key=True)
    agreement_id = db.Column(db.Integer, db.ForeignKey("agreements.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    signed_at = db.Column(db.DateTime, default=datetime.utcnow)


class Flat(db.Model):
    __tablename__ = "flats"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    listing_id = db.Column(db.Integer, db.ForeignKey("listings.id"), unique=True)
    members = db.relationship("FlatMember", backref="flat", cascade="all, delete-orphan")
    expenses = db.relationship("Expense", backref="flat", cascade="all, delete-orphan")


class FlatMember(db.Model):
    __tablename__ = "flat_members"
    flat_id = db.Column(db.Integer, db.ForeignKey("flats.id"), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)
    user = db.relationship("User")


class Expense(db.Model):
    __tablename__ = "expenses"
    id = db.Column(db.Integer, primary_key=True)
    flat_id = db.Column(db.Integer, db.ForeignKey("flats.id"), nullable=False, index=True)
    payer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    label = db.Column(db.String(100), nullable=False)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    spent_on = db.Column(db.Date, default=date.today)
    category = db.Column(db.String(30), default="Other")
    due_date = db.Column(db.Date)
    payer = db.relationship("User")
    shares = db.relationship("ExpenseShare", backref="expense", cascade="all, delete-orphan")


class ExpenseShare(db.Model):
    __tablename__ = "expense_shares"
    reminded_at = db.Column(db.DateTime)
    expense_id = db.Column(db.Integer, db.ForeignKey("expenses.id"), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    user = db.relationship("User")


class RequestToConnect(db.Model):
    __tablename__ = "connection_requests"
    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    recipient_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("listings.id"), nullable=True)
    kind = db.Column(db.String(16), nullable=False)  # room / roommate / move_in
    message = db.Column(db.String(500), nullable=False)
    move_in_date = db.Column(db.Date, nullable=True)
    status = db.Column(db.String(16), nullable=False, default="pending")
    booking_status = db.Column(db.String(20), nullable=False, default="none")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    sender = db.relationship("User", foreign_keys=[sender_id])
    recipient = db.relationship("User", foreign_keys=[recipient_id])
    listing = db.relationship("Listing")


class SavedHome(db.Model):
    __tablename__ = 'saved_homes'
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey('listings.id'), primary_key=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    listing = db.relationship('Listing')


class ChatMessage(db.Model):
    """Private two-account message; history is independent of bookings."""
    __tablename__ = "chat_messages"
    __table_args__ = (
        db.Index("ix_chat_pair_id", "sender_id", "recipient_id", "id"),
        db.Index("ix_chat_unread", "recipient_id", "read_at"),
        db.CheckConstraint("sender_id <> recipient_id", name="ck_chat_different_users"),
    )
    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    recipient_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    body = db.Column(db.String(1000), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    read_at = db.Column(db.DateTime, nullable=True)


class ChatBlock(db.Model):
    """Either user may stop messages between a pair, across all requests."""
    __tablename__ = "chat_blocks"
    __table_args__ = (db.CheckConstraint("blocker_id <> blocked_id", name="ck_chat_block_different_users"),)
    blocker_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)
    blocked_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
