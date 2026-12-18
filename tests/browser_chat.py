"""Desktop/mobile smoke test for nearby facilities and consent-gated chat.

Run with Playwright/Chromium installed: python tests/browser_chat.py
Uses a new temporary fictional database; no existing user data is changed.
"""
import sys
import os
from pathlib import Path
from threading import Thread
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
from test_smoke import WorkflowTests
from models import ChatMessage, db

def exercise(browser,width,height):
    fixture=WorkflowTests()
    fixture.setUp()
    server=None
    try:
        fixture.connect(fixture.a,fixture.b,fixture.b_id)
        server=make_server("127.0.0.1",0,fixture.app,threaded=True)
        Thread(target=server.serve_forever,daemon=True).start()
        base=f"http://127.0.0.1:{server.server_port}"
        errors=[]
        def login(email):
            page=browser.new_page(viewport={"width":width,"height":height})
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(base+"/login")
            page.locator("#email").fill(email)
            page.locator("#password").fill("DemoPass123!")
            page.locator("form[data-api] button[type=submit]").click()
            page.wait_for_url(base+"/")
            return page
        def no_overflow(page):
            assert not page.evaluate("document.documentElement.scrollWidth > innerWidth"),f"Overflow at {width}: {page.url}"
        alice=login("alice@example.com")
        bob=login("bob@example.com")
        alice.goto(base+"/pin")
        alice.locator("#title").fill("Demo facility flat")
        alice.locator("#rent").fill("6000")
        alice.locator("#area").fill("Demo area")
        for i,(kind,name,distance) in enumerate([("railway","Railway demo","1500"),("dmart","DMart demo","350"),("mall","Mall demo","500")]):
            if i: alice.locator("#add-place").click()
            row=alice.locator(".place-row").nth(i)
            row.locator(".place-kind").select_option(kind)
            row.locator(".place-name").fill(name)
            row.locator(".place-distance").fill(distance)
        no_overflow(alice)
        alice.get_by_role("button",name="Publish listing").click()
        alice.wait_for_url("**/listing/*")
        assert alice.locator(".receipt li").filter(has_text="DMart demo").is_visible()
        assert alice.get_by_text("Shopping mall",exact=True).is_visible()
        no_overflow(alice)
        alice.goto(base+"/matches")
        alice.locator(".roommate-card").filter(has_text="Bob").get_by_role("link",name="Chat",exact=True).click()
        alice.wait_for_url(base+f"/chat/{fixture.b_id}")
        no_overflow(alice)
        alice.locator("#chat-body").fill("Hello, can we discuss the kitchen preferences?")
        alice.get_by_role("button",name="Send",exact=True).click()
        alice.locator(".chat-bubble").get_by_text("Hello, can we discuss the kitchen preferences?",exact=True).wait_for()
        bob.goto(base+"/chat")
        assert bob.locator(".chat-contact").filter(has_text="Alice").is_visible()
        assert bob.locator(".chat-contact .nav-count").inner_text()=="1"
        no_overflow(bob)
        bob.locator(".chat-contact").filter(has_text="Alice").click()
        bob.locator(".chat-bubble").get_by_text("Hello, can we discuss the kitchen preferences?",exact=True).wait_for()
        bob.locator("#chat-body").fill("Of course. Let's keep the common areas tidy.")
        bob.get_by_role("button",name="Send",exact=True).click()
        bob.locator(".chat-bubble").get_by_text("Of course. Let's keep the common areas tidy.",exact=True).wait_for()
        alice.bring_to_front()
        alice.locator(".chat-bubble").get_by_text("Of course. Let's keep the common areas tidy.",exact=True).wait_for(timeout=12000)
        no_overflow(alice);no_overflow(bob)
        bob.bring_to_front()
        bob.once("dialog",lambda dialog:dialog.accept())
        bob.get_by_role("button",name="Block chat").click()
        bob.get_by_text("You have blocked this conversation.",exact=True).wait_for()
        alice.bring_to_front()
        alice.locator("#chat-compose").wait_for(state="hidden",timeout=12000)
        with fixture.app.app_context():
            assert ChatMessage.query.count()==2
        assert not errors,errors
        print(f"{width}x{height}: publish new facilities, accepted connection chat, message polling, unread badge, block and no overflow PASS")
        alice.close();bob.close()
    finally:
        if server:server.shutdown()
        fixture.tearDown()

if __name__=="__main__":
    with sync_playwright() as p:
        opts={"headless":True,"args":["--no-sandbox"]}
        if os.getenv("BROWSER_EXECUTABLE"):opts["executable_path"]=os.environ["BROWSER_EXECUTABLE"]
        browser=p.chromium.launch(**opts)
        for size in ((1440,1000),(390,844)):
            exercise(browser,*size)
        browser.close()
