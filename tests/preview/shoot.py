"""Screenshot routes of the local preview at phone and laptop widths.
    python tests/preview/shoot.py <data dir> <png dir> route [route...]      (route "" = home; "bet/arbs" -> #/bet/arbs)
Prints console errors and whether the page scrolls sideways at each width. Exits 1 on a page error, sideways scroll,
or a section title from env EXPECT ("a|b|c") that is missing."""
import os
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright

data, out, routes = sys.argv[1], sys.argv[2], sys.argv[3:] or [""]
need = [x for x in os.environ.get("EXPECT", "").split("|") if x]      # section titles every route must show
bad = False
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
            pg.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" and "Failed to load resource" not in m.text and "ERR_" not in m.text else None)
            pg.on("pageerror", lambda e: errs.append("PAGEERROR " + str(e)[:300]))
            for r in routes:
                pg.goto(f"http://127.0.0.1:{port}/#/{r}")
                pg.wait_for_timeout(1500)
                wide = pg.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                name = (r or "home").replace("/", "_")
                pg.screenshot(path=os.path.join(out, f"{name}_{w}.png"), full_page=bool(os.environ.get("FULL")))
                heads = pg.evaluate("[...document.querySelectorAll('.sec-title, .td-head h3')].map(x => x.textContent.trim().slice(0, 30))")
                bad = bad or bool(errs) or wide > 1 or any(n not in " | ".join(heads) for n in need)
                on = pg.evaluate("[...document.querySelectorAll('.bar .chip.on')].slice(0, 1).map(x => x.textContent.trim().slice(0, 16))")
                print(f"{name} @{w}: sideways overflow {wide}px, tab {on}, {len(heads)} sections {heads[:8]}, errors {errs[-3:]}")
                errs.clear()
            pg.close()
        b.close()
finally:
    srv.terminate()
sys.exit(1 if bad else 0)
