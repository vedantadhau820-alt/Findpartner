"""Isolated desktop/mobile move-in UI smoke test (needs Playwright + Chromium).
Run: python tests/browser_move_in.py
Uses disposable fictional SQLite data, not your configured project database.
"""
import os
import sys
from pathlib import Path
from threading import Thread
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
from test_smoke import WorkflowTests
from models import db, Expense, FlatMember, Stay

def exercise(browser, width, height):
    fixture = WorkflowTests()
    fixture.setUp()
    server = None
    try:
        lid = fixture.listing(cap=3)
        fid = fixture.book(fixture.a, lid)
        assert fixture.api(fixture.a, f"/api/flats/{fid}/expenses",
                           {"label":"Before joining","amount":"120.00"}).status_code == 201
        assert fixture.post(fixture.b, "/requests/send", kind="roommate",
                            target_id=fixture.owner_id).status_code == 302
        server = make_server("127.0.0.1", 0, fixture.app, threaded=True)
        Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}"
        errors = []
        def open_account(email):
            page = browser.new_page(viewport={"width":width,"height":height})
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(base+"/login")
            page.locator("#email").fill(email)
            page.locator("#password").fill("DemoPass123!")
            page.locator("form[data-api] button[type=submit]").click()
            page.wait_for_url(base+"/")
            return page
        def no_overflow(page):
            assert not page.evaluate("document.documentElement.scrollWidth > innerWidth"), f"Overflow {width} on {page.url}"
        owner = open_account("owner@example.com")
        bob = open_account("bob@example.com")
        alice = open_account("alice@example.com")
        owner.goto(base+"/requests")
        owner.get_by_role("button", name="Accept roommate request", exact=True).click()
        owner.locator("details.move-in-options summary").click()
        owner.locator("select[name=listing_id]").select_option(str(lid))
        owner.get_by_role("button", name="Invite roommate", exact=True).click()
        assert owner.get_by_text("Awaiting roommate acceptance",exact=True).is_visible()
        no_overflow(owner)
        bob.goto(base+"/requests")
        bob.get_by_role("button",name="Accept move-in",exact=True).click()
        assert bob.get_by_text("Awaiting owner confirmation",exact=True).is_visible()
        no_overflow(bob)
        bob.goto(base+"/flat")
        assert bob.get_by_text("Expenses unlock after confirmed residence",exact=True).is_visible()
        owner.goto(base+"/requests")
        assert owner.get_by_role("button",name="Confirm move-in & add roommate").is_visible()
        no_overflow(owner)
        owner.get_by_role("button",name="Confirm move-in & add roommate").click()
        assert owner.get_by_text("Residence confirmed",exact=True).is_visible()
        assert owner.get_by_role("link",name="Open shared expenses",exact=True).count()==0
        bob.goto(base+"/flat")
        assert bob.locator(".group-member").count()==2
        no_overflow(bob)
        bob.locator("#label").fill("After joining")
        bob.locator("#amount").fill("101.00")
        assert "2 confirmed members" in bob.locator("#split-preview").inner_text()
        bob.get_by_role("button",name="Save and split equally").click()
        bob.get_by_text("Rent · After joining",exact=True).wait_for()
        alice.goto(base+"/flat")
        assert alice.locator(".group-member").count()==2
        alice.get_by_text("Rent · After joining",exact=True).wait_for()
        no_overflow(alice)
        with fixture.app.app_context():
            assert FlatMember.query.filter_by(flat_id=fid).count()==2
            assert Stay.query.filter_by(listing_id=lid,confirmed_by_owner=True).count()==2
            assert len(Expense.query.filter_by(label="Before joining").one().shares)==1
            assert len(Expense.query.filter_by(label="After joining").one().shares)==2
        assert not errors,errors
        print(f"{width}x{height}: move-in invitation, consent, owner confirmation, expense sharing, history and responsive layout PASS")
        for page in (owner,bob,alice): page.close()
    finally:
        if server: server.shutdown()
        fixture.tearDown()

if __name__=="__main__":
    with sync_playwright() as p:
        opts={"headless":True,"args":["--no-sandbox"]}
        if os.getenv("BROWSER_EXECUTABLE"):
            opts["executable_path"]=os.environ["BROWSER_EXECUTABLE"]
        browser=p.chromium.launch(**opts)
        for viewport in ((1440,1000),(390,844)):
            exercise(browser,*viewport)
        browser.close()
