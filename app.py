import os, re, secrets, time, base64, hmac, hashlib, gzip, json, threading
import urllib.parse, urllib.request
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

SECRET_KEY = os.environ.get("SECRET_KEY", "").strip()
if not SECRET_KEY:
    SECRET_KEY = secrets.token_hex(32)
    print("⚠️  SECRET_KEY مش متحدد في البيئة — باستخدام مفتاح مؤقت، والجلسات هتتصفّر مع كل تشغيل.")
app.secret_key = SECRET_KEY

# إعدادات الحماية والكوكيز
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
# ⚠️ لو بتشغل الموقع على http (لوكال أو IP بتاع الشبكة) سيبها 0،
# لو شغال على https حط SESSION_COOKIE_SECURE=1 في البيئة.
# لما تكون 1 على http، المتصفح بيرفض يحفظ كوكي الجلسة، والسلة بتفضل فاضية.
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"

# رابط الداتابيز (بيقرا من البيئة الأول)
# ⚠️ كل الإعدادات الحساسة من البيئة بس، ومفيش أي قيمة افتراضية في الكود.
MONGO_URI = os.environ.get("MONGO_URI", "").strip()
DB_NAME = os.environ.get("DB_NAME", "astore_db")
ADMIN_USER = (os.environ.get("ADMIN_USER", "admin").strip() or "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "").strip()  # فاضي = الدخول للإدارة مقفول

class ConfigError(Exception):
    """إعداد ناقص في البيئة."""
    pass

# ---- دالة الاتصال بقاعدة البيانات ----
# عميل واحد مشترك: قبل كده كان بيعمل اتصال جديد لكل طلب،
# وده كان بيخلي كل صفحة تاخد ثانية ونص تقريباً (handshake مع Atlas).
_client = None

def db():
    global _client
    if not MONGO_URI:
        raise ConfigError()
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
        d.orders.create_index([("created_at", -1)])   # ترتيب الطلبات وإحصائيات الفترات
        d.books.create_index([("created_at", -1)])
        d.books.create_index([("grade", 1), ("subject", 1), ("teacher", 1)])
        _indexes_ready = True
    except Exception:
        pass

DEFAULT_SETTINGS = {
    "store_name": "A STORE", "shipping": "60", "free_shipping_over": "0",
    "pay_cod": "1", "pay_vodafone": "1", "pay_instapay": "1", "pay_card": "0",
    # أقصى عدد كتب في الطلب الواحد (بيتعدل من صفحة الإعدادات وبيتنفذ هنا)
    "max_books_per_order": "2",
    "vodafone_number": "", "instapay_address": "",
    # إشعارات الطلبات: تيليجرام (الأساسي، مفعّل افتراضيًا) + واتساب CallMeBot (بديل)
    # + ntfy (إشعار على الموبايل من غير بوت ولا تسجيل)
    "notify_telegram": "1", "notify_tg_token": "", "notify_tg_chatid": "",
    "notify_whatsapp": "0", "notify_wa_phone": "", "notify_wa_apikey": "",
    "notify_ntfy": "0", "notify_ntfy_topic": "",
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

def read_settings():
    return {r["_id"]: r["value"] for r in db().settings.find()}

def settings(fresh=False):
    """إعدادات المتجر المحفوظة.

    fresh=True بيقرا من الداتابيز على طول وبيتخطى الكاش: صفحة الإعدادات في لوحة
    الإدارة لازم تعرض اللي محفوظ فعلاً، مش نسخة قديمة عالقة في كاش worker تاني.
    """
    try:
        if fresh:
            return read_settings()
        return cached("settings", 30, read_settings)
    except Exception:
        return dict(DEFAULT_SETTINGS)

def settings_for_admin():
    """كل الإعدادات (الافتراضي + اللي محفوظ) عشان الفورم يفتح على القيم الحقيقية."""
    s = dict(DEFAULT_SETTINGS)
    s.update(settings(fresh=True))
    return s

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

# حالات الطلب والدفع بالترتيب اللي بتظهر بيه في اللوحة
ORDER_STATUSES = ["جديد", "مؤكد", "تم الشحن", "تم التسليم", "ملغي"]
PAY_STATUSES = ["في انتظار التأكيد", "مدفوع", "فشل"]

def enabled_pay_methods():
    s = settings()
    return [{"key": k, "label": label} for k, label, flag in PAY_METHODS if str(s.get(flag, "0")) == "1"]

def pay_enabled(key):
    s = settings()
    for k, _, flag in PAY_METHODS:
        if k == key:
            return str(s.get(flag, "0")) == "1"
    return False

# ---- الحد الأقصى لعدد الكتب في الطلب الواحد ----
MAX_BOOKS_DEFAULT = 2

def max_books_limit():
    """الحد الأقصى لعدد الكتب في الطلب الواحد من الإعدادات.

    بيرجع 0 لو الإعداد متسجل بصفر أو بقيمة مش رقم، ومعناها مفيش حد أقصى.
    لو الإعداد مش موجود أصلاً (داتابيز قديمة) بنرجع للافتراضي.
    """
    s = settings()
    raw = s.get("max_books_per_order", None)
    if raw is None:
        return MAX_BOOKS_DEFAULT
    try:
        n = int(float(str(raw).strip()))
    except (TypeError, ValueError):
        return MAX_BOOKS_DEFAULT
    return n if n > 0 else 0

def books_phrase(n):
    """صيغة عربية سليمة لعدد الكتب: كتاب واحد / كتابين / 3 كتب / 11 كتاب."""
    n = int(num(n, 0))
    if n == 1:
        return "كتاب واحد"
    if n == 2:
        return "كتابين"
    if 3 <= n <= 10:
        return f"{n} كتب"
    return f"{n} كتاب"

def limit_message(limit=None):
    """رسالة واحدة للعميل في السلة وصفحة الدفع."""
    limit = max_books_limit() if limit is None else limit
    return f"الحد الأقصى {books_phrase(limit)} في الطلب الواحد. شيل كتاب وجرب تاني."

def cart_qty_total(cart):
    return sum(int(num(q, 0)) for q in (cart or {}).values())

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
        is_admin=bool(session.get("admin")),
        money=money,
        today_text=today_text,
        max_books=max_books_limit(),
        books_phrase=books_phrase,
    )

# ---- صفحات المتجر ----
@app.route("/")
def home():
    # التصميم الجديد بيرندر الكتب من الداتابيز مش من كود ثابت
    try:
        books = [public_book(b) for b in db().books.find().sort("_id", -1).limit(6)]
    except Exception:
        books = []
    return render_template("A.store(home).html", books=books)

@app.route("/books")
def books():
    """صفحة الكتب بالتصميم الجديد — الفلترة والترقيم على السيرفر."""
    q = (request.args.get("q") or "").strip()
    grade = (request.args.get("grade") or "").strip()
    subject = (request.args.get("subject") or "").strip()
    teacher = (request.args.get("teacher") or "").strip()
    sort = (request.args.get("sort") or "featured").strip()
    try:
        page = max(1, int(request.args.get("page") or 1))
    except (TypeError, ValueError):
        page = 1

    flt = {}
    if grade: flt["grade"] = grade
    if subject: flt["subject"] = subject
    if teacher: flt["teacher"] = teacher
    if q:
        rx = re.compile(re.escape(q), re.IGNORECASE)
        flt["$or"] = [{"title": rx}, {"teacher": rx}, {"subject": rx}, {"description": rx}]

    order = [("_id", -1)]
    if sort == "featured": order = [("featured", -1), ("_id", -1)]
    elif sort == "price-asc": order = [("price", 1), ("_id", -1)]
    elif sort == "price-desc": order = [("price", -1), ("_id", -1)]

    per_page = 12
    try:
        total = db().books.count_documents(flt)
        books_list = [public_book(b) for b in db().books.find(flt).sort(order).skip((page - 1) * per_page).limit(per_page)]
        facets = list(db().books.find({}, {"grade": 1, "subject": 1, "teacher": 1}))
    except Exception:
        total, books_list, facets = 0, [], []

    def distinct(key):
        return sorted({(d.get(key) or "").strip() for d in facets} - {""})

    pages = max(1, (total + per_page - 1) // per_page)

    def page_url(n):
        args = {}
        for k, v in (("q", q), ("grade", grade), ("subject", subject), ("teacher", teacher), ("sort", sort)):
            if v: args[k] = v
        args["page"] = n
        return url_for("books", **args)

    return render_template(
        "A.store(books).html",
        books=books_list, total=total, pages=pages,
        grades=distinct("grade"), subjects=distinct("subject"), teachers=distinct("teacher"),
        f={"q": q, "grade": grade, "subject": subject, "teacher": teacher, "sort": sort},
        sort_options=[("featured", "المميزة أولاً"), ("price-asc", "السعر: من الأقل للأعلى"), ("price-desc", "السعر: من الأعلى للأقل")],
        page_links=[{"n": n, "url": page_url(n), "active": n == page} for n in range(1, pages + 1)],
        prev_url=page_url(page - 1) if page > 1 else None,
        next_url=page_url(page + 1) if page < pages else None,
    )

@app.route("/offers")
def offers():
    """صفحة العروض بالتصميم الجديد — الفلترة والترتيب والترقيم على السيرفر."""
    q = (request.args.get("q") or "").strip()
    grade = (request.args.get("grade") or "").strip()
    subject = (request.args.get("subject") or "").strip()
    teacher = (request.args.get("teacher") or "").strip()
    sort = (request.args.get("sort") or "discount-desc").strip()
    try:
        min_discount = int(float(request.args.get("min_discount") or 0))
    except (TypeError, ValueError):
        min_discount = 0
    min_discount = max(0, min(100, min_discount))
    try:
        page = max(1, int(request.args.get("page") or 1))
    except (TypeError, ValueError):
        page = 1

    flt = {"discount": {"$gt": 0}} if min_discount <= 0 else {"discount": {"$gte": min_discount}}
    if grade: flt["grade"] = grade
    if subject: flt["subject"] = subject
    if teacher: flt["teacher"] = teacher
    if q:
        rx = re.compile(re.escape(q), re.IGNORECASE)
        flt["$or"] = [{"title": rx}, {"teacher": rx}, {"subject": rx}]

    order = OFFERS_SORTS.get(sort) or OFFERS_SORTS["discount-desc"]
    per_page = OFFERS_PER_PAGE
    try:
        total = db().books.count_documents(flt)
        pages = max(1, (total + per_page - 1) // per_page)
        page = min(page, pages)
        cursor = db().books.find(flt).sort(order).skip((page - 1) * per_page).limit(per_page)
        offers_list = [public_book(b) for b in cursor]
        facets = list(db().books.find({}, {"grade": 1, "subject": 1, "teacher": 1}))
    except Exception:
        total, pages, offers_list, facets = 0, 1, [], []

    def distinct(key):
        return sorted({(d.get(key) or "").strip() for d in facets} - {""})

    def page_url(n, **over):
        args = {}
        for k, v in (("q", q), ("grade", grade), ("subject", subject), ("teacher", teacher), ("sort", sort)):
            if v: args[k] = v
        if min_discount: args["min_discount"] = min_discount
        args.update(over)
        args["page"] = n
        return url_for("offers", **args)

    def pill_url(val):
        args = {}
        for k, v in (("q", q), ("grade", grade), ("subject", subject), ("teacher", teacher), ("sort", sort)):
            if v: args[k] = v
        if val: args["min_discount"] = val
        return url_for("offers", **args)

    def sort_url(val):
        args = {}
        for k, v in (("q", q), ("grade", grade), ("subject", subject), ("teacher", teacher)):
            if v: args[k] = v
        if min_discount: args["min_discount"] = min_discount
        args["sort"] = val
        return url_for("offers", **args)

    return render_template(
        "A.store(offers).html",
        offers=offers_list, total=total, pages=pages, min_discount=min_discount,
        grades=distinct("grade"), subjects=distinct("subject"), teachers=distinct("teacher"),
        f={"q": q, "grade": grade, "subject": subject, "teacher": teacher, "sort": sort},
        discount_pills=[(0, "كل الخصومات"), (15, "15% فأكثر"), (25, "25% فأكثر"), (30, "30% فأكثر")],
        sort_options=[("discount-desc", "الأعلى خصماً"), ("featured", "المميزة أولاً"),
                      ("price-asc", "السعر: من الأقل للأعلى"), ("price-desc", "السعر: من الأعلى للأقل")],
        page_links=[{"n": n, "url": page_url(n), "active": n == page} for n in range(1, pages + 1)],
        prev_url=page_url(page - 1) if page > 1 else None,
        next_url=page_url(page + 1) if page < pages else None,
        pill_url=pill_url, sort_url=sort_url,
    )

@app.route("/cart")
def cart():
    items, subtotal, ship = cart_contents()
    in_cart = {it["id"] for it in items}
    try:
        sugg = [public_book(b) for b in db().books.find({}, {"image": 0}).sort([("featured", -1), ("_id", -1)]).limit(8)]
    except Exception:
        sugg = []
    suggestions = [b for b in sugg if b["id"] not in in_cart][:4]
    return render_template("A.store(bascet).html", items=items, subtotal=subtotal,
                           shipping=ship, suggestions=suggestions,
                           pay_methods=enabled_pay_methods(),
                           limit_notice=limit_message(max_books_limit()) if max_books_limit() else "")

@app.route("/checkout")
def checkout():
    lim = max_books_limit()
    return render_template("A.store(checkout).html", pay_methods=enabled_pay_methods(),
                           limit_notice=limit_message(lim) if lim else "")

@app.route("/book/<bid>")
def book_details(bid):
    try:
        b = db().books.find_one({"_id": ObjectId(bid)})
    except Exception:
        b = None
    if not b:
        abort(404)
    return render_template("A.store(book-details).html", b=public_book(b))

@app.route("/about")
def about(): return render_template("A.store(about).html")

@app.route("/contact")
def contact():
    wa = (settings().get("notify_wa_phone") or "").strip()
    return render_template("A.store(contact).html", wa_phone=wa)

# ---- APIs للمتجر ----
def book_discount(b):
    """نسبة الخصم المسجلة على الكتاب (0 - 100)."""
    try:
        d = float(b.get("discount", 0) or 0)
    except (TypeError, ValueError):
        d = 0.0
    return max(0.0, min(100.0, d))

def with_offer_fields(b):
    """بيحسب حقول العرض على الكتاب: نسبة الخصم والسعر المشطوب.

    السعر اللي العميل بيدفعه هو price زي ما هو (مفيش أي خصم بيتخصم تاني).
    السعر المشطوب هو old_price لو متسجل وأكبر من price، ولو مش متسجل بنحسبه
    من نسبة الخصم، عشان الكارت يبقى دايمًا فيه رقم مشطوب حقيقي.
    """
    d = book_discount(b)
    price = num(b.get("price", 0))
    old = num(b.get("old_price", 0))
    # السعر المشطوب مايتحسبش من نسبة الخصم — يظهر بس لو قديم مسجّل وأكبر من السعر
    if old > price:
        pct = int(round((old - price) / old * 100))
    else:
        old = 0
        pct = int(d)
    b["discount"] = pct
    b["price_before"] = old
    b["on_offer"] = bool(d > 0)
    return b

def public_book(b):
    """بيمنع إن الغلاف (base64) يتبعت مع كل قائمة كتب — الصورة بتتحمل من /img/<id>."""
    b = fix_id(b)
    img = b.pop("image", None)
    if img is not None:
        b["has_image"] = True
        b["image_url"] = f"/img/{b['id']}"
    else:
        # ممكن الصورة تكون مستبعدة من الاستعلام أصلاً، وفي الحالة دي بنعتمد على has_image
        b["has_image"] = bool(b.get("has_image"))
        if b["has_image"]:
            b["image_url"] = f"/img/{b['id']}"
    return with_offer_fields(b)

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
            limit = max_books_limit()
            if limit and cart_qty_total(c) + 1 > limit:
                return jsonify({"status": "error", "message": limit_message(limit)}), 400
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
                # بنحسب الباقي الأول عشان لو الكمية الجديدة عدّت الحد نرفض قبل ما نحفظ
                others = cart_qty_total({k: v for k, v in c.items() if k != bid})
                limit = max_books_limit()
                if limit and others + q > limit:
                    return jsonify({"status": "error", "message": limit_message(limit)}), 400
                c[bid] = q
            msg = "تم التحديث"
        else:
            msg = "تم التحديث"

        session["cart"] = c
        session.modified = True
        return jsonify({"status": "ok", "message": msg}), 200

    items, subtotal, ship = cart_contents()
    return jsonify({"items": items, "subtotal": subtotal, "shipping": ship, "total": subtotal + ship})

OFFERS_PER_PAGE = 6
OFFERS_SORTS = {
    "discount-desc": [("discount", -1), ("_id", -1)],
    "featured": [("featured", -1), ("discount", -1), ("_id", -1)],
    "price-asc": [("price", 1), ("_id", -1)],
    "price-desc": [("price", -1), ("_id", -1)],
}

@app.route("/api/offers")
def api_offers():
    """العروض: الفلترة والترتيب والترقيم كله في الاستعلام، وبنرجّع صفحة واحدة بس.

    مش بنقرا الوصف ولا صورة الغلاف (base64) — بس الحقول اللي الكارت محتاجها.
    """
    try:
        min_disc = int(float(request.args.get("min_discount", 0) or 0))
    except (TypeError, ValueError):
        min_disc = 0
    min_disc = max(0, min(100, min_disc))

    sort_key = request.args.get("sort", "discount-desc")
    order = OFFERS_SORTS.get(sort_key) or OFFERS_SORTS["discount-desc"]

    try:
        page = int(request.args.get("page", 1) or 1)
    except (TypeError, ValueError):
        page = 1
    page = max(1, page)

    # الخصم لازم يكون أكبر من صفر، ولو العميل اختار نسبة معينة بنفلتر بيها
    query = {"discount": {"$gt": 0}} if min_disc <= 0 else {"discount": {"$gte": min_disc}}

    try:
        total = db().books.count_documents(query)
        pages = max(1, -(-total // OFFERS_PER_PAGE))
        page = min(page, pages)
        cursor = (
            db().books.aggregate([
                {"$match": query},
                {"$sort": dict(order)},
                {"$skip": (page - 1) * OFFERS_PER_PAGE},
                {"$limit": OFFERS_PER_PAGE},
                {"$project": {
                    "title": 1, "teacher": 1, "grade": 1, "subject": 1,
                    "price": 1, "old_price": 1, "discount": 1, "stock": 1, "featured": 1,
                    "has_image": {"$gt": [{"$ifNull": ["$image", ""]}, ""]},
                }},
            ])
        )
        items = [public_book(b) for b in cursor]
    except Exception:
        return jsonify({"status": "error", "message": "مش قادر أجيب العروض دلوقتي"}), 500

    resp = jsonify({
        "status": "ok", "total": total, "page": page, "pages": pages,
        "per_page": OFFERS_PER_PAGE, "min_discount": min_disc, "sort": sort_key,
        "items": items,
    })
    resp.headers["Cache-Control"] = "no-store, max-age=0"
    return resp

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

    # الحد الأقصى لعدد الكتب — نفس الرقم اللي في السلة والإعدادات
    limit = max_books_limit()
    if limit and sum(int(it["qty"]) for it in items) > limit:
        return jsonify({"status": "error", "message": limit_message(limit)}), 400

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
        # مصدر الطلب: عشان تعرف الطلب جاي منين وإيه نوع الجهاز اللي اتعمل منه
        "source": {
            "channel": "website",
            "page": "/checkout",
            "referrer": (request.headers.get("Referer") or "")[:300],
            "user_agent": (request.headers.get("User-Agent") or "")[:200],
        },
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
    # إشعار صاحب المتجر (واتساب/تيليجرام) — في الخلفية، ومش بيوقف الطلب لو فشل
    notify_order_async(order)
    return jsonify({"status": "success", "url": f"/order/{code}"})

def cairo_time(ts):
    """التاريخ والوقت بتوقيت القاهرة بصيغة مقروءة: 08/12/2026 - 9:41 م"""
    try:
        dt = datetime.fromtimestamp(float(ts), _tz_cairo())
        hour = dt.hour % 12 or 12
        ampm = "م" if dt.hour >= 12 else "ص"
        return f"{dt.day:02d}/{dt.month:02d}/{dt.year} - {hour}:{dt.minute:02d} {ampm}"
    except Exception:
        return ""

# ============================================================
#  أدوات لوحة الإدارة: التواريخ، شكل الطلب، والإحصائيات
# ============================================================
def _tz_cairo():
    """توقيت القاهرة (بيتعامل مع التوقيت الصيفي لوحده)."""
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("Africa/Cairo")
    except Exception:
        return timezone(timedelta(hours=2))

def cairo_now():
    return datetime.now(_tz_cairo())

AR_WEEKDAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
             "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]

def today_text():
    d = cairo_now()
    return f"{AR_WEEKDAYS[d.weekday()]} {d.day} {AR_MONTHS[d.month - 1]} {d.year}"

def money(v):
    """رقم بفواصل آلاف، من غير كسور لو مفيش كسور."""
    v = num(v, 0)
    if abs(v - round(v)) < 0.005:
        return f"{int(round(v)):,}"
    return f"{v:,.2f}"

def device_label(ua):
    ua = str(ua or "")
    if not ua:
        return "مش معروف"
    if "Mobi" in ua or "Android" in ua or "iPhone" in ua:
        return "موبايل"
    return "كمبيوتر"

def order_admin_view(o):
    """شكل الطلب اللي بيتبعت للوحة: كل اللي محتاجه عشان تقرا الطلب من نظرة واحدة."""
    o = fix_id(o)
    items = o.get("items") or []
    for it in items:
        it["qty"] = int(num(it.get("qty", 0)))
        it["price"] = num(it.get("price", 0))
        it["line_total"] = it["price"] * it["qty"]
    o["items"] = items
    o["created_ts"] = num(o.get("created_at", 0))
    o["created_at_text"] = cairo_time(o.get("created_at", 0))
    o["items_count"] = len(items)
    o["qty_total"] = sum(it["qty"] for it in items)
    o["items_brief"] = "، ".join(str(it.get("title", "")) for it in items[:2])
    o["payment_method_label"] = o.get("payment_method") or PAY_LABELS.get(o.get("payment_method_key", ""), "—")
    o["total"] = num(o.get("total", 0))
    o["subtotal"] = num(o.get("subtotal", 0))
    o["shipping"] = num(o.get("shipping", 0))
    src = o.get("source") or {}
    if isinstance(src, str):
        src = {"channel": src}
    o["source_channel"] = src.get("channel") or "website"
    o["source_label"] = "الموقع — صفحة إتمام الطلب" if o["source_channel"] == "website" else str(o["source_channel"])
    o["source_referrer"] = src.get("referrer") or ""
    o["device_label"] = device_label(src.get("user_agent"))
    return o

def _period_bounds():
    """بدايات ونهايات الفترات اللي اللوحة بتحسب عليها (بتوقيت القاهرة)."""
    now = cairo_now()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow = today + timedelta(days=1)
    week = today - timedelta(days=6)              # آخر 7 أيام شاملة النهارده
    month = today.replace(day=1)                  # الشهر الحالي
    prev_today = today - timedelta(days=1)
    prev_week = week - timedelta(days=7)
    prev_month = (month - timedelta(days=1)).replace(day=1)
    t = lambda d: d.timestamp()
    return {
        "today": (t(today), t(tomorrow)),
        "week": (t(week), t(tomorrow)),
        "month": (t(month), t(tomorrow)),
        "prev_today": (t(prev_today), t(today)),
        "prev_week": (t(prev_week), t(week)),
        "prev_month": (t(prev_month), t(month)),
    }

def _sum_period(orders, lo, hi):
    """عدد الطلبات وقيمتها في فترة (الملغي مبيتحسبش في الإيراد)."""
    sel = [o for o in orders if lo <= num(o.get("created_at", 0), 0) < hi]
    revenue = sum(num(o.get("total", 0)) for o in sel if o.get("status") != "ملغي")
    paid = sum(num(o.get("total", 0)) for o in sel
               if o.get("status") != "ملغي" and o.get("payment_status") == "مدفوع")
    return {"orders": len(sel), "revenue": revenue, "paid": paid}

def _pct_change(cur, prev):
    """نسبة التغيير عن الفترة اللي فاتت. None معناها مفيش بيانات للمقارنة."""
    if prev <= 0:
        return None if cur <= 0 else 100.0
    return (cur - prev) / prev * 100.0

def build_admin_stats():
    """كل أرقام الداشبورد من قراءة واحدة للطلبات (المتجر صغير، فده أسرع وأبسط من aggregation)."""
    d = db()
    books_total = d.books.count_documents({})
    books_low = d.books.count_documents({"stock": {"$lte": 3, "$gt": 0}})
    books_out = d.books.count_documents({"stock": {"$lte": 0}})
    units = sum(int(num(b.get("stock", 0))) for b in d.books.find({}, {"stock": 1}))

    orders = list(d.orders.find({}, {
        "code": 1, "name": 1, "phone": 1, "governorate": 1, "total": 1, "status": 1,
        "payment_status": 1, "payment_method": 1, "payment_method_key": 1,
        "created_at": 1, "items": 1, "source": 1, "shipping": 1, "subtotal": 1,
    }))

    by_status = {s: 0 for s in ORDER_STATUSES}
    for o in orders:
        st = o.get("status") or "جديد"
        by_status[st] = by_status.get(st, 0) + 1
    total_orders = len(orders)
    live = [o for o in orders if o.get("status") != "ملغي"]
    orders_total = sum(num(o.get("total", 0)) for o in live)
    paid_total = sum(num(o.get("total", 0)) for o in live if o.get("payment_status") == "مدفوع")
    awaiting = sum(1 for o in orders if o.get("payment_status") == "في انتظار التأكيد")
    need_action = by_status.get("جديد", 0) + by_status.get("مؤكد", 0)

    b = _period_bounds()
    periods = []
    for key, label, prev_key in (("today", "النهارده", "prev_today"),
                                 ("week", "آخر 7 أيام", "prev_week"),
                                 ("month", "الشهر الحالي", "prev_month")):
        cur = _sum_period(orders, *b[key])
        prev = _sum_period(orders, *b[prev_key])
        cur["key"] = key
        cur["label"] = label
        cur["delta_orders"] = _pct_change(cur["orders"], prev["orders"])
        cur["delta_revenue"] = _pct_change(cur["revenue"], prev["revenue"])
        cur["prev_orders"] = prev["orders"]
        cur["prev_revenue"] = prev["revenue"]
        periods.append(cur)

    top = {}
    for o in live:
        for it in (o.get("items") or []):
            title = str(it.get("title") or "—")
            teacher = str(it.get("teacher") or "")
            row = top.setdefault((title, teacher), {"title": title, "teacher": teacher, "qty": 0, "revenue": 0.0})
            q = int(num(it.get("qty", 0)))
            row["qty"] += q
            row["revenue"] += num(it.get("price", 0)) * q
    top_books = sorted(top.values(), key=lambda r: (-r["qty"], -r["revenue"]))[:5]
    top_max = max([r["qty"] for r in top_books] or [1]) or 1
    for r in top_books:
        r["pct"] = round(r["qty"] / top_max * 100)

    recent = sorted(orders, key=lambda o: num(o.get("created_at", 0)), reverse=True)[:5]
    s = settings()
    return {
        "today_text": today_text(),
        "orders": {
            "total": total_orders,
            "need_action": need_action,
            "awaiting_payment": awaiting,
            "completed": by_status.get("تم التسليم", 0),
            "cancelled": by_status.get("ملغي", 0),
            "by_status": [{"status": k, "count": v,
                            "pct": round(v / total_orders * 100) if total_orders else 0}
                           for k, v in by_status.items()],
        },
        "revenue": {
            "orders_total": orders_total,
            "paid_total": paid_total,
            "unpaid_total": orders_total - paid_total,
            "avg": (orders_total / len(live)) if live else 0,
        },
        "periods": periods,
        "books": {"total": books_total, "low": books_low, "out": books_out, "units": units},
        "top_books": top_books,
        "recent": [order_admin_view(o) for o in recent],
        "notifications": {
            "telegram": str(s.get("notify_telegram", "0")) == "1",
            "telegram_ready": str(s.get("notify_telegram", "0")) == "1" and bool(str(s.get("notify_tg_token", "")).strip()) and bool(str(s.get("notify_tg_chatid", "")).strip()),
            "whatsapp": str(s.get("notify_whatsapp", "0")) == "1",
            "whatsapp_ready": str(s.get("notify_whatsapp", "0")) == "1" and bool(str(s.get("notify_wa_phone", "")).strip()) and bool(str(s.get("notify_wa_apikey", "")).strip()),
            "ntfy": str(s.get("notify_ntfy", "0")) == "1",
            "ntfy_ready": str(s.get("notify_ntfy", "0")) == "1" and bool(ntfy_topic(s.get("notify_ntfy_topic", ""))),
        },
        # أسماء قديمة عشان أي حاجة قديمة بتقرا من الـ endpoint ده تفضل شغالة
        "books_count": books_total, "new": by_status.get("جديد", 0),
        "pending": awaiting, "low": books_low, "revenue_paid": paid_total,
    }

# ============================================================
#  إشعارات الطلبات (واتساب CallMeBot / بوت تيليجرام / ntfy)
#  التلاتة اختياريين ومجانيين، والفشل فيهم مبيأثرش على الطلب نفسه.
# ============================================================
NOTIFY_TIMEOUT = 6

# ntfy: السيرفر العام المجاني. الرسالة بتتبعت POST على https://ntfy.sh/<topic>.
# ⚠️ التوبيك على السيرفر العام هو الحماية الوحيدة: أي حد يعرف اسمه بيقرا كل
# الرسايل اللي بتيجي عليه. عشان كده إشعار ntfy بيتبعت قصير ومن غير أي بيانات
# للعميل (مفيش اسم ولا موبايل ولا عنوان ولا رقم عملية)، والتفاصيل كلها في اللوحة.
NTFY_SERVER = "https://ntfy.sh"
NTFY_TOPIC_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

def ntfy_topic(raw):
    """اسم التوبيك نضيف: بنقبل اللينك الكامل كمان، وبنرفض أي حروف ntfy مش بيقبلها."""
    t = str(raw or "").strip()
    if not t:
        return ""
    low = t.lower()
    for pre in ("https://", "http://"):
        if low.startswith(pre):
            t = t[len(pre):]
            break
    if t.lower().startswith("ntfy.sh/"):
        t = t[len("ntfy.sh/"):]
    t = t.strip().strip("/").strip()
    return t if NTFY_TOPIC_RE.match(t) else ""

def ntfy_order_text(o):
    """نص إشعار ntfy: كود الطلب، اسم العميل ورقمه، عدد النسخ، الإجمالي، والمحافظة.

    الاسم والرقم بيتحطوا هنا بناءً على طلبه. التوبيك على ntfy.sh عام، فأي حد
    يعرف اسم التوبيك يقدر يقرا الرسالة، فخليه سر.
    """
    items = o.get("items") or []
    qty = sum(int(num(it.get("qty", 0))) for it in items)
    parts = [f"طلب جديد {o.get('code', '')}"]
    name = str(o.get("name") or "").strip()
    if name:
        parts.append(name)
    phone = str(o.get("phone") or "").strip()
    if phone:
        parts.append(phone)
    parts.append(f"{qty} نسخة")
    parts.append(f"{money(o.get('total', 0))} ج.م")
    if str(o.get("governorate") or "").strip():
        parts.append(str(o.get("governorate")).strip())
    return " • ".join(parts)

def order_notification_text(o):
    """نص الرسالة اللي بتتبعت لصاحب المتجر مع كل طلب جديد."""
    s = settings()
    items = o.get("items") or []
    lines = [
        f"🛒 طلب جديد في {s.get('store_name') or 'A STORE'}",
        f"رقم الطلب: {o.get('code', '')}",
        f"العميل: {o.get('name', '')}",
        f"الموبايل: {o.get('phone', '')}",
        f"المحافظة: {o.get('governorate', '')}",
    ]
    if o.get("address"):
        lines.append(f"العنوان: {o.get('address')}")
    lines.append("")
    lines.append("الكتب:")
    for it in items:
        qty = int(num(it.get("qty", 0)))
        price = num(it.get("price", 0))
        lines.append(f"• {it.get('title', '')} ×{qty} = {money(price * qty)} ج.م")
    lines.append("")
    lines.append(f"الإجمالي: {money(o.get('total', 0))} ج.م (شحن {money(o.get('shipping', 0))} ج.م)")
    lines.append(f"طريقة الدفع: {o.get('payment_method') or '—'}")
    if o.get("payment_ref"):
        lines.append(f"رقم العملية: {o.get('payment_ref')}")
    if o.get("notes"):
        lines.append(f"ملاحظات: {o.get('notes')}")
    lines.append(f"الوقت: {cairo_time(o.get('created_at', 0))}")
    return "\n".join(lines)

def _http_get(url, timeout=NOTIFY_TIMEOUT):
    req = urllib.request.Request(url, headers={"User-Agent": "AStore-Notifier/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read(2000).decode("utf-8", "ignore")

def _http_post_json(url, payload, timeout=NOTIFY_TIMEOUT):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={
        "Content-Type": "application/json", "User-Agent": "AStore-Notifier/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read(2000).decode("utf-8", "ignore")

def notify_whatsapp(text, s):
    """رسالة واتساب عن طريق CallMeBot (بيوصل على الرقم المسجل عندهم بس)."""
    phone = str(s.get("notify_wa_phone", "") or "").strip()
    key = str(s.get("notify_wa_apikey", "") or "").strip()
    if not phone or not key:
        return False, "رقم الواتساب أو الـ API key مش متحددين"
    url = "https://api.callmebot.com/whatsapp.php?" + urllib.parse.urlencode(
        {"phone": phone, "text": text, "apikey": key})
    try:
        status, body = _http_get(url)
        low = body.lower()
        ok = 200 <= status < 300 and not any(w in low for w in ("error", "invalid", "not registered"))
        return ok, (body.strip()[:180] or f"HTTP {status}")
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"[:180]

def notify_telegram(text, s):
    """رسالة تيليجرام عن طريق بوت بتاعك."""
    token = str(s.get("notify_tg_token", "") or "").strip()
    chat = str(s.get("notify_tg_chatid", "") or "").strip()
    if not token or not chat:
        return False, "توكن البوت أو الـ chat id مش متحددين"
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        status, body = _http_post_json(url, {"chat_id": chat, "text": text,
                                            "disable_web_page_preview": True})
        ok = False
        try:
            ok = bool(json.loads(body).get("ok"))
        except Exception:
            ok = 200 <= status < 300 and '"ok":true' in body.replace(" ", "").lower()
        return ok, (body.strip()[:180] or f"HTTP {status}")
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"[:180]

def notify_ntfy(text, s):
    """إشعار على تطبيق ntfy: POST على التوبيك، النص UTF-8 والعنوان في هيدر."""
    topic = ntfy_topic(s.get("notify_ntfy_topic", ""))
    if not topic:
        return False, "اسم التوبيك فاضي أو فيه حروف مش مسموحة (إنجليزي وأرقام و - و _ بس)"
    body = str(text or "").strip().encode("utf-8")
    if not body:
        return False, "نص الرسالة فاضي"
    # الهيدرز لازم ASCII، فالعنوان إنجليزي قصير والعربي كله في نص الرسالة
    req = urllib.request.Request(f"{NTFY_SERVER}/{topic}", data=body, method="POST", headers={
        "Title": "A STORE - new order",
        "Priority": "high",
        "Tags": "shopping_cart",
        "Content-Type": "text/plain; charset=utf-8",
        "User-Agent": "AStore-Notifier/1.0",
    })
    try:
        with urllib.request.urlopen(req, timeout=NOTIFY_TIMEOUT) as r:
            status = r.status
            raw = r.read(2000).decode("utf-8", "ignore")
        ok = 200 <= status < 300
        if ok:
            # ntfy بيرجّع JSON فيه id الرسالة؛ لو مفيش، بنعتبر أي 2xx مقبول
            try:
                ok = bool(json.loads(raw).get("id"))
            except Exception:
                ok = True
        return ok, (raw.strip()[:180] or f"HTTP {status}")
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"[:180]

def notify_send(text, s, channels, ntfy_text=None):
    results = []
    for ch in channels:
        if ch == "whatsapp":
            ok, msg = notify_whatsapp(text, s)
        elif ch == "telegram":
            ok, msg = notify_telegram(text, s)
        elif ch == "ntfy":
            # ntfy بياخد النص القصير (من غير بيانات العميل) مش الرسالة الكاملة
            ok, msg = notify_ntfy(ntfy_text or text, s)
        else:
            continue
        if not ok:
            print(f"⚠️ إشعار {ch} مابعتش: {msg}")
        results.append({"channel": ch, "ok": ok, "message": msg})
    return results

def notify_settings():
    """الإعدادات كاملة (الافتراضي + المحفوظ) زي ما هي محتاجة للإشعارات."""
    s = dict(DEFAULT_SETTINGS)
    try:
        s.update(settings(fresh=True))
    except Exception:
        pass
    return s

def notify_order_async(order):
    """بيبعت إشعار الطلب في ثريد لوحده: لو الإشعار وقع أو اتأخر، الطلب بيكمل عادي."""
    try:
        s = notify_settings()
        channels = []
        if str(s.get("notify_whatsapp", "0")) == "1":
            channels.append("whatsapp")
        if str(s.get("notify_telegram", "0")) == "1":
            channels.append("telegram")
        if str(s.get("notify_ntfy", "0")) == "1":
            channels.append("ntfy")
        if not channels:
            return
        text = order_notification_text(order)
        short = ntfy_order_text(order)
        threading.Thread(target=notify_send, args=(text, s, channels),
                         kwargs={"ntfy_text": short}, daemon=True).start()
    except Exception as e:
        print("⚠️ إشعار الطلب مابعتش:", type(e).__name__, e)

@app.route("/order/<code>")
def order_done(code):
    o = db().orders.find_one({"code": code})
    if not o:
        abort(404)
    o = fix_id(o)
    return render_template("A.store(order-success).html", order=o, created=cairo_time(o.get("created_at", 0)))

# ---- حالة الطلب للعميل (جرس الإشعارات) ----
# العميل بيعرف طلبه بالكود اللي معاه، ومفيش أي بيانات شخصية بتطلع من هنا.
ORDER_STATUS_HINTS = {
    "جديد": "طلبك وصلنا وهو في انتظار المراجعة.",
    "مؤكد": "تم تأكيد طلبك وهنبدأ نجهزه ليك.",
    "تم الشحن": "طلبك اتشحن وهو في الطريق ليك.",
    "تم التسليم": "طلبك اتسلم. شكراً ليك.",
    "ملغي": "الطلب ده اتلغى. لو مش متوقع كده كلمنا على واتساب.",
}
PAY_STATUS_HINTS = {
    "في انتظار التأكيد": "الدفع لسه في انتظار التأكيد.",
    "مدفوع": "تم تأكيد الدفع.",
    "فشل": "الدفع فشل. لو المبلغ اتخصم منك كلمنا على واتساب.",
}

BELL_MAX_CODES = 8   # نفس الحد اللي الجرس بيحفظه على الجهاز

def _bell_codes(raw):
    """بينضّف أكواد الطلبات اللي جاية من المتصفح وبيشيل المكرر."""
    out = []
    for c in str(raw or "").split(","):
        c = c.strip().upper()[:12]
        if c and c not in out:
            out.append(c)
        if len(out) >= BELL_MAX_CODES:
            break
    return out

@app.route("/api/orders/status")
def api_orders_status():
    """حالة كل طلبات العميل في طلب واحد صغير.

    بيرجع كود الطلب وحالته وحالة الدفع بس — مفيش اسم ولا موبايل ولا عنوان،
    ومفيش أي بيانات زيادة عن اللي العدّاد واللوحة محتاجينه.
    استعلام واحد على فهرس code، والرد أصغر من 100 بايت للطلب الواحد.
    """
    codes = _bell_codes(request.args.get("codes", ""))
    if not codes:
        resp = jsonify({"status": "ok", "orders": []})
        resp.headers["Cache-Control"] = "no-store, max-age=0"
        return resp

    try:
        found = {}
        for d in db().orders.find(
            {"code": {"$in": codes}},
            {"code": 1, "status": 1, "payment_status": 1},
        ):
            found[d.get("code")] = d
    except Exception:
        return jsonify({"status": "error", "message": "مش قادر أقرا حالة الطلبات"}), 500

    orders = []
    for c in codes:
        d = found.get(c)
        if not d:
            orders.append({"code": c, "missing": 1})
        else:
            orders.append({
                "code": c,
                "status": d.get("status") or "جديد",
                "pay": d.get("payment_status") or "",
            })

    resp = jsonify({"status": "ok", "orders": orders})
    resp.headers["Cache-Control"] = "no-store, max-age=0"
    return resp

@app.route("/api/order/<code>")
def api_order_status(code):
    """نسخة الطلب الواحد — سايبينها عشان أي تاب فاتح بالجرس القديم يفضل شغال.

    بترجع نفس بيانات /api/orders/status لطلب واحد بشكلها القديم.
    """
    c = (code or "").strip().upper()
    o = db().orders.find_one({"code": c}, {"code": 1, "status": 1, "payment_status": 1})
    if not o:
        return jsonify({"status": "error", "message": "الطلب مش موجود"}), 404
    st = o.get("status") or "جديد"
    pay = o.get("payment_status") or ""
    resp = jsonify({
        "status": "ok", "code": o.get("code") or c,
        "order_status": st, "order_hint": ORDER_STATUS_HINTS.get(st, ""),
        "payment_status": pay, "payment_hint": PAY_STATUS_HINTS.get(pay, ""),
    })
    resp.headers["Cache-Control"] = "no-store, max-age=0"
    return resp

# ---- لوحة الإدارة ----
@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        if not ADMIN_PASSWORD:
            flash("ADMIN_PASSWORD مش متحدد في البيئة، لازم تحدده الأول قبل الدخول للإدارة.")
        elif request.form.get("user") == ADMIN_USER and request.form.get("password") == ADMIN_PASSWORD:
            session["admin"] = True
            return redirect(url_for("admin_home"))
        else:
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
def admin_orders():
    orders = [order_admin_view(o) for o in db().orders.find().sort("created_at", -1)]
    return render_template(
        "A.store(admin-orders).html",
        orders=orders,
        statuses=ORDER_STATUSES,
        pay_statuses=PAY_STATUSES,
        pay_options=[{"key": k, "label": label} for k, label, _ in PAY_METHODS],
    )

@app.route("/admin/orders/<code>")
@admin_required
def admin_order_details(code):
    o = db().orders.find_one({"code": code})
    if not o:
        abort(404)
    return render_template(
        "A.store(admin-order-details).html",
        order=order_admin_view(o),
        statuses=ORDER_STATUSES,
        pay_statuses=PAY_STATUSES,
    )

@app.route("/admin/settings")
@admin_required
def admin_settings():
    # ⚠️ قبل كده الصفحة كانت بتترندر من غير أي بيانات، والفورم كان فيه قيم ثابتة
    # في الـ HTML (A STORE و 60 و 0 وخانات فاضية)، فالحفظ كان بيتم فعلاً في
    # الداتابيز وبعد الريفريش الفورم يرجع يعرض القيم القديمة.
    return render_template("A.store(admin-settings).html", s=settings_for_admin())

# ---- APIs للوحة الإدارة ----
@app.route("/api/admin/stats")
@admin_required
def api_admin_stats():
    return jsonify(build_admin_stats())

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

    # نسبة الخصم: رقم من 0 لـ 100، وأي قيمة غلط بتتحول لصفر
    try:
        discount = float(f.get("discount") or 0)
    except (TypeError, ValueError):
        discount = 0.0
    discount = max(0.0, min(100.0, discount))

    book = {
        "title": f["title"], "teacher": f["teacher"], "grade": f["grade"], "subject": f["subject"],
        "price": float(f["price"]), "stock": int(f["stock"]), "description": f.get("description", ""),
        "featured": 1 if f.get("featured") == "1" else 0,
        "discount": discount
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
    orders = [order_admin_view(o) for o in db().orders.find().sort("created_at", -1)]
    return jsonify(orders)

@app.route("/api/admin/orders/<code>")
@admin_required
def api_admin_order(code):
    o = db().orders.find_one({"code": code})
    if not o:
        return jsonify({"status": "error", "message": "الطلب مش موجود"}), 404
    return jsonify(order_admin_view(o))

@app.route("/admin/orders/<code>/delete", methods=["POST"])
@admin_required
def api_delete_order(code):
    """حذف الطلب نهائياً، وبيرجّع الكتب للمخزون لو كانت متخصمة منه."""
    d = db()
    o = d.orders.find_one({"code": code})
    if not o:
        return jsonify({"status": "error", "message": "الطلب مش موجود، ممكن يكون اتحذف قبل كده"}), 404

    restored = False
    if not o.get("stock_restored"):
        for it in (o.get("items") or []):
            try:
                d.books.update_one({"_id": ObjectId(it["book_id"])},
                                   {"$inc": {"stock": int(num(it.get("qty", 0)))}})
                restored = True
            except Exception:
                pass

    d.orders.delete_one({"code": code})
    cache_clear("books")
    return jsonify({"status": "success", "code": code, "stock_restored": restored})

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
        # وقت آخر تغيير: جرس العميل بيعتمد عليه عشان يعرف إن في تحديث جديد
        "updated_at": time.time(),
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

@app.route("/api/admin/settings")
@admin_required
def api_get_settings():
    # الصفحة بتقرا القيم المحفوظة من هنا بعد التحميل وبعد الحفظ،
    # عشان اللي بيتحفظ هو اللي بيتعرض حتى لو الصفحة جاية من كاش المتصفح.
    return jsonify(settings_for_admin())

@app.route("/admin/settings/test-notify", methods=["POST"])
@admin_required
def api_test_notify():
    """زرار «رسالة تجريبية»: بيبعت رسالة بإعدادات الفورم الحالية قبل الحفظ كمان."""
    data = request.get_json(silent=True) or {}
    channel = str(data.get("channel") or "all").strip()
    s = notify_settings()
    for k in ("notify_wa_phone", "notify_wa_apikey", "notify_tg_token", "notify_tg_chatid",
              "notify_ntfy_topic", "store_name"):
        if k in data and data.get(k) is not None:
            s[k] = str(data.get(k)).strip()

    channels = ["whatsapp", "telegram", "ntfy"] if channel == "all" else [channel]
    channels = [c for c in channels if c in ("whatsapp", "telegram", "ntfy")]
    if not channels:
        return jsonify({"status": "error", "message": "قناة غير معروفة"}), 400

    text = (f"🔔 رسالة تجريبية من {s.get('store_name') or 'A STORE'}\n"
            "لو وصلتك الرسالة دي يبقى الإشعارات شغالة تمام ✅\n" + today_text())
    results = notify_send(text, s, channels)
    ok = any(r["ok"] for r in results)
    return jsonify({"status": "success" if ok else "error", "results": results})

@app.route("/admin/settings", methods=["POST"])
@admin_required
def api_update_settings():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "بيانات غير صالحة"}), 400
    for k, v in data.items():
        if not isinstance(k, str) or not k:
            continue
        # القيم بتتخزن نص زي ما الفورم بيبعتها، والقراءة بتقارن بيها كنص
        val = "" if v is None else str(v).strip()
        # توبيك ntfy بيتخزن نضيف لو سليم (لو حط اللينك الكامل بناخد اسم التوبيك بس)
        if k == "notify_ntfy_topic" and val:
            val = ntfy_topic(val) or val
        # الحد الأقصى للكتب: رقم صحيح من 1 لـ 99، وأي حاجة غلط بترجع للافتراضي
        if k == "max_books_per_order":
            try:
                n = int(float(val))
            except (TypeError, ValueError):
                n = MAX_BOOKS_DEFAULT
            val = str(n if 1 <= n <= 99 else MAX_BOOKS_DEFAULT)
        db().settings.update_one({"_id": k}, {"$set": {"value": val}}, upsert=True)
    cache_clear("settings")
    # بنرجّع اللي اتخزن فعلاً، مش رسالة نجاح وخلاص
    return jsonify({"status": "success", "settings": settings_for_admin()})

# ---- سرعة: ضغط الردود النصية + كاش للملفات الثابتة ----
GZIP_TYPES = ("text/html", "text/css", "text/javascript", "application/javascript", "application/json", "image/svg+xml")

@app.after_request
def speed_headers(resp):
    # صفحات لوحة الإدارة ميتكاشش خالص: بعد الحفظ لازم الريفريش يجيب القيم الجديدة
    if request.path.startswith("/admin") and resp.mimetype == "text/html":
        resp.headers["Cache-Control"] = "no-store, max-age=0"
    if request.path.startswith("/static/"):
        ext = request.path.rsplit(".", 1)[-1].lower()
        # css/js: no-cache (المتصفح يتأكد من السيرفر كل مرة) عشان أي تحديث يظهر على طول
        resp.headers["Cache-Control"] = "no-cache" if ext in ("css", "js") else "public, max-age=604800"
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

# ---- إعداد ناقص في البيئة ----
@app.errorhandler(ConfigError)
def missing_config(e):
    msg = "MONGO_URI مش متحدد في متغيرات البيئة. حدده (رابط Atlas) وشغّل الموقع تاني."
    if request.path.startswith("/api/"):
        return jsonify({"status": "error", "message": msg}), 503
    return (f"<html dir='rtl'><body style='background:#0b0f14;color:#fff;font-family:sans-serif;text-align:center;padding:60px'>"
            f"<h2>إعداد ناقص</h2><p>{msg}</p></body></html>", 503)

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
    if not MONGO_URI:
        print("❌ MONGO_URI مش متحدد في البيئة. حطه في .env أو في متغيرات البيئة.")
    if not ADMIN_PASSWORD:
        print("ℹ️  ADMIN_PASSWORD مش متحدد — الدخول للوحة الإدارة مقفول لحد ما تحدده.")
    try:
        db().command("ping")
        print("✅ متصل بقاعدة البيانات:", DB_NAME)
    except Exception as e:
        print("❌ مش قادر أوصل لقاعدة البيانات:", type(e).__name__, e)
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 3000)), debug=True)
