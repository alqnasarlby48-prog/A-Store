import os, re, secrets, time, base64, hmac, hashlib, gzip
from datetime import datetime, timezone, timedelta
from functools import wraps
from flask import (Flask, render_template, request, jsonify, session, redirect, url_for, g, flash, abort)
from pymongo import MongoClient
from pymongo.errors import PyMongoError, ServerSelectionTimeoutError
from bson.objectid import ObjectId
from dotenv import load_dotenv

# تحميل متغيرات البيئة (للتشغيل المحلي)
load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "super_secret_key_123456")

# إعدادات الحماية والكوكيز
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
# ⚠️ لو بتشغل الموقع على http (لوكال أو IP بتاع الشبكة) سيبها 0،
# لو شغال على https حط SESSION_COOKIE_SECURE=1 في البيئة.
# لما تكون 1 على http، المتصفح بيرفض يحفظ كوكي الجلسة، والسلة بتفضل فاضية.
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"

# رابط الداتابيز (بيقرا من البيئة الأول)
MONGO_URI = os.environ.get("MONGO_URI", "mongodb+srv://alqnasalrby48_db_user:admin2010@cluster0.rqvh5tx.mongodb.net/?retryWrites=true&w=majority")
DB_NAME = os.environ.get("DB_NAME", "astore_db")
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

# ---- دالة الاتصال بقاعدة البيانات ----
# عميل واحد مشترك: قبل كده كان بيعمل اتصال جديد لكل طلب،
# وده كان بيخلي كل صفحة تاخد ثانية ونص تقريباً (handshake مع Atlas).
_client = None

def db():
    global _client
    if _client is None:
        _client = MongoClient(
            MONGO_URI,
            serverSelectionTimeoutMS=5000,   # لو السيرفر بعيد/واقع بيرجع خطأ بدل ما يعلّق
            connectTimeoutMS=5000,
            socketTimeoutMS=15000,
            maxPoolSize=20,                  # pool واحد لكل عملية، مش اتصال لكل طلب
            minPoolSize=1,
            retryWrites=True,
        )
    return _client.get_database(DB_NAME)

# ---- كاش بسيط في الذاكرة (لكل worker) ----
_cache = {}

def cached(key, ttl, producer):
    hit = _cache.get(key)
    now = time.time()
    if hit and hit[0] > now:
        return hit[1]
    val = producer()
    _cache[key] = (now + ttl, val)
    return val

def cache_clear(*keys):
    if not keys:
        _cache.clear()
        return
    for k in keys:
        _cache.pop(k, None)

# ---- فهارس الداتابيز (بتتعمل مرة واحدة لكل عملية) ----
_indexes_ready = False

def ensure_indexes():
    global _indexes_ready
    if _indexes_ready:
        return
    try:
        d = db()
        d.orders.create_index("code", unique=True)
        d.orders.create_index([("status", 1), ("created_at", -1)])
        d.orders.create_index("payment_status")
        d.books.create_index([("created_at", -1)])
        d.books.create_index([("grade", 1), ("subject", 1), ("teacher", 1)])
        _indexes_ready = True
    except Exception:
        pass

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
        ensure_indexes()
        _db_initialized = True

def settings():
    try:
        return cached("settings", 30, lambda: {r["_id"]: r["value"] for r in db().settings.find()})
    except Exception:
        return DEFAULT_SETTINGS

def fix_id(doc):
    if doc and "_id" in doc:
        doc["id"] = str(doc["_id"])
        doc.pop("_id", None)
    return doc

def num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default

def shipping_for(subtotal):
    """سعر الشحن من إعدادات لوحة الإدارة، مع احترام حد الشحن المجاني."""
    s = settings()
    ship = num(s.get("shipping", 60), 60.0)
    free_over = num(s.get("free_shipping_over", 0), 0.0)
    if free_over > 0 and subtotal >= free_over:
        return 0.0
    return ship

# طرق الدفع: المفتاح اللي بيتخزن، الاسم اللي بيظهر، والإعداد اللي بيفعّلها
PAY_METHODS = [
    ("cod", "الدفع عند الاستلام", "pay_cod"),
    ("vodafone", "فودافون كاش", "pay_vodafone"),
    ("instapay", "إنستا باي", "pay_instapay"),
]
PAY_LABELS = {k: label for k, label, _ in PAY_METHODS}
# الطرق اللي بتطلب رقم عملية تحويل
PAY_NEEDS_REF = {"vodafone", "instapay"}

def enabled_pay_methods():
    s = settings()
    return [{"key": k, "label": label} for k, label, flag in PAY_METHODS if str(s.get(flag, "0")) == "1"]

def pay_enabled(key):
    s = settings()
    for k, _, flag in PAY_METHODS:
        if k == key:
            return str(s.get(flag, "0")) == "1"
    return False

# ---- الأمان (CSRF) ----
def generate_csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]

@app.before_request
def check_csrf():
    if request.method == "POST" and request.endpoint != "paymob_callback":
        token = request.headers.get("X-CSRFToken") or request.form.get("csrf")

        if request.is_json:
            json_data = request.get_json(silent=True) or {}
            token = token or json_data.get("csrf")

        if not hmac.compare_digest(token or "", session.get("csrf", "x")):
            abort(400, "طلب غير صالح (CSRF)")

def admin_required(f):
    @wraps(f)
    def w(*a, **k):
        if not session.get("admin"):
            return redirect(url_for("admin_login", next=request.path))
        return f(*a, **k)
    return w

@app.context_processor
def inject_globals():
    cart = session.get("cart", {})
    return dict(
        csrf_token=generate_csrf_token,
        cart_count=sum(cart.values()),
        S=settings(),
        is_admin=bool(session.get("admin"))
    )

# ---- صفحات المتجر ----
@app.route("/")
def home(): return render_template("A.store(home).html")

@app.route("/books")
def books(): return render_template("A.store(books).html")

@app.route("/cart")
def cart(): return render_template("A.store(bascet).html")

@app.route("/checkout")
def checkout(): return render_template("A.store(checkout).html", pay_methods=enabled_pay_methods())

@app.route("/about")
def about(): return render_template("about.html")

# ---- APIs للمتجر ----
def public_book(b):
    

    """بيمنع إن الغلاف (base64) يتبعت مع كل قائمة كتب — الصورة بتتحمل من /img/<id>."""
    b = fix_id(b)
    img = b.pop("image", None)
    b["has_image"] = bool(img)
    if img:
        b["image_url"] = f"/img/{b['id']}"
    return b

@app.route("/img/<bid>")
def book_image(bid):
    try:
        b = db().books.find_one({"_id": ObjectId(bid)}, {"image": 1})
    except Exception:
        b = None
    if not b or not b.get("image"):
        abort(404)
    data = b["image"]
    if not str(data).startswith("data:"):
        return redirect(data)
    try:
        header, b64 = str(data).split(",", 1)
        mime = header[5:].split(";")[0] or "image/jpeg"
        raw = base64.b64decode(b64)
    except Exception:
        abort(404)
    resp = app.response_class(raw, mimetype=mime)
    resp.headers["Cache-Control"] = "public, max-age=604800"
    resp.set_etag(hashlib.md5(raw).hexdigest())
    return resp.make_conditional(request)

@app.route("/api/books")
def api_books():
    books_list = cached("books", 10, lambda: [public_book(b) for b in db().books.find().sort("_id", -1)])
    return jsonify(books_list)

def cart_contents():
    """السلة من الجلسة + بيانات الكتب + المجاميع (المصدر الوحيد للحساب)."""
    items, subtotal = [], 0.0
    for bid, qty in session.get("cart", {}).items():
        try:
            oid = ObjectId(bid)
        except Exception:
            continue
        b = db().books.find_one({"_id": oid})
        if not b:
            continue
        b = public_book(b)
        b["qty"] = int(qty)
        b["stock"] = int(num(b.get("stock", 0), 0))
        items.append(b)
        subtotal += num(b.get("price", 0)) * int(qty)
    ship = shipping_for(subtotal) if items else 0.0
    return items, subtotal, ship

@app.route("/api/cart", methods=["GET", "POST"])
def api_cart():
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        action, bid = data.get("action"), data.get("book_id")
        c = session.get("cart", {})

        if action == "add":
            try:
                b = db().books.find_one({"_id": ObjectId(bid)})
            except Exception:
                b = None
            if not b:
                return jsonify({"status": "error", "message": "الكتاب مش موجود"}), 404
            if int(num(b.get("stock", 0), 0)) <= 0:
                return jsonify({"status": "error", "message": "الكتاب ده خلص من المخزون"}), 400
            c[bid] = c.get(bid, 0) + 1
            msg = "تمت الإضافة للسلة بنجاح ✅"
        elif action == "remove":
            c.pop(bid, None)
            msg = "تم الحذف"
        elif action == "set":
            try:
                q = int(data.get("qty", 1))
            except (TypeError, ValueError):
                q = 1
            if q <= 0:
                c.pop(bid, None)
            else:
                c[bid] = q
            msg = "تم التحديث"
        else:
            msg = "تم التحديث"

        session["cart"] = c
        session.modified = True
        return jsonify({"status": "ok", "message": msg}), 200

    items, subtotal, ship = cart_contents()
    return jsonify({"items": items, "subtotal": subtotal, "shipping": ship, "total": subtotal + ship})

@app.route("/api/checkout-data")
def api_checkout_data():
    items, subtotal, ship = cart_contents()
   

    return jsonify({
        "cart": {"items": items, "subtotal": subtotal, "shipping": ship, "total": subtotal + ship},
        "settings": settings(),
        "pay_methods": enabled_pay_methods(),
    })

@app.route("/checkout", methods=["POST"])
def api_do_checkout():
    data = request.get_json(silent=True) or {}

    name = (data.get("name") or "").strip()
    phone = (data.get("phone") or "").strip()
    governorate = (data.get("governorate") or "").strip()
    address = (data.get("address") or "").strip()
    notes = (data.get("notes") or "").strip()
    method = (data.get("payment_method") or "").strip()
    ref = (data.get("payment_ref") or "").strip()

    if not name or not phone or not governorate or not address:
        return jsonify({"status": "error", "message": "لازم تكمل الاسم والموبايل والمحافظة والعنوان"}), 400
    if not re.fullmatch(r"01[0-9]{9}", phone):
        return jsonify({"status": "error", "message": "رقم الموبايل غلط، لازم يبدأ بـ 01 ويكون 11 رقم"}), 400

    if method not in PAY_LABELS:
        return jsonify({"status": "error", "message": "اختار طريقة دفع صحيحة"}), 400
    if not pay_enabled(method):
        return jsonify({"status": "error", "message": "طريقة الدفع دي مش متاحة حالياً، اختار طريقة تانية"}), 400
    if method in PAY_NEEDS_REF and not ref:
        return jsonify({"status": "error", "message": "اكتب رقم العملية أو الرقم اللي حوّلت منه"}), 400

    items, subtotal, ship = cart_contents()
    if not items:
        return jsonify({"status": "error", "message": "السلة فارغة"}), 400

    order_items = [{
        "book_id": it["id"],
        "title": it.get("title", ""),
        "teacher": it.get("teacher", ""),
        "price": num(it.get("price", 0)),
        "qty": it["qty"],
    } for it in items]

    # خصم المخزون (لو كتاب خلص، بنرجّع اللي اتخصم)
    done = []
    for it in order_items:
        res = db().books.update_one(
            {"_id": ObjectId(it["book_id"]), "stock": {"$gte": it["qty"]}},
            {"$inc": {"stock": -it["qty"]}}
        )
        if res.matched_count == 0:
            for d in done:
                db().books.update_one({"_id": ObjectId(d["book_id"])}, {"$inc": {"stock": d["qty"]}})
            return jsonify({
                "status": "error",
                "message": f"الكتاب «{it['title']}» مش متوفر بالكمية دي، عدّل السلة وجرب تاني"
            }), 400
        done.append(it)

    code = "K" + secrets.token_hex(3).upper()
    order = {
        "code": code, "name": name, "phone": phone,
        "governorate": governorate, "address": address,
        "notes": notes, "payment_method": PAY_LABELS[method], "payment_method_key": method,
        "payment_ref": ref, "items": order_items,
        "subtotal": subtotal, "shipping": ship,
        "total": subtotal + ship, "status": "جديد", "payment_status": "في انتظار التأكيد",
        "stock_restored": False,
        "created_at": time.time()
    }

    try:
        db().orders.insert_one(order)
    except Exception as e:
        for d in done:
            db().books.update_one({"_id": ObjectId(d["book_id"])}, {"$inc": {"stock": d["qty"]}})
        return jsonify({"status": "error", "message": "حصلت مشكلة وإحنا بنسجل الطلب، جرب تاني"}), 500

    session["cart"] = {}
    session.modified = True
    cache_clear("books")
    

    return jsonify({"status": "success", "url": f"/order/{code}"})

def cairo_time(ts):
    try:
        ts = float(ts)
        try:
            from zoneinfo import ZoneInfo
            dt = datetime.fromtimestamp(ts, ZoneInfo("Africa/Cairo"))
        except Exception:
            dt = datetime.fromtimestamp(ts, timezone(timedelta(hours=2)))
        return dt.strftime("%d/%m/%Y - %I:%M %p")
    except Exception:
        return ""

@app.route("/order/<code>")
def order_done(code):
    o = db().orders.find_one({"code": code})
    if not o:
        abort(404)
    o = fix_id(o)
    return render_template("A.store(order-success).html", order=o, created=cairo_time(o.get("created_at", 0)))

# ---- لوحة الإدارة ----
@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        if request.form.get("user") == ADMIN_USER and request.form.get("password") == ADMIN_PASSWORD:
            session["admin"] = True
            return redirect(url_for("admin_home"))
        flash("بيانات الدخول غلط.")
    return render_template("login.html")

@app.route("/admin/logout")
def admin_logout():
    session.pop("admin", None)
    return redirect(url_for("home"))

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

# ---- APIs للوحة الإدارة ----
@app.route("/api/admin/stats")
@admin_required
def api_admin_stats():
    d = db()
    return jsonify({
        "books": d.books.count_documents({}),
        "new": d.orders.count_documents({"status": "جديد"}),
        "pending": d.orders.count_documents({"payment_status": "في انتظار التأكيد"}),
        "low": d.books.count_documents({"stock": {"$lte": 3}}),
        "revenue": sum(num(o.get("total", 0)) for o in d.orders.find({"payment_status": "مدفوع"}))
    })

@app.route("/api/admin/books/<bid>")
@admin_required
def api_admin_book(bid):
    try:
        b = db().books.find_one({"_id": ObjectId(bid)})
    except Exception:
        b = None
    if not b:
        return jsonify({"status": "error", "message": "الكتاب مش موجود"}), 404
    return jsonify(fix_id(b))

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
    if f.get("old_price"):
        book["old_price"] = float(f.get("old_price"))

    if img: book["image"] = img

    if bid:
        db().books.update_one({"_id": ObjectId(bid)}, {"$set": book})
    else:
        book["created_at"] = time.time()
        db().books.insert_one(book)
    cache_clear("books")
    return jsonify({"status": "success"})

@app.route("/admin/books/delete/<bid>", methods=["POST"])
@admin_required
def api_delete_book(bid):
    db().books.delete_one({"_id": ObjectId(bid)})
    cache_clear("books")
    return jsonify({"status": "success"})

@app.route("/api/admin/orders")
@admin_required
def api_admin_orders():
    return jsonify([fix_id(o) for o in db().orders.find().sort("_id", -1)])

@app.route("/api/admin/orders/<code>")
@admin_required
def api_admin_order(code):
    o = db().orders.find_one({"code": code})
    if not o:
        return jsonify({"status": "error", "message": "الطلب مش موجود"}), 404
    o = fix_id(o)
    o["created_at_text"] = cairo_time(o.get("created_at", 0))
    return jsonify(o)

@app.route("/admin/orders/<code>", methods=["POST"])
@admin_required
def api_update_order(code):
    data = request.get_json(silent=True) or {}
    o = db().orders.find_one({"code": code})
    if not o:
        return jsonify({"status": "error", "message": "الطلب مش موجود"}), 404

    new_status = data.get("status", o.get("status"))
    updates = {
        "status": new_status,
        "payment_status": data.get("payment_status", o.get("payment_status")),
    }

    items = o.get("items") or []
    # إلغاء الطلب بيرجّع المخزون، والرجوع عن الإلغاء بيخصمه تاني
    if new_status == "ملغي" and not o.get("stock_restored") and items:
        for it in items:
            try:
                db().books.update_one({"_id": ObjectId(it["book_id"])}, {"$inc": {"stock": int(it["qty"])}})
            except Exception:
                pass
        updates["stock_restored"] = True
    elif new_status != "ملغي" and o.get("stock_restored") and items:
        for it in items:
            try:
                db().books.update_one({"_id": ObjectId(it["book_id"])}, {"$inc": {"stock": -int(it["qty"])}})
            except Exception:
                pass
        updates["stock_restored"] = False

    db().orders.update_one({"code": code}, {"$set": updates})
    if items:
        cache_clear("books")
    return jsonify({"status": "success"})

@app.route("/admin/settings", methods=["POST"])
@admin_required
def api_update_settings():
    data = request.get_json(silent=True) or {}
    for k, v in data.items():
        db().settings.update_one({"_id": k}, {"$set": {"value": v}}, upsert=True)
    cache_clear("settings")
    return jsonify({"status": "success"})

# ---- سرعة: ضغط الردود النصية + كاش للملفات الثابتة ----
GZIP_TYPES = ("text/html", "text/css", "text/javascript", "application/javascript", "application/json", "image/svg+xml")

@app.after_request
def speed_headers(resp):
    if request.path.startswith("/static/"):
        ext = request.path.rsplit(".", 1)[-1].lower()
        

        resp.headers["Cache-Control"] = "public, max-age=3600" if ext in ("css", "js") else "public, max-age=604800"
        return resp

    if (not resp.direct_passthrough and resp.status_code < 300
            and resp.mimetype in GZIP_TYPES
            and "gzip" in (request.headers.get("Accept-Encoding") or "")):
        data = resp.get_data()
        if len(data) >= 600:
            resp.set_data(gzip.compress(data, 6))
            resp.headers["Content-Encoding"] = "gzip"
            resp.headers["Vary"] = "Accept-Encoding"
            resp.headers["Content-Length"] = str(len(resp.get_data()))
    return resp

# ---- لو الداتابيز مش متاحة، رسالة واضحة بدل traceback ----
@app.errorhandler(ServerSelectionTimeoutError)
@app.errorhandler(PyMongoError)
def db_unavailable(e):
    msg = "مش قادر أوصل لقاعدة البيانات. اتأكد من MONGO_URI والإنترنت، وإن IP الجهاز مضاف في Atlas (Network Access)."
    if request.path.startswith("/api/"):
        return jsonify({"status": "error", "message": msg}), 503
    return (f"<html dir='rtl'><body style='background:#0b0f14;color:#fff;font-family:sans-serif;text-align:center;padding:60px'>"
            f"<h2>قاعدة البيانات مش متاحة</h2><p>{msg}</p></body></html>", 503)

# تشغيل التطبيق
if __name__ == "__main__":
    try:
        db().command("ping")
        print("✅ متصل بقاعدة البيانات:", DB_NAME)
    except Exception as e:
        print("❌ مش قادر أوصل لقاعدة البيانات:", type(e).__name__, e)
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 3000)), debug=True)