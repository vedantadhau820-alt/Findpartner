"""Idempotent, additive migration for the two chat tables.

Stop Flask and back up your existing database. Run with the same .env and
DATABASE_URL as the app. Does not seed, delete, or transform existing rows.
"""
from app import create_app
from models import db, ChatMessage, ChatBlock

if __name__ == "__main__":
    app = create_app()
    with app.app_context():
        ChatMessage.__table__.create(db.engine, checkfirst=True)
        ChatBlock.__table__.create(db.engine, checkfirst=True)
        print("Chat schema ready: chat_messages and chat_blocks. Existing rows retained.")
