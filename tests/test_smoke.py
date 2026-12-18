"""Integration tests using Flask's real request stack and temporary SQLite DB."""
import io
import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from PIL import Image
from app import create_app, KEYS, compare
from models import db, User, Listing, Stay, Flat, FlatMember, ExpenseShare, Expense, RequestToConnect, SavedHome, Signature, ChatMessage, ChatBlock
from services import split_amount

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.app=create_app({"SECRET_KEY":"tests-only-secret","SQLALCHEMY_DATABASE_URI":"sqlite:///"+str(Path(self.tmp.name)/"test.db"),"TESTING":True})
        self.owner=self.app.test_client()
        self.a=self.app.test_client()
        self.b=self.app.test_client()
        self.stranger=self.app.test_client()
        self.owner_id=self.register(self.owner,"owner")
        self.a_id=self.register(self.a,"alice")
        self.b_id=self.register(self.b,"bob")
        self.stranger_id=self.register(self.stranger,"stranger")
    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tmp.cleanup()
    def token(self, c):
        with c.session_transaction() as s:
            tok=s.get("csrf")
        if not tok:
            c.get("/login")
            with c.session_transaction() as s: tok=s["csrf"]
        return tok
    def api(self,c,path,data=None,method="POST",**kw):
        headers={"X-CSRF-Token":self.token(c)}
        return c.open(path,method=method,headers=headers,json=data,**kw)
    def post(self,c,path,**data):
        return c.post(path,data={"csrf_token":self.token(c),**data})
    def register(self,c,name):
        res=self.api(c,"/api/signup",{"name":name.title(),"email":name+"@example.com","password":"DemoPass123!","area":"Pune","is_admin":True})
        self.assertEqual(res.status_code,201,res.data)
        self.assertEqual(self.api(c,"/api/quiz",{"answers":dict.fromkeys(KEYS,1)},"PUT").status_code,200)
        return res.json["id"]
    def listing(self,cap=2,**extra):
        data={"title":"Sunny Flat","area":"Kothrud, Pune","kind":"flat","rent":7500,"deposit":10000,"capacity":cap,"existing_residents":0,"private_room":True,"amenities":{"wifi":True},"places":[{"kind":"store","name":"Grocery","distance_m":100}]}
        res=self.api(self.owner,"/api/listings",{**data,**extra})
        self.assertEqual(res.status_code,201,res.data)
        return res.json["id"]
    def request(self,c,lid):
        self.assertEqual(self.post(c,"/requests/send",kind="room",target_id=self.owner_id,listing_id=lid,message="Request a visit").status_code,302)
        with self.app.app_context():
            with c.session_transaction() as sess: uid=sess["uid"]
            return RequestToConnect.query.filter_by(sender_id=uid,listing_id=lid).order_by(RequestToConnect.id.desc()).first().id
    def approve(self,rid):
        self.assertEqual(self.post(self.owner,f"/requests/{rid}/status",action="accepted").status_code,302)
    def offer(self,rid):
        self.assertEqual(self.post(self.owner,f"/requests/{rid}/booking",action="offer").status_code,302)
    def book(self,c,lid):
        rid=self.request(c,lid); self.approve(rid); self.offer(rid)
        res=self.post(c,f"/requests/{rid}/booking",action="confirm")
        self.assertEqual(res.status_code,302,res.data)
        with self.app.app_context(): return Flat.query.filter_by(listing_id=lid).first().id

    def test_authentication_and_permissions(self):
        guest=self.app.test_client()
        self.assertEqual(guest.get("/").status_code,302)
        self.assertEqual(guest.get("/api/listings").status_code,401)
        self.assertEqual(guest.post("/api/signup",json={}).status_code,403)
        self.assertEqual(self.api(guest,"/api/signup",{"name":"Duplicate","email":"ALICE@example.com","password":"DemoPass123!"}).status_code,409)
        self.assertEqual(self.api(guest,"/api/login",{"email":"alice@example.com","password":"wrong"}).status_code,401)
        old=self.token(guest)
        self.assertEqual(self.api(guest,"/api/login",{"email":"alice@example.com","password":"DemoPass123!"}).status_code,200)
        self.assertNotEqual(self.token(guest),old)
        self.assertEqual(guest.get("/admin").status_code,403)
        with self.app.app_context():
            u=db.session.get(User,self.a_id);self.assertNotEqual(u.password_hash,"DemoPass123!");self.assertFalse(u.is_admin)
        self.assertEqual(self.api(guest,"/api/logout",{}).status_code,200)
        self.assertEqual(guest.get("/dashboard").status_code,302)
    def test_creation_edit_filters_and_saving(self):
        lid=self.listing()
        self.listing(title="Budget PG",kind="pg",rent=4500,private_room=False,area="Baner")
        res=self.a.get("/api/listings?kind=flat&area=kothrud&max_rent=8000&private_room=1")
        self.assertEqual([l["id"] for l in res.json],[lid])
        self.assertEqual(self.a.get("/api/listings?sort=rent_low").json[0]["rent"],4500)
        self.assertEqual(self.a.get("/api/listings?min_rent=8000").json,[])
        self.assertEqual(self.post(self.a,f"/saved/{lid}").status_code,302)
        self.assertIn(b"Sunny Flat",self.a.get("/saved").data)
        self.assertEqual(self.post(self.a,f"/saved/{lid}").status_code,302)
        self.assertEqual(self.a.get(f"/listings/{lid}/edit").status_code,403)
        self.assertEqual(self.post(self.owner,f"/listings/{lid}/edit",title="Updated Flat",area="Pune",kind="flat",rent=8000,deposit=11000,description="Updated details",private_room="on").status_code,302)
        self.assertEqual(self.a.get(f"/api/listings/{lid}").json["rent"],8000)
        self.assertEqual(self.post(self.stranger,f"/listings/{lid}/delete").status_code,403)
    def test_invalid_property_payloads(self):
        base={"title":"Demo","area":"Pune","rent":4000,"capacity":2}
        for invalid in ({"rent":-2},{"capacity":0},{"existing_residents":3},{"area":""},{"deposit":-1},{"lat":500,"lng":0},{"places":[{"name":"x","distance_m":-1}]}):
            self.assertEqual(self.api(self.owner,"/api/listings",{**base,**invalid}).status_code,400)
    def test_upload_validation(self):
        lid=self.listing()
        invalid=self.owner.post(f"/api/listings/{lid}/photo",data={"csrf_token":self.token(self.owner),"photo":(io.BytesIO(b"not a photo"),"fake.jpg")})
        self.assertEqual(invalid.status_code,400)
        img=io.BytesIO();Image.new("RGB",(16,20),(120,110,100)).save(img,format="JPEG");img.seek(0)
        good=self.owner.post(f"/api/listings/{lid}/photo",data={"csrf_token":self.token(self.owner),"photo":(img,"valid.jpg")})
        self.assertEqual(good.status_code,200,good.data)
        image_path=self.a.get(f"/api/listings/{lid}").json["image_path"]
        self.assertTrue(image_path.startswith("uploads/"))
        (Path(self.app.static_folder)/image_path).unlink()
    def test_quiz_matches_and_no_self(self):
        self.assertEqual(compare(dict.fromkeys(KEYS,0),dict.fromkeys(KEYS,2))[0],0)
        self.assertEqual(compare(dict.fromkeys(KEYS,1),dict.fromkeys(KEYS,1))[0],100)
        self.assertEqual(self.api(self.a,"/api/quiz",{"answers":dict.fromkeys(KEYS,True)},"PUT").status_code,400)
        results=self.a.get("/api/matches").json
        self.assertNotIn(self.a_id,[x["user"]["id"] for x in results])
        self.assertEqual(results[0]["score"],100)
    def test_booking_four_stages_overbooking_and_protection(self):
        lid=self.listing(cap=1)
        rid=self.request(self.a,lid)
        rid2=self.request(self.b,lid)
        self.assertEqual(self.post(self.a,f"/requests/{rid}/booking",action="confirm").status_code,400)
        self.assertEqual(self.post(self.stranger,f"/requests/{rid}/status",action="accepted").status_code,403)
        self.approve(rid);self.approve(rid2)
        with self.app.app_context(): self.assertEqual(Stay.query.count(),0);self.assertEqual(Flat.query.count(),0)
        self.offer(rid);self.offer(rid2)
        self.assertEqual(self.post(self.a,f"/requests/{rid}/booking",action="confirm").status_code,302)
        self.assertEqual(self.post(self.b,f"/requests/{rid2}/booking",action="confirm").status_code,409)
        self.assertEqual(self.post(self.a,f"/requests/{rid}/booking",action="confirm").status_code,403)
        self.assertEqual(self.a.get("/api/listings").json,[])
        self.assertEqual(self.a.get("/api/listings?availability=full").json[0]["vacancies"],0)
        self.assertEqual(self.post(self.owner,f"/listings/{lid}/residents",capacity=1,existing_residents=1).status_code,400)
        self.assertEqual(self.post(self.owner,f"/listings/{lid}/delete").status_code,409)
    def test_expense_shares_persistence_and_authorization(self):
        lid=self.listing(cap=3);fid=self.book(self.a,lid)
        self.assertEqual(self.api(self.stranger,f"/api/flats/{fid}/expenses",{"label":"Hacked","amount":"2"}).status_code,403)
        self.assertEqual(self.api(self.a,f"/api/flats/{fid}/expenses",{"label":"Old bill","amount":"100.01","category":"Rent"}).status_code,201)
        self.book(self.b,lid);self.book(self.stranger,lid)
        result=self.api(self.a,f"/api/flats/{fid}/expenses",{"label":"New bill","amount":"100.00","category":"Wi-Fi"})
        self.assertEqual(result.status_code,201,result.data)
        shares=[Decimal(v) for v in result.json["shares"].values()]
        self.assertEqual(sum(shares),Decimal("100.00"))
        self.assertEqual(sorted(shares),[Decimal("33.33"),Decimal("33.33"),Decimal("33.34")])
        with self.app.app_context():
            old=Expense.query.filter_by(label="Old bill").first();self.assertEqual(len(old.shares),1);self.assertEqual(old.shares[0].amount,Decimal("100.01"))
        self.assertEqual(self.api(self.a,f"/api/flats/{fid}/expenses",{"label":"Invalid","amount":"1.001"}).status_code,400)
        self.assertEqual(self.a.get(f"/api/flats/{fid}/ledger").status_code,200)
        self.assertEqual(self.a.get("/flat").status_code,200)
        self.assertIn(b"Member share",self.a.get("/flat/export").data)
        self.assertEqual(self.owner.get(f"/api/flats/{fid}/ledger").status_code,403)
        self.assertEqual(self.owner.get("/flat/export").status_code,403)
    def test_agreements_reviews_and_verification(self):
        lid=self.listing()
        self.assertEqual(self.post(self.owner,f"/listings/{lid}/request-verification").status_code,302)
        self.assertEqual(self.post(self.a,f"/admin/listings/{lid}",action="approve").status_code,403)
        with self.app.app_context():
            db.session.get(User,self.owner_id).is_admin=True;db.session.commit()
        self.assertEqual(self.owner.get("/admin").status_code,200)
        self.assertEqual(self.post(self.owner,f"/admin/listings/{lid}",action="approve").status_code,302)
        self.assertTrue(self.a.get(f"/api/listings/{lid}").json["verified"])
        self.assertEqual(self.post(self.owner,f"/listings/{lid}/amenities",wifi="available").status_code,302)
        self.assertFalse(self.a.get(f"/api/listings/{lid}").json["verified"])
        self.assertEqual(self.a.get(f"/listing/{lid}/agreement").status_code,403)
        self.book(self.a,lid)
        clause=[{"before":"Quiet hours start at","value":"10pm","after":"."}]
        ag=self.api(self.owner,f"/api/listings/{lid}/agreement",{"clauses":clause})
        self.assertEqual(ag.status_code,201)
        self.assertEqual(self.api(self.b,f"/api/agreements/{ag.json['id']}/sign",{}).status_code,403)
        self.assertEqual(self.api(self.a,f"/api/agreements/{ag.json['id']}/sign",{}).status_code,200)
        self.assertEqual(self.api(self.a,f"/api/agreements/{ag.json['id']}/sign",{}).status_code,409)
        self.assertEqual(self.a.get(f"/listing/{lid}/agreement").status_code,200)
        self.assertEqual(self.api(self.owner,f"/api/listings/{lid}/reviews",{"body":"Nice place indeed"}).status_code,403)
        review=self.api(self.a,f"/api/listings/{lid}/reviews",{"body":"Nice place indeed"})
        self.assertEqual(review.status_code,201);self.assertTrue(review.json["verified_tenant"])
        self.assertEqual(self.api(self.a,f"/api/listings/{lid}/reviews",{"body":"Another review"}).status_code,409)
    def test_data_persists_across_app_restart(self):
        lid=self.listing()
        new=create_app({"SECRET_KEY":"tests-only-secret","SQLALCHEMY_DATABASE_URI":self.app.config["SQLALCHEMY_DATABASE_URI"],"TESTING":True})
        with new.app_context():
            self.assertEqual(db.session.get(Listing,lid).title,"Sunny Flat")
            self.assertEqual(User.query.count(),4)
            db.session.remove();db.engine.dispose()
    def test_cancellation_and_duplicate_request(self):
        lid=self.listing();rid=self.request(self.a,lid)
        self.request(self.a,lid)
        with self.app.app_context():self.assertEqual(RequestToConnect.query.count(),1)
        self.approve(rid);self.offer(rid)
        self.assertEqual(self.post(self.a,f"/requests/{rid}/status",action="cancelled").status_code,302)
        self.assertEqual(self.post(self.a,f"/requests/{rid}/booking",action="confirm").status_code,400)
    def test_concurrent_last_vacancy(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        lid=self.listing(cap=1)
        r1,r2=self.request(self.a,lid),self.request(self.b,lid)
        for rid in (r1,r2): self.approve(rid);self.offer(rid)
        barrier=Barrier(2)
        def confirm(pair):
            c,r=pair
            barrier.wait()
            return self.post(c,f"/requests/{r}/booking",action="confirm").status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(confirm,[(self.a,r1),(self.b,r2)]))
        self.assertEqual(sorted(outcomes),[302,409])
        with self.app.app_context():
            self.assertEqual(Stay.query.filter_by(listing_id=lid,confirmed_by_owner=True).count(),1)
            self.assertEqual(FlatMember.query.count(),1)

    def test_roommate_listing_filter(self):
        lid=self.listing(seeking_roommate=True)
        self.listing(title="Ordinary flat",seeking_roommate=False)
        self.assertEqual([l["id"] for l in self.a.get("/api/listings?seeking_roommate=1").json],[lid])

    def test_roommate_connection_accept_and_property_visit(self):
        lid=self.listing(seeking_roommate=True)
        r=self.post(self.a,"/requests/send",kind="roommate",target_id=self.owner_id,message="Interested in roommate compatibility")
        self.assertEqual(r.status_code,302)
        with self.app.app_context():
            rid=RequestToConnect.query.filter_by(kind="roommate").first().id
        received=self.owner.get("/requests")
        self.assertEqual(received.status_code,200)
        self.assertIn(b"Accept roommate request",received.data)
        self.assertIn(b"Incoming roommate request",self.owner.get("/matches").data)
        self.assertIn(b"Accept roommate request",self.owner.get("/matches").data)
        self.assertIn(b"Awaiting response",self.a.get("/matches").data)
        self.assertIn(b"Request visit",self.a.get("/matches").data)
        # The sender and a stranger cannot approve an incoming request.
        self.assertEqual(self.post(self.a,f"/requests/{rid}/status",action="accepted").status_code,400)
        self.assertEqual(self.post(self.stranger,f"/requests/{rid}/status",action="accepted").status_code,403)
        # Reciprocal pending request must not create a duplicate.
        self.assertEqual(self.post(self.owner,"/requests/send",kind="roommate",target_id=self.a_id,message="Duplicate").status_code,302)
        with self.app.app_context():
            self.assertEqual(RequestToConnect.query.filter_by(kind="roommate").count(),1)
        self.assertEqual(self.post(self.owner,f"/requests/{rid}/status",action="accepted",return_to="matches").status_code,302)
        accepted=self.a.get("/requests")
        self.assertIn(b"Connection accepted",accepted.data)
        self.assertIn(f"/listing/{lid}#visit".encode(),accepted.data)
        self.assertIn(b"No available home listed",self.owner.get("/requests").data)
        self.assertIn(b'Connection accepted',self.a.get("/matches").data)
        # A direct connection cannot be converted into a confirmed booking.
        self.assertEqual(self.post(self.owner,f"/requests/{rid}/booking",action="offer").status_code,400)
        with self.app.app_context():
            self.assertEqual(Stay.query.count(),0)
            self.assertEqual(Flat.query.count(),0)
        visit=self.request(self.a,lid)
        self.approve(visit)
        self.offer(visit)
        self.assertEqual(self.post(self.a,f"/requests/{visit}/booking",action="confirm").status_code,302)
        with self.app.app_context(): self.assertEqual(Stay.query.count(),1)

    def test_roommate_decline_and_resend(self):
        self.assertEqual(self.post(self.a,"/requests/send",kind="roommate",target_id=self.b_id,message="Hello").status_code,302)
        with self.app.app_context(): rid=RequestToConnect.query.filter_by(kind="roommate").first().id
        self.assertEqual(self.post(self.b,f"/requests/{rid}/status",action="declined").status_code,302)
        self.assertIn(b"Declined",self.a.get("/requests").data)
        self.assertEqual(self.post(self.a,"/requests/send",kind="roommate",target_id=self.b_id,message="New request").status_code,302)
        with self.app.app_context(): self.assertEqual(RequestToConnect.query.filter_by(kind="roommate").count(),2)

    def test_convenience_rating_nearest_and_coverage(self):
        lid=self.listing(places=[
            {"kind":"pharmacy","name":"Far pharmacy","distance_m":2200},
            {"kind":"pharmacy","name":"Closest pharmacy","distance_m":200},
            {"kind":"hospital","name":"Hospital","distance_m":800},
            {"kind":"bus","name":"Bus stop","distance_m":400},
            {"kind":"metro","name":"Metro stop","distance_m":1100},
        ])
        score=self.a.get(f"/api/listings/{lid}").json["convenience"]
        self.assertEqual(score["score"],8.0)
        self.assertEqual(score["covered"],3)
        self.assertEqual(score["groups"]["pharmacy"]["name"],"Closest pharmacy")
        self.assertEqual(score["groups"]["transport"]["distance_m"],400)
        partial=self.listing(title="Partial",places=[{"kind":"railway","name":"Train station","distance_m":250}])
        unknown=self.listing(title="No reported data",places=[])
        p=self.a.get(f"/api/listings/{partial}").json["convenience"]
        self.assertEqual(p["score"],3.3)
        self.assertEqual(p["covered"],1)
        self.assertIsNone(self.a.get(f"/api/listings/{unknown}").json["convenience"]["score"])
        self.assertEqual([l["id"] for l in self.a.get("/api/listings?sort=convenience").json],[lid,partial,unknown])
        self.assertIn(b"Convenience",self.a.get("/").data)
        self.assertIn(b"1/3 reported",self.a.get("/").data)
        self.assertIn(b"Not rated",self.a.get("/").data)
        self.assertIn(b"Closest pharmacy",self.a.get(f"/listing/{lid}").data)
        self.assertEqual(self.post(self.a,f"/saved/{lid}").status_code,302)
        self.assertIn(b"Convenience",self.a.get("/saved").data)
        self.assertIn(b"Convenience",self.owner.get("/dashboard").data)

    def test_convenience_recalculates_after_facility_edit(self):
        lid=self.listing(places=[])
        old=self.a.get(f"/api/listings/{lid}").json["convenience"]
        self.assertIsNone(old["score"])
        r=self.post(self.owner,f"/listings/{lid}/edit",title="Updated Flat",area="Pune",kind="flat",rent=8000,deposit=11000,
                    description="Updated details",complete_form="1",private_room="on",
                    place_name=["Pharmacy","Hospital","Railway"],place_kind=["pharmacy","hospital","railway"],place_distance=["100","200","250"])
        self.assertEqual(r.status_code,302,r.data)
        revised=self.a.get(f"/api/listings/{lid}").json["convenience"]
        self.assertEqual(revised["score"],10.0)
        self.assertEqual(revised["covered"],3)

    def connect(self, sender, recipient, recipient_id):
        self.assertEqual(self.post(sender,"/requests/send",kind="roommate",target_id=recipient_id,message="Roommate connection").status_code,302)
        with self.app.app_context():
            cid=RequestToConnect.query.filter_by(kind="roommate",recipient_id=recipient_id,status="pending").order_by(RequestToConnect.id.desc()).first().id
        self.assertEqual(self.post(recipient,f"/requests/{cid}/status",action="accepted").status_code,302)
        return cid

    def move_in_invite(self, sender, cid, lid, recipient_id):
        response=self.post(sender,"/requests/roommate-move-in",connection_id=cid,listing_id=lid)
        self.assertEqual(response.status_code,302,response.data)
        with self.app.app_context():
            return RequestToConnect.query.filter_by(kind="move_in",listing_id=lid,recipient_id=recipient_id).order_by(RequestToConnect.id.desc()).first().id

    def test_roommate_move_in_expense_enrollment_and_history(self):
        lid=self.listing(cap=3)
        fid=self.book(self.a,lid)
        self.assertEqual(self.api(self.a,f"/api/flats/{fid}/expenses",{"label":"Before joining","amount":"125.01"}).status_code,201)
        cid=self.connect(self.a,self.b,self.b_id)
        self.assertIn(b"Add roommate",self.a.get("/flat").data)
        self.assertIn(b"Add roommate to home",self.a.get("/requests").data)
        self.assertEqual(self.post(self.stranger,"/requests/roommate-move-in",connection_id=cid,listing_id=lid).status_code,403)
        rid=self.move_in_invite(self.a,cid,lid,self.b_id)
        self.assertIn(b"Accept move-in",self.b.get("/requests").data)
        # Nobody can approve before the invitee's explicit acceptance.
        self.assertEqual(self.post(self.owner,f"/requests/{rid}/move-in",action="confirm",occupancy_mode="new").status_code,409)
        self.assertEqual(self.post(self.a,f"/requests/{rid}/status",action="accepted").status_code,400)
        self.assertEqual(self.api(self.b,f"/api/flats/{fid}/expenses",{"label":"Premature","amount":"10"}).status_code,403)
        self.assertEqual(self.post(self.b,f"/requests/{rid}/status",action="accepted").status_code,302)
        self.assertIn(b"Awaiting owner confirmation",self.b.get("/requests").data)
        self.assertIn(b"Confirm move-in &amp; add roommate",self.owner.get("/requests").data)
        self.assertEqual(self.post(self.a,f"/requests/{rid}/move-in",action="confirm",occupancy_mode="new").status_code,403)
        self.assertEqual(self.post(self.owner,f"/requests/{rid}/move-in",action="confirm",occupancy_mode="new").status_code,302)
        self.assertEqual(self.a.get(f"/api/listings/{lid}").json["vacancies"],1)
        self.assertIn(b"Roommates in this group",self.b.get("/flat").data)
        self.assertIn(b"Residence confirmed",self.b.get("/requests").data)
        self.assertIn(b"Open shared expenses",self.b.get("/requests").data)
        self.assertNotIn(b"Open shared expenses",self.owner.get("/requests").data)
        self.assertEqual(self.api(self.b,f"/api/flats/{fid}/expenses",{"label":"After joining","amount":"101.01"}).status_code,201)
        with self.app.app_context():
            self.assertEqual(Flat.query.filter_by(listing_id=lid).count(),1)
            self.assertIsNotNone(db.session.get(FlatMember,(fid,self.b_id)))
            self.assertEqual(Stay.query.filter_by(listing_id=lid,confirmed_by_owner=True).count(),2)
            old=Expense.query.filter_by(label="Before joining").first()
            self.assertEqual({s.user_id:s.amount for s in old.shares},{self.a_id:Decimal("125.01")})
            later=Expense.query.filter_by(label="After joining").first()
            self.assertEqual({s.user_id:s.amount for s in later.shares},{self.a_id:Decimal("50.51"),self.b_id:Decimal("50.50")})
        self.assertEqual(self.post(self.owner,f"/requests/{rid}/move-in",action="confirm",occupancy_mode="new").status_code,409)
        self.assertEqual(self.post(self.a,"/requests/roommate-move-in",connection_id=cid,listing_id=lid).status_code,409)

    def test_move_in_converts_existing_residents_without_extra_capacity(self):
        # Both the owner and roommate already occupy the two counted spaces.
        lid=self.listing(cap=2,existing_residents=2,seeking_roommate=True)
        cid=self.connect(self.owner,self.b,self.b_id)
        rid=self.move_in_invite(self.owner,cid,lid,self.b_id)
        self.assertEqual(self.post(self.b,f"/requests/{rid}/status",action="accepted").status_code,302)
        self.assertEqual(self.post(self.owner,f"/requests/{rid}/move-in",action="confirm",occupancy_mode="new",owner_already_resident="1").status_code,409)
        self.assertEqual(self.post(self.owner,f"/requests/{rid}/move-in",action="confirm",occupancy_mode="existing",owner_already_resident="1").status_code,302)
        payload=self.a.get(f"/api/listings/{lid}").json
        self.assertEqual((payload["existing_residents"],payload["confirmed_residents"],payload["occupied"],payload["vacancies"]),(0,2,2,0))
        with self.app.app_context():
            group=Flat.query.filter_by(listing_id=lid).one()
            self.assertEqual({m.user_id for m in group.members},{self.owner_id,self.b_id})
        self.assertIn(b"Roommates in this group",self.owner.get("/flat").data)
        self.assertIn(b"Roommates in this group",self.b.get("/flat").data)

    def test_move_in_owner_not_automatically_resident_and_cancellation(self):
        lid=self.listing(cap=2,existing_residents=1)
        cid=self.connect(self.owner,self.b,self.b_id)
        rid=self.move_in_invite(self.owner,cid,lid,self.b_id)
        self.assertEqual(self.post(self.owner,"/requests/roommate-move-in",connection_id=cid,listing_id=lid).status_code,302)
        with self.app.app_context(): self.assertEqual(RequestToConnect.query.filter_by(kind="move_in").count(),1)
        self.assertEqual(self.post(self.b,f"/requests/{rid}/status",action="accepted").status_code,302)
        self.assertEqual(self.post(self.b,f"/requests/{rid}/status",action="declined").status_code,302)
        self.assertEqual(self.post(self.owner,f"/requests/{rid}/move-in",action="confirm",occupancy_mode="existing").status_code,409)
        rid2=self.move_in_invite(self.owner,cid,lid,self.b_id)
        self.assertEqual(self.post(self.b,f"/requests/{rid2}/status",action="accepted").status_code,302)
        self.assertEqual(self.post(self.owner,f"/requests/{rid2}/move-in",action="confirm",occupancy_mode="existing").status_code,302)
        with self.app.app_context():
            group=Flat.query.filter_by(listing_id=lid).one()
            self.assertEqual({m.user_id for m in group.members},{self.b_id})
        self.assertIn(b"Expenses unlock after confirmed residence",self.owner.get("/flat").data)

    def test_move_in_rejects_unrelated_property_and_other_active_stay(self):
        lid=self.listing(cap=3)
        other=self.listing(cap=3,title="Other home")
        self.book(self.a,lid)
        cid=self.connect(self.a,self.b,self.b_id)
        self.assertEqual(self.post(self.a,"/requests/roommate-move-in",connection_id=cid,listing_id=other).status_code,403)
        rid=self.move_in_invite(self.a,cid,lid,self.b_id)
        self.assertEqual(self.post(self.b,f"/requests/{rid}/status",action="accepted").status_code,302)
        self.book(self.b,other)
        self.assertEqual(self.post(self.owner,f"/requests/{rid}/move-in",action="confirm",occupancy_mode="new").status_code,409)
        with self.app.app_context():
            self.assertEqual(Stay.query.filter_by(user_id=self.b_id,confirmed_by_owner=True).count(),1)
            self.assertEqual(Stay.query.filter_by(listing_id=lid,confirmed_by_owner=True).count(),1)

    def test_move_in_and_booking_compete_for_last_vacancy(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        lid=self.listing(cap=2)
        fid=self.book(self.a,lid)
        cid=self.connect(self.a,self.b,self.b_id)
        move=self.move_in_invite(self.a,cid,lid,self.b_id)
        self.assertEqual(self.post(self.b,f"/requests/{move}/status",action="accepted").status_code,302)
        booking=self.request(self.stranger,lid)
        self.approve(booking);self.offer(booking)
        barrier=Barrier(2)
        def confirm_move():
            barrier.wait()
            return self.post(self.owner,f"/requests/{move}/move-in",action="confirm",occupancy_mode="new").status_code
        def confirm_booking():
            barrier.wait()
            return self.post(self.stranger,f"/requests/{booking}/booking",action="confirm").status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(confirm_move),pool.submit(confirm_booking)]
            self.assertEqual(sorted(f.result() for f in futures),[302,409])
        with self.app.app_context():
            self.assertEqual(Stay.query.filter_by(listing_id=lid,confirmed_by_owner=True).count(),2)
            self.assertEqual(FlatMember.query.filter_by(flat_id=fid).count(),2)
            self.assertEqual(Flat.query.filter_by(listing_id=lid).count(),1)

    def test_expanded_facilities_create_edit_and_convenience(self):
        from facilities import FACILITY_OPTIONS
        kinds=["railway","dmart","mall","supermarket","atm","gym","park","clinic","bank","library"]
        places=[{"kind":k,"name":FACILITY_OPTIONS[k],"distance_m":300+i*20} for i,k in enumerate(kinds)]
        lid=self.listing(places=places)
        detail=self.a.get(f"/api/listings/{lid}").json
        self.assertEqual({p["kind"] for p in detail["places"]},set(kinds))
        self.assertEqual(detail["convenience"]["covered"],1)
        self.assertEqual(detail["convenience"]["groups"]["transport"]["name"],"Railway station")
        # Both forms offer the same categories and editing retains existing facilities.
        for path in ("/pin",f"/listings/{lid}/edit"):
            html=self.owner.get(path).data
            for k in kinds:
                self.assertIn(f'value="{k}"'.encode(),html)
        response=self.post(self.owner,f"/listings/{lid}/edit",title="Expanded facilities",area="Pune",
            kind="flat",rent=7000,deposit=0,capacity=2,existing_residents=0,complete_form="1",
            place_name=[p["name"] for p in places],place_kind=kinds,place_distance=[str(p["distance_m"]) for p in places])
        self.assertEqual(response.status_code,302)
        self.assertEqual({p["kind"] for p in self.a.get(f"/api/listings/{lid}").json["places"]},set(kinds))
        self.assertIn(b"DMart",self.a.get(f"/listing/{lid}").data)
        self.assertEqual(self.api(self.owner,"/api/listings",{"title":"Bad","area":"Pune","rent":5000,
            "places":[{"kind":"invalid","name":"Bad","distance_m":5}]}).status_code,400)

    def test_chat_requires_consent_and_keeps_history_private(self):
        route=f"/api/chat/{self.b_id}/messages"
        self.assertEqual(self.a.get(route).status_code,403)
        self.assertEqual(self.api(self.a,route,{"body":"No consent"}).status_code,403)
        self.assertEqual(self.app.test_client().get(route).status_code,401)
        cid=self.connect(self.a,self.b,self.b_id)
        self.assertEqual(self.a.get(f"/chat/{self.b_id}").status_code,200)
        self.assertIn(b"Chat with Bob",self.a.get("/requests").data)
        self.assertNotIn(b"bob@example.com",self.a.get("/requests").data)
        self.assertEqual(self.a.post(route,json={"body":"No CSRF"}).status_code,403)
        self.assertEqual(self.api(self.a,route,{"body":"   "}).status_code,400)
        self.assertEqual(self.api(self.a,route,{"body":"x"*1001}).status_code,400)
        result=self.api(self.a,route,{"body":"<script>alert(1)</script>","sender_id":self.stranger_id})
        self.assertEqual(result.status_code,201,result.data)
        mid=result.json["message"]["id"]
        inbox=self.b.get("/chat").data
        self.assertIn(b"Alice",inbox)
        self.assertIn(b'id="chat-unread"',inbox)
        reverse=f"/api/chat/{self.a_id}/messages"
        self.assertEqual(self.b.get(reverse).json["messages"][0]["body"],"<script>alert(1)</script>")
        self.assertFalse(self.b.get(reverse).json["messages"][0]["mine"])
        self.assertIn(b"&lt;script&gt;",self.b.get(f"/chat/{self.a_id}").data)
        self.assertNotIn(b"<script>alert(1)</script>",self.b.get(f"/chat/{self.a_id}").data)
        self.assertEqual(self.stranger.get(reverse).status_code,403)
        self.assertEqual(self.api(self.stranger,f"/api/chat/{self.a_id}/read",{"through":mid}).status_code,403)
        self.assertEqual(self.api(self.b,f"/api/chat/{self.a_id}/read",{"through":mid}).json["unread"],0)
        with self.app.app_context():
            m=db.session.get(ChatMessage,mid)
            self.assertEqual((m.sender_id,m.recipient_id),(self.a_id,self.b_id))
            self.assertIsNotNone(m.read_at)
        self.assertEqual(self.api(self.b,reverse,{"body":"Reply"}).status_code,201)
        self.assertEqual(len(self.a.get(route).json["messages"]),2)
        self.assertEqual(self.post(self.b,f"/requests/{cid}/status",action="declined").status_code,302)
        self.assertFalse(self.a.get(route).json["state"]["can_send"])
        self.assertEqual(len(self.a.get(route).json["messages"]),2)
        self.assertEqual(self.api(self.a,route,{"body":"After withdrawal"}).status_code,403)

    def test_chat_block_unblock_and_rate_limit(self):
        cid=self.connect(self.a,self.b,self.b_id)
        route=f"/api/chat/{self.b_id}/messages"
        reverse=f"/api/chat/{self.a_id}/messages"
        self.assertEqual(self.post(self.a,f"/chat/{self.b_id}/block",action="block").status_code,302)
        self.assertEqual(self.api(self.a,route,{"body":"Blocked"}).status_code,403)
        self.assertEqual(self.api(self.b,reverse,{"body":"Blocked"}).status_code,403)
        self.assertEqual(self.post(self.b,f"/chat/{self.a_id}/block",action="unblock").status_code,302)
        self.assertEqual(self.api(self.b,reverse,{"body":"Still blocked"}).status_code,403)
        self.assertEqual(self.post(self.a,f"/chat/{self.b_id}/block",action="unblock").status_code,302)
        for i in range(12):
            self.assertEqual(self.api(self.a,route,{"body":f"Demo message {i}"}).status_code,201)
        self.assertEqual(self.api(self.a,route,{"body":"Too many"}).status_code,429)
        self.assertEqual(self.api(self.b,reverse,{"body":"Independent sender"}).status_code,201)
        self.assertEqual(len(self.a.get(route).json["messages"]),13)

    def test_chat_property_approval_and_deleted_listing_history(self):
        lid=self.listing()
        rid=self.request(self.a,lid)
        route=f"/api/chat/{self.owner_id}/messages"
        self.assertEqual(self.api(self.a,route,{"body":"Pending approval"}).status_code,403)
        self.approve(rid)
        self.assertIn(b"Chat with owner",self.a.get(f"/listing/{lid}").data)
        result=self.api(self.a,route,{"body":"Is the shared kitchen available?"})
        self.assertEqual(result.status_code,201)
        self.assertEqual(self.post(self.owner,f"/listings/{lid}/delete").status_code,302)
        self.assertEqual(len(self.a.get(route).json["messages"]),1)
        self.assertFalse(self.a.get(route).json["state"]["can_send"])
        # A fresh app instance reads the same chat history.
        restarted=create_app({"SECRET_KEY":"tests-only-secret","SQLALCHEMY_DATABASE_URI":"sqlite:///"+str(Path(self.tmp.name)/"test.db"),"TESTING":True})
        with restarted.app_context():
            self.assertEqual(ChatMessage.query.count(),1)
            self.assertEqual(Listing.query.count(),0)
            db.session.remove();db.engine.dispose()

    def test_chat_pagination(self):
        self.connect(self.a,self.b,self.b_id)
        with self.app.app_context():
            db.session.add_all([ChatMessage(sender_id=self.a_id,recipient_id=self.b_id,body=f"Message {i}") for i in range(105)])
            db.session.commit()
        data=self.a.get(f"/api/chat/{self.b_id}/messages").json
        self.assertEqual(len(data["messages"]),100)
        self.assertTrue(data["more"])
        oldest=data["messages"][0]["id"]
        earlier=self.a.get(f"/chat/{self.b_id}?before={oldest}").data
        self.assertIn(b"Message 0",earlier)
        self.assertIn(b"Message 4",earlier)
        self.assertNotIn(b"Message 104",earlier)

    def test_strict_signup(self):
        c=self.app.test_client()
        good={"name":"Demo","email":"demo+test@example.com","password":"abcde12!"}
        for addr in ["bad","a@b","a@@example.com","x..y@example.org","a@-bad.org","a b@example.org"]:
            self.assertEqual(self.api(c,"/api/signup",{**good,"email":addr}).status_code,400)
        for pw in ["abcdefg1","abcdefg!","1234567!"," abcde12!","abcde12! ","abc de12!","abcde12!\t","a1!"]:
            self.assertEqual(self.api(c,"/api/signup",{**good,"password":pw}).status_code,400)
        self.assertEqual(self.api(c,"/api/signup",{**good,"confirm_password":"wrong"}).status_code,400)
        self.assertEqual(self.api(c,"/api/signup",good).status_code,201)

    def test_location_search(self):
        from unittest.mock import patch,MagicMock
        import listing_location as loc
        loc._cache.clear();loc._last=-100
        url="/api/listing-location"
        self.assertEqual(self.a.post(url,json={"query":"Pune"}).status_code,403)
        self.assertEqual(self.api(self.app.test_client(),url,{"query":"Pune"}).status_code,401)
        self.assertEqual(self.api(self.a,url,{"query":" "}).status_code,400)
        res=MagicMock()
        res.__enter__.return_value.read.return_value=json.dumps({"features":[
            {"geometry":{"coordinates":[73.8,18.5]},"properties":{"name":"Demo","city":"Pune"}},
            {"geometry":{"coordinates":[73.8,999]},"properties":{"name":"Invalid"}}]}).encode()
        with patch.object(loc,"urlopen",return_value=res) as mock:
            for _ in range(2):
                self.assertEqual(self.api(self.a,url,{"query":"Demo Pune"}).json["results"],
                                    [{"label":"Demo, Pune","lat":18.5,"lng":73.8}])
            self.assertEqual(mock.call_count,1)
            self.assertEqual(self.api(self.a,url,{"query":"Other Pune"}).status_code,429)
        loc._last=-100
        with patch.object(loc,"urlopen",side_effect=TimeoutError()):
            self.assertEqual(self.api(self.a,url,{"query":"Other Pune"}).status_code,503)
        loc._cache.clear();loc._last=-100

    def test_map_storage(self):
        lid=self.listing(lat=18.5,lng=73.8)
        self.assertIn(b'query=18.5%2C73.8',self.a.get(f"/listing/{lid}").data)
        self.assertIn(b'id="find-location"',self.owner.get(f"/listings/{lid}/edit").data)
        fields=dict(title="Test",area="Pune",rent=5000,kind="room")
        self.assertEqual(self.post(self.owner,f"/listings/{lid}/edit",lat="91",lng="73",**fields).status_code,400)
        self.assertEqual(self.post(self.owner,f"/listings/{lid}/edit",lat="0",lng="0",**fields).status_code,302)
        self.assertIn(b'query=0.0%2C0.0',self.a.get(f"/listing/{lid}").data)

    def test_routes_render(self):
        lid=self.listing()
        for route in ["/","/pin","/dashboard","/matches","/quiz","/requests","/flat","/saved","/profile/edit","/chat",f"/listing/{lid}",f"/listings/{lid}/edit","/guide"]:
            self.assertEqual(self.owner.get(route).status_code,200,route)
    def test_split_exact(self):
        self.assertEqual(split_amount(Decimal("0.01"),[5,2,3]),{2:Decimal("0.01"),3:Decimal("0"),5:Decimal("0")})

if __name__=="__main__":
    unittest.main()
