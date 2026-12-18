"""Run with Playwright and Chromium. Uses simulated search and tile responses."""
from browser_chat import WorkflowTests,make_server,Thread,os,sync_playwright
from unittest.mock import patch

def run(browser,w):
    fx=WorkflowTests();fx.setUp()
    server=make_server("127.0.0.1",0,fx.app,threaded=True)
    Thread(target=server.serve_forever,daemon=True).start()
    base=f'http://127.0.0.1:{server.server_port}'
    p=browser.new_page(viewport={"width":w,"height":860})
    p.set_default_timeout(4500)
    errors=[]
    p.on("pageerror",lambda e:errors.append(str(e)))
    p.route("https://tile.openstreetmap.org/**",lambda r:r.abort())
    try:
        p.goto(base+"/signup")
        p.fill("#name","Demo");p.fill("#email","demo@test")
        p.fill("#password","abc1234! ");p.fill("#confirm_password","abc1234!")
        assert not p.eval_on_selector("#email","el=>el.checkValidity()")
        assert not p.eval_on_selector("#password","el=>el.checkValidity()")
        assert not p.eval_on_selector("#confirm_password","el=>el.checkValidity()")
        p.fill("#email","demo@example.org");p.fill("#password","abc1234!")
        assert p.eval_on_selector("form[data-api]","el=>el.checkValidity()")
        p.goto(base+"/login");p.fill("#email","alice@example.com");p.fill("#password","DemoPass123!")
        p.click("form[data-api] button[type=submit]");p.wait_for_url(base+"/")
        p.goto(base+"/pin")
        p.fill("#area","Demo Park, Pune");p.fill("#title","Demo Room");p.fill("#rent","5000")
        assert "Demo%20Park" in p.get_attribute("#address-search","href")
        with patch("listing_location.lookup",side_effect=TimeoutError()):
            p.click("#find-location")
            p.wait_for_selector("#location-map:visible")
            assert "timed out" in p.inner_text("#location-status")
        assert p.input_value("#lat")=="" and p.input_value("#lng")==""
        p.locator("#location-map").click(position={"x":135,"y":125})
        assert p.input_value("#lat") and p.input_value("#lng")
        p.click("#clear-location")
        p.click("#paste-location summary")
        p.fill("#coordinate-pair","99, 181");p.click("#apply-pair")
        assert not p.input_value("#lat")
        p.fill("#coordinate-pair","18.52, 73.85");p.click("#apply-pair")
        assert p.input_value("#lat")=="18.520000" and p.input_value("#lng")=="73.850000"
        p.click("#clear-location")
        with patch("listing_location.lookup",return_value=[dict(label="Demo Park",lat=18.5,lng=73.8),dict(label="Demo North",lat=18.55,lng=73.82)]):
            p.click("#find-location");p.wait_for_selector(".listing-point")
        assert p.input_value("#lat")=="18.500000"
        p.select_option("#location-result","1")
        assert "18.55%2C73.82" in p.get_attribute("#google-location","href")
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        p.click("form[data-api] button[type=submit]");p.wait_for_url("**/listing/*")
        assert "18.55%2C73.82" in p.locator('a[href*="google.com/maps"]').get_attribute("href")
        p.goto(base+"/listings/1/edit")
        assert p.input_value("#lat")=="18.55"
        p.fill("#area","Another landmark")
        assert p.input_value("#lat")=="" and p.locator("#google-location").is_hidden()
        assert not errors,errors
        print("PASS",w)
    finally:
        p.close();server.shutdown();fx.tearDown()
if __name__=="__main__":
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv("BROWSER_EXECUTABLE"),args=["--no-sandbox"])
        for w in (1440,390):run(browser,w)
        browser.close()
