"""Optional local Chromium integration check: python tests/browser_smoke.py."""
from pathlib import Path
import os
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from liveplot.drivers import Runner, Simulator
from liveplot.engine import Canvas, Session
from liveplot.server import PlotServer

session = Session(Canvas())
server = PlotServer(("127.0.0.1", 0), session, "browser-test", "Simulator")
worker = Runner(session, Simulator(speed_factor=40))
worker.start()
threading.Thread(target=server.serve_forever, daemon=True).start()
try:
    with sync_playwright() as p:
        exe = os.environ.get("CHROMIUM_PATH")
        browser = p.chromium.launch(**({"executable_path": exe} if exe else {}))
        page = browser.new_page(viewport={"width": 1180, "height": 820}, accept_downloads=True)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"http://127.0.0.1:{server.server_port}/#key=browser-test")
        page.wait_for_function("document.querySelector('#mode').textContent === 'Simulator'")
        box = page.locator("#input").bounding_box()
        x,y=box["x"]+box["width"]*.3,box["y"]+box["height"]*.3
        page.mouse.move(x,y)
        page.mouse.down()
        page.mouse.move(x+55,y+28,steps=10)
        page.wait_for_function("Number(document.querySelector('#completed').textContent) > 2")
        assert session.status()["active"], "Plot must progress before pen-up."
        page.mouse.move(x+90,y-10,steps=9)
        page.mouse.up()
        page.wait_for_function("document.querySelector('#pen').textContent === 'Up' && document.querySelector('#queued').textContent === '0' && document.querySelector('#buffer').textContent === '0 buffered'")
        assert session.status()["completed"] > 3
        assert page.locator("#trace path").count() == 1
        with page.expect_download() as info:
            page.locator("#save").click()
        path = info.value.path()
        assert 'width="148mm"' in path.read_text()
        if os.environ.get("LIVEPLOT_SCREENSHOT"):
            page.screenshot(path=os.environ["LIVEPLOT_SCREENSHOT"])
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator("#stop").click()
        page.wait_for_function("document.querySelector('#stop').disabled")
        assert session.status()["stopped"]
        page.on("dialog",lambda dialog:dialog.accept())
        page.locator("#reset").click()
        page.wait_for_function("document.querySelector('#completed').textContent === '0'")
        assert not session.status()["stopped"]
        assert not errors, errors
        browser.close()
        print("Browser smoke: streamed before pen-up, verified plot, SVG download, mobile layout, stop/reset.")
finally:
    server.shutdown()
    server.server_close()
    worker.close()
