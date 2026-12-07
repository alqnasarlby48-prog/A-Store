import os, secrets, time, base64, hmac, hashlib
from functools import wraps
from flask import (Flask, render_template, request, jsonify, session, redirect, url_for, g, flash, abort)
from pymongo import MongoClient
from bson.objectid import ObjectId
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "super_secret_key_123456")
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = False 

MONGO_URI = os.environ.get("MONGO_URI", "mongodb+srv://alqnasalrby48_db_user:admin2010@cluster0.rqvh5tx.mongodb.net/?retryWrites=true&w=majority")
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

def db():
    if "db" not in g:
        g.db = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000).get_database("astore_db")
    return g.db

@app.teardown_appcontext
def close_db(_):
    g.pop("db", None)

DEFAULT_SETTINGS = {
    "store_name": "A STORE", "shipping": "60", "free_shipping_over": "0",
    "pay_cod": "1", "pay_vodafone": "1", "pay_instapay": "1", "pay_card": "0",
    "vodafone_number": "", "instapay_address": "",
}

def init_db():
    d = db()
    if d.settings.count_documents({}) == 0:
        for k, v in DEFAULT_SETTINGS.items(): 
            d.settings.insert_one({"_id": k, "value": v})

_db_initialized = False

@app.before_request
def ensure_db_initialized():
    global _db_initialized
    if not _db_initialized:
        init_db()
        _db_initialized = True

def settings():
    try:
        return {r["_id"]: r["value"] for r in db().settings.find()}
    except Exception:
        return DEFAULT_SETTINGS

def fix_id(doc):
    if doc and "_id" in doc:
        doc["id"] = str(doc["_id"])
        doc.pop("_id", None)
    return doc

def generate_csrf_token():
    if "csrf" not in session: 
        session["csrf"] = secrets.token_hex(16)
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
def inject_globals():
    cart = session.get("cart", {})
    return dict(csrf_token=generate_csrf_token, cart_count=sum(cart.values()), S=settings(), is_admin=bool(session.get("admin")))

@app.route("/")
def home(): return render_template("A.store(home).html")

@app.route("/books")
def books(): return render_template("A.store(books).html")

@app.route("/cart")
def cart(): return render_template("A.store(bascet).html")

@app.route("/checkout", methods=["POST"])
def api_do_checkout():
    data = request.json
    items, subtotal = [], 0
    
    # تجميع المنتجات من السلة
    for bid, qty in session.get("cart", {}).items():
        try:
            b = db().books.find_one({"_id": ObjectId(bid)})
            if b:
                items.append((b, qty))
                subtotal += float(b["price"]) * qty
        except: pass

    if not items:
        return jsonify({"status": "error", "message": "السلة فارغة"}), 400

    code = "K" + secrets.token_hex(3).upper()
    order = {
        "code": code, "name": data.get("name"), "phone": data.get("phone"),
        "governorate": data.get("governorate"), "address": data.get("address"),
        "notes": data.get("notes"), "payment_method": data.get("payment_method"),
        "payment_ref": data.get("payment_ref"), "subtotal": subtotal, "shipping": 60,
        "total": subtotal + 60, "status": "جديد", "payment_status": "في انتظار التأكيد", 
        "created_at": time.time()
    }
    
    try:
        db().orders.insert_one(order)
        session["cart"] = {} # تفريغ السلة بعد الطلب
        return jsonify({"status": "success", "url": f"/order/{code}"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
@app.route("/about")
def about(): return render_template("about.html")

@app.route("/api/books")
def api_books():
    books_list = [fix_id(b) for b in db().books.find().sort("_id", -1)]
    return jsonify(books_list)

@app.route("/api/cart", methods=["GET", "POST"])
def api_cart():
    if request.method == "POST":
        data = request.json
        action, bid = data.get("action"), data.get("book_id")
        c = session.get("cart", {})
        msg = "تم التحديث"
        if action == "add": c[bid] = c.get(bid, 0) + 1; msg = "تمت الإضافة للسلة بنجاح ✅"
        elif action == "remove": c.pop(bid, None); msg = "تم الحذف"
        elif action == "set":
            q = int(data.get("qty", 1))
            if q <= 0: c.pop(bid, None)
            else: c[bid] = q
        session["cart"] = c; session.modified = True
        return jsonify({"status": "ok", "message": msg}), 200
    
    items, subtotal = [], 0
    for bid, qty in session.get("cart", {}).items():
        b = db().books.find_one({"_id": ObjectId(bid)})
        if b:
            b = fix_id(b); b["qty"] = qty
            items.append(b); subtotal += float(b["price"]) * qty
    return jsonify({"items": items, "subtotal": subtotal, "shipping": 60})

@app.route("/api/checkout-data")
def api_checkout_data():
    items, subtotal = [], 0
    for bid, qty in session.get("cart", {}).items():
        b = db().books.find_one({"_id": ObjectId(bid)})
        if b:
            b = fix_id(b); b["qty"] = qty
            items.append(b); subtotal += float(b["price"]) * qty
    return jsonify({"cart": {"items": items, "subtotal": subtotal, "shipping": 60}, "settings": settings()})

@app.route("/checkout", methods=["POST"])
def api_do_checkout():
    data = request.json
    items, subtotal = [], 0
    for bid, qty in session.get("cart", {}).items():
        b = db().books.find_one({"_id": ObjectId(bid)})
        if b: items.append((b, qty)); subtotal += float(b["price"]) * qty

    code = "K" + secrets.token_hex(3).upper()
    order = {
        "code": code, "name": data.get("name"), "phone": data.get("phone"),
        "governorate": data.get("governorate"), "address": data.get("address"),
        "notes": data.get("notes"), "payment_method": data.get("payment_method"),
        "payment_ref": data.get("payment_ref"), "subtotal": subtotal, "shipping": 60,
        "total": subtotal + 60, "status": "جديد", "payment_status": "في انتظار التأكيد", "created_at": time.time()
    }
    db().orders.insert_one(order)
    session["cart"] = {}
    return jsonify({"status": "success", "url": f"/order/{code}"})

@app.route("/order/<code>")
def order_done(code):
    return f"<h1 style='text-align:center; margin-top:50px;'>تم الطلب بنجاح! رقم طلبك: {code}</h1>"

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        if request.form.get("user") == ADMIN_USER and request.form.get("password") == ADMIN_PASSWORD:
            session["admin"] = True; return redirect(url_for("admin_home"))
        flash("بيانات الدخول غلط.")
    return render_template("login.html")

@app.route("/admin/logout")
def admin_logout():
    session.pop("admin", None); return redirect(url_for("home"))

@app.route("/admin")
@admin_required
def admin_home(): return render_template("A.store(admin).html")

@app.route("/admin/books")
@admin_required
def admin_books(): return render_template("A.store(admin-books).html")

@app.route("/admin/books/new")
@app.route("/admin/books/edit/<bid>")
@admin_required
def admin_books_new(bid=None): return render_template("A.store(admin-books-form).html")

@app.route("/admin/orders")
@admin_required
def admin_orders(): return render_template("A.store(admin-orders).html")

@app.route("/admin/orders/<code>")
@admin_required
def admin_order_details(code): return render_template("A.store(admin-order-details).html")

@app.route("/admin/settings")
@admin_required
def admin_settings(): return render_template("A.store(admin-settings).html")

@app.route("/api/admin/stats")
@admin_required
def api_admin_stats():
    d = db()
    return jsonify({
        "books": d.books.count_documents({}),
        "new": d.orders.count_documents({"status": "جديد"}),
        "pending": d.orders.count_documents({"payment_status": "في انتظار التأكيد"}),
        "low": d.books.count_documents({"stock": {"$lte": 3}}),
        "revenue": sum(o.get("total", 0) for o in d.orders.find({"payment_status": "مدفوع"}))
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
        "price": float(f["price"]), "stock": int(f["stock"]), "description": f.get("description", ""),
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
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 3000)), debug=True, threaded=True)