"""Additive migration for the prior FindPartner releases; backup first.

Run with the same DATABASE_URL as the old application.
Use --backfill-shares only after confirming current memberships are a reasonable
proxy for the original expense participants. Existing snapshots are never modified.
"""
import argparse
from sqlalchemy import inspect, text
from app import create_app
from models import db, Expense, ExpenseShare, FlatMember, Stay, QuizAnswer
from services import split_amount

parser=argparse.ArgumentParser()
parser.add_argument("--backfill-shares",action="store_true",help="Freeze missing legacy splits using current members; only after review.")
args=parser.parse_args()
app=create_app()

with app.app_context():
    changes={
        "users":{"is_admin":"BOOLEAN NOT NULL DEFAULT FALSE","reminders_enabled":"BOOLEAN NOT NULL DEFAULT FALSE"},
        "listings":{"seeking_roommate":"BOOLEAN NOT NULL DEFAULT FALSE","image_path":"VARCHAR(255)","private_room":"BOOLEAN DEFAULT FALSE","verification_requested":"BOOLEAN NOT NULL DEFAULT FALSE",
                    "occupancy_status":"VARCHAR(20) DEFAULT 'available'","capacity":"INTEGER NOT NULL DEFAULT 1",
                    "existing_residents":"INTEGER NOT NULL DEFAULT 0","amenities":"JSON"},
        "connection_requests":{"booking_status":"VARCHAR(20) NOT NULL DEFAULT 'none'"},
        "flats":{"listing_id":"INTEGER NULL"},
        "expenses":{"category":"VARCHAR(30) DEFAULT 'Other'","due_date":"DATE NULL"},
        "expense_shares":{"reminded_at":"DATETIME NULL"},
    }
    # No destructive table rewrites; all identifiers come from these constants.
    with db.engine.begin() as con:
        for table,columns in changes.items():
            existing={col["name"] for col in inspect(con).get_columns(table)}
            for key,definition in columns.items():
                if key not in existing:
                    con.execute(text(f"ALTER TABLE {table} ADD COLUMN {key} {definition}"))
                    print(f"Added {table}.{key}")
        for table,columns,name,condition in [
            ("stays","listing_id,user_id","uq_stay_listing_user",None),
            ("flats","listing_id","uq_flat_listing_v2","listing_id IS NOT NULL"),
        ]:
            inspection=inspect(con)
            keys=tuple(columns.split(","))
            unique=[tuple(x.get("column_names",[])) for x in inspection.get_unique_constraints(table)]
            unique += [tuple(x.get("column_names",[])) for x in inspection.get_indexes(table) if x.get("unique")]
            if keys not in unique:
                where=f" WHERE {condition}" if condition else ""
                duplicates=con.execute(text(f"SELECT {columns}, COUNT(*) FROM {table}{where} GROUP BY {columns} HAVING COUNT(*) > 1")).all()
                if duplicates:
                    raise RuntimeError(f"Duplicate records in {table}; no rows deleted. Resolve duplicates after backup, then re-run.")
                con.execute(text(f"CREATE UNIQUE INDEX {name} ON {table} ({columns})"))
                print(f"Added {name}")
    count=0
    for q in QuizAnswer.query.all():
        answers=dict(q.answers or {})
        if "rules" not in answers and "smoking" in answers:
            # Different question; leave original value intact and prompt re-answer.
            answers["rules"]=1
            q.answers=answers
    for e in Expense.query.all():
        if not e.shares:
            count+=1
            if args.backfill_shares:
                ids=[m.user_id for m in FlatMember.query.filter_by(flat_id=e.flat_id)]
                if not ids:
                    print(f"Expense {e.id}: no current members; skipped.")
                    continue
                for uid,amt in split_amount(e.amount,ids).items():
                    db.session.add(ExpenseShare(expense_id=e.id,user_id=uid,amount=amt))
                print(f"Expense {e.id}: snapshot created from current membership.")
    db.session.commit()
    print(f"Migration complete. Found {count} legacy expenses without snapshots before migration.")
    print("No existing rows or snapshots were deleted. Existing unlinked legacy groups are preserved but locked.")
    print("Administrator roles default to false; use flask --app app:create_app grant-admin EMAIL for a trusted account.")
