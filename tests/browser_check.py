"""Optional Chromium UI smoke test. Run after seed: python tests/browser_check.py.
Install playwright and its chromium browser separately if desired.
Set BROWSER_EXECUTABLE to use an existing Chromium binary.
"""
import os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from threading import Thread
from werkzeug.serving import make_server
from app import create_app

app=create_app()
server=make_server("127.0.0.1",8765,app,threaded=True)
Thread(target=server.serve_forever,daemon=True).start()
base="http://127.0.0.1:8765"
try:
    with sync_playwright() as p:
        opts={"headless":True,"args":["--no-sandbox"]}
        if os.getenv("BROWSER_EXECUTABLE"): opts["executable_path"]=os.environ["BROWSER_EXECUTABLE"]
        browser=p.chromium.launch(**opts)
        for width,height in [(1440,1000),(390,844)]:
            page=browser.new_page(viewport={"width":width,"height":height})
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(base+"/")
            page.locator("#email").fill("fresh.demo01@example.com")
            page.locator("#password").fill("DemoPass123!")
            page.locator("form[data-api] button[type=submit]").click()
            page.wait_for_url(base+"/")
            assert page.locator(".property-card").count()>0
            assert not page.evaluate("document.documentElement.scrollWidth > innerWidth"),"Discovery overflow"
            if width<850:
                page.locator("#filter-mobile").click()
                assert page.locator("#discovery-filters").is_visible()
            page.locator("#q").fill("Sunny")
            page.locator(".search-bar button").click()
            page.wait_for_load_state()
            assert page.locator(".property-card").count()>0
            page.locator(".property-card .card-bottom a").first.click()
            page.wait_for_load_state()
            assert not page.evaluate("document.documentElement.scrollWidth > innerWidth"),"Detail overflow"
            for route in ["/pin","/dashboard","/matches","/requests","/flat","/saved","/quiz","/admin"]:
                response=page.goto(base+route)
                assert response.status==200,route
                assert not page.evaluate("document.documentElement.scrollWidth > innerWidth"),f"Overflow on {route}"
            assert not errors,errors
            print(f"{width}x{height}: login, discovery/filter, details, protected pages and script errors PASS")
            page.close()
        browser.close()
finally:
    server.shutdown()
