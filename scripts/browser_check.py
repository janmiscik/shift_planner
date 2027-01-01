"""Kontrola appky v skutočnom prehliadači (Playwright): téma, presunuté handlery, CSP.
Spustenie z koreňa projektu: PYTHONPATH=. python scripts/browser_check.py
Potrebuje: pip install playwright && playwright install chromium"""
import datetime
import os
import tempfile
import threading

os.environ["RATE_LIMIT_DISABLED"]="1"
from flask_migrate import upgrade
from werkzeug.serving import make_server

from app.services.auth_service import create_admin
from app.services.department_service import add_department
from app.services.employee_department_service import add_employee_department
from app.services.employee_service import add_employee
from app.services.shift_service import add_shift
from app.web.app import create_app

d=tempfile.mkdtemp()
app=create_app(database_path=os.path.join(d,"t.db"))
with app.app_context():
    upgrade()
    create_admin("admin","Heslo12345!x")
    eid=add_employee("Anna","Nováková","Predavač",40)
    dep=add_department("Pokladňa")
    add_employee_department(eid,dep,40)
    day=(datetime.date.today()+datetime.timedelta(days=1)).isoformat()
    add_shift(eid,day,"08:00","16:00","day",department_id=dep)

srv=make_server("127.0.0.1",5055,app,threaded=True)
threading.Thread(target=srv.serve_forever,daemon=True).start()

from playwright.sync_api import sync_playwright

problems=[]; results=[]
with sync_playwright() as p:
    b=p.chromium.launch(); ctx=b.new_context(); page=ctx.new_page()
    def on_console(m):
        t=m.text
        if m.type in ("error","warning") and "cdnjs" not in t and "ERR_" not in t and "Failed to load resource" not in t:
            problems.append((page.url,m.type,t[:200]))
    page.on("console",on_console)
    page.on("pageerror",lambda e: problems.append((page.url,"pageerror",str(e)[:200])))
    B="http://127.0.0.1:5055"

    page.goto(B+"/login"); results.append(("login načítaný", page.title()))
    page.fill("input[name=username]","admin"); page.fill("input[name=password]","Heslo12345!x")
    page.click("button[type=submit]"); page.wait_for_load_state()
    results.append(("po logine url", page.url))

    # prepínač témy
    before=page.evaluate("document.documentElement.getAttribute('data-theme')")
    page.click("#theme-toggle")
    after=page.evaluate("document.documentElement.getAttribute('data-theme')")
    results.append(("téma", (before,after)))
    page.reload()
    results.append(("téma po reloade (theme-init.js)", page.evaluate("document.documentElement.getAttribute('data-theme')")))

    # loadDepartments cez data-load-departments
    page.goto(B+"/shifts/add")
    page.select_option("#employee_id", index=1)
    page.wait_for_timeout(800)
    opts=page.eval_on_selector_all("#department_id option","o=>o.map(x=>x.textContent.trim())")
    results.append(("oddelenia po výbere zamestnanca", opts))

    # toggleBranches
    page.goto(B+"/users/add")
    page.select_option("#role","admin"); page.wait_for_timeout(200)
    hidden=page.evaluate("document.getElementById('branches-group').style.display")
    page.select_option("#role","manager"); page.wait_for_timeout(200)
    shown=page.evaluate("document.getElementById('branches-group').style.display")
    results.append(("toggleBranches admin/manager", (hidden,shown)))

    # data-confirm na mazaní smeny
    page.goto(B+"/shifts")
    dialogs=[]
    page.on("dialog",lambda dlg:(dialogs.append(dlg.message),dlg.dismiss()))
    form=page.query_selector("form[data-confirm]")
    if form:
        btn=form.query_selector("button"); btn.click(); page.wait_for_timeout(300)
    results.append(("confirm dialóg", dialogs))
    still=page.query_selector("form[data-confirm]") is not None
    results.append(("smena ostala po zrušení", still))

    # autosubmit
    page.goto(B+"/absences")
    sel=page.query_selector("select[data-autosubmit]")
    if sel:
        opts2=sel.eval_on_selector_all("option","o=>o.map(x=>x.value)")
        if len(opts2)>1:
            with page.expect_navigation(timeout=3000):
                sel.select_option(opts2[1])
            results.append(("autosubmit navigoval", page.url))
        else:
            results.append(("autosubmit","len 1 možnosť"))
    else:
        results.append(("autosubmit","select nenájdený"))

    # kalendár (cdnjs nedostupný v sandboxe -> iba kontrola CSP hlavičky + nonce skriptu)
    resp=page.goto(B+"/calendar")
    results.append(("calendar CSP script-src",next(x for x in resp.headers["content-security-policy"].split("; ") if x.startswith("script-src"))[:120]))
    b.close()
srv.shutdown()
for r in results: print(r)
print("PROBLÉMY:",problems or "žiadne")
