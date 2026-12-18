"""Populate an empty FindPartner database. WARNING: --reset --yes deletes ALL application rows.
Run: python seed_fresh.py --demo-admin
"""
import argparse
from datetime import date, timedelta
from decimal import Decimal
from random import Random
from app import create_app, AMENITIES
from models import (db, User, Listing, Place, Review, Stay, QuizAnswer, Agreement,
                    Signature, Flat, FlatMember, Expense, ExpenseShare, RequestToConnect, SavedHome, ChatMessage, ChatBlock)

parser = argparse.ArgumentParser(description="Populate fresh FindPartner demo records")
parser.add_argument('--reset', action='store_true', help='Delete all existing application records first')
parser.add_argument('--yes', action='store_true', help='Confirm destructive reset')
parser.add_argument('--demo-admin', action='store_true', help='Grant the first fictional account administrator access on a disposable demo database')
args = parser.parse_args()
if args.reset and not args.yes:
    parser.error('Reset deletes ALL application records. Supply --reset --yes only for a disposable database.')

app = create_app()
rng = Random(20261120)
NAMES = [
    'Aarav Patil','Sneha Deshmukh','Kabir Joshi','Isha Kulkarni',
    'Aditya Pawar','Meera Shah','Rohan Jadhav','Tara Nair',
    'Yash Bhosale','Priya Rao','Sahil More','Anika Mehta',
    'Omkar Shinde','Diya Jain','Harsh Vyas','Kavya Iyer',
    'Nikhil Chavan','Pooja Soni','Arjun Malhotra','Neha Gokhale',
    'Samar Khan','Rutuja Kale','Dev Shah','Aditi Singh'
]
AREAS = ['Kothrud','Karve Nagar','Shivajinagar','Viman Nagar','Wakad','Baner','Aundh','Hadapsar','Katraj','Pimpri','Kalyani Nagar','Hinjawadi']
KINDS = ['flat','pg','room','hostel']
QUIZ = ['sleep','guests','cleaning','noise','cooking','alarm','rules','budget']
AMENITY_KEYS = list(AMENITIES)

def fresh_data():
    users=[]
    for i,name in enumerate(NAMES):
        u=User(name=name,email=f'fresh.demo{i+1:02d}@example.com',gender=('female' if i%2 else 'male'),college=AREAS[i%len(AREAS)])
        u.is_admin = bool(args.demo_admin and i==0)
        u.set_password('DemoPass123!')
        db.session.add(u)
        users.append(u)
    db.session.flush()
    for i,u in enumerate(users):
        db.session.add(QuizAnswer(user_id=u.id,answers={k:(i+j)%3 for j,k in enumerate(QUIZ)}))

    listings=[]
    for i in range(36):
        area=AREAS[i%len(AREAS)]
        owner=users[i%len(users)]
        capacity=2+i%4
        existing=min(capacity-1,i%3) if i%5 else 0
        if i==0: capacity,existing=3,0
        available={key:(i+j)%4!=0 for j,key in enumerate(AMENITY_KEYS)}
        l=Listing(owner_id=owner.id,title=f'{["Sunny","Comfortable","Spacious","Cozy"][i%4]} {KINDS[i%4].title()} in {area} #{i+1}',
            kind=KINDS[i%4],rent=4500+(i%12)*850,deposit=5000+(i%5)*2000,
            seeking_roommate=existing>0,private_room=(i%5==0),verified=(i%7==0),verification_requested=(i%7==1),
            image_path=f'demo/{KINDS[i%4]}.jpg' if (__import__('pathlib').Path(app.static_folder)/f'demo/{KINDS[i%4]}.jpg').exists() else None,
            curfew_free=(i%3==0),mess=(i%4==1),college=area,
            capacity=capacity,existing_residents=existing,
            occupancy_status='has_roommate' if existing else 'available',
            amenities=available,description=f'Fictional demonstration property in {area}, Pune. Photo and amenities are illustrative, not an actual rental. Capacity {capacity}; {existing} existing residents.',
            campus_distance_m=400+i*85,
            lat=18.52+(i%4)*.005 if i%6==0 else None, lng=73.85+(i%5)*.004 if i%6==0 else None)
        db.session.add(l)
        listings.append(l)
    db.session.flush()
    for i,l in enumerate(listings):
        facilities = [('Grocery store','store',130+20*(i%5)),
                      ('Pharmacy','pharmacy',[120,280,650,1200,2600,550][i%6]),
                      ('Hospital','hospital',[300,850,1700,3200,5000,600][i%6]),
                      ('Bus stop','bus_stop',[100,450,800,1800,260,1200][i%6]),
                      ('Railway station (demo)','railway',1200+i*65),
                      ('DMart (demo)','dmart',450+i*40),
                      ('Shopping mall (demo)','mall',900+i*70),
                      ('ATM (demo)','atm',200+i*25),
                      ('Park (demo)','park',350+i*30)]
        for name,kind,distance in facilities:
            db.session.add(Place(listing_id=l.id,name=name,kind=kind,distance_m=distance))
        reviewer=users[(i+7)%len(users)]
        if reviewer.id!=l.owner_id:
            db.session.add(Review(listing_id=l.id,user_id=reviewer.id,body='Demo review: convenient location and useful nearby facilities.',verified_tenant=False))

    # 8 confirmed resident stays: each represents a completed final booking.
    # Owners are not automatically counted as occupants.
    confirmed=[]
    for i in range(8):
        l=listings[i]
        resident=users[(i+10)%len(users)]
        db.session.add(Stay(listing_id=l.id,user_id=resident.id,confirmed_by_owner=True))
        db.session.add(RequestToConnect(sender_id=resident.id,recipient_id=l.owner_id,listing_id=l.id,
            kind='room',message='I visited and accepted the final booking offer.',
            move_in_date=date.today()-timedelta(days=7),status='accepted',booking_status='confirmed'))
        confirmed.append((l,resident))
    for i in range(8,24):
        l=listings[i]
        sender=users[(i+10)%len(users)]
        if sender.id==l.owner_id: sender=users[(i+11)%len(users)]
        db.session.add(RequestToConnect(sender_id=sender.id,recipient_id=l.owner_id,listing_id=l.id,
            kind='room',message='Hello, I would like to visit and see the property.',
            move_in_date=date.today()+timedelta(days=i+2),
            status=('pending' if i%3==0 else 'accepted' if i%3==1 else 'declined'),
            booking_status='none'))

    # Separate personal roommate requests, not bookings.
    for i, status in enumerate(("pending", "accepted", "declined", "pending")):
        db.session.add(RequestToConnect(sender_id=users[19+i].id, recipient_id=users[i].id,
            kind="roommate", message="Demo connection: interested in compatible shared living.", status=status))
    # Create a second resident in the first group to demonstrate exact splits.
    l0, resident0 = confirmed[0]
    second = users[18]
    db.session.add(Stay(listing_id=l0.id,user_id=second.id,confirmed_by_owner=True))
    db.session.add(RequestToConnect(sender_id=second.id,recipient_id=l0.owner_id,listing_id=l0.id,kind='room',message='Demo completed booking.',status='accepted',booking_status='confirmed'))
    db.session.flush()
    # Expense groups have confirmed occupants only. Snapshot shares are stored
    # per expense so older expenses are not recalculated if membership changes.
    for i,(l,resident) in enumerate(confirmed):
        flat=Flat(name=f'{l.title} · Shared expenses'[:80],listing_id=l.id)
        db.session.add(flat)
        db.session.flush()
        db.session.add(FlatMember(flat_id=flat.id,user_id=resident.id))
        if i==0: db.session.add(FlatMember(flat_id=flat.id,user_id=second.id))
        for j,(label,category,amount) in enumerate([('Electricity','Electricity','1200.00'),('Internet','Wi-Fi','799.00'),('Groceries','Groceries','1500.00')]):
            e=Expense(flat_id=flat.id,payer_id=resident.id,label=label,category=category,
                amount=Decimal(amount),spent_on=date.today()-timedelta(days=j*6),
                due_date=date.today()+timedelta(days=4+j))
            db.session.add(e)
            db.session.flush()
            from services import split_amount
            for uid,share in split_amount(e.amount,[resident.id,second.id] if i==0 else [resident.id]).items():
                db.session.add(ExpenseShare(expense_id=e.id,user_id=uid,amount=share))

with app.app_context():
    try:
        # The delete order follows foreign keys. Everything is committed only
        # after fresh records are inserted successfully.
        if args.reset:
            for model in [ChatMessage, ChatBlock, SavedHome, ExpenseShare, Expense, FlatMember, Signature, Agreement,
                          Review, Place, RequestToConnect, Stay, QuizAnswer, Flat, Listing, User]:
                db.session.query(model).delete(synchronize_session=False)
        elif User.query.count() or Listing.query.count():
            raise RuntimeError('Database already contains users or listings. Use a new demo database. No existing data changed.')
        db.session.flush()
        fresh_data()
        db.session.commit()
        print('Fresh demo data created: 24 users, 36 listings, 9 confirmed bookings, 16 other visit requests, 4 roommate connections, 8 expense groups, 24 expenses.')
        print('Login: fresh.demo01@example.com / DemoPass123!')
        print('All accounts and property data are fictional.')
    except Exception:
        db.session.rollback()
        raise
