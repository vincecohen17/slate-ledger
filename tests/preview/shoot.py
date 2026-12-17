"""Screenshot routes of the local preview at phone and laptop widths.
    python tests/preview/shoot.py <data dir> <png dir> route [route...]      (route "" = home; "bet/arbs" -> #/bet/arbs)
Prints console errors and whether the page scrolls sideways at each width."""
import os
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright

data, out, routes = sys.argv[1], sys.argv[2], sys.argv[3:] or [""]
os.makedirs(out, exist_ok=True)
here = os.path.dirname(os.path.abspath(__file__))
port = 8765 + os.getpid() % 500
srv = subprocess.Popen([sys.executable, os.path.join(here, "serve.py"), data, str(port)])
time.sleep(0.8)
try:
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        for w, h in ((390, 844), (1280, 900)):
            pg = b.new_page(viewport={"width": w, "height": h})
            errs = []
            pg.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" and "fonts.g" not in m.text and "ERR_" not in m.text else None)
            pg.on("pageerror", lambda e: errs.append("PAGEERROR " + str(e)[:300]))
            for r in routes:
                pg.goto(f"http://127.0.0.1:{port}/#/{r}")
                pg.wait_for_timeout(1500)
                wide = pg.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                name = (r or "home").replace("/", "_")
                pg.screenshot(path=os.path.join(out, f"{name}_{w}.png"), full_page=False)
                heads = pg.evaluate("[...document.querySelectorAll('.sec-title')].map(x => x.textContent.trim().slice(0, 30))")
                print(f"{name} @{w}: sideways overflow {wide}px, {len(heads)} sections {heads[:8]}, errors {errs[-3:]}")
                errs.clear()
            pg.close()
        b.close()
finally:
    srv.terminate()
