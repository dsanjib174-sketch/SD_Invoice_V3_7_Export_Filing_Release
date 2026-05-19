
from flask import Flask, request, redirect, session, g, render_template_string, Response
import sqlite3, os, json, datetime, traceback, base64, csv, io, secrets, csv, io
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

APP_VERSION = "SD Invoice V3.7 Export & Filing Release"
DB=os.path.join(os.path.dirname(os.path.abspath(__file__)),"sd_invoice_v37_export_filing.db")
app=Flask(__name__)
app.secret_key=os.environ.get("SECRET_KEY","sd-invoice-v23-complete-secret")

def conn():
    if "db" not in g:
        g.db=sqlite3.connect(DB)
        g.db.row_factory=sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(error):
    d=g.pop("db",None)
    if d: d.close()

def init_db():
    c=sqlite3.connect(DB); x=c.cursor()
    x.execute("CREATE TABLE IF NOT EXISTS super_settings(id INTEGER PRIMARY KEY CHECK(id=1),platform_name TEXT DEFAULT 'SD Invoice',super_user TEXT DEFAULT 'superadmin',super_password TEXT DEFAULT 'admin123',support_email TEXT DEFAULT '',logo_data TEXT,default_footer TEXT DEFAULT 'This invoice generated from SD Invoice portal.')")
    x.execute("INSERT OR IGNORE INTO super_settings(id,platform_name,super_user,super_password,default_footer) VALUES(1,'SD Invoice','superadmin','admin123','This invoice generated from SD Invoice portal.')")
    x.execute("CREATE TABLE IF NOT EXISTS plans(id INTEGER PRIMARY KEY AUTOINCREMENT,plan_code TEXT,plan_name TEXT,yearly_amount REAL DEFAULT 0,gst REAL DEFAULT 18,branch_limit INTEGER DEFAULT 1,user_limit INTEGER DEFAULT 1,invoice_limit INTEGER DEFAULT 1000,status TEXT DEFAULT 'Active')")
    x.execute("CREATE TABLE IF NOT EXISTS clients(id INTEGER PRIMARY KEY AUTOINCREMENT,company_name TEXT,email TEXT,user_id TEXT,password TEXT,gstin TEXT,pan TEXT,state TEXT,state_code TEXT,phone TEXT,address TEXT,bank_name TEXT,bank_account TEXT,bank_ifsc TEXT,bank_branch TEXT,payment_terms TEXT,manual_signature_name TEXT DEFAULT 'Authorised Signatory',logo_data TEXT,signature_data TEXT,qr_data TEXT,plan_code TEXT DEFAULT 'premium',subscription_start TEXT,subscription_end TEXT,footer_text TEXT DEFAULT 'This invoice generated from SD Invoice portal.',footer_enabled INTEGER DEFAULT 1,status TEXT DEFAULT 'Active')")
    x.execute("CREATE TABLE IF NOT EXISTS branches(id INTEGER PRIMARY KEY AUTOINCREMENT,client_id INTEGER,branch_code TEXT,name TEXT,prefix TEXT)")
    x.execute("CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT,client_id INTEGER,user_id TEXT,password TEXT,name TEXT,role TEXT DEFAULT 'Admin',status TEXT DEFAULT 'Active')")
    x.execute("CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY AUTOINCREMENT,client_id INTEGER,name TEXT,gstin TEXT,pan TEXT,phone TEXT,email TEXT,state TEXT,state_code TEXT,address TEXT,shipping_name TEXT,shipping_address TEXT,shipping_state TEXT,shipping_state_code TEXT,due_days INTEGER DEFAULT 15)")
    x.execute("CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY AUTOINCREMENT,client_id INTEGER,name TEXT,hsn TEXT,price REAL DEFAULT 0,gst REAL DEFAULT 0,unit TEXT DEFAULT 'Nos')")
    x.execute("CREATE TABLE IF NOT EXISTS rate_contracts(id INTEGER PRIMARY KEY AUTOINCREMENT,client_id INTEGER,customer_id INTEGER,product_id INTEGER,customer_name TEXT,item_name TEXT,hsn TEXT,uom TEXT,approved_rate REAL DEFAULT 0,gst REAL DEFAULT 0,valid_from TEXT,valid_to TEXT,status TEXT DEFAULT 'Active',manual_locked TEXT DEFAULT 'Manual Rate Locked',remarks TEXT)")
    x.execute("CREATE TABLE IF NOT EXISTS invoices(id INTEGER PRIMARY KEY AUTOINCREMENT,client_id INTEGER,branch_id INTEGER,invoice_type TEXT,invoice_no TEXT,invoice_date TEXT,due_date TEXT,customer_id INTEGER,customer_name TEXT,taxable REAL DEFAULT 0,gst_amount REAL DEFAULT 0,total REAL DEFAULT 0,status TEXT DEFAULT 'Unpaid',invoice_json TEXT)")
    x.execute("CREATE TABLE IF NOT EXISTS receipts(id INTEGER PRIMARY KEY AUTOINCREMENT,client_id INTEGER,invoice_id INTEGER,receipt_no TEXT,receipt_date TEXT,amount REAL DEFAULT 0,payment_mode TEXT,payment_ref TEXT,remarks TEXT)")
    x.execute("CREATE TABLE IF NOT EXISTS credit_notes(id INTEGER PRIMARY KEY AUTOINCREMENT,client_id INTEGER,invoice_id INTEGER,credit_note_no TEXT,credit_note_date TEXT,customer_name TEXT,amount REAL DEFAULT 0,reason TEXT)")
    x.execute("CREATE TABLE IF NOT EXISTS subscription_invoices(id INTEGER PRIMARY KEY AUTOINCREMENT,client_id INTEGER,invoice_no TEXT,invoice_date TEXT,plan_code TEXT,amount REAL DEFAULT 0,gst_amount REAL DEFAULT 0,total REAL DEFAULT 0,status TEXT DEFAULT 'Paid',subscription_start TEXT,subscription_end TEXT)")
    x.execute("CREATE TABLE IF NOT EXISTS audit_logs(id INTEGER PRIMARY KEY AUTOINCREMENT,created_at TEXT,login_type TEXT,user_id TEXT,action TEXT,remarks TEXT)")
    x.execute("SELECT COUNT(*) FROM plans")
    if x.fetchone()[0]==0:
        x.executemany("INSERT INTO plans(plan_code,plan_name,yearly_amount,gst,branch_limit,user_limit,invoice_limit) VALUES(?,?,?,?,?,?,?)",[("trial","Trial Yearly",0,18,1,1,100),("basic","Basic Yearly",1499,18,1,3,1000),("premium","Premium Yearly",4999,18,5,10,10000),("enterprise","Enterprise Yearly",14999,18,999,999,999999)])
    x.execute("SELECT COUNT(*) FROM clients")
    if x.fetchone()[0]==0:
        start=datetime.date.today().isoformat(); end=(datetime.date.today()+datetime.timedelta(days=365)).isoformat()
        x.execute("INSERT INTO clients(company_name,email,user_id,password,gstin,pan,state,state_code,phone,address,payment_terms,plan_code,subscription_start,subscription_end) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",("Demo Client Company","demo@sdinvoice.com","admin","1234","24ABCDE1234F1Z5","ABCDE1234F","Gujarat","24","9999999999","Ahmedabad, Gujarat","As per agreement","premium",start,end))
        cid=x.lastrowid
        x.execute("INSERT INTO branches(client_id,branch_code,name,prefix) VALUES(?,?,?,?)",(cid,"BR-001","Main Branch","INV"))
        x.execute("INSERT INTO users(client_id,user_id,password,name,role) VALUES(?,?,?,?,?)",(cid,"admin","1234","Admin User","Admin"))
    
    try:
        x.execute("""CREATE TABLE IF NOT EXISTS communication_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id INTEGER,
            document_type TEXT,
            document_no TEXT,
            customer_name TEXT,
            channel TEXT,
            recipient TEXT,
            status TEXT,
            message TEXT,
            created_at TEXT
        )""")
    except Exception:
        pass

    
    try:
        def add_cancel_col(table):
            cols = [r[1] for r in x.execute(f"PRAGMA table_info({table})").fetchall()]
            if "cancel_reason" not in cols:
                x.execute(f"ALTER TABLE {table} ADD COLUMN cancel_reason TEXT")
        add_cancel_col("invoices")
        add_cancel_col("credit_notes")
    except Exception:
        pass

    
    try:
        cols = [r[1] for r in x.execute("PRAGMA table_info(credit_notes)").fetchall()]
        if "status" not in cols:
            x.execute("ALTER TABLE credit_notes ADD COLUMN status TEXT DEFAULT 'Active'")
    except Exception:
        pass

    
    try:
        cols = [r[1] for r in x.execute("PRAGMA table_info(invoices)").fetchall()]
        for col, typ in [
            ("description","TEXT"),
            ("discount_enabled","INTEGER DEFAULT 0"),
            ("discount_amount","REAL DEFAULT 0"),
            ("roundoff_enabled","INTEGER DEFAULT 1"),
            ("roundoff_amount","REAL DEFAULT 0"),
            ("final_total","REAL DEFAULT 0")
        ]:
            if col not in cols:
                x.execute(f"ALTER TABLE invoices ADD COLUMN {col} {typ}")
    except Exception:
        pass

    
    try:
        cols = [r[1] for r in x.execute("PRAGMA table_info(invoices)").fetchall()]
        for col, typ in [
            ("quotation_status","TEXT DEFAULT 'Draft'"),
            ("converted_from_id","INTEGER"),
            ("converted_invoice_id","INTEGER"),
            ("delivery_challan_enabled","INTEGER DEFAULT 0"),
            ("delivery_challan_no","TEXT")
        ]:
            if col not in cols:
                x.execute(f"ALTER TABLE invoices ADD COLUMN {col} {typ}")
    except Exception:
        pass

    
    try:
        cols = [r[1] for r in x.execute("PRAGMA table_info(invoices)").fetchall()]
        for col, typ in [
            ("proforma_status","TEXT DEFAULT 'Draft'"),
            ("converted_proforma_invoice_id","INTEGER")
        ]:
            if col not in cols:
                x.execute(f"ALTER TABLE invoices ADD COLUMN {col} {typ}")
    except Exception:
        pass

    c.commit(); c.close()
init_db()

def v31_schema_upgrade():
    c = sqlite3.connect(DB)
    x = c.cursor()
    def add_col(table, col, typ):
        cols = [r[1] for r in x.execute(f"PRAGMA table_info({table})").fetchall()]
        if col not in cols:
            x.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
    for col, typ in [
        ("terms_conditions","TEXT"),
        ("qr_enabled","INTEGER DEFAULT 1"),
        ("email_host","TEXT"),("email_port","TEXT"),("email_user","TEXT"),("email_password","TEXT"),
        ("whatsapp_api_url","TEXT"),("whatsapp_token","TEXT")
    ]:
        try: add_col("clients", col, typ)
        except Exception: pass
    try:
        x.execute("UPDATE clients SET terms_conditions=COALESCE(terms_conditions,'1. Payment due on or before due date.\n2. Payment accepted via UPI / NEFT / Cash.\n3. Please mention invoice number while making payment.\n4. Subject to local jurisdiction.')")
    except Exception:
        pass
    c.commit(); c.close()

v31_schema_upgrade()


def hash_password(p):
    p = str(p or "")
    if p.startswith("pbkdf2:") or p.startswith("scrypt:"):
        return p
    return generate_password_hash(p)

def verify_password(stored, plain):
    stored = str(stored or "")
    plain = str(plain or "")
    if stored.startswith("pbkdf2:") or stored.startswith("scrypt:"):
        return check_password_hash(stored, plain)
    return stored == plain

def harden_existing_passwords():
    try:
        s = conn().execute("SELECT * FROM super_settings WHERE id=1").fetchone()
        if s and not str(s["super_password"] or "").startswith(("pbkdf2:","scrypt:")):
            conn().execute("UPDATE super_settings SET super_password=? WHERE id=1",(hash_password(s["super_password"]),))
        for c in conn().execute("SELECT id,password FROM clients").fetchall():
            if not str(c["password"] or "").startswith(("pbkdf2:","scrypt:")):
                conn().execute("UPDATE clients SET password=? WHERE id=?",(hash_password(c["password"]),c["id"]))
        conn().commit()
    except Exception:
        pass

def require_role(*roles):
    def deco(f):
        @wraps(f)
        def w(*a, **k):
            if session.get("login_type") == "superadmin":
                return f(*a, **k)
            role = session.get("role","Admin")
            if role not in roles:
                raise Exception("Permission denied")
            return f(*a, **k)
        return w
    return deco

def audit(action,remarks=""):
    try:
        conn().execute("INSERT INTO audit_logs(created_at,login_type,user_id,action,remarks) VALUES(?,?,?,?,?)",(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),session.get("login_type"),session.get("user"),action,remarks))
        conn().commit()
    except Exception: pass

def req(f):
    @wraps(f)
    def w(*a,**k):
        if not session.get("login_type"): return redirect("/")
        return f(*a,**k)
    return w

def super_only(f):
    @wraps(f)
    def w(*a,**k):
        if session.get("login_type")!="superadmin": return redirect("/dashboard")
        return f(*a,**k)
    return w

def cid():
    if session.get("login_type")=="superadmin":
        s=session.get("active_client_id")
        if s: return s
        r=conn().execute("SELECT id FROM clients ORDER BY id LIMIT 1").fetchone()
        return r["id"] if r else None
    return session.get("client_id")

def settings(): return conn().execute("SELECT * FROM super_settings WHERE id=1").fetchone()
def fl(v,d=0):
    try: return float(v if v not in ("",None) else d)
    except Exception: return float(d)
def today(): return datetime.date.today().isoformat()
def sc(g): return (g or "")[:2] if (g or "")[:2].isdigit() else ""
def nextno(t,p,cidv=None):
    if cidv: n=conn().execute(f"SELECT COUNT(*) c FROM {t} WHERE client_id=?",(cidv,)).fetchone()["c"]+1
    else: n=conn().execute(f"SELECT COUNT(*) c FROM {t}").fetchone()["c"]+1
    return f"{p}-{datetime.date.today().year}-{str(n).zfill(5)}"
def file_b64(field):
    f=request.files.get(field)
    if not f or not f.filename: return None
    raw=f.read(); ext=f.filename.rsplit(".",1)[-1].lower(); mime="image/png" if ext=="png" else "image/jpeg"
    return f"data:{mime};base64,"+base64.b64encode(raw).decode()

CSS="""<style>body{font-family:Arial;margin:0;background:#eef4fb;color:#00112b}header{background:#123b63;color:white;padding:18px 24px;display:flex;justify-content:space-between;align-items:center}header a{color:white}.logo{max-height:52px;max-width:120px;background:white;border-radius:8px;padding:4px}.tabs{padding:12px;background:#e7f0fb}.tabs a{background:#dbeafe;color:#00112b;padding:10px 13px;border-radius:8px;text-decoration:none;margin:4px;display:inline-block;font-weight:bold}section{background:white;margin:16px;padding:20px;border-radius:14px;border:1px solid #cbd5e1}.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}input,select,textarea{padding:10px;border:1px solid #cbd5e1;border-radius:8px;width:100%;box-sizing:border-box}button,.btn{background:#16813a;color:white;border:0;border-radius:8px;padding:10px 14px;font-weight:bold;text-decoration:none;display:inline-block;cursor:pointer}.btn{background:#0f3157}.danger{background:#b91c1c}.gray{background:#475569}.warn{background:#b45309}table{width:100%;border-collapse:collapse;margin-top:14px}th,td{border:1px solid #cbd5e1;padding:9px}th{background:#e8f0fb}.kpis{display:grid;grid-template-columns:repeat(5,1fr);gap:12px}.kpi{background:white;border:1px solid #cbd5e1;border-radius:12px;padding:14px}.kpi b{font-size:24px}.err{color:#b91c1c;font-weight:bold}.note{font-size:12px;color:#64748b;text-align:center;border-top:1px solid #ddd;padding-top:10px;margin-top:20px}.small{font-size:12px;color:#64748b}@media(max-width:900px){.grid,.kpis{grid-template-columns:1fr}}@media print{header,.tabs,.toolbar{display:none}section{border:0;margin:0}.btn,button{display:none}}</style>"""
TOP="""<!DOCTYPE html><html><head><title>{{version}}</title>"""+CSS+"""</head><body><header><div style="display:flex;gap:12px;align-items:center">{% if set.logo_data %}<img class="logo" src="{{set.logo_data}}">{% endif %}<h2>{{set.platform_name}} - {{version}}</h2></div><div>{{session.get('user')}} | <a href="/logout">Logout</a></div></header><div class="tabs"><a href="/dashboard">Dashboard</a>{% if session.get('login_type')=='superadmin' %}<a href="/super-profile">Super Profile</a><a href="/clients">Clients</a><a href="/plans">Plans</a><a href="/subscription">Offline Subscription</a><a href="/audit">Audit Report</a>{% endif %}<a href="/company">Company/Profile</a><a href="/security">Security</a><a href="/branches">Branches</a><a href="/masters">Masters</a><a href="/roc">Rate Contract</a><a href="/invoices">Invoice</a><a href="/receipts">Receipts</a><a href="/document-register">Document Register</a><a href="/ledger">Ledger</a><a href="/credit-notes">Credit Note</a><a href="/gst-gsp">GST/GSP</a><a href="/tally-sap">Tally/SAP</a><a href="/communication">Communication</a>{% if session.get('login_type')=='superadmin' %}<a href="/backup">Backup</a><a href="/production-checklist">Production Checklist</a>{% endif %}</div>"""
END="</body></html>"
def page(body,**kw): return render_template_string(TOP+body+END,version=APP_VERSION,set=settings(),**kw)

@app.errorhandler(Exception)
def err(e):
    return render_template_string("<html><head>"+CSS+"</head><body><section><h1>Application Error</h1><p class='err'>{{e}}</p><pre>{{tr}}</pre><a class='btn' href='/'>Login</a></section></body></html>",e=str(e),tr=traceback.format_exc()),500

@app.route("/")
def login():
    return render_template_string("""<!DOCTYPE html><html><head><title>{{version}}</title>"""+CSS+"""</head><body style="background:#123b63;min-height:100vh;display:flex;align-items:center;justify-content:center"><section style="width:760px"><h1>{{set.platform_name}} - {{version}}</h1>{% if set.logo_data %}<img class="logo" src="{{set.logo_data}}">{% endif %}<p><b>Super Admin:</b> superadmin / admin123</p><p><b>Demo Client:</b> demo@sdinvoice.com / admin / 1234</p><form method="post" action="/login" class="grid" style="grid-template-columns:1fr"><select name="login_type"><option value="superadmin">Super Admin</option><option value="client">Client</option></select><input name="email" placeholder="Client Email"><input name="user_id" placeholder="User ID" value="superadmin"><input name="password" type="password" placeholder="Password" value="admin123"><button>Login</button></form><p><a href="/forgot-password" style="color:#0f3157;font-weight:bold">Forgot Password?</a></p></section></body></html>""",version=APP_VERSION,set=settings())


@app.route("/login", methods=["GET"])
def login_get_v31():
    return redirect("/")

@app.errorhandler(405)
def method_not_allowed_v31(e):
    return redirect("/")

@app.post("/login")
def do_login():
    lt=request.form.get("login_type"); email=request.form.get("email","").strip(); uid=request.form.get("user_id","").strip(); pwd=request.form.get("password","").strip(); s=settings()
    if lt=="superadmin" and uid==s["super_user"] and verify_password(s["super_password"], pwd):
        session.clear(); session["login_type"]="superadmin"; session["user"]=uid; audit("LOGIN","Super Admin login"); return redirect("/dashboard")
    r=conn().execute("SELECT * FROM clients WHERE email=? AND user_id=? AND status='Active'",(email,uid)).fetchone()
    if r and verify_password(r["password"], pwd):
        session.clear(); session["login_type"]="client"; session["client_id"]=r["id"]; session["user"]=uid; session["role"]="Admin"; audit("LOGIN","Client login"); return redirect("/dashboard")
    return render_template_string("<html><head>"+CSS+"</head><body><section><p class='err'>Invalid login</p><a class='btn' href='/'>Back</a></section></body></html>")

@app.route("/forgot-password")
def forgot_password():
    return render_template_string("<html><head>"+CSS+"</head><body><section><h2>Forgot Password</h2><p class='small'>Demo recovery. In production, email OTP/reset link should be added.</p><form method='post' action='/forgot-password' class='grid'><input name='email' placeholder='Registered Email'><button>Find Password</button></form><p><a class='btn' href='/'>Back</a></p></section></body></html>")
@app.post("/forgot-password")
def forgot_password_post():
    email=request.form.get("email","").strip(); c=conn().execute("SELECT * FROM clients WHERE email=?",(email,)).fetchone()
    msg=f"Client User ID: {c['user_id']} | Password: {c['password']}" if c else "Email not found"
    return render_template_string("<html><head>"+CSS+"</head><body><section><h2>Password Recovery</h2><p>{{msg}}</p><a class='btn' href='/'>Back Login</a></section></body></html>",msg=msg)
@app.route("/logout")
def logout(): audit("LOGOUT","User logout"); session.clear(); return redirect("/")

@app.route("/super-profile")
@req
@super_only
def super_profile():
    s=settings(); return page("""<section><h2>Super Admin / Branding Profile</h2><form method="post" action="/super-profile/save" enctype="multipart/form-data" class="grid"><input name="platform_name" value="{{s.platform_name}}" placeholder="Platform Name"><input name="super_user" value="{{s.super_user}}" placeholder="Super User"><input name="super_password" value="{{s.super_password}}" placeholder="Super Password"><input name="support_email" value="{{s.support_email or ''}}" placeholder="Support Email"><input name="default_footer" value="{{s.default_footer}}" placeholder="Default Footer"><input type="file" name="logo"><button>Save Super Profile</button></form></section>""",s=s)
@app.post("/super-profile/save")
@req
@super_only
def super_profile_save():
    f=request.form; logo=file_b64("logo")
    if logo: conn().execute("UPDATE super_settings SET platform_name=?,super_user=?,super_password=?,support_email=?,default_footer=?,logo_data=? WHERE id=1",(f.get("platform_name"),f.get("super_user"),hash_password(f.get("super_password")),f.get("support_email"),f.get("default_footer"),logo))
    else: conn().execute("UPDATE super_settings SET platform_name=?,super_user=?,super_password=?,support_email=?,default_footer=? WHERE id=1",(f.get("platform_name"),f.get("super_user"),hash_password(f.get("super_password")),f.get("support_email"),f.get("default_footer")))
    conn().commit(); audit("SUPER_PROFILE_UPDATE","Updated branding/profile"); return redirect("/super-profile")

@app.route("/dashboard")
@req
def dashboard():
    c=cid(); client=conn().execute("SELECT * FROM clients WHERE id=?",(c,)).fetchone()
    counts={k:conn().execute(f"SELECT COUNT(*) c FROM {t} WHERE client_id=?",(c,)).fetchone()["c"] for k,t in [("branches","branches"),("customers","customers"),("products","products"),("invoices","invoices")]}
    counts["clients"]=conn().execute("SELECT COUNT(*) c FROM clients").fetchone()["c"]
    return page("""<section><h2>Dashboard</h2><div class="kpis"><div class="kpi">Clients<br><b>{{counts.clients}}</b></div><div class="kpi">Branches<br><b>{{counts.branches}}</b></div><div class="kpi">Customers<br><b>{{counts.customers}}</b></div><div class="kpi">Products<br><b>{{counts.products}}</b></div><div class="kpi">Invoices<br><b>{{counts.invoices}}</b></div></div><h3>Active Client</h3><p>{{client.company_name}} | {{client.email}} | Plan: {{client.plan_code}} | {{client.subscription_start}} to {{client.subscription_end}}</p>{% if client.logo_data %}<p><img class="logo" src="{{client.logo_data}}"></p>{% endif %}</section>""",counts=counts,client=client)

@app.route("/clients")
@req
@super_only
def clients():
    rows=conn().execute("SELECT * FROM clients ORDER BY id DESC").fetchall(); plans=conn().execute("SELECT * FROM plans WHERE status='Active'").fetchall()
    return page("""<section><h2>Client Registration</h2><form method="post" action="/client/save" class="grid"><input name="company_name" placeholder="Company Name" required><input name="email" placeholder="Email" required><input name="user_id" value="admin"><input name="password" value="1234"><input name="gstin" placeholder="GSTIN"><input name="pan" placeholder="PAN"><input name="phone" placeholder="Phone"><input name="state" placeholder="State"><input name="state_code" placeholder="State Code"><input name="address" placeholder="Address"><select name="plan_code">{% for p in plans %}<option value="{{p.plan_code}}">{{p.plan_name}}</option>{% endfor %}</select><select name="status"><option>Active</option><option>Inactive</option><option>Suspended</option></select><button>Save Client</button></form></section><section><h2>Clients</h2><table><tr><th>Company</th><th>Email</th><th>Plan</th><th>Status</th><th>Action</th></tr>{% for r in rows %}<tr><td>{{r.company_name}}</td><td>{{r.email}}</td><td>{{r.plan_code}}</td><td>{{r.status}}</td><td><a class="btn" href="/client/edit/{{r.id}}">Edit</a> <a class="btn" href="/select-client/{{r.id}}">Work as Client</a> <a class="btn gray" href="/client/status/{{r.id}}/Active">Active</a> <a class="btn warn" href="/client/status/{{r.id}}/Suspended">Suspend</a></td></tr>{% endfor %}</table></section>""",rows=rows,plans=plans)
@app.post("/client/save")
@req
@super_only
def client_save():
    f=request.form; start=today(); end=(datetime.date.today()+datetime.timedelta(days=365)).isoformat()
    conn().execute("INSERT INTO clients(company_name,email,user_id,password,gstin,pan,state,state_code,phone,address,plan_code,subscription_start,subscription_end,status,footer_text) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(f.get("company_name"),f.get("email"),f.get("user_id"),hash_password(f.get("password")),f.get("gstin"),f.get("pan"),f.get("state"),f.get("state_code") or sc(f.get("gstin")),f.get("phone"),f.get("address"),f.get("plan_code"),start,end,f.get("status"),settings()["default_footer"]))
    new=conn().execute("SELECT last_insert_rowid() id").fetchone()["id"]; conn().execute("INSERT INTO branches(client_id,branch_code,name,prefix) VALUES(?,?,?,?)",(new,"BR-001","Main Branch","INV")); conn().execute("INSERT INTO users(client_id,user_id,password,name,role) VALUES(?,?,?,?,?)",(new,f.get("user_id"),hash_password(f.get("password")),"Admin User","Admin")); conn().commit(); audit("CLIENT_CREATE",f.get("company_name")); return redirect("/clients")
@app.route("/client/status/<int:i>/<st>")
@req
@super_only
def client_status(i,st):
    conn().execute("UPDATE clients SET status=? WHERE id=?",(st,i)); conn().commit(); audit("CLIENT_STATUS",f"{i} -> {st}"); return redirect("/clients")
@app.route("/select-client/<int:i>")
@req
def select_client(i): session["active_client_id"]=i; return redirect("/dashboard")

@app.route("/plans")
@req
@super_only
def plans():
    rows=conn().execute("SELECT * FROM plans ORDER BY id").fetchall()
    return page("""<section><h2>Plan Edit</h2><form method="post" action="/plan/save" class="grid"><input name="plan_code" placeholder="Plan Code"><input name="plan_name" placeholder="Plan Name"><input name="yearly_amount" placeholder="Yearly Amount"><input name="gst" value="18"><input name="branch_limit" value="1"><input name="user_limit" value="1"><input name="invoice_limit" value="1000"><button>Save Plan</button></form></section><section><table><tr><th>Code</th><th>Name</th><th>Yearly</th><th>GST</th><th>Limits</th><th>Action</th></tr>{% for r in rows %}<tr><td>{{r.plan_code}}</td><td>{{r.plan_name}}</td><td>₹{{r.yearly_amount}}</td><td>{{r.gst}}%</td><td>B:{{r.branch_limit}} U:{{r.user_limit}} I:{{r.invoice_limit}}</td><td><a class="btn" href="/plan/edit/{{r.id}}">Edit</a></td></tr>{% endfor %}</table></section>""",rows=rows)
@app.post("/plan/save")
@req
@super_only
def plan_save():
    f=request.form; conn().execute("INSERT INTO plans(plan_code,plan_name,yearly_amount,gst,branch_limit,user_limit,invoice_limit) VALUES(?,?,?,?,?,?,?)",(f.get("plan_code"),f.get("plan_name"),fl(f.get("yearly_amount")),fl(f.get("gst"),18),f.get("branch_limit"),f.get("user_limit"),f.get("invoice_limit"))); conn().commit(); audit("PLAN_CREATE",f.get("plan_name")); return redirect("/plans")

@app.route("/subscription")
@req
@super_only
def subscription():
    clients=conn().execute("SELECT * FROM clients").fetchall(); plans=conn().execute("SELECT * FROM plans").fetchall(); rows=conn().execute("SELECT si.*,c.company_name FROM subscription_invoices si LEFT JOIN clients c ON c.id=si.client_id ORDER BY si.id DESC").fetchall()
    return page("""<section><h2>Offline Subscription</h2><form method="post" action="/subscription/save" class="grid"><select name="client_id">{% for c in clients %}<option value="{{c.id}}">{{c.company_name}}</option>{% endfor %}</select><select name="plan_code">{% for p in plans %}<option value="{{p.plan_code}}">{{p.plan_name}} - ₹{{p.yearly_amount}}</option>{% endfor %}</select><input name="start" type="date" value="{{today}}"><input name="end" type="date"><button>Generate Subscription</button></form></section><section><table><tr><th>No</th><th>Client</th><th>Plan</th><th>Total</th><th>Status</th></tr>{% for r in rows %}<tr><td>{{r.invoice_no}}</td><td>{{r.company_name}}</td><td>{{r.plan_code}}</td><td>₹{{r.total}}</td><td>{{r.status}}</td></tr>{% endfor %}</table></section>""",clients=clients,plans=plans,rows=rows,today=today())
@app.post("/subscription/save")
@req
@super_only
def subscription_save():
    f=request.form; p=conn().execute("SELECT * FROM plans WHERE plan_code=?",(f.get("plan_code"),)).fetchone(); amt=fl(p["yearly_amount"]); gst=amt*fl(p["gst"])/100; total=amt+gst; start=f.get("start") or today(); end=f.get("end") or (datetime.date.fromisoformat(start)+datetime.timedelta(days=365)).isoformat(); no=nextno("subscription_invoices","SUB")
    conn().execute("INSERT INTO subscription_invoices(client_id,invoice_no,invoice_date,plan_code,amount,gst_amount,total,status,subscription_start,subscription_end) VALUES(?,?,?,?,?,?,?,?,?,?)",(f.get("client_id"),no,today(),f.get("plan_code"),amt,gst,total,"Paid",start,end)); conn().execute("UPDATE clients SET plan_code=?,subscription_start=?,subscription_end=? WHERE id=?",(f.get("plan_code"),start,end,f.get("client_id"))); conn().commit(); audit("SUBSCRIPTION_ASSIGN",no); return redirect("/subscription")


@app.route("/client/edit/<int:i>")
@req
@super_only
def client_edit(i):
    r=conn().execute("SELECT * FROM clients WHERE id=?",(i,)).fetchone()
    plans=conn().execute("SELECT * FROM plans WHERE status='Active' ORDER BY id").fetchall()
    return page("""<section><h2>Edit Client - {{r.company_name}}</h2>
<form method="post" action="/client/update/{{r.id}}" enctype="multipart/form-data" class="grid">
<input name="company_name" value="{{r.company_name or ''}}" placeholder="Company Name">
<input name="email" value="{{r.email or ''}}" placeholder="Email">
<input name="user_id" value="{{r.user_id or ''}}" placeholder="User ID">
<input name="password" value="{{r.password or ''}}" placeholder="Password">
<input name="gstin" value="{{r.gstin or ''}}" placeholder="GSTIN">
<input name="pan" value="{{r.pan or ''}}" placeholder="PAN">
<input name="phone" value="{{r.phone or ''}}" placeholder="Phone">
<input name="state" value="{{r.state or ''}}" placeholder="State">
<input name="state_code" value="{{r.state_code or ''}}" placeholder="State Code">
<input name="address" value="{{r.address or ''}}" placeholder="Address">
<input name="bank_name" value="{{r.bank_name or ''}}" placeholder="Bank Name">
<input name="bank_account" value="{{r.bank_account or ''}}" placeholder="Bank Account">
<input name="bank_ifsc" value="{{r.bank_ifsc or ''}}" placeholder="IFSC">
<input name="bank_branch" value="{{r.bank_branch or ''}}" placeholder="Bank Branch">
<input name="payment_terms" value="{{r.payment_terms or ''}}" placeholder="Payment Terms">
<input name="manual_signature_name" value="{{r.manual_signature_name or ''}}" placeholder="Signature Name">
<select name="plan_code">{% for p in plans %}<option value="{{p.plan_code}}" {% if p.plan_code==r.plan_code %}selected{% endif %}>{{p.plan_name}}</option>{% endfor %}</select>
<input name="subscription_start" value="{{r.subscription_start or ''}}" type="date">
<input name="subscription_end" value="{{r.subscription_end or ''}}" type="date">
<select name="status"><option {% if r.status=='Active' %}selected{% endif %}>Active</option><option {% if r.status=='Inactive' %}selected{% endif %}>Inactive</option><option {% if r.status=='Suspended' %}selected{% endif %}>Suspended</option></select>
<select name="footer_enabled"><option value="1" {% if r.footer_enabled==1 %}selected{% endif %}>Footer Enabled</option><option value="0" {% if r.footer_enabled==0 %}selected{% endif %}>Footer Disabled</option></select>
<input name="footer_text" value="{{r.footer_text or ''}}" placeholder="Invoice Footer"><textarea name="terms_conditions" placeholder="Terms & Conditions">{{r.terms_conditions or ''}}</textarea><select name="qr_enabled"><option value="1" {% if r.qr_enabled==1 %}selected{% endif %}>QR Enabled</option><option value="0" {% if r.qr_enabled==0 %}selected{% endif %}>QR Disabled</option></select>
<label>Logo<input type="file" name="logo"></label>
<label>Signature<input type="file" name="signature"></label>
<label>Payment QR<input type="file" name="qr"></label>
<button>Update Client</button>
</form>
{% if r.logo_data %}<p><b>Current Logo:</b><br><img class="logo" src="{{r.logo_data}}"></p>{% endif %}
{% if r.signature_data %}<p><b>Current Signature:</b><br><img class="logo" src="{{r.signature_data}}"></p>{% endif %}
{% if r.qr_data %}<p><b>Current QR:</b><br><img class="logo" src="{{r.qr_data}}"></p>{% endif %}
</section>""",r=r,plans=plans)

@app.post("/client/update/<int:i>")
@req
@super_only
def client_update(i):
    f=request.form
    logo=file_b64("logo")
    sig=file_b64("signature")
    qr=file_b64("qr")
    conn().execute("""UPDATE clients SET company_name=?,email=?,user_id=?,password=?,gstin=?,pan=?,phone=?,state=?,state_code=?,address=?,bank_name=?,bank_account=?,bank_ifsc=?,bank_branch=?,payment_terms=?,manual_signature_name=?,plan_code=?,subscription_start=?,subscription_end=?,status=?,footer_enabled=?,footer_text=? WHERE id=?""",
        (f.get("company_name"),f.get("email"),f.get("user_id"),hash_password(f.get("password")),f.get("gstin"),f.get("pan"),f.get("phone"),f.get("state"),f.get("state_code") or sc(f.get("gstin")),f.get("address"),f.get("bank_name"),f.get("bank_account"),f.get("bank_ifsc"),f.get("bank_branch"),f.get("payment_terms"),f.get("manual_signature_name"),f.get("plan_code"),f.get("subscription_start"),f.get("subscription_end"),f.get("status"),f.get("footer_enabled"),f.get("footer_text"),i))
    if logo: conn().execute("UPDATE clients SET logo_data=? WHERE id=?",(logo,i))
    if sig: conn().execute("UPDATE clients SET signature_data=? WHERE id=?",(sig,i))
    if qr: conn().execute("UPDATE clients SET qr_data=? WHERE id=?",(qr,i))
    conn().commit()
    audit("CLIENT_UPDATE",f"Client updated: {i}")
    return redirect("/clients")

@app.route("/plan/edit/<int:i>")
@req
@super_only
def plan_edit(i):
    r=conn().execute("SELECT * FROM plans WHERE id=?",(i,)).fetchone()
    return page("""<section><h2>Edit Plan - {{r.plan_name}}</h2>
<form method="post" action="/plan/update/{{r.id}}" class="grid">
<input name="plan_code" value="{{r.plan_code}}" placeholder="Plan Code">
<input name="plan_name" value="{{r.plan_name}}" placeholder="Plan Name">
<input name="yearly_amount" value="{{r.yearly_amount}}" placeholder="Yearly Amount">
<input name="gst" value="{{r.gst}}" placeholder="GST">
<input name="branch_limit" value="{{r.branch_limit}}" placeholder="Branch Limit">
<input name="user_limit" value="{{r.user_limit}}" placeholder="User Limit">
<input name="invoice_limit" value="{{r.invoice_limit}}" placeholder="Invoice Limit">
<select name="status"><option {% if r.status=='Active' %}selected{% endif %}>Active</option><option {% if r.status=='Inactive' %}selected{% endif %}>Inactive</option></select>
<button>Update Plan</button>
</form></section>""",r=r)

@app.post("/plan/update/<int:i>")
@req
@super_only
def plan_update(i):
    f=request.form
    conn().execute("UPDATE plans SET plan_code=?,plan_name=?,yearly_amount=?,gst=?,branch_limit=?,user_limit=?,invoice_limit=?,status=? WHERE id=?",
        (f.get("plan_code"),f.get("plan_name"),fl(f.get("yearly_amount")),fl(f.get("gst"),18),f.get("branch_limit"),f.get("user_limit"),f.get("invoice_limit"),f.get("status"),i))
    conn().commit()
    audit("PLAN_UPDATE",f.get("plan_name"))
    return redirect("/plans")


@app.route("/company")
@req
def company():
    r=conn().execute("SELECT * FROM clients WHERE id=?",(cid(),)).fetchone()
    return page("""<section><h2>Company / Invoice Profile</h2><form method="post" action="/company/save" enctype="multipart/form-data" class="grid"><input name="company_name" value="{{r.company_name or ''}}" placeholder="Company"><input name="phone" value="{{r.phone or ''}}" placeholder="Phone"><input name="gstin" value="{{r.gstin or ''}}" placeholder="GSTIN"><input name="pan" value="{{r.pan or ''}}" placeholder="PAN"><input name="state" value="{{r.state or ''}}" placeholder="State"><input name="state_code" value="{{r.state_code or ''}}" placeholder="State Code"><input name="address" value="{{r.address or ''}}" placeholder="Address"><input name="payment_terms" value="{{r.payment_terms or ''}}" placeholder="Payment Terms"><input name="bank_name" value="{{r.bank_name or ''}}" placeholder="Bank Name"><input name="bank_account" value="{{r.bank_account or ''}}" placeholder="Account No"><input name="bank_ifsc" value="{{r.bank_ifsc or ''}}" placeholder="IFSC"><input name="bank_branch" value="{{r.bank_branch or ''}}" placeholder="Bank Branch"><input name="manual_signature_name" value="{{r.manual_signature_name or ''}}" placeholder="Manual Signature Name"><input name="footer_text" value="{{r.footer_text or ''}}" placeholder="Invoice Footer"><textarea name="terms_conditions" placeholder="Terms & Conditions">{{r.terms_conditions or ''}}</textarea><select name="qr_enabled"><option value="1" {% if r.qr_enabled==1 %}selected{% endif %}>QR Enabled</option><option value="0" {% if r.qr_enabled==0 %}selected{% endif %}>QR Disabled</option></select><select name="footer_enabled"><option value="1">Footer Enabled</option><option value="0">Footer Disabled</option></select><label>Logo<input type="file" name="logo"></label><label>Signature<input type="file" name="signature"></label><label>Payment QR<input type="file" name="qr"></label><button>Save Profile</button></form>{% if r.logo_data %}<p>Current Logo:<br><img class="logo" src="{{r.logo_data}}"></p>{% endif %}</section>""",r=r)
@app.post("/company/save")
@req
def company_save():
    c=cid(); f=request.form; logo=file_b64("logo"); sig=file_b64("signature"); qr=file_b64("qr")
    conn().execute("UPDATE clients SET company_name=?,phone=?,gstin=?,pan=?,state=?,state_code=?,address=?,payment_terms=?,bank_name=?,bank_account=?,bank_ifsc=?,bank_branch=?,manual_signature_name=?,footer_text=?,footer_enabled=? WHERE id=?",(f.get("company_name"),f.get("phone"),f.get("gstin"),f.get("pan"),f.get("state"),f.get("state_code") or sc(f.get("gstin")),f.get("address"),f.get("payment_terms"),f.get("bank_name"),f.get("bank_account"),f.get("bank_ifsc"),f.get("bank_branch"),f.get("manual_signature_name"),f.get("footer_text"),f.get("footer_enabled"),c))
    if logo: conn().execute("UPDATE clients SET logo_data=? WHERE id=?",(logo,c))
    if sig: conn().execute("UPDATE clients SET signature_data=? WHERE id=?",(sig,c))
    if qr: conn().execute("UPDATE clients SET qr_data=? WHERE id=?",(qr,c))
    conn().execute("UPDATE clients SET terms_conditions=?, qr_enabled=? WHERE id=?",(f.get("terms_conditions"), f.get("qr_enabled") or 1, c)); conn().commit(); audit("COMPANY_PROFILE_UPDATE","Updated company profile"); return redirect("/company")

@app.route("/security")
@req
def security():
    return page("""<section><h2>Change Password</h2><form method="post" action="/security/change-password" class="grid"><input name="old_password" type="password" placeholder="Old Password"><input name="new_password" type="password" placeholder="New Password"><input name="confirm_password" type="password" placeholder="Confirm Password"><button>Change Password</button></form></section>""")
@app.post("/security/change-password")
@req
def change_password():
    old=request.form.get("old_password"); new=request.form.get("new_password"); conf=request.form.get("confirm_password")
    if new!=conf: raise Exception("New password and confirm password do not match")
    if session.get("login_type")=="superadmin":
        s=settings()
        if not verify_password(s["super_password"], old): raise Exception("Old password is incorrect")
        conn().execute("UPDATE super_settings SET super_password=? WHERE id=1",(hash_password(new),))
    else:
        c=conn().execute("SELECT * FROM clients WHERE id=?",(cid(),)).fetchone()
        if not verify_password(c["password"], old): raise Exception("Old password is incorrect")
        conn().execute("UPDATE clients SET password=? WHERE id=?",(hash_password(new),cid()))
    conn().commit(); audit("PASSWORD_CHANGE","Password changed"); return redirect("/security")

@app.route("/branches")
@req
def branches():
    rows=conn().execute("SELECT * FROM branches WHERE client_id=?",(cid(),)).fetchall()
    return page("""<section><h2>Branches</h2><form method="post" action="/branch/save" class="grid"><input name="branch_code" placeholder="Code"><input name="name" placeholder="Name"><input name="prefix" placeholder="Prefix"><button>Save Branch</button></form></section><section><table><tr><th>Code</th><th>Name</th><th>Prefix</th></tr>{% for r in rows %}<tr><td>{{r.branch_code}}</td><td>{{r.name}}</td><td>{{r.prefix}}</td></tr>{% endfor %}</table></section>""",rows=rows)
@app.post("/branch/save")
@req
def branch_save():
    f=request.form; conn().execute("INSERT INTO branches(client_id,branch_code,name,prefix) VALUES(?,?,?,?)",(cid(),f.get("branch_code"),f.get("name"),f.get("prefix"))); conn().commit(); audit("BRANCH_CREATE",f.get("name")); return redirect("/branches")

@app.route("/masters")
@req
def masters():
    c=cid(); customers=conn().execute("SELECT * FROM customers WHERE client_id=? ORDER BY id DESC",(c,)).fetchall(); products=conn().execute("SELECT * FROM products WHERE client_id=? ORDER BY id DESC",(c,)).fetchall()
    return page("""<section><h2>Customer Master</h2><form method="post" action="/customer/save" class="grid"><input name="name" placeholder="Customer Name" required><input name="gstin" placeholder="GSTIN"><input name="pan" placeholder="PAN"><input name="phone" placeholder="Phone"><input name="email" placeholder="Email"><input name="state" placeholder="State"><input name="state_code" placeholder="State Code"><input name="due_days" value="15"><input name="address" placeholder="Bill To Address"><input name="shipping_name" placeholder="Ship To Name"><input name="shipping_address" placeholder="Ship To Address"><input name="shipping_state" placeholder="Ship To State"><input name="shipping_state_code" placeholder="Ship State Code"><button>Save Customer</button></form></section><section><h2>Product Master</h2><form method="post" action="/product/save" class="grid"><input name="name" placeholder="Product / Service" required><input name="hsn" placeholder="HSN"><input name="price" placeholder="Rate"><input name="gst" placeholder="GST"><input name="unit" value="Nos"><button>Save Product</button></form></section><section><h2>Customers</h2><table><tr><th>Name</th><th>GSTIN</th><th>Phone</th><th>Address</th></tr>{% for r in customers %}<tr><td>{{r.name}}</td><td>{{r.gstin}}</td><td>{{r.phone}}</td><td>{{r.address}}</td></tr>{% endfor %}</table></section><section><h2>Products</h2><table><tr><th>Name</th><th>HSN</th><th>Rate</th><th>GST</th></tr>{% for r in products %}<tr><td>{{r.name}}</td><td>{{r.hsn}}</td><td>₹{{r.price}}</td><td>{{r.gst}}%</td></tr>{% endfor %}</table></section>""",customers=customers,products=products)
@app.post("/customer/save")
@req
def customer_save():
    f=request.form; st=f.get("state_code") or sc(f.get("gstin")); conn().execute("INSERT INTO customers(client_id,name,gstin,pan,phone,email,state,state_code,address,shipping_name,shipping_address,shipping_state,shipping_state_code,due_days) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(cid(),f.get("name"),f.get("gstin"),f.get("pan"),f.get("phone"),f.get("email"),f.get("state"),st,f.get("address"),f.get("shipping_name") or f.get("name"),f.get("shipping_address") or f.get("address"),f.get("shipping_state") or f.get("state"),f.get("shipping_state_code") or st,f.get("due_days") or 15)); conn().commit(); audit("CUSTOMER_CREATE",f.get("name")); return redirect("/masters")
@app.post("/product/save")
@req
def product_save():
    f=request.form; conn().execute("INSERT INTO products(client_id,name,hsn,price,gst,unit) VALUES(?,?,?,?,?,?)",(cid(),f.get("name"),f.get("hsn"),fl(f.get("price")),fl(f.get("gst")),f.get("unit") or "Nos")); conn().commit(); audit("PRODUCT_CREATE",f.get("name")); return redirect("/masters")

@app.route("/roc")
@req
def roc():
    c=cid(); customers=conn().execute("SELECT * FROM customers WHERE client_id=?",(c,)).fetchall(); products=conn().execute("SELECT * FROM products WHERE client_id=?",(c,)).fetchall(); rocs=conn().execute("SELECT * FROM rate_contracts WHERE client_id=? ORDER BY id DESC",(c,)).fetchall()
    return page("""<script>function fillProduct(){const s=document.getElementById('product_id');const o=s.options[s.selectedIndex];document.getElementById('item_name').value=o.dataset.name||'';document.getElementById('hsn').value=o.dataset.hsn||'';document.getElementById('approved_rate').value=o.dataset.price||'';document.getElementById('gst').value=o.dataset.gst||'';document.getElementById('uom').value=o.dataset.unit||'Nos';}</script><section><h2>Rate Contract</h2><form method="post" action="/roc/save" class="grid"><select name="customer_id" required><option value="">Select Customer</option>{% for r in customers %}<option value="{{r.id}}">{{r.name}}</option>{% endfor %}</select><select id="product_id" name="product_id" onchange="fillProduct()"><option value="">Manual / Select Product</option>{% for p in products %}<option value="{{p.id}}" data-name="{{p.name}}" data-hsn="{{p.hsn}}" data-price="{{p.price}}" data-gst="{{p.gst}}" data-unit="{{p.unit}}">{{p.name}}</option>{% endfor %}</select><input id="item_name" name="item_name" placeholder="Item"><input id="hsn" name="hsn" placeholder="HSN"><input id="uom" name="uom" value="Nos"><input id="approved_rate" name="approved_rate" placeholder="Approved Rate"><input id="gst" name="gst" placeholder="GST"><input name="valid_from" type="date"><input name="valid_to" type="date"><input name="remarks" placeholder="Remarks"><button>Save ROC</button></form></section><section><h2>ROC List</h2><table><tr><th>Customer</th><th>Item</th><th>Rate</th><th>GST</th></tr>{% for r in rocs %}<tr><td>{{r.customer_name}}</td><td>{{r.item_name}}</td><td>₹{{r.approved_rate}}</td><td>{{r.gst}}%</td></tr>{% endfor %}</table></section>""",customers=customers,products=products,rocs=rocs)
@app.post("/roc/save")
@req
def roc_save():
    f=request.form; c=cid(); cu=conn().execute("SELECT * FROM customers WHERE id=?",(f.get("customer_id"),)).fetchone(); pr=conn().execute("SELECT * FROM products WHERE id=?",(f.get("product_id"),)).fetchone(); conn().execute("INSERT INTO rate_contracts(client_id,customer_id,product_id,customer_name,item_name,hsn,uom,approved_rate,gst,valid_from,valid_to,status,remarks) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",(c,f.get("customer_id"),f.get("product_id"),cu["name"] if cu else "",f.get("item_name") or (pr["name"] if pr else ""),f.get("hsn") or (pr["hsn"] if pr else ""),f.get("uom") or "Nos",fl(f.get("approved_rate")),fl(f.get("gst")) or (pr["gst"] if pr else 0),f.get("valid_from"),f.get("valid_to"),"Active",f.get("remarks"))); conn().commit(); audit("ROC_CREATE",f.get("item_name")); return redirect("/roc")


@app.get("/api/roc-rate")
@req
def api_roc_rate_v31():
    c = cid()
    customer_id = request.args.get("customer_id")
    product_id = request.args.get("product_id")
    inv_date = request.args.get("invoice_date") or today()
    product = conn().execute("SELECT * FROM products WHERE id=? AND client_id=?", (product_id,c)).fetchone()
    roc = conn().execute("""SELECT * FROM rate_contracts
                            WHERE client_id=? AND customer_id=? AND product_id=? AND status='Active'
                            AND (valid_from IS NULL OR valid_from='' OR valid_from<=?)
                            AND (valid_to IS NULL OR valid_to='' OR valid_to>=?)
                            ORDER BY id DESC LIMIT 1""", (c,customer_id,product_id,inv_date,inv_date)).fetchone()
    if roc:
        return {"found": True, "source":"ROC", "item_name":roc["item_name"], "hsn":roc["hsn"], "uom":roc["uom"], "rate":roc["approved_rate"], "gst":roc["gst"]}
    if product:
        return {"found": False, "source":"Product Master", "item_name":product["name"], "hsn":product["hsn"], "uom":product["unit"], "rate":product["price"], "gst":product["gst"]}
    return {"found": False, "source":"None", "error":"Product not found"}


def apply_roundoff_v34(amount):
    rounded = round(float(amount or 0))
    return rounded, round(rounded - float(amount or 0), 2)

@app.route("/invoices")
@req
def invoices():
    c=cid()
    customers=conn().execute("SELECT * FROM customers WHERE client_id=?",(c,)).fetchall()
    products=conn().execute("SELECT * FROM products WHERE client_id=?",(c,)).fetchall()
    branches=conn().execute("SELECT * FROM branches WHERE client_id=?",(c,)).fetchall()
    inv=conn().execute("SELECT * FROM invoices WHERE client_id=? ORDER BY id DESC",(c,)).fetchall()
    return page("""<script>
function documentTypeChanged(){
 const type=document.getElementById('invoice_type').value;
 const manualOnly = type === 'Quotation';
 for(let i=1;i<=10;i++){
   const btn=document.getElementById('manual_btn_'+i);
   if(btn) btn.style.display=manualOnly?'inline-block':'none';
 }
 document.getElementById('manual_note').innerText=manualOnly?'Manual entry enabled for Quotation.':'Manual entry disabled. Use Product Master / ROC for Invoice and Proforma.';
}
function enableManual(row){
 if(document.getElementById('invoice_type').value!=='Quotation'){ alert('Manual entry is allowed only for Quotation.'); return; }
 document.getElementById('product_id_'+row).value='manual';
 ['item_name_','hsn_','uom_','rate_','gst_','description_'].forEach(p=>{let e=document.getElementById(p+row); if(e) e.readOnly=false;});
 document.getElementById('item_name_'+row).focus();
}
async function fetchRowRate(row){
 const customer=document.getElementById('customer_id').value;
 const product=document.getElementById('product_id_'+row).value;
 const invoiceDate=document.getElementById('invoice_date').value;
 if(product==='manual'){ enableManual(row); return; }
 if(!customer || !product) return;
 const r=await fetch('/api/roc-rate?customer_id='+encodeURIComponent(customer)+'&product_id='+encodeURIComponent(product)+'&invoice_date='+encodeURIComponent(invoiceDate));
 const d=await r.json();
 document.getElementById('item_name_'+row).value=d.item_name||'';
 document.getElementById('hsn_'+row).value=d.hsn||'';
 document.getElementById('uom_'+row).value=d.uom||'Nos';
 document.getElementById('rate_'+row).value=d.rate||0;
 document.getElementById('gst_'+row).value=d.gst||0;
 document.getElementById('description_'+row).value=d.item_name||'';
 document.getElementById('roc_source_'+row).innerText=(d.source||'')+' rate applied';
 calcGrandTotal();
}
function calcGrandTotal(){
 let taxable=0,gstAmt=0,total=0;
 for(let i=1;i<=10;i++){
   let qty=parseFloat((document.getElementById('qty_'+i)||{}).value||0);
   let rate=parseFloat((document.getElementById('rate_'+i)||{}).value||0);
   let gst=parseFloat((document.getElementById('gst_'+i)||{}).value||0);
   let lineTax=qty*rate; let lineGst=lineTax*gst/100; let lineTotal=lineTax+lineGst;
   taxable+=lineTax; gstAmt+=lineGst; total+=lineTotal;
   if(document.getElementById('line_total_'+i)) document.getElementById('line_total_'+i).innerText='₹'+lineTotal.toFixed(2);
 }
 let discountEnabled=document.getElementById('discount_enabled').checked;
 let discount=discountEnabled?parseFloat(document.getElementById('discount_amount').value||0):0;
 let afterDiscount=Math.max(total-discount,0);
 let roundEnabled=document.getElementById('roundoff_enabled').checked;
 let finalTotal=roundEnabled?Math.round(afterDiscount):afterDiscount;
 let roundoff=finalTotal-afterDiscount;
 document.getElementById('grand_total').innerText='Taxable ₹'+taxable.toFixed(2)+' | GST ₹'+gstAmt.toFixed(2)+' | Discount ₹'+discount.toFixed(2)+' | Round Off ₹'+roundoff.toFixed(2)+' | Final ₹'+finalTotal.toFixed(2);
}
function cancelDoc(id,no){
 const reason=prompt('Enter cancellation reason for '+no);
 if(reason && reason.trim()) window.location='/invoice/cancel/'+id+'?reason='+encodeURIComponent(reason);
}
window.addEventListener('load',documentTypeChanged);
</script>
<section><h2>Create Multi-Item Invoice / Proforma / Quotation</h2>
<p id="manual_note" class="small"></p>
<form method="post" action="/invoice/save">
<div class="grid">
<select id="invoice_type" name="invoice_type" onchange="documentTypeChanged()"><option>Tax Invoice</option><option>Proforma Invoice</option><option>Quotation</option><option>Delivery Challan</option></select>
<select name="branch_id">{% for b in branches %}<option value="{{b.id}}">{{b.name}}</option>{% endfor %}</select>
<input name="invoice_no" placeholder="Auto if blank">
<input id="invoice_date" name="invoice_date" type="date" value="{{today}}">
<input name="due_date" type="date">
<select id="customer_id" name="customer_id" required><option value="">Select Customer</option>{% for r in customers %}<option value="{{r.id}}">{{r.name}}</option>{% endfor %}</select>
<input name="description" placeholder="Document Description / Subject">
<label><input type="checkbox" id="discount_enabled" name="discount_enabled" value="1" onchange="calcGrandTotal()"> Enable Discount</label>
<input id="discount_amount" name="discount_amount" placeholder="Discount Amount" value="0" oninput="calcGrandTotal()">
<label><input type="checkbox" id="roundoff_enabled" name="roundoff_enabled" value="1" checked onchange="calcGrandTotal()"> Enable Round Off</label><label><input type="checkbox" name="delivery_challan_enabled" value="1"> Enable Delivery Challan Reference</label>
</div>
<table>
<tr><th>#</th><th>Product</th><th>Item</th><th>Description</th><th>HSN</th><th>UOM</th><th>Qty</th><th>Rate</th><th>GST %</th><th>Line Total</th></tr>
{% for n in range(1,11) %}
<tr>
<td>{{n}}</td>
<td><select id="product_id_{{n}}" name="product_id_{{n}}" onchange="fetchRowRate({{n}})"><option value="">Select Product</option><option value="manual">Manual Entry</option>{% for p in products %}<option value="{{p.id}}">{{p.name}}</option>{% endfor %}</select><br><button type="button" id="manual_btn_{{n}}" class="gray" onclick="enableManual({{n}})" style="display:none">Manual</button><p id="roc_source_{{n}}" class="small"></p></td>
<td><input id="item_name_{{n}}" name="item_name_{{n}}" readonly></td>
<td><input id="description_{{n}}" name="description_{{n}}" placeholder="Description"></td>
<td><input id="hsn_{{n}}" name="hsn_{{n}}" readonly></td>
<td><input id="uom_{{n}}" name="uom_{{n}}" readonly></td>
<td><input id="qty_{{n}}" name="qty_{{n}}" value="{% if n==1 %}1{% endif %}" oninput="calcGrandTotal()"></td>
<td><input id="rate_{{n}}" name="rate_{{n}}" oninput="calcGrandTotal()"></td>
<td><input id="gst_{{n}}" name="gst_{{n}}" oninput="calcGrandTotal()"></td>
<td><b id="line_total_{{n}}">₹0.00</b></td>
</tr>
{% endfor %}
</table>
<p id="grand_total" class="ok"></p>
<button>Save Document</button>
</form></section>
<section><h2>Invoices / Quotations / Proforma</h2>
<table><tr><th>No</th><th>Type</th><th>Date</th><th>Customer</th><th>Total</th><th>Status</th><th>Action</th></tr>
{% for i in inv %}
<tr><td>{{i.invoice_no}}</td><td>{{i.invoice_type}}</td><td>{{i.invoice_date}}</td><td>{{i.customer_name}}</td><td>₹{{i.final_total if i.final_total else i.total}}</td><td>{{i.status}}</td>
<td><a class="btn" href="/invoice/{{i.id}}" target="_blank">Print/PDF</a> <a class="btn gray" href="/send/email/{{i.id}}">Email</a> <a class="btn warn" href="/send/whatsapp/{{i.id}}">WhatsApp</a> {% if i.delivery_challan_enabled %}<a class="btn" href="/delivery-challan/{{i.id}}" target="_blank">Delivery Challan</a>{% endif %} {% if i.invoice_type=='Quotation' and i.status!='Cancelled' and (i.quotation_status=='Draft' or not i.quotation_status) %}<a class="btn" href="/quotation/approve/{{i.id}}">Approve Quotation</a>{% endif %} {% if i.invoice_type=='Quotation' and (i.quotation_status=='Approved' or i.status=='Approved') %}<a class="btn" href="/quotation/convert/{{i.id}}">Create Invoice</a>{% endif %} {% if i.invoice_type=='Proforma Invoice' and i.status!='Cancelled' and (i.proforma_status=='Draft' or not i.proforma_status) %}<a class="btn" href="/proforma/approve/{{i.id}}">Approve Proforma</a>{% endif %} {% if i.invoice_type=='Proforma Invoice' and (i.proforma_status=='Approved' or i.status=='Approved') %}<a class="btn" href="/proforma/convert/{{i.id}}">Create Invoice</a>{% endif %} {% if i.status!='Cancelled' %}<button class="danger" type="button" onclick="cancelDoc({{i.id}},'{{i.invoice_no}}')">Cancel</button> {% if i.invoice_type=='Tax Invoice' %}<a class="btn danger" href="/credit-note/create/{{i.id}}">Credit Note</a>{% endif %}{% endif %}</td></tr>
{% endfor %}
</table></section>""",customers=customers,products=products,branches=branches,inv=inv,today=today())

@app.post("/invoice/save")
@req
def invoice_save():
    c=cid()
    f=request.form
    doc_type=f.get("invoice_type")
    cu=conn().execute("SELECT * FROM customers WHERE id=? AND client_id=?",(f.get("customer_id"),c)).fetchone()
    br=conn().execute("SELECT * FROM branches WHERE id=? AND client_id=?",(f.get("branch_id"),c)).fetchone()
    if not cu or not br:
        raise Exception("Customer or Branch missing")

    items=[]; taxable=0; gstamt=0; total=0
    for n in range(1,11):
        product_id=f.get(f"product_id_{n}")
        item_name=f.get(f"item_name_{n}")
        if not product_id and not item_name:
            continue
        if product_id=="manual" and doc_type!="Quotation":
            continue
        pr=None
        if product_id and product_id!="manual":
            pr=conn().execute("SELECT * FROM products WHERE id=? AND client_id=?",(product_id,c)).fetchone()
        qty=fl(f.get(f"qty_{n}"),0); rate=fl(f.get(f"rate_{n}"),0); gst=fl(f.get(f"gst_{n}"),0)
        if qty<=0:
            continue
        line_tax=qty*rate; line_gst=line_tax*gst/100; line_total=line_tax+line_gst
        taxable+=line_tax; gstamt+=line_gst; total+=line_total
        items.append({"product_id":product_id,"name":item_name or (pr["name"] if pr else ""),"description":f.get(f"description_{n}") or "","hsn":f.get(f"hsn_{n}") or (pr["hsn"] if pr else ""),"uom":f.get(f"uom_{n}") or (pr["unit"] if pr else "Nos"),"qty":qty,"rate":rate,"gst":gst,"taxable":line_tax,"gst_amount":line_gst,"total":line_total})
    if not items:
        raise Exception("Please select at least one product line item")

    discount_enabled=1 if f.get("discount_enabled")=="1" else 0
    discount_amount=fl(f.get("discount_amount"),0) if discount_enabled else 0
    after_discount=max(total-discount_amount,0)
    roundoff_enabled=1 if f.get("roundoff_enabled")=="1" else 0
    final_total, roundoff_amount = apply_roundoff_v34(after_discount) if roundoff_enabled else (after_discount,0)

    no=f.get("invoice_no") or f"{br['prefix']}/{datetime.date.today().year}-{str(conn().execute('SELECT COUNT(*) c FROM invoices WHERE client_id=?',(c,)).fetchone()['c']+1).zfill(3)}"
    invdate=f.get("invoice_date") or today()
    due=f.get("due_date") or invdate
    data={"description":f.get("description") or "","customer_name":cu["name"],"customer_gstin":cu["gstin"],"customer_pan":cu["pan"],"customer_phone":cu["phone"],"customer_email":cu["email"],"bill_to_address":cu["address"],"ship_to_name":cu["shipping_name"] or cu["name"],"ship_to_address":cu["shipping_address"] or cu["address"],"items":items,"discount_enabled":discount_enabled,"discount_amount":discount_amount,"roundoff_enabled":roundoff_enabled,"roundoff_amount":roundoff_amount,"final_total":final_total}
    conn().execute("""INSERT INTO invoices(client_id,branch_id,invoice_type,invoice_no,invoice_date,due_date,customer_id,customer_name,taxable,gst_amount,total,status,invoice_json,description,discount_enabled,discount_amount,roundoff_enabled,roundoff_amount,final_total)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (c,br["id"],doc_type,no,invdate,due,cu["id"],cu["name"],taxable,gstamt,total,"Unpaid",json.dumps(data),f.get("description"),discount_enabled,discount_amount,roundoff_enabled,roundoff_amount,final_total))
    new_id=conn().execute("SELECT last_insert_rowid() id").fetchone()["id"]
    quotation_status = "Draft"
    proforma_status = "Draft"
    if doc_type=="Quotation":
        quotation_status = "Draft"
    if doc_type=="Proforma Invoice":
        proforma_status = "Draft"
    dc_enabled = 1 if f.get("delivery_challan_enabled")=="1" else 0
    dc_no = ("DC-" + no.replace("/","-")) if dc_enabled else ""
    conn().execute("UPDATE invoices SET quotation_status=?, proforma_status=?, delivery_challan_enabled=?, delivery_challan_no=? WHERE id=?",(quotation_status,proforma_status,dc_enabled,dc_no,new_id))
    conn().commit()
    audit("DOCUMENT_CREATE", no)
    return redirect("/invoices")

@app.route("/invoice/cancel/<int:i>")
@req
def invoice_cancel(i):
    reason=request.args.get("reason","Cancelled by user")
    inv=conn().execute("SELECT * FROM invoices WHERE id=?",(i,)).fetchone()
    if not inv:
        raise Exception("Document not found")
    if session.get("login_type")!="superadmin" and inv["client_id"]!=cid():
        raise Exception("Permission denied")
    conn().execute("UPDATE invoices SET status='Cancelled', cancel_reason=? WHERE id=?",(reason,i))
    conn().commit()
    audit("DOCUMENT_CANCEL", f"{inv['invoice_no']} | {reason}")
    return redirect("/invoices")


@app.route("/quotation/approve/<int:i>")
@req
def quotation_approve(i):
    q=conn().execute("SELECT * FROM invoices WHERE id=?",(i,)).fetchone()
    if not q:
        raise Exception("Quotation not found")
    if q["invoice_type"]!="Quotation":
        raise Exception("Only quotation can be approved")
    conn().execute("UPDATE invoices SET quotation_status='Approved', status='Approved' WHERE id=?",(i,))
    conn().commit()
    audit("QUOTATION_APPROVE", q["invoice_no"])
    return redirect("/invoices")

@app.route("/quotation/convert/<int:i>")
@req
def quotation_convert(i):
    q=conn().execute("SELECT * FROM invoices WHERE id=?",(i,)).fetchone()
    if not q:
        raise Exception("Quotation not found")
    if q["invoice_type"]!="Quotation":
        raise Exception("Only quotation can be converted")
    if q["quotation_status"]!="Approved" and q["status"]!="Approved":
        raise Exception("Quotation must be approved before invoice creation")
    br=conn().execute("SELECT * FROM branches WHERE id=?",(q["branch_id"],)).fetchone()
    no=f"{br['prefix']}/{datetime.date.today().year}-{str(conn().execute('SELECT COUNT(*) c FROM invoices WHERE client_id=? AND invoice_type!=?',(q['client_id'],'Quotation')).fetchone()['c']+1).zfill(3)}"
    conn().execute("""INSERT INTO invoices(client_id,branch_id,invoice_type,invoice_no,invoice_date,due_date,customer_id,customer_name,taxable,gst_amount,total,status,invoice_json,description,discount_enabled,discount_amount,roundoff_enabled,roundoff_amount,final_total,converted_from_id)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (q["client_id"],q["branch_id"],"Tax Invoice",no,today(),today(),q["customer_id"],q["customer_name"],q["taxable"],q["gst_amount"],q["total"],"Unpaid",q["invoice_json"],q["description"],q["discount_enabled"],q["discount_amount"],q["roundoff_enabled"],q["roundoff_amount"],q["final_total"],q["id"]))
    inv_id=conn().execute("SELECT last_insert_rowid() id").fetchone()["id"]
    conn().execute("UPDATE invoices SET quotation_status='Converted', converted_invoice_id=? WHERE id=?",(inv_id,i))
    conn().commit()
    audit("QUOTATION_CONVERT_TO_INVOICE", f"{q['invoice_no']} -> {no}")
    return redirect("/invoices")

@app.route("/delivery-challan/<int:i>")
@req
def delivery_challan_print(i):
    inv=conn().execute("SELECT * FROM invoices WHERE id=?",(i,)).fetchone()
    client=conn().execute("SELECT * FROM clients WHERE id=?",(inv["client_id"],)).fetchone()
    data=json.loads(inv["invoice_json"] or "{}")
    if "items" not in data: data["items"]=[]
    return render_template_string("""<!DOCTYPE html><html><head><title>{{inv.delivery_challan_no or inv.invoice_no}}</title>"""+CSS+"""<style>.invoice-page{background:white;max-width:1000px;margin:20px auto;padding:30px;border-radius:14px;border:1px solid #cbd5e1}.inv-head{display:flex;justify-content:space-between;border-bottom:3px solid #123b63;padding-bottom:16px}.box{border:1px solid #cbd5e1;border-radius:12px;padding:14px;background:#f8fafc}@media print{.toolbar{display:none}.invoice-page{border:0;margin:0}}</style></head><body><div class="toolbar" style="text-align:right;padding:10px"><button onclick="window.print()">Print / Save PDF</button></div><div class="invoice-page"><div class="inv-head"><div>{% if client.logo_data %}<img class="logo" src="{{client.logo_data}}">{% endif %}<h1>{{client.company_name}}</h1><p>{{client.address or '-'}}</p></div><div><h1>Delivery Challan</h1><p><b>DC No:</b> {{inv.delivery_challan_no or inv.invoice_no}}</p><p><b>Date:</b> {{inv.invoice_date}}</p><p><b>Reference:</b> {{inv.invoice_no}}</p></div></div><div class="box" style="margin-top:15px"><h3>Deliver To</h3><b>{{data.ship_to_name or data.customer_name}}</b><p>{{data.ship_to_address or data.bill_to_address}}</p></div><table><tr><th>#</th><th>Item</th><th>Description</th><th>HSN/SAC</th><th>UOM</th><th>Qty</th></tr>{% for it in data["items"] %}<tr><td>{{loop.index}}</td><td>{{it.name}}</td><td>{{it.description if it.description is defined else ""}}</td><td>{{it.hsn}}</td><td>{{it.uom if it.uom is defined else 'Nos'}}</td><td>{{it.qty}}</td></tr>{% endfor %}</table><div class="box" style="margin-top:15px"><b>Note:</b> This is a delivery challan and not a tax invoice.</div></div></body></html>""",inv=inv,client=client,data=data)


@app.route("/proforma/approve/<int:i>")
@req
def proforma_approve(i):
    p=conn().execute("SELECT * FROM invoices WHERE id=?",(i,)).fetchone()
    if not p:
        raise Exception("Proforma not found")
    if p["invoice_type"]!="Proforma Invoice":
        raise Exception("Only Proforma Invoice can be approved")
    conn().execute("UPDATE invoices SET proforma_status='Approved', status='Approved' WHERE id=?",(i,))
    conn().commit()
    audit("PROFORMA_APPROVE", p["invoice_no"])
    return redirect("/invoices")

@app.route("/proforma/convert/<int:i>")
@req
def proforma_convert(i):
    p=conn().execute("SELECT * FROM invoices WHERE id=?",(i,)).fetchone()
    if not p:
        raise Exception("Proforma not found")
    if p["invoice_type"]!="Proforma Invoice":
        raise Exception("Only Proforma Invoice can be converted")
    if p["proforma_status"]!="Approved" and p["status"]!="Approved":
        raise Exception("Proforma must be approved before invoice creation")
    br=conn().execute("SELECT * FROM branches WHERE id=?",(p["branch_id"],)).fetchone()
    no=f"{br['prefix']}/{datetime.date.today().year}-{str(conn().execute('SELECT COUNT(*) c FROM invoices WHERE client_id=? AND invoice_type=?',(p['client_id'],'Tax Invoice')).fetchone()['c']+1).zfill(3)}"
    conn().execute("""INSERT INTO invoices(client_id,branch_id,invoice_type,invoice_no,invoice_date,due_date,customer_id,customer_name,taxable,gst_amount,total,status,invoice_json,description,discount_enabled,discount_amount,roundoff_enabled,roundoff_amount,final_total,converted_from_id)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (p["client_id"],p["branch_id"],"Tax Invoice",no,today(),today(),p["customer_id"],p["customer_name"],p["taxable"],p["gst_amount"],p["total"],"Unpaid",p["invoice_json"],p["description"],p["discount_enabled"],p["discount_amount"],p["roundoff_enabled"],p["roundoff_amount"],p["final_total"],p["id"]))
    inv_id=conn().execute("SELECT last_insert_rowid() id").fetchone()["id"]
    conn().execute("UPDATE invoices SET proforma_status='Converted', converted_proforma_invoice_id=? WHERE id=?",(inv_id,i))
    conn().commit()
    audit("PROFORMA_CONVERT_TO_INVOICE", f"{p['invoice_no']} -> {no}")
    return redirect("/invoices")


@app.route("/invoice/<int:i>")
@req
def invoice_view(i):
    inv=conn().execute("SELECT * FROM invoices WHERE id=?",(i,)).fetchone()
    client=conn().execute("SELECT * FROM clients WHERE id=?",(inv["client_id"],)).fetchone()
    data=json.loads(inv["invoice_json"] or "{}")
    if "items" not in data: data["items"]=[]
    return render_template_string("""<!DOCTYPE html><html><head><title>{{inv.invoice_no}}</title>"""+CSS+"""<style>
.invoice-page{background:white;max-width:1000px;margin:20px auto;padding:30px;border-radius:14px;border:1px solid #cbd5e1}
.inv-head{display:flex;justify-content:space-between;gap:20px;border-bottom:3px solid #123b63;padding-bottom:16px}
.inv-title{text-align:right}.box{border:1px solid #cbd5e1;border-radius:12px;padding:14px;background:#f8fafc}.right{text-align:right}.terms{white-space:pre-line;font-size:13px;line-height:1.5}
@media print{.toolbar{display:none}.invoice-page{border:0;margin:0}}
</style></head><body><div class="toolbar" style="text-align:right;padding:10px"><button onclick="window.print()">Print / Save PDF</button></div>
<div class="invoice-page"><div class="inv-head"><div>{% if client.logo_data %}<img class="logo" src="{{client.logo_data}}">{% endif %}<h1>{{client.company_name}}</h1><p>{{client.address or '-'}}</p><p><b>GSTIN:</b> {{client.gstin or '-'}} | <b>PAN:</b> {{client.pan or '-'}}</p><p><b>Phone:</b> {{client.phone or '-'}}</p></div><div class="inv-title"><h1>{{inv.invoice_type}}</h1><p><b>No:</b> {{inv.invoice_no}}</p><p><b>Date:</b> {{inv.invoice_date}}</p><p><b>Due Date:</b> {{inv.due_date}}</p><p><b>Status:</b> {{inv.status}}</p>{% if inv.invoice_type=="Proforma Invoice" %}<p><b>Proforma Status:</b> {{inv.proforma_status or "Draft"}}</p>{% endif %}{% if inv.status=="Cancelled" %}<p><b>Cancel Reason:</b> {{inv.cancel_reason or "-"}}</p>{% endif %}</div></div>{% if data.description %}<div class="box" style="margin-top:12px"><b>Description:</b> {{data.description}}</div>{% endif %}
<div class="grid" style="grid-template-columns:1fr 1fr;margin-top:18px"><div class="box"><h3>Bill To</h3><b>{{data.customer_name}}</b><p>{{data.bill_to_address}}</p><p><b>GSTIN:</b> {{data.customer_gstin or '-'}}</p></div><div class="box"><h3>Ship To</h3><b>{{data.ship_to_name or data.customer_name}}</b><p>{{data.ship_to_address or data.bill_to_address}}</p></div></div>
<table><tr><th>#</th><th>Item</th><th>Description</th><th>HSN/SAC</th><th>UOM</th><th>Qty</th><th>Rate</th><th>GST</th><th>Taxable</th><th>Total</th></tr>{% for it in data["items"] %}<tr><td>{{loop.index}}</td><td>{{it.name}}</td><td>{{it.description if it.description is defined else ""}}</td><td>{{it.hsn}}</td><td>{{it.uom if it.uom is defined else 'Nos'}}</td><td>{{it.qty}}</td><td>₹{{it.rate}}</td><td>{{it.gst}}%</td><td>₹{{it.taxable}}</td><td>₹{{it.total}}</td></tr>{% endfor %}</table>
<div class="grid" style="grid-template-columns:1fr 1fr;margin-top:15px"><div class="box"><h3>Bank / Payment Details</h3><p><b>Bank:</b> {{client.bank_name or '-'}}</p><p><b>A/c No:</b> {{client.bank_account or '-'}}</p><p><b>IFSC:</b> {{client.bank_ifsc or '-'}}</p><p><b>Payment Terms:</b> {{client.payment_terms or 'Payment should be processed through UPI / NEFT / Cash.'}}</p>{% if client.qr_enabled and client.qr_data %}<h3>Scan & Pay</h3><img class="logo" src="{{client.qr_data}}">{% endif %}</div><div><table><tr><th>Taxable</th><td class="right">₹{{inv.taxable}}</td></tr><tr><th>GST</th><td class="right">₹{{inv.gst_amount}}</td></tr><tr><th>Sub Total</th><td class="right">₹{{inv.total}}</td></tr><tr><th>Discount</th><td class="right">₹{{inv.discount_amount if inv.discount_amount else 0}}</td></tr><tr><th>Round Off</th><td class="right">₹{{inv.roundoff_amount if inv.roundoff_amount else 0}}</td></tr><tr><th>Final Payable</th><td class="right"><b>₹{{inv.final_total if inv.final_total else inv.total}}</b></td></tr></table><div class="right">{% if client.signature_data %}<img class="logo" src="{{client.signature_data}}">{% endif %}<p>{{client.manual_signature_name or 'Authorised Signatory'}}</p></div></div></div>
<div class="box" style="margin-top:15px"><h3>Terms & Conditions</h3><div class="terms">{{client.terms_conditions or 'Payment due on or before due date. Payment accepted via UPI / NEFT / Cash.'}}</div></div>{% if client.footer_enabled %}<p class="note">{{client.footer_text}}</p>{% endif %}</div></body></html>""", inv=inv, client=client, data=data)



def communication_log(client_id, doc_type, doc_no, customer_name, channel, recipient, status, message):
    try:
        conn().execute("""INSERT INTO communication_logs(client_id,document_type,document_no,customer_name,channel,recipient,status,message,created_at)
                          VALUES(?,?,?,?,?,?,?,?,?)""",
                       (client_id,doc_type,doc_no,customer_name,channel,recipient,status,message,datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        conn().commit()
    except Exception:
        pass

def invoice_public_text(inv):
    return f"{inv['invoice_type']} {inv['invoice_no']} dated {inv['invoice_date']} amount Rs.{inv['total']} is ready. Payment due date: {inv['due_date']}."

@app.route("/communication")
@req
def communication_page_v32():
    c = cid()
    client = conn().execute("SELECT * FROM clients WHERE id=?", (c,)).fetchone()
    logs = conn().execute("SELECT * FROM communication_logs WHERE client_id=? ORDER BY id DESC LIMIT 100", (c,)).fetchall()
    return page("""<section><h2>Communication Settings</h2>
<form method="post" action="/communication/save" class="grid">
<input name="email_host" value="{{client.email_host or ''}}" placeholder="SMTP Host e.g. smtp.gmail.com">
<input name="email_port" value="{{client.email_port or '587'}}" placeholder="SMTP Port">
<input name="email_user" value="{{client.email_user or ''}}" placeholder="SMTP Email/User">
<input name="email_password" value="{{client.email_password or ''}}" placeholder="SMTP Password / App Password">
<input name="whatsapp_api_url" value="{{client.whatsapp_api_url or ''}}" placeholder="WhatsApp Cloud/Twilio API URL">
<input name="whatsapp_token" value="{{client.whatsapp_token or ''}}" placeholder="WhatsApp Bearer Token">
<button>Save Communication Settings</button>
</form>
<p class="small"><b>Email:</b> Use Gmail App Password, Zoho SMTP, Outlook SMTP or SendGrid SMTP.</p>
<p class="small"><b>WhatsApp:</b> Configure Meta WhatsApp Cloud API or Twilio WhatsApp API. If not configured, system will open WhatsApp Web share link.</p>
</section>
<section><h2>Communication Logs</h2><table><tr><th>Time</th><th>Document</th><th>Customer</th><th>Channel</th><th>Recipient</th><th>Status</th><th>Message</th></tr>
{% for l in logs %}<tr><td>{{l.created_at}}</td><td>{{l.document_type}} {{l.document_no}}</td><td>{{l.customer_name}}</td><td>{{l.channel}}</td><td>{{l.recipient}}</td><td>{{l.status}}</td><td>{{l.message}}</td></tr>{% endfor %}
</table></section>""", client=client, logs=logs)

@app.post("/communication/save")
@req
def communication_save_v32():
    c = cid()
    f = request.form
    conn().execute("UPDATE clients SET email_host=?,email_port=?,email_user=?,email_password=?,whatsapp_api_url=?,whatsapp_token=? WHERE id=?",
                   (f.get("email_host"),f.get("email_port"),f.get("email_user"),f.get("email_password"),f.get("whatsapp_api_url"),f.get("whatsapp_token"),c))
    conn().commit()
    audit("COMMUNICATION_SETTINGS_UPDATE","Communication settings updated")
    return redirect("/communication")

@app.route("/send/email/<int:i>", methods=["GET","POST"], endpoint="send_email_invoice")
@req
def send_email_invoice_v32(i):
    inv = conn().execute("SELECT * FROM invoices WHERE id=?", (i,)).fetchone()
    client = conn().execute("SELECT * FROM clients WHERE id=?", (inv["client_id"],)).fetchone()
    data = json.loads(inv["invoice_json"] or "{}")
    recipient = request.form.get("recipient") if request.method == "POST" else (data.get("customer_email") or "")
    subject = request.form.get("subject") if request.method == "POST" else f"{inv['invoice_type']} {inv['invoice_no']} from {client['company_name']}"
    body = request.form.get("body") if request.method == "POST" else invoice_public_text(inv) + "\\n\\nRegards,\\n" + (client["company_name"] or "")
    if request.method == "GET":
        return page("""<section><h2>Send by Email</h2><form method="post" class="grid">
<input name="recipient" value="{{recipient}}" placeholder="Customer Email">
<input name="subject" value="{{subject}}" placeholder="Subject">
<textarea name="body">{{body}}</textarea>
<button>Send Email</button>
</form><p><a class="btn" href="/invoice/{{inv.id}}" target="_blank">Preview Invoice</a></p></section>""", inv=inv, recipient=recipient, subject=subject, body=body)
    if not client["email_host"] or not client["email_user"] or not client["email_password"]:
        communication_log(inv["client_id"], inv["invoice_type"], inv["invoice_no"], inv["customer_name"], "Email", recipient, "Not Configured", "SMTP details missing")
        return page("""<section><h2>Email Not Configured</h2><p>Please configure SMTP details in Communication Settings.</p><a class="btn" href="/communication">Open Communication Settings</a></section>""")
    try:
        msg = MIMEMultipart()
        msg["From"] = client["email_user"]
        msg["To"] = recipient
        msg["Subject"] = subject
        msg.attach(MIMEText(body + "\\n\\nInvoice Link: " + request.host_url.rstrip("/") + "/invoice/" + str(inv["id"]), "plain"))
        server = smtplib.SMTP(client["email_host"], int(client["email_port"] or 587), timeout=20)
        server.starttls()
        server.login(client["email_user"], client["email_password"])
        server.sendmail(client["email_user"], [recipient], msg.as_string())
        server.quit()
        communication_log(inv["client_id"], inv["invoice_type"], inv["invoice_no"], inv["customer_name"], "Email", recipient, "Sent", subject)
        return page("""<section><h2>Email Sent Successfully</h2><p>Invoice {{inv.invoice_no}} sent to {{recipient}}</p><a class="btn" href="/invoices">Back</a></section>""", inv=inv, recipient=recipient)
    except Exception as e:
        communication_log(inv["client_id"], inv["invoice_type"], inv["invoice_no"], inv["customer_name"], "Email", recipient, "Failed", str(e))
        return page("""<section><h2>Email Failed</h2><p class="err">{{error}}</p><a class="btn" href="/communication">Check Settings</a></section>""", error=str(e))

@app.route("/send/whatsapp/<int:i>", methods=["GET","POST"], endpoint="send_whatsapp_invoice")
@req
def send_whatsapp_invoice_v32(i):
    inv = conn().execute("SELECT * FROM invoices WHERE id=?", (i,)).fetchone()
    client = conn().execute("SELECT * FROM clients WHERE id=?", (inv["client_id"],)).fetchone()
    data = json.loads(inv["invoice_json"] or "{}")
    phone = request.form.get("phone") if request.method == "POST" else (data.get("customer_phone") or "")
    message = request.form.get("message") if request.method == "POST" else invoice_public_text(inv) + "\\nInvoice Link: " + request.host_url.rstrip("/") + "/invoice/" + str(inv["id"])
    if request.method == "GET":
        encoded = urllib.parse.quote(message)
        return page("""<section><h2>Send by WhatsApp</h2><form method="post" class="grid">
<input name="phone" value="{{phone}}" placeholder="Customer WhatsApp Number with country code">
<textarea name="message">{{message}}</textarea>
<button>Send / Log WhatsApp</button>
</form>
<p><a class="btn" target="_blank" href="https://wa.me/{{phone}}?text={{encoded}}">Open WhatsApp Web</a></p>
<p class="small">If API is not configured, use WhatsApp Web button. If API is configured, POST will call your configured endpoint.</p>
</section>""", phone=phone, message=message, encoded=encoded)
    if not client["whatsapp_api_url"]:
        communication_log(inv["client_id"], inv["invoice_type"], inv["invoice_no"], inv["customer_name"], "WhatsApp", phone, "Web Link", "WhatsApp API missing. Use wa.me link.")
        return redirect("https://wa.me/" + phone + "?text=" + urllib.parse.quote(message))
    try:
        payload = json.dumps({"to": phone, "message": message, "invoice_no": inv["invoice_no"]}).encode("utf-8")
        req_obj = urllib.request.Request(client["whatsapp_api_url"], data=payload, headers={"Content-Type":"application/json","Authorization":"Bearer " + (client["whatsapp_token"] or "")})
        with urllib.request.urlopen(req_obj, timeout=20) as resp:
            result = resp.read().decode("utf-8")
        communication_log(inv["client_id"], inv["invoice_type"], inv["invoice_no"], inv["customer_name"], "WhatsApp", phone, "Sent/API", result[:200])
        return page("""<section><h2>WhatsApp API Sent</h2><p>Invoice {{inv.invoice_no}} sent to {{phone}}</p><a class="btn" href="/invoices">Back</a></section>""", inv=inv, phone=phone)
    except Exception as e:
        communication_log(inv["client_id"], inv["invoice_type"], inv["invoice_no"], inv["customer_name"], "WhatsApp", phone, "Failed", str(e))
        return page("""<section><h2>WhatsApp Failed</h2><p class="err">{{error}}</p><a class="btn" href="/communication">Check Settings</a></section>""", error=str(e))

@app.route("/receipts")
@req
def receipts():
    c=cid(); inv=conn().execute("SELECT * FROM invoices WHERE client_id=? ORDER BY id DESC",(c,)).fetchall(); rec=conn().execute("SELECT r.*,i.invoice_no FROM receipts r LEFT JOIN invoices i ON i.id=r.invoice_id WHERE r.client_id=? ORDER BY r.id DESC",(c,)).fetchall()
    return page("""<section><h2>Receipts</h2><form method="post" action="/receipt/save" class="grid"><select name="invoice_id">{% for i in inv %}<option value="{{i.id}}">{{i.invoice_no}} - {{i.customer_name}} - ₹{{i.total}}</option>{% endfor %}</select><input name="amount" placeholder="Amount"><input name="payment_mode" placeholder="Cash/UPI/Bank"><input name="payment_ref" placeholder="Payment Ref"><button>Save Receipt</button></form></section><section><table><tr><th>Receipt</th><th>Invoice</th><th>Amount</th><th>Mode</th></tr>{% for r in rec %}<tr><td>{{r.receipt_no}}</td><td>{{r.invoice_no}}</td><td>₹{{r.amount}}</td><td>{{r.payment_mode}}</td></tr>{% endfor %}</table></section>""",inv=inv,rec=rec)
@app.post("/receipt/save")
@req
def receipt_save():
    c=cid(); f=request.form; no=nextno("receipts","REC",c); conn().execute("INSERT INTO receipts(client_id,invoice_id,receipt_no,receipt_date,amount,payment_mode,payment_ref,remarks) VALUES(?,?,?,?,?,?,?,?)",(c,f.get("invoice_id"),no,today(),fl(f.get("amount")),f.get("payment_mode"),f.get("payment_ref"),"")); conn().execute("UPDATE invoices SET status='Paid' WHERE id=?",(f.get("invoice_id"),)); conn().commit(); audit("RECEIPT_CREATE",no); return redirect("/receipts")


@app.route("/document-register")
@req
def document_register():
    c=cid()
    rows=conn().execute("SELECT * FROM invoices WHERE client_id=? ORDER BY id DESC",(c,)).fetchall()
    return page("""<section><h2>Document Register</h2><p class="small">This register shows all Tax Invoice, Quotation, Proforma and Delivery Challan records.</p>
<table><tr><th>No</th><th>Type</th><th>Date</th><th>Customer</th><th>Total</th><th>Status</th><th>Quotation Status</th><th>Proforma Status</th><th>Action</th></tr>
{% for i in rows %}
<tr><td>{{i.invoice_no}}</td><td>{{i.invoice_type}}</td><td>{{i.invoice_date}}</td><td>{{i.customer_name}}</td><td>₹{{i.final_total if i.final_total else i.total}}</td><td>{{i.status}}</td><td>{{i.quotation_status if i.quotation_status is defined else '-'}}</td><td>{{i.proforma_status if i.proforma_status is defined else '-'}}</td><td><a class="btn" href="/invoice/{{i.id}}" target="_blank">Open</a></td></tr>
{% endfor %}
</table></section>""", rows=rows)

@app.route("/ledger")
@req
def ledger():
    c=cid(); inv=conn().execute("SELECT * FROM invoices WHERE client_id=? AND invoice_type NOT IN ('Quotation','Proforma Invoice','Delivery Challan') ORDER BY id DESC",(c,)).fetchall(); rec=conn().execute("SELECT * FROM receipts WHERE client_id=? ORDER BY id DESC",(c,)).fetchall()
    return page("""<section><h2>Ledger</h2><h3>Invoices</h3><table><tr><th>No</th><th>Date</th><th>Customer</th><th>Total</th><th>Status</th></tr>{% for i in inv %}<tr><td>{{i.invoice_no}}</td><td>{{i.invoice_date}}</td><td>{{i.customer_name}}</td><td>₹{{i.total}}</td><td>{{i.status}}</td></tr>{% endfor %}</table><h3>Receipts</h3><table><tr><th>No</th><th>Date</th><th>Amount</th><th>Mode</th></tr>{% for r in rec %}<tr><td>{{r.receipt_no}}</td><td>{{r.receipt_date}}</td><td>₹{{r.amount}}</td><td>{{r.payment_mode}}</td></tr>{% endfor %}</table></section>""",inv=inv,rec=rec)

@app.route("/credit-notes")
@req
def credit_notes():
    c=cid(); notes=conn().execute("SELECT * FROM credit_notes WHERE client_id=? ORDER BY id DESC",(c,)).fetchall()
    return page("""<section><h2>Credit Notes</h2><table><tr><th>No</th><th>Date</th><th>Customer</th><th>Amount</th><th>Reason</th></tr>{% for n in notes %}<tr><td>{{n.credit_note_no}}</td><td>{{n.credit_note_date}}</td><td>{{n.customer_name}}</td><td>₹{{n.amount}}</td><td>{{n.reason}}</td></tr>{% endfor %}</table></section>""",notes=notes)
@app.route("/credit-note/create/<int:i>")
@req
def cn(i):
    inv=conn().execute("SELECT * FROM invoices WHERE id=?",(i,)).fetchone(); no=nextno("credit_notes","CN",inv["client_id"]); conn().execute("INSERT INTO credit_notes(client_id,invoice_id,credit_note_no,credit_note_date,customer_name,amount,reason) VALUES(?,?,?,?,?,?,?)",(inv["client_id"],i,no,today(),inv["customer_name"],inv["total"],"Invoice cancellation/adjustment")); conn().execute("UPDATE invoices SET status='Cancelled' WHERE id=?",(i,)); conn().commit(); audit("CREDIT_NOTE_CREATE",no); return redirect("/credit-notes")


def csv_download(filename, headers, rows):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    return Response(out.getvalue(), mimetype="text/csv", headers={"Content-Disposition":f"attachment; filename={filename}"})

def json_download(filename, data):
    return Response(json.dumps(data, indent=2), mimetype="application/json", headers={"Content-Disposition":f"attachment; filename={filename}"})

def row_has(row, key):
    try:
        return key in row.keys()
    except Exception:
        return False

def invoice_final_amount(i):
    return i["final_total"] if row_has(i,"final_total") and i["final_total"] else i["total"]

def accounting_invoices():
    return conn().execute("SELECT * FROM invoices WHERE client_id=? AND invoice_type='Tax Invoice' AND status!='Cancelled' ORDER BY id DESC", (cid(),)).fetchall()

def invoice_items(inv):
    try:
        return json.loads(inv["invoice_json"] or "{}").get("items", [])
    except Exception:
        return []

@app.route("/gst-gsp")
@req
def gst_gsp():
    inv=accounting_invoices()
    tax=sum([r["taxable"] for r in inv])
    gst=sum([r["gst_amount"] for r in inv])
    total=sum([invoice_final_amount(r) for r in inv])
    hsn={}
    for r in inv:
        for it in invoice_items(r):
            key=it.get("hsn") or "NA"
            hsn.setdefault(key,{"taxable":0,"gst":0,"total":0})
            hsn[key]["taxable"]+=fl(it.get("taxable"))
            hsn[key]["gst"]+=fl(it.get("gst_amount"))
            hsn[key]["total"]+=fl(it.get("total"))
    return page("""<section><h2>GST/GSP Reports</h2><p class="small">Only Tax Invoice records are included. Quotation, Proforma and Delivery Challan are excluded.</p><p><a class="btn" onclick="window.print()">Print GSTR-1</a> <a class="btn" href="/export/gstr1.csv">Export GSTR-1 CSV</a> <a class="btn" href="/export/gstr1-json">Export GSTR-1 JSON</a> <a class="btn" href="/export/hsn.csv">Export HSN CSV</a> <a class="btn" href="/export/gst-summary.csv">Export GST Summary</a></p><table><tr><th>Taxable</th><th>CGST</th><th>SGST</th><th>IGST</th><th>Total GST</th><th>Total</th></tr><tr><td>₹{{tax}}</td><td>₹{{gst/2}}</td><td>₹{{gst/2}}</td><td>₹0</td><td>₹{{gst}}</td><td>₹{{total}}</td></tr></table></section><section><h2>GSTR-1 Sales Register</h2><table><tr><th>Invoice</th><th>Date</th><th>Customer</th><th>Taxable</th><th>GST</th><th>Total</th></tr>{% for i in inv %}<tr><td>{{i.invoice_no}}</td><td>{{i.invoice_date}}</td><td>{{i.customer_name}}</td><td>₹{{i.taxable}}</td><td>₹{{i.gst_amount}}</td><td>₹{{invoice_final_amount(i)}}</td></tr>{% endfor %}</table></section><section><h2>HSN Summary</h2><table><tr><th>HSN/SAC</th><th>Taxable</th><th>GST</th><th>Total</th></tr>{% for k,v in hsn.items() %}<tr><td>{{k}}</td><td>₹{{"%.2f"|format(v.taxable)}}</td><td>₹{{"%.2f"|format(v.gst)}}</td><td>₹{{"%.2f"|format(v.total)}}</td></tr>{% endfor %}</table></section><section><h2>GST Filing Workflow</h2><p>Download CSV/JSON and upload manually on GST portal or share with your CA. Direct GST portal filing requires approved GSP API integration.</p></section>""", inv=inv,tax=round(tax,2),gst=round(gst,2),total=round(total,2),hsn=hsn,invoice_final_amount=invoice_final_amount)

@app.route("/tally-sap")
@req
def tally_sap():
    inv=accounting_invoices()
    return page("""<section><h2>Tally/SAP Export</h2><p class="small">Only final Tax Invoice records are exported.</p><p><a class="btn" onclick="window.print()">Print Report</a> <a class="btn" href="/export/tally.csv">Export Tally CSV</a> <a class="btn" href="/export/tally.xml">Export Tally XML</a> <a class="btn" href="/export/sap.csv">Export SAP CSV</a> <a class="btn" href="/export/accounting-json">Export Accounting JSON</a></p><table><tr><th>Voucher Type</th><th>Invoice No</th><th>Date</th><th>Customer</th><th>Taxable</th><th>GST</th><th>Amount</th><th>Status</th></tr>{% for i in inv %}<tr><td>Sales</td><td>{{i.invoice_no}}</td><td>{{i.invoice_date}}</td><td>{{i.customer_name}}</td><td>{{i.taxable}}</td><td>{{i.gst_amount}}</td><td>{{invoice_final_amount(i)}}</td><td>{{i.status}}</td></tr>{% endfor %}</table></section><section><h2>Accounting Export Workflow</h2><p>Use Tally XML/CSV for Tally Prime import. Use SAP CSV/JSON as middleware-ready format for SAP B1/S4HANA integration.</p></section>""", inv=inv, invoice_final_amount=invoice_final_amount)

@app.route("/audit")
@req
@super_only
def audit_page():
    rows=conn().execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 500").fetchall()
    return page("""<section><h2>Audit Report</h2><table><tr><th>Time</th><th>Login Type</th><th>User</th><th>Action</th><th>Remarks</th></tr>{% for r in rows %}<tr><td>{{r.created_at}}</td><td>{{r.login_type}}</td><td>{{r.user_id}}</td><td>{{r.action}}</td><td>{{r.remarks}}</td></tr>{% endfor %}</table></section>""",rows=rows)

@app.route("/health")
def health():
    return {"status":"ok","version":APP_VERSION,"time":datetime.datetime.now().isoformat()}


@app.route("/export/gstr1.csv")
@req
def export_gstr1_csv():
    rows=[[i["invoice_no"],i["invoice_date"],i["customer_name"],i["taxable"],i["gst_amount"],invoice_final_amount(i),i["status"]] for i in accounting_invoices()]
    return csv_download("gstr1_sales_register.csv", ["Invoice No","Invoice Date","Customer","Taxable","GST","Total","Status"], rows)

@app.route("/export/gstr1-json")
@req
def export_gstr1_json():
    data=[{"invoice_no":i["invoice_no"],"invoice_date":i["invoice_date"],"customer":i["customer_name"],"taxable":i["taxable"],"gst":i["gst_amount"],"total":invoice_final_amount(i),"items":invoice_items(i)} for i in accounting_invoices()]
    return json_download("gstr1_sales_register.json", data)

@app.route("/export/hsn.csv")
@req
def export_hsn_csv():
    hsn={}
    for i in accounting_invoices():
        for it in invoice_items(i):
            key=it.get("hsn") or "NA"
            hsn.setdefault(key,{"taxable":0,"gst":0,"total":0})
            hsn[key]["taxable"]+=fl(it.get("taxable"))
            hsn[key]["gst"]+=fl(it.get("gst_amount"))
            hsn[key]["total"]+=fl(it.get("total"))
    return csv_download("hsn_summary.csv", ["HSN/SAC","Taxable","GST","Total"], [[k,round(v["taxable"],2),round(v["gst"],2),round(v["total"],2)] for k,v in hsn.items()])

@app.route("/export/gst-summary.csv")
@req
def export_gst_summary_csv():
    inv=accounting_invoices(); tax=sum([r["taxable"] for r in inv]); gst=sum([r["gst_amount"] for r in inv]); total=sum([invoice_final_amount(r) for r in inv])
    return csv_download("gst_summary.csv", ["Particular","Amount"], [["Taxable",round(tax,2)],["CGST",round(gst/2,2)],["SGST",round(gst/2,2)],["IGST",0],["Total GST",round(gst,2)],["Total",round(total,2)]])

@app.route("/export/tally.csv")
@req
def export_tally_csv():
    return csv_download("tally_sales_vouchers.csv", ["Voucher Type","Invoice No","Date","Ledger Name","Taxable","GST","Amount"], [["Sales",i["invoice_no"],i["invoice_date"],i["customer_name"],i["taxable"],i["gst_amount"],invoice_final_amount(i)] for i in accounting_invoices()])

@app.route("/export/sap.csv")
@req
def export_sap_csv():
    return csv_download("sap_sales_import.csv", ["DocNum","DocDate","CardName","AccountCode","Taxable","TaxAmount","DocTotal","Currency"], [[i["invoice_no"],i["invoice_date"],i["customer_name"],"SALES",i["taxable"],i["gst_amount"],invoice_final_amount(i),"INR"] for i in accounting_invoices()])

@app.route("/export/accounting-json")
@req
def export_accounting_json():
    data=[{"voucher_type":"Sales","invoice_no":i["invoice_no"],"date":i["invoice_date"],"customer":i["customer_name"],"taxable":i["taxable"],"gst":i["gst_amount"],"total":invoice_final_amount(i),"items":invoice_items(i)} for i in accounting_invoices()]
    return json_download("accounting_export.json", data)

@app.route("/export/tally.xml")
@req
def export_tally_xml():
    xml=["<ENVELOPE>","<HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER>","<BODY><IMPORTDATA><REQUESTDESC><REPORTNAME>Vouchers</REPORTNAME></REQUESTDESC><REQUESTDATA>"]
    for i in accounting_invoices():
        amount=invoice_final_amount(i); date=str(i["invoice_date"]).replace("-","")
        xml.append('<TALLYMESSAGE><VOUCHER VCHTYPE="Sales" ACTION="Create"><DATE>{}</DATE><VOUCHERTYPENAME>Sales</VOUCHERTYPENAME><VOUCHERNUMBER>{}</VOUCHERNUMBER><PARTYLEDGERNAME>{}</PARTYLEDGERNAME><NARRATION>Imported from SD Invoice</NARRATION><ALLLEDGERENTRIES.LIST><LEDGERNAME>{}</LEDGERNAME><ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE><AMOUNT>-{}</AMOUNT></ALLLEDGERENTRIES.LIST><ALLLEDGERENTRIES.LIST><LEDGERNAME>Sales</LEDGERNAME><ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE><AMOUNT>{}</AMOUNT></ALLLEDGERENTRIES.LIST><ALLLEDGERENTRIES.LIST><LEDGERNAME>GST</LEDGERNAME><ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE><AMOUNT>{}</AMOUNT></ALLLEDGERENTRIES.LIST></VOUCHER></TALLYMESSAGE>'.format(date,i["invoice_no"],i["customer_name"],i["customer_name"],amount,i["taxable"],i["gst_amount"]))
    xml.append("</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>")
    return Response("\n".join(xml), mimetype="application/xml", headers={"Content-Disposition":"attachment; filename=tally_sales_import.xml"})


@app.route("/backup")
@req
@super_only
def backup_page():
    return page("""<section><h2>Backup & Export</h2>
<p>This section is for production support and data backup.</p>
<p><a class="btn" href="/backup/database">Download SQLite DB</a>
<a class="btn" href="/export/invoices.csv">Export Invoices CSV</a>
<a class="btn" href="/export/customers.csv">Export Customers CSV</a>
<a class="btn" href="/export/products.csv">Export Products CSV</a></p>
</section>""")

@app.route("/backup/database")
@req
@super_only
def backup_database():
    from flask import send_file
    audit("DB_BACKUP","SQLite DB downloaded")
    return send_file(DB, as_attachment=True, download_name="sd_invoice_v37_export_filing.db")

def csv_response(filename, headers, rows):
    from flask import Response
    out=io.StringIO()
    writer=csv.writer(out)
    writer.writerow(headers)
    for r in rows:
        writer.writerow([r[h] if h in r.keys() else "" for h in headers])
    return Response(out.getvalue(), mimetype="text/csv", headers={"Content-Disposition":f"attachment; filename={filename}"})

@app.route("/export/invoices.csv")
@req
def export_invoices():
    rows=conn().execute("SELECT invoice_no,invoice_date,invoice_type,customer_name,taxable,gst_amount,total,status FROM invoices WHERE client_id=? ORDER BY id DESC",(cid(),)).fetchall()
    return csv_response("invoices.csv",["invoice_no","invoice_date","invoice_type","customer_name","taxable","gst_amount","total","status"],rows)

@app.route("/export/customers.csv")
@req
def export_customers():
    rows=conn().execute("SELECT name,gstin,pan,phone,email,state,state_code,address FROM customers WHERE client_id=? ORDER BY id DESC",(cid(),)).fetchall()
    return csv_response("customers.csv",["name","gstin","pan","phone","email","state","state_code","address"],rows)

@app.route("/export/products.csv")
@req
def export_products():
    rows=conn().execute("SELECT name,hsn,price,gst,unit FROM products WHERE client_id=? ORDER BY id DESC",(cid(),)).fetchall()
    return csv_response("products.csv",["name","hsn","price","gst","unit"],rows)

@app.route("/production-checklist")
@req
def production_checklist():
    return page("""<section><h2>V3.0 Production Checklist</h2>
<table><tr><th>Area</th><th>Status</th></tr>
<tr><td>Password hashing</td><td>Enabled</td></tr>
<tr><td>Audit logs</td><td>Enabled</td></tr>
<tr><td>Backup download</td><td>Enabled for Super Admin</td></tr>
<tr><td>CSV exports</td><td>Enabled</td></tr>
<tr><td>Branding controls</td><td>Enabled</td></tr>
<tr><td>Logo / Signature / QR</td><td>Enabled</td></tr>
<tr><td>SQLite support</td><td>Enabled</td></tr>
<tr><td>Render deployment</td><td>Ready</td></tr>
</table></section>""")

if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)),debug=True)
