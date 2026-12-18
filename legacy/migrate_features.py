"""Run once after backing up your database: python migrate_features.py"""
from sqlalchemy import inspect, text
from app import create_app
from models import db

app = create_app()
with app.app_context():
    engine = db.engine
    inspector = inspect(engine)
    changes = {
        'listings': {
            'verification_requested': 'BOOLEAN NOT NULL DEFAULT FALSE',
            'occupancy_status': "VARCHAR(20) DEFAULT 'available'",
            'capacity': 'INTEGER NOT NULL DEFAULT 1',
            'existing_residents': 'INTEGER NOT NULL DEFAULT 0',
            'amenities': 'JSON',
        },
        'connection_requests': {'booking_status': "VARCHAR(20) NOT NULL DEFAULT 'none'"},
        'flats': {'listing_id': 'INTEGER NULL'},
        'expenses': {'category': "VARCHAR(30) DEFAULT 'Other'", 'due_date': 'DATE NULL'},
    }
    with engine.begin() as connection:
        for table, columns in changes.items():
            if not inspector.has_table(table):
                continue
            existing = {column['name'] for column in inspector.get_columns(table)}
            for name, ddl in columns.items():
                if name not in existing:
                    connection.execute(text(f'ALTER TABLE {table} ADD COLUMN {name} {ddl}'))
                    print(f'Added {table}.{name}')
    db.create_all()
    print('Feature migration complete. Existing data was preserved.')
