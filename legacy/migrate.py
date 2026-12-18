"""Small additive migration for RoomMate Radar's new fields.
Run: python migrate.py after configuring .env.
"""
from sqlalchemy import inspect, text
from app import create_app
from models import db

app = create_app()
with app.app_context():
    inspector = inspect(db.engine)
    listing_cols = {c['name'] for c in inspector.get_columns('listings')}
    expense_cols = {c['name'] for c in inspector.get_columns('expenses')}
    if 'occupancy_status' not in listing_cols:
        db.session.execute(text("ALTER TABLE listings ADD COLUMN occupancy_status VARCHAR(20) DEFAULT 'available'"))
        print('Added listings.occupancy_status')
    if 'category' not in expense_cols:
        db.session.execute(text("ALTER TABLE expenses ADD COLUMN category VARCHAR(30) DEFAULT 'Other'"))
        print('Added expenses.category')
    if 'due_date' not in expense_cols:
        db.session.execute(text("ALTER TABLE expenses ADD COLUMN due_date DATE NULL"))
        print('Added expenses.due_date')
    db.session.commit()
    print('Migration complete.')
