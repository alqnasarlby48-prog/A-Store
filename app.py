"""A-STORE: MongoDB Edition for Render deployment."""
import hashlib, hmac, json, os, secrets, time, base64
from urllib.parse import parse_qs, unquote, urlparse
from functools import wraps
from threading import Lock
from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for, jsonify)
from werkzeug.utils import secure_filename
from pymongo import MongoClient
from bson.objectid import ObjectId

BASE = os.path.dirname(os.path.abspath(__file__))
MONGO_URI = os.environ.get("MONGO_URI", "")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024

def _secret():
    configured = os.environ.get("SECRET_KEY", "")
    if configured: return configured
    p = os.path.join(BASE, "instance", "secret.key")
    if not os.path.exists(p):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f: f.write(secrets.token_hex(32))
    return open(p, encoding="utf-8").read().strip()

app.secret_key = _secret()
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "None" if MONGO_URI else "Lax"
app.config["SESSION_COOKIE_SECURE"] = bool(MONGO_URI)
app.config["SESSION_COOKIE_NAME"] = "astore_session"
app.config["PERMANENT_SESSION_LIFETIME"] = 60 * 60 * 12

ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

DEFAULT_GRADES = ["الصف الأول الثانوي", "الصف الثاني الثانوي (البكالوريا)", "الصف الثالث الثانوي"]
DEFAULT_SUBJECTS = ["أحياء", "كيمياء", "فيزياء", "عربي", "رياضيات", "لغة فرنسية", "لغة إنجليزية", "تاريخ", "فلسفة", "علم النفس","البرمحه"]
ORDER_STATUSES = {"new": "جديد", "confirmed": "مؤكد", "shipped": "تم الشحن", "delivered": "تم التسليم", "cancelled": "ملغي"}
PAY_STATUSES = {"unpaid": "غير مدفوع", "pending": "في انتظار التأكيد", "paid": "مدفوع", "failed": "فشل"}
PAY_METHODS = {"cod": "الدفع عند الاستلام", "vodafone": "فودافون كاش", "instapay": "إنستا باي", "card": "بطاقة بنكية"}

def db():
    if "db" not in g:
        g.db = MongoClient(MONGO_URI).get_database("astore_db")
    return g.db

@app.teardown_appcontext
def close_db(_):
    g.pop("db", None)

DEFAULT_SETTINGS = {
    "store_name": "A STORE", "shipping": "40", "free_shipping_over": "0",
    "pay_cod": "1", "pay_vodafone": "0", "pay_instapay": "0", "pay_card": "0",
    "vodafone_number": "", "instapay_address": "",
}

def init_db():
    d = db()
    if d.settings.count_documents({}) == 0:
        for k, v in DEFAULT_SETTINGS.items(): d.settings.insert_one({"_id": k, "value": v})

_db_initialized = False
_db_init_lock = Lock()

@app.before_request
def ensure_db_initialized():
    global _db_initialized
    if _db_initialized:
        return
    with _db_init_lock:
        if not _db_initialized:
            init_db()
            _db_initialized = True

def settings():
    return {r["_id"]: r["value"] for r in db().settings.find()}

def fix_id(doc):
    if doc and "_id" in doc:
        doc["id"] = str(doc["_id"])
    return doc

def csrf_token():
    if "csrf" not in session: session["csrf"] = secrets.token_hex(16)
    return session["csrf"]

@app.before_request
def check_csrf():
    if request.method == "POST" and request.endpoint != "paymob_callback":
        token = request.headers.get("X-CSRFToken") or request.form.get("csrf") or (request.json.get("csrf") if request.is_json else None)
        if not hmac.compare_digest(token or "", session.get("csrf", "x")):
            abort(400, "طلب غير صالح (CSRF)")

def admin_required(f):
    @wraps(f)
    def w(*a, **k):
        if not session.get("admin"): return redirect(url_for("admin_login", next=request.path))
        return f(*a, **k)
    return w

@app.context_processor
def inject():
    cart = session.get("cart", {})
    return dict(csrf=csrf_token, cart_count=sum(cart.values()), S=settings(), PAY_METHODS=PAY_METHODS,
                ORDER_STATUSES=ORDER_STATUSES, PAY_STATUSES=PAY_STATUSES, is_admin=bool(session.get("admin")))

# 1. صفحات الـ HTML (Templates)
@app.route("/")
def home(): return render_template("A.store(home).html")

@app.route("/books")
def books(): return render_template("A.store(books).html")

@app.route("/cart")
def cart(): return render_template("A.store(bascet).html")

@app.route("/checkout")
def checkout(): return render_template("A.store(checkout).html")

@app.route("/about")
def about(): return render_template("about.html")

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        if request.form.get("user") == ADMIN_USER and request.form.get("password") == ADMIN_PASSWORD:
            session["admin"] = True; return redirect(url_for("admin_home"))
        flash("بيانات الدخول غلط.")
    return "صفحة تسجيل الدخول (اكتب هنا كود HTML للوجين أو استخدم اللي في الكود القديم)"

@app.route("/admin")
@admin_required
def admin_home(): return render_template("A.store(admin).html")

@app.route("/admin/books")
@admin_required
def admin_books(): return render_template("A.store(admin-books).html")

@app.route("/admin/books/new")
@admin_required
def admin_books_new(): return render_template("A.store(admin-books-form).html")

@app.route("/admin/books/edit/<bid>")
@admin_required
def admin_books_edit(bid): return render_template("A.store(admin-books-form).html")

@app.route("/admin/orders")
@admin_required
def admin_orders(): return render_template("A.store(admin-orders).html")

@app.route("/admin/orders/<code>")
@admin_required
def admin_order_details(code): return render_template("A.store(admin-order-details).html")

@app.route("/admin/settings")
@admin_required
def admin_settings(): return render_template("A.store(admin-settings).html")

# 2. APIs للـ Frontend
@app.route("/api/books")
def api_books():
    books = [fix_id(b) for b in db().books.find().sort("_id", -1)]
    return jsonify(books)

@app.route("/api/cart", methods=["GET", "POST"])
def api_cart():
    if request.method == "POST":
        data = request.json
        action, bid = data.get("action"), data.get("book_id")
        c = session.get("cart", {})
        if action == "add": c[bid] = c.get(bid, 0) + 1
        elif action == "remove": c.pop(bid, None)
        elif action == "set":
            q = int(data.get("qty", 1))
            if q <= 0: c.pop(bid, None)
            else: c[bid] = q
        session["cart"] = c; session.modified = True
        return jsonify({"status": "ok", "message": "تم التحديث"}), 200
    
    items, subtotal = [], 0
    for bid, qty in session.get("cart", {}).items():
        b = db().books.find_one({"_id": ObjectId(bid)})
        if b:
            b = fix_id(b); b["qty"] = qty
            items.append(b); subtotal += b["price"] * qty
    return jsonify({"items": items, "subtotal": subtotal, "shipping": 60})

@app.route("/api/checkout-data")
def api_checkout_data():
    s = settings()
    items, subtotal = [], 0
    for bid, qty in session.get("cart", {}).items():
        b = db().books.find_one({"_id": ObjectId(bid)})
        if b:
            b = fix_id(b); b["qty"] = qty
            items.append(b); subtotal += b["price"] * qty
    return jsonify({"cart": {"items": items, "subtotal": subtotal, "shipping": 60}, "settings": s})

@app.route("/checkout", methods=["POST"])
def api_do_checkout():
    data = request.json
    items, subtotal = [], 0
    for bid, qty in session.get("cart", {}).items():
        b = db().books.find_one({"_id": ObjectId(bid)})
        if b:
            items.append((b, qty)); subtotal += b["price"] * qty

    code = "K" + secrets.token_hex(3).upper()
    order = {
        "code": code, "name": data.get("name"), "phone": data.get("phone"),
        "governorate": data.get("governorate"), "address": data.get("address"),
        "notes": data.get("notes"), "payment_method": data.get("payment_method"),
        "payment_ref": data.get("payment_ref"), "subtotal": subtotal, "shipping": 60,
        "total": subtotal + 60, "status": "new", "payment_status": "pending", "created_at": time.time()
    }
    db().orders.insert_one(order)
    session["cart"] = {}
    return jsonify({"status": "success", "url": f"/order/{code}"})

@app.route("/order/<code>")
def order_done(code):
    return f"<h1>تم الطلب بنجاح! رقم طلبك: {code}</h1>"

# 3. APIs للوحة الإدارة
@app.route("/api/admin/stats")
@admin_required
def api_admin_stats():
    d = db()
    return jsonify({
        "books": d.books.count_documents({}),
        "new": d.orders.count_documents({"status": "new"}),
        "pending": d.orders.count_documents({"payment_status": "pending"}),
        "low": d.books.count_documents({"stock": {"$lte": 3}}),
        "revenue": sum(o.get("total", 0) for o in d.orders.find({"payment_status": "paid"}))
    })

@app.route("/admin/books/new", methods=["POST"])
@app.route("/admin/books/edit/<bid>", methods=["POST"])
@admin_required
def api_save_book(bid=None):
    f = request.form
    img = None
    file = request.files.get("image")
    if file and file.filename:
        encoded = base64.b64encode(file.read()).decode('utf-8')
        img = f"data:{file.content_type};base64,{encoded}"

    book = {
        "title": f["title"], "teacher": f["teacher"], "grade": f["grade"], "subject": f["subject"],
        "price": float(f["price"]), "stock": int(f["stock"]), "description": f["description"],
        "featured": 1 if f.get("featured") == "1" else 0
    }
    if img: book["image"] = img
    if bid: db().books.update_one({"_id": ObjectId(bid)}, {"$set": book})
    else: book["created_at"] = time.time(); db().books.insert_one(book)
    return jsonify({"status": "success"})

@app.route("/admin/books/delete/<bid>", methods=["POST"])
@admin_required
def api_delete_book(bid):
    db().books.delete_one({"_id": ObjectId(bid)})
    return jsonify({"status": "success"})

@app.route("/api/admin/orders")
@admin_required
def api_admin_orders():
    return jsonify([fix_id(o) for o in db().orders.find().sort("_id", -1)])

@app.route("/admin/orders/<code>", methods=["POST"])
@admin_required
def api_update_order(code):
    data = request.json
    db().orders.update_one({"code": code}, {"$set": {"status": data["status"], "payment_status": data["payment_status"]}})
    return jsonify({"status": "success"})

@app.route("/admin/settings", methods=["POST"])
@admin_required
def api_update_settings():
    data = request.json
    for k, v in data.items():
        db().settings.update_one({"_id": k}, {"$set": {"value": v}}, upsert=True)
    return jsonify({"status": "success"})

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 3000)))