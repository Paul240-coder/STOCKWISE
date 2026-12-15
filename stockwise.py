"""
STOCKWISE — Single-file local-first inventory manager
Owner profile: CEO Lydiah
Theme: Midnight Navy · Lavender · Electric Blue · Clean White (+ coral, mint, amber accents)
Run: pip install flask werkzeug
Optional Cloudflare R2 backup: pip install boto3
Then: python stockwise.py
Open: http://127.0.0.1:5000

For R2, set these environment variables before starting:
R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET
Optional: R2_ENDPOINT_URL (defaults to Cloudflare's endpoint)
Do not put cloud credentials in this source file.
"""

import os
import io
import csv
import sqlite3
import secrets
from datetime import datetime, date
from pathlib import Path
from functools import wraps

from flask import (
    Flask, request, redirect, url_for, session, flash,
    render_template_string, send_file, abort
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR / "stockwise_data"
UPLOAD_DIR = DATA_DIR / "uploads"
BACKUP_DIR = DATA_DIR / "backups"
DB_PATH = DATA_DIR / "stockwise.db"
for folder in (DATA_DIR, UPLOAD_DIR, BACKUP_DIR):
    folder.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.environ.get("STOCKWISE_SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
app.config["UPLOAD_FOLDER"] = str(UPLOAD_DIR)
ALLOWED_IMAGES = {"jpg", "jpeg", "png", "webp"}


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sku TEXT UNIQUE,
            name TEXT NOT NULL,
            category TEXT DEFAULT '',
            description TEXT DEFAULT '',
            unit TEXT DEFAULT 'pcs',
            cost_price REAL NOT NULL DEFAULT 0,
            selling_price REAL NOT NULL DEFAULT 0,
            quantity REAL NOT NULL DEFAULT 0,
            reorder_level REAL NOT NULL DEFAULT 0,
            image TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS movements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL REFERENCES products(id),
            movement_type TEXT NOT NULL,
            quantity REAL NOT NULL,
            note TEXT DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS backup_log (
            filename TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            uploaded_at TEXT DEFAULT '',
            cloud_key TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS price_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL REFERENCES products(id),
            cost_price REAL NOT NULL,
            selling_price REAL NOT NULL,
            recorded_at TEXT NOT NULL
        );
        """)
        defaults = {
            "business_name": "StockWise Shop",
            "owner_name": "CEO Lydiah",
            "owner_title": "Business Owner",
            "owner_photo": ""
        }
        for key, value in defaults.items():
            con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (key, value))


def setting(key, default=""):
    with db() as con:
        row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key, value):
    with db() as con:
        con.execute("""INSERT INTO settings(key,value) VALUES(?,?)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value""", (key, value))


def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped


def save_image(file, prefix):
    if not file or not file.filename:
        return ""
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_IMAGES:
        raise ValueError("Use JPG, JPEG, PNG or WEBP images only.")
    filename = secure_filename(f"{prefix}_{secrets.token_hex(8)}.{ext}")
    file.save(UPLOAD_DIR / filename)
    return filename


BASE = r"""
<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }} · StockWise</title>
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" rel="stylesheet">
<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
<style>
:root{
  --navy:#0b1230; --navy2:#141b4d; --navy3:#1d2670;
  --lavender:#b9a8ff; --lav-soft:#efeaff; --lav-mist:#f7f5ff;
  --blue:#2f6bff; --blue2:#5b8cff;
  --white:#ffffff;
  --ink:#141a3d; --muted:#6b7195;
  --coral:#ff6b8b; --mint:#22d3a6; --amber:#ffb547; --violet:#8b5cf6; --sky:#38bdf8;
  --line:#e7e3fb;
}
body{
  color:var(--ink);font-family:system-ui,-apple-system,"Segoe UI",sans-serif;
  background:
    radial-gradient(900px 420px at 100% -10%, #dfe6ff 0%, transparent 60%),
    radial-gradient(800px 400px at -10% 0%, #ece6ff 0%, transparent 55%),
    var(--lav-mist);
  min-height:100vh;
}
body.guest{
  background:
    radial-gradient(700px 500px at 15% 10%, #3a2fa8 0%, transparent 60%),
    radial-gradient(700px 500px at 90% 90%, #1f4bd8 0%, transparent 60%),
    linear-gradient(160deg,var(--navy),var(--navy2));
}
/* top bar */
.navbar{background:linear-gradient(90deg,var(--navy) 0%,var(--navy2) 55%,var(--navy3) 100%);
  box-shadow:0 6px 24px #0b123040;border-bottom:1px solid #ffffff14}
.navbar-brand{font-weight:800;letter-spacing:1.2px;
  background:linear-gradient(90deg,#fff,var(--lavender));-webkit-background-clip:text;background-clip:text;color:transparent}
.navbar .biz{color:#cfd6ff}
.btn-outline-light{border-color:#ffffff55}
.btn-outline-light:hover{background:var(--lavender);border-color:var(--lavender);color:var(--navy)}
/* sidebar */
.sidebar{background:linear-gradient(180deg,var(--navy) 0%,var(--navy2) 100%);border:1px solid #ffffff12;
  border-radius:20px;padding:18px;color:#e9ecff;box-shadow:0 12px 34px #0b123033}
.sidebar hr{border-color:#ffffff22;opacity:1}
.sidebar .muted{color:#aab3e6}
.sidebar a{display:block;padding:10px 12px;border-radius:12px;color:#d7dcff;text-decoration:none;
  margin-bottom:2px;transition:all .18s ease}
.sidebar a:hover{background:linear-gradient(90deg,var(--blue),var(--violet));color:#fff;transform:translateX(3px)}
.sidebar a.active{background:#ffffff1c;color:#fff}
/* cards */
.card{background:var(--white);border:1px solid var(--line);border-radius:20px;
  box-shadow:0 8px 28px #2f6bff12,0 2px 6px #8b5cf60d}
.card h5{color:var(--navy2);font-weight:700}
.metric{font-size:1.75rem;font-weight:800;color:var(--navy2)}
.muted{color:var(--muted)}
h2.fw-bold{color:var(--navy2)}
.kpi{position:relative;overflow:hidden}
.kpi::before{content:"";position:absolute;left:0;top:0;bottom:0;width:6px;background:var(--accent,var(--blue))}
.kpi::after{content:"";position:absolute;right:-30px;top:-30px;width:110px;height:110px;border-radius:50%;
  background:var(--accent,var(--blue));opacity:.10}
/* buttons */
.btn-success{background:linear-gradient(135deg,var(--blue),var(--violet));border:0;color:#fff;font-weight:600;
  box-shadow:0 6px 18px #2f6bff45;transition:transform .15s,box-shadow .15s}
.btn-success:hover,.btn-success:focus{background:linear-gradient(135deg,#1f58f0,#7c4be8);color:#fff;
  transform:translateY(-1px);box-shadow:0 10px 24px #2f6bff55}
.btn-outline-success{color:var(--blue);border-color:var(--blue2)}
.btn-outline-success:hover{background:var(--blue);border-color:var(--blue);color:#fff}
.btn-outline-secondary{color:var(--navy3);border-color:#c9c3f2}
.btn-outline-secondary:hover{background:var(--lavender);border-color:var(--lavender);color:var(--navy)}
/* forms */
.form-control,.form-select{border-radius:12px;border:1px solid #d8d3f5;background:#fcfbff}
.form-control:focus,.form-select:focus{border-color:var(--blue);box-shadow:0 0 0 .2rem #2f6bff26;background:#fff}
.form-label{font-weight:600;color:var(--navy3);font-size:.9rem}
/* tables */
.table{--bs-table-bg:transparent}
.table thead th{color:var(--violet);font-size:.78rem;text-transform:uppercase;letter-spacing:.6px;
  border-bottom:2px solid var(--lav-soft)}
.table tbody tr:hover{background:var(--lav-mist)}
.table td{border-color:#f0edff}
.avatar{width:58px;height:58px;border-radius:50%;object-fit:cover;background:var(--lav-soft);
  border:3px solid var(--lavender);color:var(--navy)}
.thumb{width:48px;height:48px;object-fit:cover;border-radius:12px;background:var(--lav-soft);border:1px solid var(--line)}
/* badges */
.tag{display:inline-block;padding:3px 11px;border-radius:999px;font-size:.78rem;font-weight:700}
.tag-in{background:#d9fbef;color:#07795c}
.tag-out{background:#ffe1e8;color:#c21f4a}
.tag-adj{background:#fff0d1;color:#9a6200}
.tag-open{background:#e0ecff;color:#1b52d6}
.tag-cat{background:var(--lav-soft);color:#5b3fd0}
.low{color:var(--coral);font-weight:700}
.alert{border-radius:14px;border:0;box-shadow:0 4px 14px #0b123012}
code{color:var(--violet)}
/* sign-in cards */
.auth-card{background:#ffffffee;backdrop-filter:blur(10px);border:1px solid #ffffff55;
  box-shadow:0 24px 60px #05091f66}
</style></head><body class="{% if not session.get('user_id') %}guest{% endif %}">
<nav class="navbar navbar-dark px-3 py-3"><a class="navbar-brand" href="{{ url_for('dashboard') }}">◈ STOCKWISE</a>
<div class="small biz">{{ business_name }}</div>
{% if session.get('user_id') %}<a class="btn btn-sm btn-outline-light" href="{{ url_for('logout') }}">Log out</a>{% endif %}</nav>
<div class="container-fluid py-4"><div class="row g-4">
{% if session.get('user_id') %}<aside class="col-lg-2"><div class="sidebar">
<div class="d-flex align-items-center gap-2 mb-3">
{% if owner_photo %}<img class="avatar" src="{{ url_for('uploaded_file', filename=owner_photo) }}">{% else %}<div class="avatar d-flex align-items-center justify-content-center fw-bold">CL</div>{% endif %}
<div><div class="fw-bold">{{ owner_name }}</div><small class="muted">{{ owner_title }}</small></div></div>
<hr><a href="{{ url_for('dashboard') }}">▦ Dashboard</a><a href="{{ url_for('products') }}">▤ Products</a>
<a href="{{ url_for('new_product') }}">＋ Add product</a><a href="{{ url_for('stock') }}">⇅ Stock movements</a>
<a href="{{ url_for('analytics') }}">◷ Analytics</a><a href="{{ url_for('settings') }}">⚙ Business profile</a>
<a href="{{ url_for('backup') }}">☁ Backup</a></div></aside>{% endif %}
<main class="{% if session.get('user_id') %}col-lg-10{% else %}col-lg-6 col-xl-5 mx-auto{% endif %}">
{% with messages=get_flashed_messages(with_categories=true) %}{% for category,message in messages %}
<div class="alert alert-{{ category }} alert-dismissible fade show">{{ message }}<button class="btn-close" data-bs-dismiss="alert"></button></div>
{% endfor %}{% endwith %}
{{ body|safe }}
</main></div></div>
<script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/js/bootstrap.bundle.min.js"></script>
</body></html>
"""


def page(title, body, **context):
    context.setdefault("business_name", setting("business_name", "StockWise Shop"))
    context.setdefault("owner_name", setting("owner_name", "CEO Lydiah"))
    context.setdefault("owner_title", setting("owner_title", "Business Owner"))
    context.setdefault("owner_photo", setting("owner_photo", ""))
    return render_template_string(BASE, title=title, body=render_template_string(body, **context), **context)


@app.route("/")
def home():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    with db() as con:
        has_user = con.execute("SELECT COUNT(*) n FROM users").fetchone()["n"] > 0
    return redirect(url_for("login" if has_user else "setup"))


@app.route("/setup", methods=["GET", "POST"])
def setup():
    with db() as con:
        exists = con.execute("SELECT COUNT(*) n FROM users").fetchone()["n"] > 0
    if exists:
        return redirect(url_for("login"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")
        if not username or len(password) < 8:
            flash("Enter a username and a password of at least 8 characters.", "warning")
        elif password != confirm:
            flash("The passwords do not match.", "danger")
        else:
            with db() as con:
                con.execute("INSERT INTO users(username,password_hash) VALUES(?,?)",
                            (username, generate_password_hash(password)))
            session["user_id"] = 1
            flash("Admin account created. Welcome to StockWise.", "success")
            return redirect(url_for("dashboard"))
    body = """
    <div class="card auth-card p-4 p-md-5 mt-5"><h2 class="fw-bold">Set up StockWise</h2>
    <p class="muted">Create the administrator account for CEO Lydiah's inventory system.</p>
    <form method="post"><label class="form-label">Username</label><input class="form-control mb-3" name="username" required>
    <label class="form-label">Password (minimum 8 characters)</label><input class="form-control mb-3" type="password" name="password" required>
    <label class="form-label">Confirm password</label><input class="form-control mb-4" type="password" name="confirm" required>
    <button class="btn btn-success w-100">Create administrator account</button></form></div>"""
    return page("Initial setup", body)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        with db() as con:
            user = con.execute("SELECT * FROM users WHERE username=?", (request.form.get("username", ""),)).fetchone()
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session.clear()
            session["user_id"] = user["id"]
            return redirect(url_for("dashboard"))
        flash("Incorrect username or password.", "danger")
    body = """
    <div class="card auth-card p-4 p-md-5 mt-5"><h2 class="fw-bold">Welcome back</h2><p class="muted">Sign in to StockWise.</p>
    <form method="post"><label class="form-label">Username</label><input class="form-control mb-3" name="username" required>
    <label class="form-label">Password</label><input class="form-control mb-4" type="password" name="password" required>
    <button class="btn btn-success w-100">Log in</button></form></div>"""
    return page("Login", body)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/uploads/<path:filename>")
@login_required
def uploaded_file(filename):
    return send_file(UPLOAD_DIR / secure_filename(filename))


@app.route("/dashboard")
@login_required
def dashboard():
    with db() as con:
        products = con.execute("SELECT * FROM products ORDER BY name").fetchall()
        totals = con.execute("""SELECT COUNT(*) count, COALESCE(SUM(quantity),0) units,
            COALESCE(SUM(quantity*cost_price),0) cost_value,
            COALESCE(SUM(quantity*selling_price),0) retail_value FROM products""").fetchone()
        low = con.execute("SELECT * FROM products WHERE quantity<=reorder_level ORDER BY quantity LIMIT 8").fetchall()
        recent = con.execute("""SELECT m.*,p.name product_name FROM movements m JOIN products p ON p.id=m.product_id
            ORDER BY m.id DESC LIMIT 8""").fetchall()
    body = """
    <div class="d-flex justify-content-between align-items-center mb-4"><div><h2 class="fw-bold mb-1">Business overview</h2>
    <div class="muted">A live view of your shop's inventory.</div></div><a class="btn btn-success" href="{{ url_for('new_product') }}">＋ Add product</a></div>
    <div class="row g-3 mb-4">
    {% for label,value,accent in [('Product types',totals['count'],'#2f6bff'),('Units in stock','{:,.2f}'.format(totals['units']),'#8b5cf6'),('Stock cost value','KSh {:,.2f}'.format(totals['cost_value']),'#ff6b8b'),('Potential retail value','KSh {:,.2f}'.format(totals['retail_value']),'#22d3a6')] %}
    <div class="col-md-6 col-xl-3"><div class="card kpi p-3 ps-4" style="--accent:{{ accent }}"><div class="muted">{{ label }}</div><div class="metric">{{ value }}</div></div></div>{% endfor %}</div>
    <div class="row g-3"><div class="col-xl-7"><div class="card p-3"><h5>Stock by category</h5><canvas id="catChart" height="150"></canvas></div></div>
    <div class="col-xl-5"><div class="card p-3"><h5>Low-stock alerts</h5>{% if low %}{% for p in low %}
    <div class="d-flex justify-content-between border-bottom py-2"><span>{{ p.name }}</span><span class="low">{{ p.quantity }} {{ p.unit }}</span></div>
    {% endfor %}{% else %}<p class="muted">No low-stock items.</p>{% endif %}</div></div></div>
    <div class="card p-3 mt-3"><h5>Recent stock activity</h5><div class="table-responsive"><table class="table align-middle"><thead><tr><th>Product</th><th>Movement</th><th>Quantity</th><th>Date & time</th></tr></thead><tbody>
    {% for m in recent %}<tr><td>{{ m.product_name }}</td><td><span class="tag {{ 'tag-in' if m.movement_type=='Stock in' else 'tag-out' if m.movement_type=='Stock out' else 'tag-adj' if m.movement_type=='Adjustment' else 'tag-open' }}">{{ m.movement_type }}</span></td><td>{{ m.quantity }}</td><td>{{ m.created_at }}</td></tr>{% else %}<tr><td colspan="4" class="muted">No stock movements yet.</td></tr>{% endfor %}
    </tbody></table></div></div>
    <script>
    const palette=['#2f6bff','#8b5cf6','#b9a8ff','#22d3a6','#ff6b8b','#ffb547','#38bdf8','#141b4d'];
    const cats={{ categories|tojson }}, vals={{ category_values|tojson }};
    new Chart(document.getElementById('catChart'),{type:'doughnut',
      data:{labels:cats,datasets:[{data:vals,backgroundColor:cats.map((_,i)=>palette[i%palette.length]),borderColor:'#ffffff',borderWidth:3,hoverOffset:8}]},
      options:{responsive:true,cutout:'62%',plugins:{legend:{position:'bottom',labels:{usePointStyle:true,color:'#141a3d'}}}}});
    </script>"""
    cats = {}
    for p in products:
        cats[p["category"] or "Uncategorised"] = cats.get(p["category"] or "Uncategorised", 0) + p["quantity"]
    return page("Dashboard", body, totals=totals, low=low, recent=recent,
                categories=list(cats.keys()), category_values=list(cats.values()))


@app.route("/products")
@login_required
def products():
    q = request.args.get("q", "").strip()
    with db() as con:
        rows = con.execute("""SELECT * FROM products WHERE name LIKE ? OR COALESCE(sku,'') LIKE ?
            OR category LIKE ? ORDER BY name""", (f"%{q}%", f"%{q}%", f"%{q}%")).fetchall()
    body = """
    <div class="d-flex justify-content-between align-items-center mb-3"><div><h2 class="fw-bold">Products</h2><p class="muted">Your complete stock catalogue.</p></div>
    <a class="btn btn-success" href="{{ url_for('new_product') }}">＋ Add product</a></div>
    <form class="row g-2 mb-3"><div class="col-md-5"><input class="form-control" name="q" value="{{ q }}" placeholder="Search product, SKU or category"></div><div class="col-auto"><button class="btn btn-outline-secondary">Search</button></div></form>
    <div class="card p-3"><div class="table-responsive"><table class="table align-middle"><thead><tr><th>Product</th><th>SKU</th><th>Category</th><th>Cost</th><th>Selling</th><th>Quantity</th><th></th></tr></thead><tbody>
    {% for p in rows %}<tr><td>{% if p.image %}<img class="thumb me-2" src="{{ url_for('uploaded_file',filename=p.image) }}">{% endif %}<strong>{{ p.name }}</strong></td><td>{{ p.sku or '—' }}</td><td>{% if p.category %}<span class="tag tag-cat">{{ p.category }}</span>{% endif %}</td><td>KSh {{ '%.2f'|format(p.cost_price) }}</td><td>KSh {{ '%.2f'|format(p.selling_price) }}</td><td>{% if p.quantity <= p.reorder_level %}<span class="low">{{ p.quantity }} {{ p.unit }}</span>{% else %}{{ p.quantity }} {{ p.unit }}{% endif %}</td><td><a class="btn btn-sm btn-outline-success" href="{{ url_for('edit_product',pid=p.id) }}">Edit</a></td></tr>
    {% else %}<tr><td colspan="7" class="muted">No products found.</td></tr>{% endfor %}</tbody></table></div></div>"""
    return page("Products", body, rows=rows, q=q)


PRODUCT_FORM = """
<div class="mb-4"><h2 class="fw-bold">{{ heading }}</h2><p class="muted">Enter accurate purchase, selling and stock details.</p></div>
<div class="card p-4"><form method="post" enctype="multipart/form-data"><div class="row g-3">
{% for field,label,value,type in fields %}<div class="col-md-6"><label class="form-label">{{ label }}</label><input class="form-control" name="{{ field }}" type="{{ type }}" value="{{ value }}" {% if field in ['name'] %}required{% endif %} step="any"></div>{% endfor %}
<div class="col-md-6"><label class="form-label">Product photo</label><input class="form-control" type="file" name="image" accept=".jpg,.jpeg,.png,.webp"></div>
<div class="col-12"><label class="form-label">Description</label><textarea class="form-control" name="description" rows="3">{{ description }}</textarea></div>
</div><button class="btn btn-success mt-4">Save product</button> <a class="btn btn-outline-secondary mt-4" href="{{ url_for('products') }}">Cancel</a></form></div>
"""


@app.route("/products/new", methods=["GET", "POST"])
@login_required
def new_product():
    if request.method == "POST":
        try:
            image = save_image(request.files.get("image"), "product")
            values = (
                request.form.get("sku", "").strip() or None, request.form["name"].strip(),
                request.form.get("category", ""), request.form.get("description", ""),
                request.form.get("unit", "pcs"), float(request.form.get("cost_price") or 0),
                float(request.form.get("selling_price") or 0), float(request.form.get("quantity") or 0),
                float(request.form.get("reorder_level") or 0), image, now(), now()
            )
            with db() as con:
                cur = con.execute("""INSERT INTO products(sku,name,category,description,unit,cost_price,selling_price,
                    quantity,reorder_level,image,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", values)
                pid = cur.lastrowid
                con.execute("INSERT INTO price_history(product_id,cost_price,selling_price,recorded_at) VALUES(?,?,?,?)",
                            (pid, values[5], values[6], now()))
                if values[7] > 0:
                    con.execute("INSERT INTO movements(product_id,movement_type,quantity,note,created_at) VALUES(?,?,?,?,?)",
                                (pid, "Opening stock", values[7], "Initial quantity", now()))
            flash("Product added successfully.", "success")
            return redirect(url_for("products"))
        except (ValueError, sqlite3.IntegrityError) as e:
            flash("Could not save product. Check numeric values and ensure the SKU is unique. " + str(e), "danger")
    fields = [(f,l,"",t) for f,l,t in [
        ("sku","SKU / product code","text"),("name","Product name","text"),("category","Category","text"),
        ("unit","Unit (kg, bag, packet, pcs...)","text"),("cost_price","Purchase price (KSh)","number"),
        ("selling_price","Selling price (KSh)","number"),("quantity","Opening quantity","number"),
        ("reorder_level","Low-stock alert level","number")]]
    return page("Add product", PRODUCT_FORM, heading="Add a product", fields=fields, description="")


@app.route("/products/<int:pid>/edit", methods=["GET", "POST"])
@login_required
def edit_product(pid):
    with db() as con:
        p = con.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
    if not p:
        abort(404)
    if request.method == "POST":
        try:
            image = save_image(request.files.get("image"), "product") or p["image"]
            cost = float(request.form.get("cost_price") or 0)
            selling = float(request.form.get("selling_price") or 0)
            with db() as con:
                con.execute("""UPDATE products SET sku=?,name=?,category=?,description=?,unit=?,cost_price=?,
                    selling_price=?,reorder_level=?,image=?,updated_at=? WHERE id=?""",
                    (request.form.get("sku", "").strip() or None, request.form["name"].strip(),
                     request.form.get("category", ""), request.form.get("description", ""),
                     request.form.get("unit", "pcs"), cost, selling,
                     float(request.form.get("reorder_level") or 0), image, now(), pid))
                if cost != p["cost_price"] or selling != p["selling_price"]:
                    con.execute("INSERT INTO price_history(product_id,cost_price,selling_price,recorded_at) VALUES(?,?,?,?)",
                                (pid, cost, selling, now()))
            flash("Product updated.", "success")
            return redirect(url_for("products"))
        except (ValueError, sqlite3.IntegrityError) as e:
            flash("Could not update product. Check the values and SKU. " + str(e), "danger")
    fields = [(f,l,p[v] if p[v] is not None else "",t) for f,l,v,t in [
        ("sku","SKU / product code","sku","text"),("name","Product name","name","text"),
        ("category","Category","category","text"),("unit","Unit","unit","text"),
        ("cost_price","Purchase price (KSh)","cost_price","number"),
        ("selling_price","Selling price (KSh)","selling_price","number"),
        ("reorder_level","Low-stock alert level","reorder_level","number")]]
    return page("Edit product", PRODUCT_FORM, heading="Edit " + p["name"], fields=fields, description=p["description"])


@app.route("/stock", methods=["GET", "POST"])
@login_required
def stock():
    if request.method == "POST":
        pid = int(request.form["product_id"])
        kind = request.form["movement_type"]
        qty = float(request.form.get("quantity") or 0)
        if qty <= 0 or kind not in {"Stock in", "Stock out", "Adjustment"}:
            flash("Choose a valid movement and quantity greater than zero.", "warning")
        else:
            with db() as con:
                p = con.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
                if not p:
                    flash("Product not found.", "danger")
                else:
                    new_qty = p["quantity"] + qty if kind == "Stock in" else p["quantity"] - qty if kind == "Stock out" else qty
                    if new_qty < 0:
                        flash("Stock out cannot exceed the quantity available.", "danger")
                    else:
                        con.execute("UPDATE products SET quantity=?,updated_at=? WHERE id=?", (new_qty, now(), pid))
                        con.execute("INSERT INTO movements(product_id,movement_type,quantity,note,created_at) VALUES(?,?,?,?,?)",
                                    (pid, kind, qty, request.form.get("note", ""), now()))
                        if kind == "Stock in" and request.form.get("new_cost"):
                            new_cost = float(request.form["new_cost"])
                            con.execute("UPDATE products SET cost_price=? WHERE id=?", (new_cost, pid))
                            con.execute("INSERT INTO price_history(product_id,cost_price,selling_price,recorded_at) VALUES(?,?,?,?)",
                                        (pid, new_cost, p["selling_price"], now()))
                        flash("Stock movement recorded.", "success")
                        return redirect(url_for("stock"))
    with db() as con:
        items = con.execute("SELECT * FROM products ORDER BY name").fetchall()
        moves = con.execute("""SELECT m.*,p.name product_name FROM movements m JOIN products p ON p.id=m.product_id
            ORDER BY m.id DESC LIMIT 50""").fetchall()
    body = """
    <h2 class="fw-bold">Stock movements</h2><p class="muted">Record incoming stock, outgoing stock and physical counts.</p>
    <div class="card p-4 mb-3"><form method="post" class="row g-3"><div class="col-md-4"><label class="form-label">Product</label>
    <select class="form-select" name="product_id" required>{% for p in items %}<option value="{{ p.id }}">{{ p.name }} ({{ p.quantity }} {{ p.unit }})</option>{% endfor %}</select></div>
    <div class="col-md-3"><label class="form-label">Movement</label><select class="form-select" name="movement_type"><option>Stock in</option><option>Stock out</option><option>Adjustment</option></select></div>
    <div class="col-md-2"><label class="form-label">Quantity</label><input class="form-control" type="number" step="any" min="0.001" name="quantity" required></div>
    <div class="col-md-3"><label class="form-label">New unit cost (optional, stock in)</label><input class="form-control" type="number" step="any" min="0" name="new_cost"></div>
    <div class="col-12"><label class="form-label">Note / supplier / reason</label><input class="form-control" name="note"></div>
    <div class="col-12"><button class="btn btn-success">Record movement</button></div></form></div>
    <div class="card p-3"><h5>Movement history</h5><div class="table-responsive"><table class="table"><thead><tr><th>Date</th><th>Product</th><th>Type</th><th>Quantity</th><th>Note</th></tr></thead><tbody>
    {% for m in moves %}<tr><td>{{ m.created_at }}</td><td>{{ m.product_name }}</td><td><span class="tag {{ 'tag-in' if m.movement_type=='Stock in' else 'tag-out' if m.movement_type=='Stock out' else 'tag-adj' if m.movement_type=='Adjustment' else 'tag-open' }}">{{ m.movement_type }}</span></td><td>{{ m.quantity }}</td><td>{{ m.note }}</td></tr>{% else %}<tr><td colspan="5">No movements yet.</td></tr>{% endfor %}
    </tbody></table></div></div>"""
    return page("Stock movements", body, items=items, moves=moves)


@app.route("/analytics")
@login_required
def analytics():
    with db() as con:
        rows = con.execute("SELECT * FROM products ORDER BY name").fetchall()
        history = con.execute("""SELECT p.name,h.cost_price,h.selling_price,h.recorded_at
            FROM price_history h JOIN products p ON p.id=h.product_id ORDER BY h.recorded_at DESC LIMIT 100""").fetchall()
        totals = con.execute("""SELECT COALESCE(SUM(quantity*(selling_price-cost_price)),0) margin_value,
            COALESCE(SUM(quantity*cost_price),0) cost_value,
            COALESCE(SUM(quantity*selling_price),0) retail_value FROM products""").fetchone()
    body = """
    <h2 class="fw-bold">Analytics & price intelligence</h2><p class="muted">Inventory valuation and indicative price trends.</p>
    <div class="row g-3 mb-3">{% for label,val,accent in [('Stock cost value',totals.cost_value,'#ff6b8b'),('Potential retail value',totals.retail_value,'#2f6bff'),('Potential gross margin',totals.margin_value,'#22d3a6')] %}
    <div class="col-md-4"><div class="card kpi p-3 ps-4" style="--accent:{{ accent }}"><div class="muted">{{ label }}</div><div class="metric">KSh {{ '%.2f'|format(val) }}</div></div></div>{% endfor %}</div>
    <div class="card p-3 mb-3"><h5>Indicative price trend</h5><p class="muted small">The simple estimate below compares the latest two recorded prices. It is not an AI market forecast and is not a guarantee of future prices.</p>
    <div class="table-responsive"><table class="table"><thead><tr><th>Product</th><th>Current cost</th><th>Previous cost</th><th>Observed change</th><th>Current selling price</th></tr></thead><tbody>
    {% for item in estimates %}<tr><td>{{ item.name }}</td><td>{{ item.current }}</td><td>{{ item.previous }}</td><td><span class="tag {{ 'tag-out' if item.up else 'tag-in' }}">{{ item.change }}</span></td><td>{{ item.selling }}</td></tr>{% else %}<tr><td colspan="5">Add products and record price updates to build history.</td></tr>{% endfor %}
    </tbody></table></div></div>
    <div class="card p-3"><h5>Recent price records</h5><div class="table-responsive"><table class="table"><thead><tr><th>Product</th><th>Cost</th><th>Selling</th><th>Recorded</th></tr></thead><tbody>
    {% for h in history %}<tr><td>{{ h.name }}</td><td>{{ h.cost_price }}</td><td>{{ h.selling_price }}</td><td>{{ h.recorded_at }}</td></tr>{% endfor %}</tbody></table></div></div>"""
    estimates = []
    with db() as con:
        for p in rows:
            hist = con.execute("SELECT cost_price FROM price_history WHERE product_id=? ORDER BY id DESC LIMIT 2", (p["id"],)).fetchall()
            if len(hist) == 2:
                previous, current = hist[1]["cost_price"], hist[0]["cost_price"]
                change = current - previous
                estimates.append({"name": p["name"], "current": current, "previous": previous,
                                  "change": f"{change:+.2f} ({(change/previous*100):+.1f}%)" if previous else f"{change:+.2f}",
                                  "up": change > 0, "selling": p["selling_price"]})
    return page("Analytics", body, totals=totals, estimates=estimates, history=history)


@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    if request.method == "POST":
        set_setting("business_name", request.form.get("business_name", "StockWise Shop").strip())
        set_setting("owner_name", request.form.get("owner_name", "CEO Lydiah").strip())
        set_setting("owner_title", request.form.get("owner_title", "Business Owner").strip())
        try:
            photo = save_image(request.files.get("owner_photo"), "owner")
            if photo:
                set_setting("owner_photo", photo)
        except ValueError as e:
            flash(str(e), "danger")
            return redirect(url_for("settings"))
        flash("Business profile saved.", "success")
        return redirect(url_for("settings"))
    body = """
    <h2 class="fw-bold">Business profile</h2><p class="muted">Set the identity displayed throughout StockWise.</p>
    <div class="card p-4"><form method="post" enctype="multipart/form-data">
    <label class="form-label">Business / shop name</label><input class="form-control mb-3" name="business_name" value="{{ business_name }}" required>
    <label class="form-label">Owner display name</label><input class="form-control mb-3" name="owner_name" value="{{ owner_name }}" required>
    <label class="form-label">Owner title</label><input class="form-control mb-3" name="owner_title" value="{{ owner_title }}">
    <label class="form-label">CEO profile picture</label><input class="form-control mb-3" type="file" name="owner_photo" accept=".jpg,.jpeg,.png,.webp">
    {% if owner_photo %}<img src="{{ url_for('uploaded_file',filename=owner_photo) }}" class="avatar mb-3">{% endif %}
    <button class="btn btn-success">Save profile</button></form></div>"""
    return page("Business profile", body)


def create_backup():
    """Make a consistent snapshot of the local database file in stockwise_data/backups."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = BACKUP_DIR / f"stockwise_{stamp}.db"
    source = sqlite3.connect(DB_PATH)
    dest = sqlite3.connect(target)
    try:
        source.backup(dest)
    finally:
        dest.close()
        source.close()
    with db() as con:
        con.execute("INSERT OR IGNORE INTO backup_log(filename,created_at) VALUES(?,?)", (target.name, now()))
    return target


def cloud_config():
    keys = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")
    values = {k: os.environ.get(k, "").strip() for k in keys}
    missing = [k for k, v in values.items() if not v]
    return values, missing


def cloud_client():
    """Return (client, bucket) or raise RuntimeError with a plain-English reason."""
    values, missing = cloud_config()
    if missing:
        raise RuntimeError("Cloud is not set up yet. Missing: " + ", ".join(missing))
    try:
        import boto3
        from botocore.config import Config
    except ImportError:
        raise RuntimeError("The cloud library is not installed. Run: pip install boto3")
    endpoint = os.environ.get("R2_ENDPOINT_URL") or f"https://{values['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com"
    client = boto3.client(
        "s3", endpoint_url=endpoint, aws_access_key_id=values["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=values["R2_SECRET_ACCESS_KEY"], region_name="auto",
        config=Config(connect_timeout=8, read_timeout=30, retries={"max_attempts": 2}))
    return client, values["R2_BUCKET"]


def upload_to_cloud(path):
    client, bucket = cloud_client()
    key = f"stockwise-backups/{path.name}"
    client.upload_file(str(path), bucket, key)
    with db() as con:
        con.execute("""INSERT INTO backup_log(filename,created_at,uploaded_at,cloud_key) VALUES(?,?,?,?)
            ON CONFLICT(filename) DO UPDATE SET uploaded_at=excluded.uploaded_at,cloud_key=excluded.cloud_key""",
                    (path.name, now(), now(), key))
    return key


def friendly_cloud_error(e):
    text = str(e)
    low = text.lower()
    if any(w in low for w in ("could not connect", "name resolution", "connection", "timed out", "timeout", "endpoint")):
        return "Could not reach the cloud. Check your internet connection and try again."
    if any(w in low for w in ("403", "forbidden", "invalidaccesskey", "signature", "access denied")):
        return "The cloud refused the credentials. Check your R2 keys and bucket permissions."
    if "nosuchbucket" in low or "404" in low:
        return "The cloud bucket was not found. Check the R2_BUCKET name."
    return "Cloud problem: " + text


@app.route("/backup", methods=["GET"])
@login_required
def backup():
    files = sorted(BACKUP_DIR.glob("*.db"), reverse=True)
    with db() as con:
        logs = {r["filename"]: r for r in con.execute("SELECT * FROM backup_log").fetchall()}
    rows = [{"name": f.name, "size_kb": max(1, f.stat().st_size // 1024),
             "created": logs[f.name]["created_at"] if f.name in logs else
             datetime.fromtimestamp(f.stat().st_mtime).astimezone().isoformat(timespec="seconds"),
             "uploaded": logs[f.name]["uploaded_at"] if f.name in logs else ""} for f in files]
    _, missing = cloud_config()
    live_kb = max(1, DB_PATH.stat().st_size // 1024) if DB_PATH.exists() else 0
    body = """
    <h2 class="fw-bold">Backups</h2>
    <p class="muted">Your data lives in one local database file on this computer. Save copies locally anytime, and upload them to the cloud whenever you are online.</p>
    <div class="row g-3 mb-3">
    <div class="col-lg-6"><div class="card kpi p-4 h-100" style="--accent:#2f6bff"><h5>1 · Local database</h5>
      <p class="muted mb-2">Live file: <code>stockwise_data/stockwise.db</code> ({{ live_kb }} KB)</p>
      <form method="post" action="{{ url_for('backup_create') }}" class="d-inline"><button class="btn btn-success">Create local backup</button></form>
      <a class="btn btn-outline-secondary" href="{{ url_for('backup_download_live') }}">Download database file</a></div></div>
    <div class="col-lg-6"><div class="card kpi p-4 h-100" style="--accent:#8b5cf6"><h5>2 · Cloud (Cloudflare R2)</h5>
      {% if missing %}<p class="muted mb-2"><span class="tag tag-adj">Not set up</span> Missing: {{ missing|join(', ') }}</p>
      {% else %}<p class="muted mb-2"><span class="tag tag-in">Credentials found</span> Press the buttons below when you are online.</p>{% endif %}
      <form method="post" action="{{ url_for('backup_test_cloud') }}" class="d-inline"><button class="btn btn-outline-secondary">Test cloud connection</button></form>
      <form method="post" action="{{ url_for('backup_upload_now') }}" class="d-inline"><button class="btn btn-success">Back up now &amp; upload to cloud</button></form></div></div></div>
    <div class="card p-3"><h5>Saved backups</h5><div class="table-responsive"><table class="table align-middle"><thead><tr><th>File</th><th>Created</th><th>Size</th><th>Cloud</th><th></th></tr></thead><tbody>
    {% for f in rows %}<tr><td>{{ f.name }}</td><td>{{ f.created }}</td><td>{{ f.size_kb }} KB</td>
    <td>{% if f.uploaded %}<span class="tag tag-in">Uploaded</span> <small class="muted">{{ f.uploaded }}</small>{% else %}<span class="tag tag-adj">Local only</span>{% endif %}</td>
    <td class="text-end"><a class="btn btn-sm btn-outline-secondary" href="{{ url_for('download_backup',filename=f.name) }}">Download</a>
    <form method="post" action="{{ url_for('backup_upload_file',filename=f.name) }}" class="d-inline"><button class="btn btn-sm btn-outline-success">{{ 'Re-upload' if f.uploaded else 'Upload to cloud' }}</button></form></td></tr>
    {% else %}<tr><td colspan="5" class="muted">No backups yet. Press "Create local backup".</td></tr>{% endfor %}</tbody></table></div></div>
    <div class="alert alert-info mt-3"><strong>Tip:</strong> Product photos are stored separately in <code>stockwise_data/uploads</code>. Copy the whole <code>stockwise_data</code> folder now and then for a complete backup.</div>
    {% if missing %}<div class="alert alert-warning"><strong>One-time cloud setup:</strong> create a Cloudflare R2 bucket and set the environment variables R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY and R2_BUCKET, then restart StockWise. Never share these keys.</div>{% endif %}"""
    return page("Backups", body, rows=rows, missing=missing, live_kb=live_kb)


@app.route("/backup/create", methods=["POST"])
@login_required
def backup_create():
    target = create_backup()
    flash(f"Local backup created: {target.name}. Press 'Upload to cloud' when you are online.", "success")
    return redirect(url_for("backup"))


@app.route("/backup/test", methods=["POST"])
@login_required
def backup_test_cloud():
    try:
        client, bucket = cloud_client()
        client.head_bucket(Bucket=bucket)
        flash("Cloud connection works. You can upload backups now.", "success")
    except Exception as e:
        flash(friendly_cloud_error(e), "danger")
    return redirect(url_for("backup"))


@app.route("/backup/upload-now", methods=["POST"])
@login_required
def backup_upload_now():
    target = create_backup()
    try:
        key = upload_to_cloud(target)
        flash(f"Backup created and uploaded to the cloud ({key}).", "success")
    except Exception as e:
        flash(f"Local backup saved ({target.name}), but it was not uploaded. " + friendly_cloud_error(e), "warning")
    return redirect(url_for("backup"))


@app.route("/backup/upload/<path:filename>", methods=["POST"])
@login_required
def backup_upload_file(filename):
    path = BACKUP_DIR / secure_filename(filename)
    if not path.exists() or path.suffix != ".db":
        abort(404)
    try:
        key = upload_to_cloud(path)
        flash(f"{path.name} uploaded to the cloud ({key}).", "success")
    except Exception as e:
        flash("Upload failed. " + friendly_cloud_error(e), "danger")
    return redirect(url_for("backup"))


@app.route("/backup/download-live")
@login_required
def backup_download_live():
    target = create_backup()
    return send_file(target, as_attachment=True, download_name=target.name)


@app.route("/backup/download/<path:filename>")
@login_required
def download_backup(filename):
    name = secure_filename(filename)
    path = BACKUP_DIR / name
    if not path.exists() or path.suffix != ".db":
        abort(404)
    return send_file(path, as_attachment=True)


@app.route("/export.csv")
@login_required
def export_csv():
    with db() as con:
        rows = con.execute("SELECT sku,name,category,unit,cost_price,selling_price,quantity,reorder_level,updated_at FROM products ORDER BY name").fetchall()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["SKU","Product","Category","Unit","Purchase price","Selling price","Quantity","Reorder level","Updated"])
    writer.writerows([tuple(row) for row in rows])
    return send_file(io.BytesIO(output.getvalue().encode("utf-8-sig")), mimetype="text/csv",
                     as_attachment=True, download_name="stockwise_products.csv")


@app.errorhandler(413)
def too_large(_):
    return "Image too large. Maximum upload size is 8 MB.", 413


init_db()

if __name__ == "__main__":
    # Local-only by default. Do not change to 0.0.0.0 unless you understand the security implications.
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "5000")), debug=False)
