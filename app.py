import os, re, sys, secrets, time, base64, hmac, hashlib, gzip, json, threading, ipaddress
import urllib.parse, urllib.request
from datetime import datetime, timezone, timedelta
from functools import wraps
from flask import (Flask, render_template, request, jsonify, session, redirect, url_for, g, flash, abort)
from pymongo import MongoClient
from pymongo.errors import PyMongoError, ServerSelectionTimeoutError, DuplicateKeyError
from bson.objectid import ObjectId
from bson.binary import Binary
from dotenv import load_dotenv
from werkzeug.middleware.proxy_fix import ProxyFix

# تحميل متغيرات البيئة (للتشغيل المحلي)
load_dotenv()

app = Flask(__name__)
# البروكسي بتاع الاستضافة بيوقّف الـTLS وبيبعتها في X-Forwarded-Proto،
# فبنسيبه يعرّفنا إن الطلب https (عشان الكوكيز تطلع Secure والـHSTS يتبعت).
# ملحوظة: x_for مش مستخدمة هنا — عناوين الزوار بتتقرأ في client_ip().
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1)

# وضع التطوير: FLASK_DEBUG=1. بيتقرا مرة واحدة هنا وبيتستخدم في كل حتة.
IS_DEBUG = os.environ.get("FLASK_DEBUG", "").strip() == "1"

# مفتاح الجلسات (SECRET_KEY): بيوقّع كوكيز الجلسة والسلة والـCSRF.
# مينفعش يبقى عشوائي في الإنتاج: لو المفتاح اتغير مع كل تشغيل، السلة بتفضى
# وجلسة الأدمن بتقع من غير سبب واضح. عشان كده في الإنتاج بنرفض التشغيل لو
# المفتاح ناقص أو قصير، وبنسيب المفتاح المؤقت للتطوير المحلي بس.
MIN_SECRET_KEY_LEN = 32
SECRET_KEY = os.environ.get("SECRET_KEY", "").strip()
SECRET_KEY_GENERATED = False
if len(SECRET_KEY) < MIN_SECRET_KEY_LEN:
    if IS_DEBUG:
        SECRET_KEY = secrets.token_hex(32)
        SECRET_KEY_GENERATED = True
        print("⚠️  SECRET_KEY مش متحدد (أو أقصر من 32 حرف) — وضع التطوير شغال بمفتاح مؤقت، والجلسات هتتصفّر مع كل تشغيل.")
    else:
        print(
            "❌ SECRET_KEY مش متحدد أو قصير أوي (لازم 32 حرف على الأقل).\n"
            "   التطبيق مش هيشتغل من غيره في الإنتاج، لأن السلة وجلسة الأدمن بتتصفّر مع كل تشغيل.\n"
            "   حدّد SECRET_KEY في متغيرات البيئة بقيمة عشوائية 64 حرف، زي اللي بيطلع من الأمر ده:\n"
            '     python -c "import secrets; print(secrets.token_hex(32))"\n'
            "   وبعد ما تحطها، اعمل نشر تاني.\n"
            "   (للتشغيل المحلي بس: FLASK_DEBUG=1)",
            file=sys.stderr,
        )
        raise SystemExit(1)
app.secret_key = SECRET_KEY

# إعدادات الحماية والكوكيز
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024

# صور أغلفة الكتب: أنواع مسموحة وحجم أقصى.
# نوع الملف بييجي من المتصفح، فأي حد يقدر يدّعي إنه صورة. عشان كده بنقبل
# الأنواع دي بس، وبنسيبها تتخدم بنفس النوع — ومفيش SVG لأنه ممكن يشيل سكربت.
ALLOWED_IMAGE_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/webp", "image/gif"}
MAX_IMAGE_BYTES = 2 * 1024 * 1024

# صور التحويل (فودافون كاش / إنستا باي): بتتخزن جوه MongoDB مش على الديسك،
# لأن استضافة زي Render بتمسح الملفات مع كل نشر. النوع بيتحدد من محتوى الملف
# نفسه (أول بايتات) مش من اسمه ولا من الهيدر اللي المتصفح بيبعته.
MAX_PROOF_BYTES = 3 * 1024 * 1024
PROOF_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}

# رقم الدعم الحقيقي (واتساب). بيتحط في كل مكان في الموقع من هنا وبس.
SUPPORT_WHATSAPP = "201090587397"
SUPPORT_WHATSAPP_DISPLAY = "01090587397"

def sniff_image_type(raw):
    """نوع الصورة من أول بايتاتها. بيرجع "" لو الملف مش صورة معروفة."""
    if not raw or len(raw) < 12:
        return ""
    if raw[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return ""
# جلسة الإدارة بتنتهي بعد المدة دي حتى لو المتصفح فاتح
ADMIN_SESSION_HOURS = int(os.environ.get("ADMIN_SESSION_HOURS", "12"))
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
# اسم الكوكي مختلف عن الافتراضي، عشان أي تطبيق تاني على نفس الدومين ميتلخبطش معاه
app.config["SESSION_COOKIE_NAME"] = "astore_s"
# ⚠️ لو بتشغل الموقع على http (لوكال أو IP بتاع الشبكة) سيبها 0،
# لو شغال على https حط SESSION_COOKIE_SECURE=1 في البيئة.
# لما تكون 1 على http، المتصفح بيرفض يحفظ كوكي الجلسة، والسلة بتفضل فاضية.
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"

@app.before_request
def secure_cookie_policy():
    """كوكي الجلسة لازم تطلع Secure على https.

    Flask بيكتب كوكي الجلسة بعد ما كل الـafter_request تخلص، فإضافة Secure هناك
    مش بتوصلها. عشان كده بنحدد السياسة هنا في config قبل نهاية الطلب.
    لو SESSION_COOKIE_SECURE متحدد في البيئة (0 أو 1) بنمشي عليه، وإلا بنتبع الطلب.
    """
    forced = (os.environ.get("SESSION_COOKIE_SECURE") or "").strip()
    if forced in ("0", "1"):
        app.config["SESSION_COOKIE_SECURE"] = forced == "1"
    else:
        app.config["SESSION_COOKIE_SECURE"] = bool(request.is_secure)


# رابط الداتابيز (بيقرا من البيئة الأول)
# ⚠️ كل الإعدادات الحساسة من البيئة بس، ومفيش أي قيمة افتراضية في الكود.
MONGO_URI = os.environ.get("MONGO_URI", "").strip()
DB_NAME = os.environ.get("DB_NAME", "astore_db")
ADMIN_USER = (os.environ.get("ADMIN_USER", "admin").strip() or "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "").strip()  # فاضي = الدخول للإدارة مقفول

# ---- حد محاولات الدخول للوحة الإدارة ----
# ٥ محاولات غلط من نفس الـIP في ربع ساعة = قفل ربع ساعة.
LOGIN_MAX_FAILS = int(os.environ.get("LOGIN_MAX_FAILS", "5"))
LOGIN_FAIL_WINDOW = int(os.environ.get("LOGIN_FAIL_WINDOW", "900"))   # ثواني
LOGIN_LOCK_SECONDS = int(os.environ.get("LOGIN_LOCK_SECONDS", "900"))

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
        # فهارس حماية التكرار: عدد طلبات الرقم في الساعة، وعدد طلبات الـIP
        d.orders.create_index([("phone", 1), ("created_at", -1)])
        d.orders.create_index([("source.ip", 1), ("created_at", -1)])
        # سجل محاولات الطلب: نافذة الساعة بتتحسب منه، وبيتشال لوحده بعد 30 يوم
        d.checkout_attempts.create_index([("ip", 1), ("ts", -1)])
        d.checkout_attempts.create_index([("phone", 1), ("ts", -1)])
        d.checkout_attempts.create_index("ts", expireAfterSeconds=ATTEMPT_LOG_TTL)
        # قفل قصير على رقم الموبايل وقت إنشاء الطلب: بيمنع إرسالين في نفس اللحظة
        # يعملوا طلبين على نفس الرقم (double submit)
        d.order_locks.create_index("ts", expireAfterSeconds=300)
        # سجل الإشعارات: عشان أي فشل في الإرسال يبان في اللوحة مش في اللوج بس
        d.notify_log.create_index([("ts", -1)])
        d.notify_log.create_index("ts", expireAfterSeconds=30 * 24 * 3600)
        # البلوكات: بتتشال لوحدها من الداتابيز بعد ما مدتها تخلص
        try:
            d.ip_bans.create_index("until", expireAfterSeconds=0)
        except Exception:
            pass
        # بلوكات الأجهزة: نفس الحكاية (المفتاح d:<رقم الجهاز> أو f:<البصمة>)
        try:
            d.device_bans.create_index("until", expireAfterSeconds=0)
        except Exception:
            pass
        d.books.create_index([("created_at", -1)])
        d.books.create_index([("grade", 1), ("subject", 1), ("teacher", 1)])
        _indexes_ready = True
        normalize_book_pricing()
    except Exception:
        pass

DEFAULT_SETTINGS = {
    "store_name": "A STORE", "shipping": "60", "free_shipping_over": "0",
    "pay_cod": "1", "pay_vodafone": "1", "pay_instapay": "1", "pay_card": "0",
    # أقصى عدد كتب في الطلب الواحد (بيتعدل من صفحة الإعدادات وبيتنفذ هنا)
    "max_books_per_order": "2",
    "vodafone_number": "", "instapay_address": "",
    # مناطق التوصيل (مفصولة بفاصلة). أول واحدة هي الافتراضية في صفحة الدفع.
    "delivery_areas": "طامية",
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

def shipping_for(subtotal, qty=1):
    """سعر الشحن × عدد الكتب، مع احترام حد الشحن المجاني."""
    s = settings()
    ship = num(s.get("shipping", 60), 60.0)
    free_over = num(s.get("free_shipping_over", 0), 0.0)
    if free_over > 0 and subtotal >= free_over:
        return 0.0
    return round(ship * max(int(qty or 1), 1), 2)

def delivery_areas():
    """مناطق التوصيل من الإعدادات (مفصولة بفاصلة أو سطر جديد). الافتراضي: طامية."""
    raw = str(settings().get("delivery_areas", "") or "")
    areas = [a.strip() for a in re.split(r"[,،\n]", raw) if a.strip()]
    return areas or ["طامية"]

def default_area():
    return delivery_areas()[0]

# ---- الخصم: السعر الأصلي هو المصدر، والسعر بعد الخصم هو اللي العميل بيدفعه ----
# كل كتاب بيتخزن بثلاث حقول متسقة:
#   old_price = السعر الأصلي (قبل الخصم)
#   price     = السعر اللي العميل بيدفعه فعلاً
#   discount  = نسبة الخصم % محسوبة من الاتنين (عدد صحيح)
# أي مكان تاني (شارة الخصم، صفحة العروض، السلة، الدفع) بيقرا من الحقول دي،
# فمستحيل صفحة تقول نسبة وصفحة تقول نسبة تانية لنفس الكتاب.
def compute_discount(old_price, price):
    old = num(old_price, 0)
    p = num(price, 0)
    if old <= 0 or p <= 0 or old <= p:
        return 0
    return int(round((old - p) / old * 100))

def price_from_discount(old_price, pct):
    old = num(old_price, 0)
    pct = max(0.0, min(100.0, num(pct, 0)))
    if old <= 0:
        return 0.0
    return round(old * (1 - pct / 100.0), 2)

def normalize_book_pricing():
    """تصليح بيانات الكتب القديمة مرة واحدة (بعد كده بتتخطى).

    قبل كده الخصم كان رقم بيتكتب لوحده والسعر مش بيتحرك، فبعض الكتب عندها
    نسبة خصم والسعر لسه كامل، وبعضها عندها سعر قديم ونسبة صفر. الدالة دي
    بتخلي الحقول التلاتة متسقة:
      • سعر قديم أكبر من السعر      → النسبة بتتحسب منه
      • نسبة من غير سعر قديم        → السعر القديم بيتحسب من النسبة
      • غير كده                      → النسبة صفر
    """
    d = db()
    try:
        if d.settings.find_one({"_id": "pricing_v2_done"}):
            return
    except PyMongoError:
        return
    fixed = 0
    try:
        for b in d.books.find({}, {"price": 1, "old_price": 1, "discount": 1}):
            price = num(b.get("price", 0))
            old = num(b.get("old_price", 0))
            disc = book_discount(b)
            update = {}
            if old > price > 0:
                new_d = compute_discount(old, price)
                if new_d != disc:
                    update["discount"] = new_d
            elif disc > 0 and old <= price:
                new_old = round(price / (1 - disc / 100.0), 2) if disc < 100 and price > 0 else 0
                if new_old > price:
                    update["old_price"] = new_old
                else:
                    update["discount"] = 0
            elif disc != 0:
                update["discount"] = 0
            if update:
                d.books.update_one({"_id": b["_id"]}, {"$set": update})
                fixed += 1
        d.settings.update_one({"_id": "pricing_v2_done"},
                              {"$set": {"value": str(time.time())}}, upsert=True)
        if fixed:
            print(f"[pricing] normalized {fixed} books")
    except Exception as e:
        print("[pricing] normalize failed:", type(e).__name__, e)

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
MAX_BOOKS_DEFAULT = 3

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

def limit_notice_for(qty):
    """تنبيه الحد الأقصى — بيظهر بس لما السلة تبقى عند الحد أو قبله بكتاب واحد.

    قبل كده كان بيظهر على طول في صفحة الدفع، فكان بيقرا كأنه خطأ حتى لو السلة
    فيها كتاب واحد. دلوقتي: فاضي لو السلة فاضية أو بعيدة عن الحد، رسالة تأكيد
    لو فاضل كتاب واحد، ورسالة الحد نفسها لو وصل الحد فعلاً.
    """
    limit = max_books_limit()
    qty = int(num(qty, 0))
    if not limit or qty <= 0:
        return ""
    if qty >= limit:
        return limit_message(limit)
    if limit > 1 and qty == limit - 1:
        return f"فاضل كتاب واحد وتوصل للحد الأقصى ({books_phrase(limit)} في الطلب الواحد)."
    return ""

def cart_savings(items):
    """إجمالي اللي العميل وفّره في السلة: (السعر القديم - السعر الحالي) × الكمية."""
    total = 0.0
    for it in items or []:
        before = num(it.get("price_before", 0))
        price = num(it.get("price", 0))
        qty = int(num(it.get("qty", 0), 0))
        if before > price > 0 and qty > 0:
            total += (before - price) * qty
    return round(total, 2)

# ---- حماية من تكرار الطلبات (سبام) ----
# القواعد دي بتتنفذ على السيرفر قبل أي خصم من المخزون، ومفيش طريقة تتخطاها من المتصفح.
# أرقام ممنوعة تماماً من عمل طلبات
BLOCKED_PHONES = {"01000000000"}
# طلبين لكل رقم موبايل في الساعة (كان طلب واحد، واتوسّع شوية بناءً على طلبه)
PHONE_ORDER_MAX = int(os.environ.get("PHONE_ORDER_MAX", "2"))
PHONE_ORDER_WINDOW = 3600
# 10 طلبات كحد أقصى من نفس الـIP في الساعة (كان 6: مستخدمي الموبايل في مصر كتير
# منهم ورا نفس IP الشبكة، والحد الصغير كان هيقفل ناس حقيقية)
IP_ORDER_MAX = int(os.environ.get("IP_ORDER_MAX", "10"))
IP_ORDER_WINDOW = 3600
# محاولات الطلب بتتسجل في الكولكشن ده، وبيتشالوا لوحدهم بعد 30 يوم
ATTEMPT_LOG_TTL = 30 * 24 * 3600

def _valid_ip(v):
    try:
        ipaddress.ip_address(v)
        return True
    except ValueError:
        return False

def _public_ip(v):
    """IP عام (مش داخلي ولا loopback) — الداخلي معناه إننا مش قادرين نعرف IP الزائر."""
    try:
        a = ipaddress.ip_address(v)
    except ValueError:
        return False
    return not (a.is_private or a.is_loopback or a.is_link_local or a.is_reserved
                or a.is_multicast or a.is_unspecified)

def _norm_ip(v):
    """شكل واحد للـIP: ::ffff:1.2.3.4 يتحول لـ 1.2.3.4 عشان العد مايتفرقش."""
    try:
        a = ipaddress.ip_address(v)
    except ValueError:
        return v
    if a.version == 6 and a.ipv4_mapped:
        a = a.ipv4_mapped
    return str(a)

def client_ip():
    """IP الزائر الحقيقي ورا بروكسي الاستضافة.

    القاعدة: بنقرا X-Forwarded-For من اليمين للشمال، وأول IP عام بنلاقيه هو الزائر،
    لأن اللي على اليمين هو اللي البروكسي بتاعنا ضافه بنفسه فمينفعش الزائر يزوّره.

    ⚠️ ممنوع نثق في CF-Connecting-IP ولا X-Real-IP: الاتنين الزائر بيقدر يبعتهم
    بنفسه، والبروكسي بيسيبهم زي ما هما. زمان كان CF-Connecting-IP بيتقرا الأول،
    وده كان بيخلي أي حد يلف على قفل الدخول للوحة الإدارة ويجرّب باسوردات بلا حد.
    لو الموقع اتحط ورا Cloudflare فعلاً، حدد TRUST_CF_HEADER=1 في البيئة.
    """
    if os.environ.get("TRUST_CF_HEADER") == "1":
        cf = (request.headers.get("CF-Connecting-IP") or "").strip()
        if _valid_ip(cf):
            return _norm_ip(cf)
    chain = [p.strip() for p in (request.headers.get("X-Forwarded-For") or "").split(",") if p.strip()]
    for cand in reversed(chain[-10:]):
        if _valid_ip(cand) and _public_ip(cand):
            return _norm_ip(cand)
    if chain and _valid_ip(chain[-1]):
        return _norm_ip(chain[-1])
    remote = (request.remote_addr or "").strip()
    return _norm_ip(remote) if _valid_ip(remote) else remote

# ---- حد لطلبات البحث بكود الطلب ----
# كود الطلب هو المفتاح الوحيد للطلب، فمنع التخمين السريع بيمنع أي حد يجرّب أكواد
# بالجملة على صفحة الطلب أو على /api/order. الحد سخي عشان العميل الحقيقي ميتأثرش.
LOOKUP_WINDOW = 60
LOOKUP_LIMIT = int(os.environ.get("LOOKUP_LIMIT", "60"))   # بحث في الدقيقة من نفس الـIP
_lookup_hits = {}
_lookup_lock = threading.Lock()

def lookup_throttled():
    """True لو الـIP ده عدّى حد البحث بالكود في الدقيقة الأخيرة."""
    if LOOKUP_LIMIT <= 0:
        return False
    ip = client_ip()
    if not ip:
        return False
    now = time.time()
    cut = now - LOOKUP_WINDOW
    with _lookup_lock:
        hits = _lookup_hits.setdefault(ip, [])
        drop = 0
        for t in hits:
            if t >= cut:
                break
            drop += 1
        if drop:
            del hits[:drop]
        hits.append(now)
        over = len(hits) > LOOKUP_LIMIT
        if len(_lookup_hits) > 5000:
            for k in [k for k, v in _lookup_hits.items() if not v or v[-1] < cut]:
                _lookup_hits.pop(k, None)
    return over

# ---- حماية الموقع كله من الفلود (كلاودفلير بتاعتنا جوه التطبيق) ----
# العد في الذاكرة (dict) وبيتنضف كل شوية: مفيش أي كتابة في الداتابيز على الطلب العادي،
# ومفيش أي قراءة كمان غير مرة كل 30 ثانية. الداتابيز بتتلمس في حالة واحدة بس:
# لما IP يتقفل، عشان الإقفال يفضل شغال بعد أي restart ويبان لكل الـworkers.
IP_GUARD_WINDOW = int(os.environ.get("IP_GUARD_WINDOW", "60"))   # نافذة العد بالثواني
IP_GUARD_LIMIT = int(os.environ.get("IP_GUARD_LIMIT", "1200"))    # أقصى طلبات من نفس الـIP في النافذة
IP_BAN_MINUTES = (10, 60, 360)   # مدة الإقفال: أول مرة / تاني مرة / بعد كده
IP_BAN_RESET = 24 * 3600         # لو آخر إقفال كان قبل 24 ساعة، نرجع لأول مدة
IP_BAN_SYNC = 30                 # كل قد إيه نقرا المقفولين من الداتابيز
# صاحب المتجر لازم يقدر يوصل لصفحة الدخول دايماً، حتى لو الـIP بتاعه اتقفل
IP_BAN_OPEN_PATHS = ("/admin/login",)

_ip_hits = {}    # ip -> [وقت كل طلب جوه النافذة]
_ip_bans = {}    # ip -> [لحد امتى مقفول, رقم الإقفال]
_guard_lock = threading.RLock()
_ban_sync_at = 0.0
_guard_prune_at = 0.0

def _guard_clean(now):
    """تنضيف الذاكرة: نشيل الـIPs اللي مابقاش ليها طلبات ولا بلوكات شغالة."""
    global _guard_prune_at
    if now - _guard_prune_at < 5:
        return
    _guard_prune_at = now
    cut = now - IP_GUARD_WINDOW
    for ip in list(_ip_hits):
        hits = _ip_hits[ip]
        if not hits or hits[-1] < cut:
            _ip_hits.pop(ip, None)
    for ip in list(_ip_bans):
        if _ip_bans[ip][0] <= now:
            _ip_bans.pop(ip, None)

def _bans_sync(now):
    """قراءة المقفولين من الداتابيز مرة كل 30 ثانية — عشان البلوك يعيش بعد الـrestart."""
    global _ban_sync_at
    if now - _ban_sync_at < IP_BAN_SYNC:
        return
    _ban_sync_at = now
    try:
        rows = list(db().ip_bans.find({"until": {"$gt": now}}, {"until": 1, "strikes": 1}))
    except Exception as e:
        # لو الداتابيز وقعت، بنكمل باللي في الذاكرة ومبنقفلش المتجر
        print("[ip-guard] ban sync failed:", type(e).__name__, e)
        return
    with _guard_lock:
        for r in rows:
            ip = r.get("_id")
            until = float(r.get("until") or 0)
            if not ip or until <= now:
                continue
            cur = _ip_bans.get(ip)
            if not cur or until > cur[0]:
                _ip_bans[ip] = [until, int(r.get("strikes") or 1)]

def _ban_ip(ip, now, hits, reason="flood"):
    """إقفال الـIP. المدة بتطول لو رجع تاني في نفس اليوم. بيرجع عدد الدقايق."""
    strikes = 1
    try:
        doc = db().ip_bans.find_one({"_id": ip})
        if doc:
            last_until = float(doc.get("until") or 0)
            if now - last_until <= IP_BAN_RESET:
                strikes = int(doc.get("strikes") or 1) + 1
    except Exception as e:
        print("[ip-guard] ban read failed:", type(e).__name__, e)
    minutes = IP_BAN_MINUTES[min(strikes, len(IP_BAN_MINUTES)) - 1]
    until = now + minutes * 60
    with _guard_lock:
        _ip_bans[ip] = [until, strikes]
        _ip_hits.pop(ip, None)
    print(f"[ip-guard] banned ip={ip} minutes={minutes} hits={hits} strikes={strikes} reason={reason}")
    try:
        db().ip_bans.update_one(
            {"_id": ip},
            {"$set": {"until": until, "minutes": minutes, "strikes": strikes,
                      "hits": hits, "reason": reason, "banned_at": now}},
            upsert=True)
    except Exception as e:
        # لو الحفظ فشل، الإقفال بيفضل شغال في الذاكرة على الأقل
        print("[ip-guard] ban save failed:", type(e).__name__, e)
    return minutes

def _minutes_text(n):
    """صيغة عربية سليمة للمدة: 10 دقايق، 60 دقيقة."""
    return f"{n} دقايق" if 3 <= n <= 10 else f"{n} دقيقة"

def _banned_page(minutes, reason="ip"):
    """صفحة قصيرة بالعربي بدل 403 جاف أو stack trace، وJSON لو الطلب من الـAPI.

    reason="ip" = الحظر على الشبكة، reason="device" = الحظر على الجهاز نفسه.
    الاتنين بجملة واحدة يفهمها العميل العادي، من غير أي تفاصيل تقنية.
    """
    left = _minutes_text(minutes)
    if reason == "device":
        msg = ("الاستخدام من الجهاز ده كان أسرع من الطبيعي، فقفلنا الوصول مؤقتاً. "
               f"جرّب تاني بعد {left}.")
    else:
        msg = ("عدد الطلبات من الشبكة دي كان أكبر من الطبيعي، فقفلنا الوصول مؤقتاً. "
               f"جرّب تاني بعد {left}.")
    if (request.path.startswith("/api/") or request.is_json
            or request.endpoint == "api_do_checkout"):
        resp = jsonify({"status": "error", "message": msg})
    else:
        try:
            # من غير context processors: الصفحة مستقلة ومحتاجة الداتابيز مش متاحة
            html = app.jinja_env.get_template("blocked.html").render(
                minutes=minutes, label=left, msg=msg)
            resp = app.make_response(html)
        except Exception as e:
            print("[ip-guard] blocked page failed:", type(e).__name__, e)
            resp = app.make_response(
                "<!doctype html><html lang='ar' dir='rtl'><meta charset='utf-8'>"
                "<title>الموقع مقفول مؤقتاً</title>"
                "<body style='background:#020408;color:#f8fafc;font-family:Tahoma,sans-serif;"
                "text-align:center;padding:60px 20px'><h2>الموقع مقفول مؤقتاً</h2>"
                f"<p>{msg}</p></body></html>")
    resp.status_code = 429
    resp.headers["Retry-After"] = str(int(minutes * 60))
    resp.headers["Cache-Control"] = "no-store"
    return resp

@app.before_request
def ip_guard():
    """عدّ طلبات كل IP على الموقع كله، وإقفال مؤقت لأي IP بيتفلود."""
    if IP_GUARD_LIMIT <= 0:
        return None
    # صاحب المتجر (جلسة إدارة) مش بيتعدّ ومش بيتقفل أبداً
    if session.get("admin"):
        return None
    ip = client_ip()
    # IP داخلي = إحنا مش عارفين الزائر الحقيقي (بروكسي محلي مش بيبعت هيدرز)،
    # وساعتها العد هيجمع كل الزوار على بعض — فبنسيبه بدل ما نقفل المتجر على الكل.
    if not ip or not _public_ip(ip):
        return None

    now = time.time()
    _bans_sync(now)
    ban = _ip_bans.get(ip)
    if ban and ban[0] > now:
        if request.path.startswith(IP_BAN_OPEN_PATHS):
            return None
        return _banned_page(max(1, int((ban[0] - now) // 60) + 1))

    cut = now - IP_GUARD_WINDOW
    with _guard_lock:
        _guard_clean(now)
        hits = _ip_hits.setdefault(ip, [])
        hits.append(now)
        drop = 0
        for t in hits:
            if t >= cut:
                break
            drop += 1
        if drop:
            del hits[:drop]
        count = len(hits)

    if count > IP_GUARD_LIMIT:
        minutes = _ban_ip(ip, now, count)
        if request.path.startswith(IP_BAN_OPEN_PATHS):
            return None
        return _banned_page(minutes)
    return None

# ---- حماية الجهاز: الحظر يتبع المتصفح نفسه، مش الشبكة بس ----
# الحظر بالـIP لوحده بيتفلت منه اللي بيقفل الواي فاي ويفتح الداتا (IP جديد).
# عشان كده بنحظر الجهاز نفسه كمان، بهويتين:
#   1. كوكي طويلة العمر (سنتين) فيها رقم عشوائي = هوية المتصفح.
#   2. كوكي تانية بيكتبها سكريبت صغير في المتصفح: بصمة متجمعة من نوع المتصفح
#      والنظام والشاشة واللغة والتوقيت والكانفس وكارت الشاشة، متحسبة hash واحد.
#      لو الزائر مسح الكوكيز، البصمة بترجع تتحسب من نفس الجهاز فبنسقطه بيها.
# العد في الذاكرة زي حماية الـIP بالظبط، والداتابيز بتتلمس وقت الحظر بس.
#
# ⚠️ الحماية دي بتفتح (fail open) لو المتصفح قافل الكوكيز: ساعتها كل طلب بياخد
# رقم جهاز جديد، وكل رقم بيبقى فيه طلب واحد، فمفيش قفل بيحصل للزائر العادي.
# ونفس الحكاية لو السكريبت مقفول: بنكمل بكوكي الجهاز لوحدها.
DEVICE_COOKIE = "astore_did"        # هوية المتصفح
DEVICE_FP_COOKIE = "astore_fp"      # البصمة
DEVICE_COOKIE_DAYS = 730            # سنتين
DEVICE_GUARD_WINDOW = int(os.environ.get("DEVICE_GUARD_WINDOW", str(IP_GUARD_WINDOW)))
DEVICE_GUARD_LIMIT = int(os.environ.get("DEVICE_GUARD_LIMIT", "90"))   # صفحات/API من نفس الجهاز في النافذة
DEVICE_FP_BAN = os.environ.get("DEVICE_FP_BAN", "1") == "1"             # الحظر بالبصمة لو الكوكي اتمسحت
DEVICE_FP_BAN_MAX = 10              # حظر البصمة لوحدها مبيعديش 10 دقايق (احتياطي)
DEVICE_BAN_MINUTES = IP_BAN_MINUTES  # نفس تدرج مدة الإقفال: 10 / 60 / 360
DEVICE_BAN_RESET = IP_BAN_RESET
DEVICE_BAN_SYNC = IP_BAN_SYNC

_dev_hits = {}   # رقم الجهاز -> [وقت كل طلب جوه النافذة]
_dev_bans = {}   # "d:<رقم الجهاز>" أو "f:<البصمة>" -> [لحد امتى, رقم الإقفال]
_dev_sync_at = 0.0
_dev_prune_at = 0.0

def _cookie_value(name, min_len, max_len):
    """قيمة كوكي سليمة (هيكس بالحروف الصغيرة وطول في المدى)، أو نص فاضي."""
    v = (request.cookies.get(name) or "").strip().lower()
    if min_len <= len(v) <= max_len and re.fullmatch(r"[0-9a-f]+", v):
        return v
    return ""

def _device_counted():
    """الملفات الثابتة وأغلفة الكتب مش بتتعد على الجهاز: صفحة واحدة = طلب أو اتنين.

    ده اللي بيخلي حد الجهاز دقيق: العميل اللي بيفتح صفحة بيحصله طلب للصفحة وطلب
    للـAPI، واللي بيعمل ريفريش في لوب بيحصله عشرات. الفلود على الصور والملفات
    الثابتة بتمسكه حماية الـIP اللي بتعد كل حاجة، فمفيش ثغرة.
    """
    p = request.path or "/"
    return not (p.startswith("/static/") or p.startswith("/img/"))

def _device_clean(now):
    """تنضيف الذاكرة: نشيل الأجهزة اللي مابقاش ليها طلبات ولا بلوكات شغالة."""
    global _dev_prune_at
    if now - _dev_prune_at < 5:
        return
    _dev_prune_at = now
    cut = now - DEVICE_GUARD_WINDOW
    for did in list(_dev_hits):
        hits = _dev_hits[did]
        if not hits or hits[-1] < cut:
            _dev_hits.pop(did, None)
    for k in list(_dev_bans):
        if _dev_bans[k][0] <= now:
            _dev_bans.pop(k, None)

def _device_sync(now):
    """قراءة الأجهزة المقفولة من الداتابيز كل 30 ثانية — عشان الإقفال يعيش بعد الـrestart."""
    global _dev_sync_at
    if now - _dev_sync_at < DEVICE_BAN_SYNC:
        return
    _dev_sync_at = now
    try:
        rows = list(db().device_bans.find({"until": {"$gt": now}}, {"until": 1, "strikes": 1}))
    except Exception as e:
        print("[device-guard] ban sync failed:", type(e).__name__, e)
        return
    with _guard_lock:
        for r in rows:
            key = r.get("_id")
            until = float(r.get("until") or 0)
            if not key or until <= now:
                continue
            cur = _dev_bans.get(key)
            if not cur or until > cur[0]:
                _dev_bans[key] = [until, int(r.get("strikes") or 1)]

def _ban_device(key, now, hits, reason, cap=None, extra=None):
    """إقفال جهاز (أو بصمة). المدة بتطول لو رجع تاني في نفس اليوم. بيرجع عدد الدقايق."""
    strikes = 1
    try:
        doc = db().device_bans.find_one({"_id": key})
        if doc:
            last_until = float(doc.get("until") or 0)
            if now - last_until <= DEVICE_BAN_RESET:
                strikes = int(doc.get("strikes") or 1) + 1
    except Exception as e:
        print("[device-guard] ban read failed:", type(e).__name__, e)
    minutes = DEVICE_BAN_MINUTES[min(strikes, len(DEVICE_BAN_MINUTES)) - 1]
    if cap:
        minutes = min(minutes, cap)
    until = now + minutes * 60
    with _guard_lock:
        _dev_bans[key] = [until, strikes]
        if key.startswith("d:"):
            _dev_hits.pop(key[2:], None)
    print(f"[device-guard] banned key={key} minutes={minutes} hits={hits} strikes={strikes} reason={reason}")
    doc = {"until": until, "minutes": minutes, "strikes": strikes, "hits": hits,
           "reason": reason, "banned_at": now}
    if extra:
        doc.update(extra)
    try:
        db().device_bans.update_one({"_id": key}, {"$set": doc}, upsert=True)
    except Exception as e:
        # لو الحفظ فشل، الإقفال بيفضل شغال في الذاكرة على الأقل
        print("[device-guard] ban save failed:", type(e).__name__, e)
    return minutes

def _ban_left(until, now):
    return max(1, int((until - now) // 60) + 1)

@app.before_request
def device_guard():
    """حظر الجهاز نفسه: نفس المتصفح بيفضل مقفول حتى لو غيّر الشبكة والـIP."""
    if DEVICE_GUARD_LIMIT <= 0 and not DEVICE_FP_BAN:
        return None
    # صاحب المتجر (جلسة إدارة) مش بيتعدّ ومش بيتقفل أبداً — زي حماية الـIP
    if session.get("admin"):
        return None

    now = time.time()
    did = _cookie_value(DEVICE_COOKIE, 32, 32)
    if not did:
        # أول زيارة: رقم جديد، وبيتحفظ في كوكي سنتين بعد ما الرد يخرج
        did = secrets.token_hex(16)
        g.device_new = did
    g.device_id = did
    fp = _cookie_value(DEVICE_FP_COOKIE, 16, 64)
    g.device_fp = fp
    open_path = request.path.startswith(IP_BAN_OPEN_PATHS)

    _device_sync(now)

    # 1) الجهاز نفسه مقفول
    ban = _dev_bans.get("d:" + did)
    if ban and ban[0] > now and not open_path:
        return _banned_page(_ban_left(ban[0], now), reason="device")
    # 2) نفس البصمة على كوكي جديدة (الزائر مسح الكوكيز أو فتح وضع التخفي)
    if fp and DEVICE_FP_BAN:
        fban = _dev_bans.get("f:" + fp)
        if fban and fban[0] > now and not open_path:
            return _banned_page(_ban_left(fban[0], now), reason="device")

    if DEVICE_GUARD_LIMIT <= 0 or open_path or not _device_counted():
        return None

    cut = now - DEVICE_GUARD_WINDOW
    with _guard_lock:
        _device_clean(now)
        hits = _dev_hits.setdefault(did, [])
        hits.append(now)
        drop = 0
        for t in hits:
            if t >= cut:
                break
            drop += 1
        if drop:
            del hits[:drop]
        count = len(hits)

    if count > DEVICE_GUARD_LIMIT:
        extra = {"device": did, "fp": fp, "ip": client_ip(),
                 "ua": (request.headers.get("User-Agent") or "")[:200]}
        minutes = _ban_device("d:" + did, now, count, "flood", extra=extra)
        if fp:
            # نفس البصمة بتتقفل كمان، عشان مسح الكوكيز مايرجّعش نفس الجهاز
            _ban_device("f:" + fp, now, count, "same-device", cap=DEVICE_FP_BAN_MAX,
                        extra={"device": did, "ip": extra["ip"], "ua": extra["ua"]})
        return _banned_page(minutes, reason="device")
    return None

# ---- هيدرز الأمان ----
# الـCSP بيسمح بالخطوط من Google Fonts والستايل/السكربت المضمّن في القوالب،
# وبيمنع أي سكربت من دومين تاني، وبيمنع إن حد يحط الموقع جوه iframe.
# img-src فيه blob: لأن معاينة صورة التحويل قبل الرفع بتتعمل بـURL.createObjectURL،
# والرابط ده بيبقى blob: — من غيره المتصفح بيمنع الصورة وبتظهر مكسورة.
CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com data:; "
    "img-src 'self' data: blob: https:; "
    "connect-src 'self'; "
    "frame-ancestors 'self'; "
    "base-uri 'self'; "
    "form-action 'self'"
)

@app.after_request
def security_headers(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
    resp.headers.setdefault("Content-Security-Policy", CSP_POLICY)

    # على https بس: نجبر الكوكيز تبقى Secure ونبعت HSTS.
    # على http (لوكال) بنسيبها زي ما هي عشان الجلسة تشتغل عادي.
    https = request.is_secure or (request.headers.get("X-Forwarded-Proto", "").lower() == "https")
    if https:
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if not app.config.get("SESSION_COOKIE_SECURE"):
            try:
                cookies = resp.headers.getlist("Set-Cookie")
                if cookies:
                    del resp.headers["Set-Cookie"]
                    for c in cookies:
                        resp.headers.add("Set-Cookie", c if "secure" in c.lower() else c + "; Secure")
            except Exception as e:
                print("[security-headers] cookie secure failed:", type(e).__name__, e)
    return resp

@app.after_request
def set_device_cookie(resp):
    """كوكي الجهاز: سنتين من غير ما تتغير، HttpOnly، SameSite=Lax."""
    did = getattr(g, "device_new", "")
    if not did:
        return resp
    try:
        resp.set_cookie(DEVICE_COOKIE, did, max_age=DEVICE_COOKIE_DAYS * 86400, path="/",
                        httponly=True, samesite="Lax",
                        secure=bool(app.config.get("SESSION_COOKIE_SECURE")))
    except Exception as e:
        print("[device-guard] cookie failed:", type(e).__name__, e)
    return resp

def _minutes_left(ts, window):
    try:
        left = (float(ts) + window) - time.time()
    except (TypeError, ValueError):
        return 0
    return max(1, int(left // 60) + 1)

# أرقام واضحة إنها مش حقيقية: نفس الرقم مكرر، أو أرقام متتالية طالعة/نازلة.
# بنرفضها من الأول، وفي نفس الوقت بنقول للعميل السبب عشان لو غلط في رقمه يصلحه.
FAKE_PHONE_REPEAT_MSG = ("الرقم ده كله نفس الرقم مكرر، فشكله مش رقم موبايل حقيقي. "
                          "اكتب رقمك الحقيقي عشان نقدر نتواصل معاك.")
FAKE_PHONE_RUN_MSG = ("الرقم ده أرقامه متتالية ورا بعض، فشكله مش رقم موبايل حقيقي. "
                      "اكتب رقمك الحقيقي عشان نقدر نتواصل معاك.")

def fake_phone_reason(phone):
    """رسالة الرفض لو الرقم شكله غير حقيقي، أو نص فاضي لو شكله عادي."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) != 11:
        return ""
    body = digits[2:]              # بعد مقدمة 01
    if len(set(body)) == 1:
        return FAKE_PHONE_REPEAT_MSG
    steps = {(int(b) - int(a)) % 10 for a, b in zip(body, body[1:])}
    if steps == {1} or steps == {9}:   # 1 = طالع، 9 = نازل (بعد اللف حول 0)
        return FAKE_PHONE_RUN_MSG
    return ""

def checkout_guard(phone, ip):
    """حدود التكرار من سجل المحاولات. بيرجع (كود HTTP، رسالة) لو الطلب مرفوض، أو (None، "")."""
    now = time.time()
    try:
        phone_flt = {"phone": phone, "outcome": "ok",
                     "ts": {"$gte": now - PHONE_ORDER_WINDOW}}
        if db().checkout_attempts.count_documents(phone_flt) >= PHONE_ORDER_MAX:
            last = db().checkout_attempts.find_one(phone_flt, sort=[("ts", -1)])
            mins = _minutes_left((last or {}).get("ts", now), PHONE_ORDER_WINDOW)
            print(f"[checkout-blocked] reason=phone_limit phone={phone} ip={ip}")
            return 429, ("الرقم ده اتعمل بيه طلب خلال آخر ساعة. "
                         "مسموح طلب واحد كل ساعة لكل رقم موبايل، "
                         f"جرب تاني بعد {mins} دقيقة.")

        # حد الـIP بيتنفذ بس لما نعرف IP الزائر الحقيقي (IP عام).
        # لو السيرفر شغال ورا بروكسي محلي مش بيبعت الهيدرز، كل الزوار هيبانوا بنفس
        # الـIP الداخلي — وساعتها تطبيق الحد ده هيقفل المتجر على الكل، فبنسيبه.
        if ip and _public_ip(ip):
            cnt = db().checkout_attempts.count_documents(
                {"ip": ip, "outcome": "ok", "ts": {"$gte": now - IP_ORDER_WINDOW}})
            if cnt >= IP_ORDER_MAX:
                print(f"[checkout-blocked] reason=ip_limit ip={ip} phone={phone} count={cnt}")
                return 429, ("في عدد طلبات كبير من الشبكة دي دلوقتي "
                             f"(الحد {IP_ORDER_MAX} طلبات في الساعة). "
                             "جرب تاني بعد شوية.")
    except PyMongoError:
        # لو الداتابيز وقعت، الطلب نفسه هيفشل بعد شوية برسالته، مش هنقفل المتجر.
        print(f"[checkout-guard] db error phone={phone} ip={ip}")
    return None, ""

# ---- الأمان (CSRF) ----
def generate_csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]

@app.before_request
def check_csrf():
    if request.method != "POST" or request.endpoint == "paymob_callback":
        return
    token = request.headers.get("X-CSRFToken") or request.form.get("csrf")
    if request.is_json:
        json_data = request.get_json(silent=True) or {}
        if isinstance(json_data, dict):
            token = token or json_data.get("csrf")
    expected = session.get("csrf") or ""
    # ⚠️ لازم الجلسة يكون فيها توكن. قبل كده المقارنة كانت بتتم مع "x"،
    # فأي حد يبعت الهيدر بقيمة x من غير ما يفتح صفحة كان بيعدي.
    if not expected or not token or not hmac.compare_digest(str(token), str(expected)):
        if request.path.startswith("/api/") or request.is_json:
            return jsonify({"status": "error", "message": "الصفحة قديمة، حدّثها وجرب تاني."}), 400
        abort(400, "طلب غير صالح (CSRF)")

@app.after_request
def log_checkout_attempt(resp):
    """كل محاولة طلب بتتسجل في Mongo بالـIP والوقت والنتيجة.

    السجل ده هو مصدر نافذة الساعة (طلب واحد لكل رقم، و6 لكل IP)، وبيتشال لوحده
    بعد 30 يوم، وعمره ما بيوقف الطلب لو الكتابة فيه فشلت.
    """
    if request.method != "POST" or request.endpoint != "api_do_checkout":
        return resp
    try:
        phone = getattr(g, "checkout_phone", "") or ""
        ip = getattr(g, "checkout_ip", "") or ""
        if not phone and not ip:
            return resp
        body = resp.get_json(silent=True) or {}
        ok = resp.status_code == 200 and body.get("status") == "success"
        db().checkout_attempts.insert_one({
            "ts": time.time(),
            "phone": phone,
            "ip": ip,
            "outcome": "ok" if ok else "blocked",
            "status": resp.status_code,
            "reason": "" if ok else str(body.get("message") or "")[:200],
            "code": str(body.get("url") or "").rsplit("/", 1)[-1] if ok else "",
            "user_agent": (request.headers.get("User-Agent") or "")[:200],
            # رقم الجهاز (كوكي الحماية) — للعرض في الداتابيز بس، مفيش قاعدة بتعتمد عليه هنا
            "device": getattr(g, "device_id", ""),
        })
    except Exception as e:
        print("[checkout-attempt] log failed:", type(e).__name__, e)
    return resp

def admin_required(f):
    @wraps(f)
    def w(*a, **k):
        if not session.get("admin"):
            return redirect(url_for("admin_login", next=request.path))
        # جلسة الإدارة ليها عمر أقصى، عشان لو المتصفح سايبه مفتوح ما يفضلش مفتوح للأبد
        started = float(session.get("admin_at") or 0)
        if not started:
            session["admin_at"] = time.time()
        elif time.time() - started > ADMIN_SESSION_HOURS * 3600:
            session.pop("admin", None)
            session.pop("admin_at", None)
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
        support_wa=SUPPORT_WHATSAPP,
        support_wa_display=SUPPORT_WHATSAPP_DISPLAY,
        delivery_areas=delivery_areas(),
    )

# ---- صفحات المتجر ----
@app.route("/")
def home():
    # التصميم الجديد بيرندر الكتب من الداتابيز مش من كود ثابت.
    # الكتب اللي عليها علامة «مميز» هي اللي بتظهر (كان بيعرض آخر ٦ بالترتيب).
    try:
        books = [public_book(b) for b in db().books.find({"featured": 1}).sort("_id", -1).limit(6)]
        if not books:
            # لو مفيش ولا كتاب متعلم عليه «مميز»، بنعرض آخر ٦ عشان الصفحة متفضلش فاضية
            books = [public_book(b) for b in db().books.find().sort("_id", -1).limit(6)]
    except Exception:
        books = []
    return render_template("A.store(home).html", books=books, featured_mode=True)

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
                           saved=cart_savings(items),
                           limit_notice=limit_notice_for(cart_qty_total(session.get("cart", {}))))

@app.route("/checkout")
def checkout():
    # تنبيه الحد الأقصى بيتحسب من عدد الكتب اللي في السلة فعلاً، مش بيتعرض على طول
    qty = cart_qty_total(session.get("cart", {}))
    return render_template("A.store(checkout).html", pay_methods=enabled_pay_methods(),
                           limit_notice=limit_notice_for(qty))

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
    # رقم الدعم الحقيقي من مكان واحد (كان بياخد رقم إشعارات CallMeBot بالغلط)
    return render_template("A.store(contact).html", wa_phone=SUPPORT_WHATSAPP,
                           wa_display=SUPPORT_WHATSAPP_DISPLAY)

# ---- APIs للمتجر ----
def book_discount(b):
    """نسبة الخصم المسجلة على الكتاب (0 - 100)."""
    try:
        d = float(b.get("discount", 0) or 0)
    except (TypeError, ValueError):
        d = 0.0
    return max(0.0, min(100.0, d))

def with_offer_fields(b):
    """حقول العرض: النسبة والسعر المشطوب، من نفس الحقول اللي السيرفر بيحسب بيها.

    السعر اللي العميل بيدفعه هو price، والنسبة محفوظة في discount ومحسوبة من
    old_price/price وقت الحفظ. لو كتاب قديم لسه مش متسق، بنحسبه للعرض بس
    (من غير ما نغيّر الداتابيز) عشان مايحصلش تناقض بين صفحة وصفحة.
    """
    price = num(b.get("price", 0))
    old = num(b.get("old_price", 0))
    if old > price > 0:
        pct = compute_discount(old, price)
        before = old
    else:
        pct = int(book_discount(b))
        before = round(price / (1 - pct / 100.0), 2) if 0 < pct < 100 and price > 0 else 0
        if before <= price:
            before, pct = 0, 0
    b["discount"] = pct
    b["price_before"] = before
    b["on_offer"] = bool(pct > 0)
    return b

def public_book(b):
    """بيمنع إن الغلاف (base64) يتبعت مع كل قائمة كتب — الصورة بتتحمل من /img/<id>."""
    b = fix_id(b)
    img = b.pop("image", None)
    img_v = b.get("image_v") or 0
    if img is not None:
        b["has_image"] = True
        b["image_url"] = f"/img/{b['id']}?v={img_v}"
    else:
        # ممكن الصورة تكون مستبعدة من الاستعلام أصلاً، وفي الحالة دي بنعتمد على has_image
        b["has_image"] = bool(b.get("has_image"))
        if b["has_image"]:
            b["image_url"] = f"/img/{b['id']}?v={img_v}"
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
        # لينك خارجي مخزّن على الكتاب: بنسمح بـhttp(s) بس
        if not re.match(r"^https?://", str(data), re.I):
            abort(404)
        return redirect(data)
    try:
        header, b64 = str(data).split(",", 1)
        mime = (header[5:].split(";")[0] or "image/jpeg").strip().lower()
        # نفس القاعدة وقت العرض: مفيش خدمة لأي نوع غير مسموح (مثل SVG)
        if mime not in ALLOWED_IMAGE_TYPES:
            mime = "application/octet-stream"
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
    subtotal = round(subtotal, 2)
    qty_total = sum(int(i["qty"]) for i in items)
    ship = shipping_for(subtotal, qty_total) if items else 0.0
    return items, subtotal, ship

@app.route("/api/cart", methods=["GET", "POST"])
def api_cart():
    if request.method == "POST":
        # لازم جسم الطلب يكون object. قبل كده لو حد بعت JSON شكله array أو رقم
        # أو نص، الدالة كانت بتقع بخطأ 500 لأنها بتنادي .get على حاجة مش dict.
        # دلوقتي أي جسم مش object بيرجع 400 برسالة عربي زي باقي الـ APIs.
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"status": "error", "message": "بيانات غير صالحة"}), 400
        action, bid = data.get("action"), data.get("book_id")
        c = session.get("cart", {})

        if action == "add":
            try:
                b = db().books.find_one({"_id": ObjectId(bid)})
            except Exception:
                b = None
            if not b:
                return jsonify({"status": "error", "message": "الكتاب مش موجود"}), 404
            stock = int(num(b.get("stock", 0), 0))
            if stock <= 0:
                return jsonify({"status": "error", "message": "الكتاب ده خلص من المخزون"}), 400
            have = int(c.get(bid, 0) or 0)
            if have + 1 > stock:
                return jsonify({"status": "error",
                                "message": f"الكتاب ده متاح منه {stock} نسخة بس، وفي سلتك {have}."}), 400
            limit = max_books_limit()
            if limit and cart_qty_total(c) + 1 > limit:
                return jsonify({"status": "error", "message": limit_message(limit)}), 400
            c[bid] = have + 1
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
                # المخزون بيتحقق منه في السلة كمان، مش عند الدفع بس
                try:
                    bk = db().books.find_one({"_id": ObjectId(bid)}, {"stock": 1})
                except Exception:
                    bk = None
                if not bk:
                    return jsonify({"status": "error", "message": "الكتاب مش موجود"}), 404
                stock = int(num(bk.get("stock", 0), 0))
                if q > stock:
                    return jsonify({"status": "error",
                                    "message": f"الكتاب ده متاح منه {max(stock, 0)} نسخة بس."}), 400
                c[bid] = q
            msg = "تم التحديث"
        else:
            msg = "تم التحديث"

        session["cart"] = c
        session.modified = True
        return jsonify({"status": "ok", "message": msg}), 200

    items, subtotal, ship = cart_contents()
    resp = jsonify({"items": items, "subtotal": subtotal, "shipping": ship, "total": subtotal + ship})
    # الرد ده فيه سلة العميل نفسه: ممنوع يتكاش في بروكسي مشترك أو متصفح مشترك
    resp.headers["Cache-Control"] = "no-store, max-age=0"
    return resp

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
    st = settings() or {}
    public = {
        "store_name": st.get("store_name", ""),
        "instapay_address": st.get("instapay_address", ""),
        "vodafone_number": st.get("vodafone_number", ""),
        "free_shipping_over": st.get("free_shipping_over", "0.0"),
        "shipping": st.get("shipping", "0"),
        "max_books_per_order": st.get("max_books_per_order", ""),
        "delivery_areas": delivery_areas(),
        "support_whatsapp": SUPPORT_WHATSAPP,
        "max_proof_mb": round(MAX_PROOF_BYTES / (1024 * 1024), 1),
    }
    resp = jsonify({
        "cart": {"items": items, "subtotal": subtotal, "shipping": ship, "total": subtotal + ship},
        "settings": public,
        "pay_methods": enabled_pay_methods(),
    })
    # الرد ده فيه سلة العميل: ممنوع يتكاش في بروكسي مشترك
    resp.headers["Cache-Control"] = "no-store, max-age=0"
    return resp

def acquire_order_lock(phone, ttl=180):
    """قفل قصير على رقم الموبايل وقت إنشاء الطلب.

    عدّاد الطلبات في checkout_attempts بيقرا الطلبات اللي خلصت، فإرسالين في
    نفس اللحظة (دوس مرتين على الزرار) بيعدّوا الاتنين قبل ما أي واحد منهم
    يتسجل. القفل ده بيتقفل على مستوى الداتابيز (_id فريد) فالتاني بيترفض.
    """
    now = time.time()
    try:
        d = db()
        d.order_locks.delete_many({"ts": {"$lt": now - ttl}})
        d.order_locks.insert_one({"_id": phone, "ts": now})
        return True
    except DuplicateKeyError:
        return False
    except PyMongoError as e:
        print("[checkout-lock] db error:", type(e).__name__)
        return True          # الطلب نفسه هيفشل برسالته لو الداتابيز واقعة


def release_order_lock(phone):
    try:
        db().order_locks.delete_one({"_id": phone})
    except PyMongoError:
        pass


def _checkout_fields(data):
    """حقول الطلب من JSON أو من فورم multipart، منضفة وبحدود أطوال."""
    def f(name, limit):
        v = data.get(name) if hasattr(data, "get") else ""
        return str(v or "").strip()[:limit]
    return {
        "name": f("name", 80),
        "phone": f("phone", 20),
        "phone_alt": f("phone_alt", 20),
        "governorate": f("governorate", 60),
        "address": f("address", 300),
        "notes": f("notes", 400),
        "method": f("payment_method", 20),
        "ref": f("payment_ref", 80),
    }


@app.route("/checkout", methods=["POST"])
def api_do_checkout():
    # الفورم بييجي JSON من صفحة الدفع، أو multipart من نافذة تأكيد الطلب
    # اللي بتبعت صورة التحويل مع البيانات.
    is_multipart = (request.content_type or "").startswith("multipart/form-data")
    data = request.form if is_multipart else (request.get_json(silent=True) or {})
    if not hasattr(data, "get"):
        return jsonify({"status": "error", "message": "بيانات غير صالحة"}), 400

    ip = client_ip()
    g.checkout_ip = ip
    f = _checkout_fields(data)
    name, phone, phone_alt = f["name"], f["phone"], f["phone_alt"]
    governorate, address, notes = f["governorate"], f["address"], f["notes"]
    method, ref = f["method"], f["ref"]
    g.checkout_phone = phone

    if not name or not phone or not governorate or not address:
        return jsonify({"status": "error", "message": "لازم تكمل الاسم والموبايل والمحافظة والعنوان"}), 400
    if not re.fullmatch(r"01[0-9]{9}", phone):
        return jsonify({"status": "error", "message": "رقم الموبايل غلط، لازم يبدأ بـ 01 ويكون 11 رقم"}), 400
    if phone_alt:
        if not re.fullmatch(r"01[0-9]{9}", phone_alt):
            return jsonify({"status": "error", "message": "الرقم التاني غلط، لازم يبدأ بـ 01 ويكون 11 رقم، أو سيبه فاضي"}), 400
        if phone_alt == phone:
            return jsonify({"status": "error", "message": "الرقم التاني لازم يكون مختلف عن رقم الموبايل الأساسي"}), 400

    # المحافظة بتتحقق في السيرفر من مناطق التوصيل في الإعدادات (كان أي نص بيعدي)
    areas = delivery_areas()
    if governorate not in areas:
        return jsonify({"status": "error",
                        "message": "التوصيل متاح في " + "، ".join(areas) + " بس."}), 400

    # أرقام ممنوعة بالاسم (زي رقم التجارب اللي اتكرر)
    if phone in BLOCKED_PHONES:
        print(f"[checkout-blocked] reason=blocked_phone phone={phone} ip={ip}")
        return jsonify({"status": "error", "message": "الرقم ده مش مسموح بيه في الطلبات. اكتب رقم موبايل تاني."}), 403

    # أرقام شكلها غير حقيقي: نفس الرقم مكرر أو أرقام متتالية
    fake_msg = fake_phone_reason(phone)
    if fake_msg:
        print(f"[checkout-blocked] reason=fake_phone phone={phone} ip={ip}")
        return jsonify({"status": "error", "message": fake_msg}), 400

    if method not in PAY_LABELS:
        return jsonify({"status": "error", "message": "اختار طريقة دفع صحيحة"}), 400
    if not pay_enabled(method):
        return jsonify({"status": "error", "message": "طريقة الدفع دي مش متاحة حالياً، اختار طريقة تانية"}), 400

    # صورة التحويل: إجبارية مع فودافون كاش وإنستا باي
    proof_raw, proof_mime = b"", ""
    if method in PAY_NEEDS_REF:
        if not ref:
            return jsonify({"status": "error", "message": "اكتب رقم العملية أو الرقم اللي حوّلت منه"}), 400
        upload = request.files.get("proof") if is_multipart else None
        if not upload or not upload.filename:
            return jsonify({"status": "error",
                            "message": "لازم ترفع صورة التحويل (سكرين شوت من فودافون كاش أو إنستا باي) عشان نأكد الدفع."}), 400
        proof_raw = upload.read(MAX_PROOF_BYTES + 1)
        if not proof_raw:
            return jsonify({"status": "error", "message": "صورة التحويل فاضية، جرّب ترفعها تاني."}), 400
        if len(proof_raw) > MAX_PROOF_BYTES:
            return jsonify({"status": "error", "message": "حجم صورة التحويل أكبر من ٣ ميجا، صغّرها وجرب تاني."}), 400
        proof_mime = sniff_image_type(proof_raw)
        if proof_mime not in PROOF_IMAGE_TYPES:
            return jsonify({"status": "error",
                            "message": "الملف اللي رفعته مش صورة. ارفع صورة JPG أو PNG أو WEBP."}), 400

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
    total = round(subtotal + ship, 2)

    # القفل: يمنع إرسالين في نفس اللحظة على نفس الرقم
    if not acquire_order_lock(phone):
        return jsonify({"status": "error",
                        "message": "طلبك بيتبعت دلوقتي، استنى لحظة وجرّب تاني."}), 429

    try:
        # حدود التكرار (طلبين لكل رقم / 10 لكل IP في الساعة)
        guard_code, guard_msg = checkout_guard(phone, ip)
        if guard_code:
            return jsonify({"status": "error", "message": guard_msg}), guard_code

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

        code = "K" + secrets.token_hex(5).upper()

        # صورة التحويل بتتحفظ في MongoDB قبل الطلب: لو فشلت، المخزون بيرجع
        # والطلب مبيتسجلش (عشان مايبقاش فيه طلب من غير إثبات دفع).
        if proof_raw:
            try:
                db().order_proofs.replace_one(
                    {"_id": code},
                    {"_id": code, "order_code": code, "mime": proof_mime,
                     "size": len(proof_raw), "sha256": hashlib.sha256(proof_raw).hexdigest(),
                     "data": Binary(proof_raw), "ts": time.time(), "phone": phone},
                    upsert=True)
            except Exception as e:
                print("[checkout] proof save failed:", type(e).__name__)
                for d in done:
                    db().books.update_one({"_id": ObjectId(d["book_id"])}, {"$inc": {"stock": d["qty"]}})
                return jsonify({"status": "error",
                                "message": "مش قادر أحفظ صورة التحويل دلوقتي، جرّب تاني بعد شوية."}), 500

        order = {
            "code": code, "name": name, "phone": phone, "phone_alt": phone_alt,
            "governorate": governorate, "address": address,
            "notes": notes, "payment_method": PAY_LABELS[method], "payment_method_key": method,
            "payment_ref": ref, "items": order_items,
            "subtotal": subtotal, "shipping": ship,
            "total": total, "status": "جديد", "payment_status": "في انتظار التأكيد",
            "stock_restored": False,
            "proof": {"mime": proof_mime, "size": len(proof_raw)} if proof_raw else {},
            # مصدر الطلب: عشان تعرف الطلب جاي منين وإيه نوع الجهاز اللي اتعمل منه
            "source": {
                "channel": "website",
                "page": "/checkout",
                "ip": ip,
                "referrer": (request.headers.get("Referer") or "")[:300],
                "user_agent": (request.headers.get("User-Agent") or "")[:200],
            },
            "created_at": time.time()
        }

        try:
            db().orders.insert_one(order)
        except Exception as e:
            print("[checkout] order insert failed:", type(e).__name__)
            for d in done:
                db().books.update_one({"_id": ObjectId(d["book_id"])}, {"$inc": {"stock": d["qty"]}})
            if proof_raw:
                try:
                    db().order_proofs.delete_one({"_id": code})
                except Exception:
                    pass
            return jsonify({"status": "error", "message": "حصلت مشكلة وإحنا بنسجل الطلب، جرب تاني"}), 500
    finally:
        release_order_lock(phone)

    session["cart"] = {}
    session.modified = True
    cache_clear("books")
    # إشعار صاحب المتجر — في الخلفية، ومش بيوقف الطلب لو فشل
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
    o["phone_alt"] = str(o.get("phone_alt") or "")
    proof = o.get("proof") or {}
    proof_size = int(num(proof.get("size", 0)))
    o["has_proof"] = bool(proof_size) and o.get("payment_method_key") in PAY_NEEDS_REF
    o["proof_size_kb"] = int(round(proof_size / 1024)) if proof_size else 0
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
        # سجل الإشعارات: آخر المحاولات ونجحت ولا لأ (كان الفشل بيتبلع في اللوج بس)
        "notify_log": _notify_log_view(),
        # تحذيرات أمان بتظهر في اللوحة لو حاجة ناقصة على السيرفر
        "security": {
            "secret_key": bool(os.environ.get("SECRET_KEY", "").strip()) and not SECRET_KEY_GENERATED,
            "secret_key_generated": SECRET_KEY_GENERATED,
            "admin_password": bool(ADMIN_PASSWORD),
            "password_weak": bool(ADMIN_PASSWORD) and len(ADMIN_PASSWORD) < 12,
            "cookie_secure": bool(app.config.get("SESSION_COOKIE_SECURE")),
            "debug": IS_DEBUG,
        },
        # أسماء قديمة عشان أي حاجة قديمة بتقرا من الـ endpoint ده تفضل شغالة
        "books_count": books_total, "new": by_status.get("جديد", 0),
        "pending": awaiting, "low": books_low, "revenue_paid": paid_total,
    }

def _notify_log_view():
    """آخر محاولات الإشعار زي ما هي متسجلة في الداتابيز."""
    try:
        rows = list(db().notify_log.find({}, {"_id": 0}).sort("ts", -1).limit(8))
    except Exception:
        return []
    out = []
    for r in rows:
        out.append({
            "channel": r.get("channel", ""),
            "ok": bool(r.get("ok")),
            "message": str(r.get("message") or "")[:160],
            "code": str(r.get("order_code") or ""),
            "at": cairo_time(r.get("ts", 0)),
        })
    return out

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
    """نص إشعار ntfy: كود الطلب وعدد النسخ والإجمالي وبس.

    التوبيك على ntfy.sh عام: أي حد يعرف اسمه بيقرا الرسالة. عشان كده مفيش
    اسم عميل ولا رقم ولا عنوان ولا رقم عملية هنا — التفاصيل كلها في اللوحة.
    """
    items = o.get("items") or []
    qty = sum(int(num(it.get("qty", 0))) for it in items)
    return " • ".join([
        f"طلب جديد {o.get('code', '')}",
        f"{qty} نسخة",
        f"{money(o.get('total', 0))} ج.م",
    ])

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

def notify_send(text, s, channels, ntfy_text=None, order_code=""):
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
    # السجل ده بيبان في اللوحة: قبل كده فشل الإشعار كان بيتبلع في اللوج بس
    try:
        now = time.time()
        for r in results:
            db().notify_log.insert_one({"ts": now, "channel": r["channel"], "ok": bool(r["ok"]),
                                        "message": str(r["message"])[:200],
                                        "order_code": str(order_code or "")})
    except Exception as e:
        print("[notify-log] save failed:", type(e).__name__)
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
                         kwargs={"ntfy_text": short, "order_code": order.get("code", "")},
                         daemon=True).start()
    except Exception as e:
        print("⚠️ إشعار الطلب مابعتش:", type(e).__name__, e)

@app.route("/order/<code>")
def order_done(code):
    if lookup_throttled():
        return ("<html dir='rtl'><body style='background:#0b0f14;color:#fff;font-family:sans-serif;"
                "text-align:center;padding:60px'><h2>محاولات كتير</h2>"
                "<p>جرّب تفتح رابط الطلب تاني بعد دقيقة.</p></body></html>", 429)
    o = db().orders.find_one({"code": code})
    if not o:
        abort(404)
    o = fix_id(o)
    st = settings()
    needs_transfer = (o.get("payment_method_key") in PAY_NEEDS_REF)
    resp = app.make_response(render_template(
        "A.store(order-success).html", order=o,
        created=cairo_time(o.get("created_at", 0)),
        needs_transfer=needs_transfer,
        vodafone_number=st.get("vodafone_number", ""),
        instapay_address=st.get("instapay_address", "")))
    resp.headers["Cache-Control"] = "no-store, max-age=0"
    return resp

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
    if lookup_throttled():
        return jsonify({"status": "error", "message": "محاولات كتير، جرّب بعد شوية"}), 429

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
    if lookup_throttled():
        return jsonify({"status": "error", "message": "محاولات كتير، جرّب بعد شوية"}), 429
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
# قفل الدخول بيتحسب في مكانين، والقفل بيسري لو أي واحد فيهم قال إن الـIP مقفول:
#   ١) سجل login_attempts في الداتابيز — بيفضل شغال بعد أي restart وبين الـworkers.
#   ٢) عدّاد في ذاكرة العملية — بيشتغل حتى لو الداتابيز واقعة.
# السبب: الباسورد بيتقارن بالمتغير اللي في البيئة من غير أي حاجة للداتابيز، فلو
# القفل كان بيعتمد على الداتابيز لوحدها، وقوعها كان معناه تخمين باسورد بلا حد.
_login_mem = {}              # ip -> [وقت كل محاولة فاشلة]
_login_mem_lock = threading.Lock()
_LOGIN_MEM_MAX_IPS = 5000    # حد للذاكرة: مفيش داعي نشيل آلاف الـIPs

def _login_mem_keep(now):
    """أقدم محاولة لسه ليها لازمة: نافذة العد أو مدة القفل، الأطول فيهم."""
    return now - max(LOGIN_FAIL_WINDOW, LOGIN_LOCK_SECONDS)

def _login_mem_left(ip, now):
    """كام ثانية فاضلة على القفل من العدّاد اللي في الذاكرة (٠ = مفتوح)."""
    if not ip or LOGIN_MAX_FAILS <= 0:
        return 0
    with _login_mem_lock:
        fails = _login_mem.get(ip)
        if not fails:
            return 0
        cut = now - LOGIN_FAIL_WINDOW
        recent = [t for t in fails if t >= cut]
        if len(recent) < LOGIN_MAX_FAILS:
            return 0
        return max(0, int(recent[-1] + LOGIN_LOCK_SECONDS - now))

def _login_mem_add(ip, now):
    """تسجيل محاولة فاشلة في الذاكرة — نفس النافذة ونفس مدة القفل."""
    if not ip or LOGIN_MAX_FAILS <= 0:
        return
    keep = _login_mem_keep(now)
    with _login_mem_lock:
        fails = _login_mem.setdefault(ip, [])
        fails.append(now)
        drop = 0
        for t in fails:
            if t >= keep:
                break
            drop += 1
        if drop:
            del fails[:drop]
        if len(_login_mem) > _LOGIN_MEM_MAX_IPS:
            for k in [k for k, v in _login_mem.items() if not v or v[-1] < keep]:
                _login_mem.pop(k, None)

def _login_mem_clear(ip):
    if not ip:
        return
    with _login_mem_lock:
        _login_mem.pop(ip, None)

def _login_lock_left(ip):
    """كام ثانية فاضلة على قفل الدخول للـIP ده (٠ = مفتوح).

    بنقرا السجلين: الداتابيز (عشان القفل يفضل بعد أي restart) والذاكرة (عشان
    يشتغل لو الداتابيز واقعة). الـIP مقفول لو أي واحد فيهم قال كده.
    """
    if not ip or LOGIN_MAX_FAILS <= 0:
        return 0
    now = time.time()
    db_left = 0
    try:
        fails = list(db().login_attempts.find(
            {"ip": ip, "ts": {"$gte": now - LOGIN_FAIL_WINDOW}},
            {"ts": 1}).sort("ts", -1).limit(LOGIN_MAX_FAILS))
        if len(fails) >= LOGIN_MAX_FAILS:
            last = float(fails[0].get("ts") or 0)
            db_left = max(0, int(last + LOGIN_LOCK_SECONDS - now))
    except PyMongoError:
        db_left = 0      # الداتابيز واقعة: بنكمل بالعدّاد اللي في الذاكرة
    return max(db_left, _login_mem_left(ip, time.time()))


def _login_fail_add(ip):
    if not ip or LOGIN_MAX_FAILS <= 0:
        return
    now = time.time()
    # الذاكرة الأول: لو الداتابيز وقعت بعد كده، المحاولة تكون متسجلة على أي حال
    _login_mem_add(ip, now)
    try:
        db().login_attempts.insert_one({"ip": ip, "ts": now})
        db().login_attempts.delete_many({"ts": {"$lt": now - 86400}})
    except PyMongoError:
        pass             # متسجلة في الذاكرة، فالقفل مش هيفلت بسبب وقوع الداتابيز


def _login_fail_clear(ip):
    if not ip:
        return
    _login_mem_clear(ip)
    try:
        db().login_attempts.delete_many({"ip": ip})
    except PyMongoError:
        pass


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    ip = client_ip()
    if request.method == "POST":
        left = _login_lock_left(ip)
        if left:
            print(f"[admin-login] locked ip={ip} left={left}s")
            flash(f"محاولات دخول كتير من الشبكة دي. جرب تاني بعد {max(1, left // 60)} دقيقة.")
            return render_template("login.html"), 429

        if not ADMIN_PASSWORD:
            flash("ADMIN_PASSWORD مش متحدد في البيئة، لازم تحدده الأول قبل الدخول للإدارة.")
        else:
            ok_user = hmac.compare_digest(request.form.get("user") or "", ADMIN_USER)
            ok_pass = hmac.compare_digest(request.form.get("password") or "", ADMIN_PASSWORD)
            if ok_user and ok_pass:
                _login_fail_clear(ip)
                # جلسة جديدة بالكامل: بتمنع أي توكن أو بيانات قديمة إنها تفضل شغالة
                session.clear()
                session["admin"] = True
                session["admin_at"] = time.time()
                session["csrf"] = secrets.token_hex(16)
                session.permanent = False
                return redirect(url_for("admin_home"))
            _login_fail_add(ip)
            print(f"[admin-login] failed ip={ip}")
            flash("بيانات الدخول غلط.")
    return render_template("login.html")

@app.route("/admin/logout", methods=["POST"])
def admin_logout():
    """الخروج POST بتوكن CSRF — مش لينك GET.

    لينك GET كان أي حد يقدر يخلي المتصفح يفتحه (صورة أو iframe في صفحة تانية)
    ويطرد صاحب المتجر من لوحته وهو شغال. POST + توكن الجلسة بيقفل ده.
    """
    session.clear()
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

ADMIN_ORDERS_PAGE = 60        # عدد الطلبات اللي بتتحمّل مرة واحدة في صفحة الطلبات
ADMIN_ORDERS_MAX = 300        # أقصى عدد ممكن يتطلب في طلب واحد

def orders_page():
    """صفحة من الطلبات بدل تحميل كل الطلبات في كل مرة.

    البحث (q) والفلتر (status / pay) والترتيب بيتنفذوا في الداتابيز، فالعميل
    بيوصل لأي طلب قديم من غير ما الصفحة تحمّل آلاف الطلبات كل مرة.
    """
    args = request.args
    try:
        limit = int(args.get("limit") or ADMIN_ORDERS_PAGE)
    except (TypeError, ValueError):
        limit = ADMIN_ORDERS_PAGE
    limit = max(1, min(limit, ADMIN_ORDERS_MAX))
    try:
        skip = max(0, int(args.get("skip") or 0))
    except (TypeError, ValueError):
        skip = 0

    q = (args.get("q") or "").strip()[:60]
    status = (args.get("status") or "").strip()
    pay = (args.get("pay") or "").strip()

    base = {}
    if q:
        rx = re.compile(re.escape(q), re.IGNORECASE)
        base["$or"] = [{"code": rx}, {"name": rx}, {"phone": rx}]
    if pay:
        base["payment_method_key"] = pay

    flt = dict(base)
    if status in ORDER_STATUSES:
        flt["status"] = status

    sort_key = (args.get("sort") or "newest").strip()
    order = {
        "newest": [("created_at", -1)],
        "oldest": [("created_at", 1)],
        "total_desc": [("total", -1)],
        "total_asc": [("total", 1)],
        "status": [("status", 1), ("created_at", -1)],
    }.get(sort_key) or [("created_at", -1)]

    d = db()
    try:
        total = d.orders.count_documents(flt)
        rows = [order_admin_view(o) for o in
                d.orders.find(flt).sort(order).skip(skip).limit(limit)]
        # عدّادات الشرايط: عدد كل حالة في نفس البحث والفلتر (من غير فلتر الحالة)
        counts = {"all": d.orders.count_documents(base)}
        for row in d.orders.aggregate([{"$match": base},
                                       {"$group": {"_id": "$status", "n": {"$sum": 1}}}]):
            counts[row.get("_id") or "جديد"] = row.get("n", 0)
    except PyMongoError:
        return {"orders": [], "total": 0, "skip": 0, "limit": limit,
                "has_more": False, "counts": {"all": 0}}

    return {"orders": rows, "total": total, "skip": skip, "limit": limit,
            "has_more": skip + len(rows) < total, "counts": counts}

@app.route("/admin/orders")
@admin_required
def admin_orders():
    return render_template(
        "A.store(admin-orders).html",
        orders_page=orders_page(),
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

    def txt(name, limit=200):
        return str(f.get(name) or "").strip()[:limit]

    title, teacher = txt("title", 120), txt("teacher", 80)
    grade, subject = txt("grade", 60), txt("subject", 60)
    description = str(f.get("description") or "").strip()[:4000]
    if not title or not teacher or not grade or not subject:
        return jsonify({"status": "error", "message": "لازم تكتب العنوان والمدرس والصف والمادة"}), 400

    try:
        stock = int(float(str(f.get("stock") or "0").strip()))
    except (TypeError, ValueError):
        return jsonify({"status": "error", "message": "المخزون لازم يكون رقم صحيح"}), 400
    if stock < 0:
        return jsonify({"status": "error", "message": "المخزون مينفعش يكون أقل من صفر"}), 400

    # ---- الأسعار: السعر الأصلي إجباري، وبعده السعر بعد الخصم أو النسبة ----
    def money_field(name):
        raw = str(f.get(name) or "").strip()
        if not raw:
            return None
        try:
            return round(float(raw), 2)
        except (TypeError, ValueError):
            return None

    old_price = money_field("old_price")
    price = money_field("price")
    pct = money_field("discount")

    if old_price is None or old_price <= 0:
        return jsonify({"status": "error",
                        "message": "اكتب السعر الأصلي للكتاب (السعر قبل الخصم). الحقل ده إجباري."}), 400
    if price is None and pct is None:
        price = old_price

    if price is not None:
        # السعر هو المصدر: النسبة بتتحسب منه لوحده
        if price <= 0:
            return jsonify({"status": "error", "message": "السعر لازم يكون أكبر من صفر"}), 400
        if price > old_price:
            return jsonify({"status": "error",
                            "message": "السعر بعد الخصم مينفعش يكون أكبر من السعر الأصلي."}), 400
        if pct is not None and 0 < pct < 100 and price < old_price:
            # لو كتب السعر والنسبة مع بعض، بنحترم السعر (هو اللي العميل بيدفعه)
            # وبنتأكد إن النسبة قريبة منه، وإلا بنحسبها من السعر
            pass
        discount = compute_discount(old_price, price)
    else:
        # النسبة هي المصدر: السعر بيتحسب منها
        pct = max(0.0, min(100.0, pct))
        price = price_from_discount(old_price, pct)
        if price <= 0:
            return jsonify({"status": "error", "message": "نسبة الخصم ١٠٠٪ معناها إن الكتاب ببلاش، عدّلها."}), 400
        discount = compute_discount(old_price, price)

    img = None
    file = request.files.get("image")
    if file and file.filename:
        raw = file.read(MAX_IMAGE_BYTES + 1)
        if len(raw) > MAX_IMAGE_BYTES:
            return jsonify({"status": "error", "message": "حجم الصورة أكبر من ٢ ميجا"}), 400
        # النوع من محتوى الملف نفسه، مش من اسمه ولا من الهيدر
        ctype = sniff_image_type(raw)
        if ctype not in ALLOWED_IMAGE_TYPES:
            return jsonify({"status": "error",
                            "message": "الملف لازم يكون صورة PNG أو JPG أو WEBP أو GIF"}), 400
        encoded = base64.b64encode(raw).decode('utf-8')
        img = f"data:{ctype};base64,{encoded}"

    book = {
        "title": title, "teacher": teacher, "grade": grade, "subject": subject,
        "price": price, "old_price": old_price, "stock": stock,
        "description": description,
        "featured": 1 if f.get("featured") == "1" else 0,
        "discount": discount,
    }

    if img:
        book["image"] = img
        book["image_v"] = int(time.time())

    try:
        if bid:
            res = db().books.update_one({"_id": ObjectId(bid)}, {"$set": book})
            if res.matched_count == 0:
                return jsonify({"status": "error", "message": "الكتاب مش موجود"}), 404
        else:
            book["created_at"] = time.time()
            db().books.insert_one(book)
    except Exception as e:
        print("[admin-books] save failed:", type(e).__name__)
        return jsonify({"status": "error", "message": "مش قادر أحفظ الكتاب دلوقتي، جرب تاني"}), 500

    cache_clear("books")
    return jsonify({"status": "success", "price": price, "old_price": old_price,
                    "discount": discount})

@app.route("/admin/books/delete/<bid>", methods=["POST"])
@admin_required
def api_delete_book(bid):
    db().books.delete_one({"_id": ObjectId(bid)})
    cache_clear("books")
    return jsonify({"status": "success"})

@app.route("/admin/orders/<code>/proof")
@admin_required
def admin_order_proof(code):
    """صورة التحويل: مسار واحد محمي بجلسة الإدارة، مش لينك عام ولا مسار متخمّن.

    الصورة متخزنة في MongoDB (مش على الديسك) عشان متضيعش مع أي نشر على Render.
    """
    try:
        doc = db().order_proofs.find_one({"_id": code})
    except PyMongoError:
        doc = None
    if not doc or not doc.get("data"):
        abort(404)
    mime = doc.get("mime") or "application/octet-stream"
    if mime not in PROOF_IMAGE_TYPES:
        mime = "application/octet-stream"
    resp = app.response_class(bytes(doc["data"]), mimetype=mime)
    resp.headers["Cache-Control"] = "private, no-store, max-age=0"
    resp.headers["Content-Disposition"] = f'inline; filename="proof-{code}.jpg"'
    return resp

@app.route("/api/admin/orders/summary")
@admin_required
def api_admin_orders_summary():
    """ملخص كل الطلبات (العدد والإجمالي والنسخ اللي هترجع للمخزون).

    الأرقام دي بتتحسب في السيرفر على كل الطلبات، مش على اللي محمّل في الصفحة،
    عشان نافذة «حذف كل الطلبات» ما تقولش رقم أقل من اللي هيتحذف فعلاً.
    """
    d = db()
    try:
        orders = list(d.orders.find({}, {"code": 1, "items": 1, "total": 1, "stock_restored": 1}))
    except PyMongoError:
        return jsonify({"status": "error", "message": "مش قادر أقرا الطلبات دلوقتي"}), 503
    copies, books, already = 0, set(), 0
    for o in orders:
        items = o.get("items") or []
        if not items:
            continue
        if o.get("stock_restored"):
            already += 1
            continue
        for it in items:
            q = int(num(it.get("qty", 0)))
            bid = str(it.get("book_id") or "")
            if bid and q > 0:
                copies += q
                books.add(bid)
    return jsonify({"status": "ok", "count": len(orders),
                    "total": sum(num(o.get("total", 0)) for o in orders),
                    "copies": copies, "books": len(books), "already": already})

@app.route("/api/admin/orders")
@admin_required
def api_admin_orders():
    return jsonify(orders_page())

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
    """حذف الطلب نهائياً، وبيرجّع الكتب للمخزون لو كانت متخصمة منه.

    الترتيب مقصود: بنرجّع المخزون الأول، والطلب بيتمسح بس لو كل الكتب رجعت
    بنجاح. لو أي كتاب فشل، بنرجّع أي زيادة اتكتبت قبله (rollback) وبنجيب خطأ —
    الطلب والمخزون بيفضلوا زي ما هما. الطلب اللي مخزونه رجع قبل كده (ملغي)
    بيتمسح على طول من غير ما نرجّع المخزون تاني.
    """
    d = db()
    o = d.orders.find_one({"code": code})
    if not o:
        return jsonify({"status": "error", "message": "الطلب مش موجود، ممكن يكون اتحذف قبل كده"}), 404

    restored = False
    if not o.get("stock_restored"):
        applied = []   # (ObjectId, qty) اللي المخزون اتزود بيها فعلاً
        missing_books = 0
        failure = ""
        for it in (o.get("items") or []):
            try:
                qty = int(num(it.get("qty", 0)))
            except (TypeError, ValueError):
                qty = 0
            bid = str(it.get("book_id") or "")
            if not bid or qty <= 0:
                continue
            try:
                oid = ObjectId(bid)
            except Exception:
                missing_books += 1   # كتاب مش في الكتالوج: مفيش مخزون يترجع فيه
                continue
            try:
                res = d.books.update_one({"_id": oid}, {"$inc": {"stock": qty}})
            except Exception as e:
                failure = type(e).__name__
                break
            if getattr(res, "matched_count", 0):
                applied.append((oid, qty))
            else:
                missing_books += 1

        if failure:
            # بنرجّع اللي اتزود قبل الفشل، عشان مفيش حاجة تتغير خالص
            for oid, qty in applied:
                try:
                    d.books.update_one({"_id": oid}, {"$inc": {"stock": -qty}})
                except Exception as e:
                    print("[orders-delete] rollback failed:", type(e).__name__, oid)
            cache_clear("books")
            print(f"[orders-delete] restore failed code={code} err={failure} "
                  f"rolled_back={len(applied)} missing_books={missing_books} ip={client_ip()}")
            return jsonify({
                "status": "error",
                "message": "مش قادر أرجّع الكتب للمخزون، فالطلب ما اتحذفش والمخزون زي ما هو. جرب تاني بعد شوية.",
            }), 503

        restored = bool(applied)
        if restored:
            # بنعلّم الطلب إن مخزونه رجع قبل الحذف نفسه، عشان لو الحذف فشل
            # وحاولنا تاني، المخزون مايرجعش مرتين.
            try:
                d.orders.update_one({"code": code}, {"$set": {"stock_restored": True}})
            except Exception as e:
                for oid, qty in applied:
                    try:
                        d.books.update_one({"_id": oid}, {"$inc": {"stock": -qty}})
                    except Exception:
                        pass
                cache_clear("books")
                print("[orders-delete] flag failed:", type(e).__name__)
                return jsonify({
                    "status": "error",
                    "message": "مش قادر أكمّل حذف الطلب، فالمخزون رجع زي ما كان والطلب زي ما هو. جرب تاني.",
                }), 503

    try:
        deleted = d.orders.delete_one({"code": code}).deleted_count
    except PyMongoError:
        deleted = 0
    if not deleted:
        cache_clear("books")
        print(f"[orders-delete] delete failed code={code} restored={restored} ip={client_ip()}")
        return jsonify({
            "status": "error",
            "message": "الكتب رجعت للمخزون بس الطلب ما اتحذفش. جرب تحذفه تاني — مش هيرجع للمخزون تاني.",
        }), 503
    try:
        d.order_proofs.delete_one({"_id": code})
    except Exception:
        pass
    cache_clear("books")
    return jsonify({"status": "success", "code": code, "stock_restored": restored})

# ---- حذف كل الطلبات (بكلمة تأكيد) ----
# الحذف ده بيمسح كل الطلبات اللي في المتجر مرة واحدة، فمش بيتنفذ غير لو
# الأدمن كتب الكلمة دي بالحرف. التحقق هنا في السيرفر نفسه، مش في الجافاسكريبت بس.
DELETE_ALL_CONFIRM_WORD = "حذف"

@app.route("/admin/orders/delete-all", methods=["POST"])
@admin_required
def api_delete_all_orders():
    """حذف كل الطلبات، مع اختيار إن الكتب اللي الطلبات دي خدتها ترجع للمخزون.

    بيرجع: عدد الطلبات اللي اتحذفت، واللي فاضل، وعدد النسخ اللي رجعت للمخزون.
    """
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "بيانات غير صالحة"}), 400
    typed = re.sub(r"\s+", " ", str(data.get("confirm") or "")).strip()
    if typed != DELETE_ALL_CONFIRM_WORD:
        return jsonify({
            "status": "error",
            "message": f"مش هينفع أحذف من غير ما تكتب كلمة «{DELETE_ALL_CONFIRM_WORD}» في خانة التأكيد.",
        }), 400

    restore = bool(data.get("restore_stock"))
    d = db()

    # بنقرا الطلبات الأول (الكود والكتب بس) عشان نعرف نرجّع المخزون بالظبط،
    # وبعد كده بنمسح نفس الطلبات اللي قريناها — لو طلب جديد وصل في النص بيفضل
    # زي ما هو بدل ما يتمسح من غير ما مخزونه يرجع.
    try:
        orders = list(d.orders.find({}, {"code": 1, "items": 1, "stock_restored": 1}))
    except PyMongoError:
        return jsonify({"status": "error", "message": "مش قادر أقرا الطلبات دلوقتي، جرب تاني."}), 503

    # بنشيل الطلبات اللي مالهاش كود مرة واحدة، عشان الدفعات (slices) تفضل
    # متطابقة بين orders و codes مهما كان فيه طلبات ناقصة.
    entries = [o for o in orders if o.get("code")]
    codes = [o.get("code") for o in entries]

    copies = 0            # النسخ اللي رجعت للمخزون
    books_touched = 0     # عدد الكتب اللي اتعدّل مخزونها
    already_restored = 0  # طلبات مخزونها رجع قبل كده (ملغية) فمش بنحسبها تاني
    missing_books = 0     # كتب اتحذفت من الكتالوج فمفيش مخزون يترجع فيها
    deleted = 0           # طلبات اتحذفت فعلاً
    skipped = 0           # طلبات سيبنها زي ما هي لأن مخزونها مرجعش
    skipped_chunks = 0    # عدد الدفعات اللي اتسابت

    # الدفعة (chunk) هي وحدة الشغل: بنرجّع مخزون الدفعة كلها الأول، وبعد كده
    # بنمسحها. لو أي كتاب في الدفعة فشل، بنرجّع أي زيادة اتكتبت فيها (rollback)
    # وبنسبها كلها مكانها — مفيش دفعة بتتمسح ومخزونها مرجعش.
    CHUNK = 500
    for start in range(0, len(codes), CHUNK):
        chunk = entries[start:start + CHUNK]
        chunk_codes = codes[start:start + CHUNK]

        per_book = {}       # book_id → إجمالي النسخ اللي هترجع للكتاب في الدفعة دي
        per_order = {}      # code → [(book_id, qty)] عشان نقدر نرجّع طلب بعينه
        applied_bids = set()   # كتب المخزون بتاعها اتزود فعلاً في الدفعة دي
        applied_qty = {}       # book_id → النسخ اللي اتزودت
        chunk_already = 0
        restore_ok = True

        if restore:
            for o in chunk:
                items = o.get("items") or []
                if not items:
                    continue
                if o.get("stock_restored"):
                    chunk_already += 1
                    continue
                for it in items:
                    bid = str(it.get("book_id") or "")
                    try:
                        qty = int(num(it.get("qty", 0)))
                    except (TypeError, ValueError):
                        qty = 0
                    if not bid or qty <= 0:
                        continue
                    per_book[bid] = per_book.get(bid, 0) + qty
                    per_order.setdefault(o.get("code"), []).append((bid, qty))

            for bid, qty in per_book.items():
                try:
                    oid = ObjectId(bid)
                except Exception:
                    missing_books += 1   # كود كتاب مش صالح: مفيش مخزون يترجع فيه
                    continue
                try:
                    res = d.books.update_one({"_id": oid}, {"$inc": {"stock": qty}})
                except Exception as e:
                    print(f"[orders-delete-all] restore failed book={bid} err={type(e).__name__}")
                    restore_ok = False
                    break
                if getattr(res, "matched_count", 0):
                    applied_bids.add(bid)
                    applied_qty[bid] = applied_qty.get(bid, 0) + qty
                else:
                    missing_books += 1

        def rollback(order_codes, applied):
            """بيرجّع المخزون اللي اتزود للطلبات دي زي ما كان."""
            for c in order_codes:
                for bid, qty in per_order.get(c, []):
                    if bid not in applied:
                        continue
                    try:
                        oid = ObjectId(bid)
                    except Exception:
                        continue
                    try:
                        d.books.update_one({"_id": oid}, {"$inc": {"stock": -qty}})
                    except Exception as e:
                        print(f"[orders-delete-all] rollback failed book={bid} err={type(e).__name__}")

        if not restore_ok:
            rollback(chunk_codes, applied_bids)
            skipped += len(chunk_codes)
            skipped_chunks += 1
            print(f"[orders-delete-all] chunk skipped at={start} orders={len(chunk_codes)}")
            continue

        try:
            chunk_deleted = d.orders.delete_many({"code": {"$in": chunk_codes}}).deleted_count
        except PyMongoError as e:
            # مش عارفين بالظبط إيه اللي اتحذف، فبنسأل الداتابيز وبنرجّع مخزون
            # الطلبات اللي لسه موجودة بس — عشان مفيش مخزون يرجع مرتين.
            print(f"[orders-delete-all] delete failed at={start} err={type(e).__name__}")
            try:
                still = [r.get("code") for r in
                         d.orders.find({"code": {"$in": chunk_codes}}, {"code": 1})]
            except PyMongoError:
                still = chunk_codes
            rollback(still, applied_bids)
            deleted += len(chunk_codes) - len(still)
            skipped += len(still) + (len(codes) - start - len(chunk_codes))
            skipped_chunks += 1
            break

        deleted += chunk_deleted
        copies += sum(applied_qty.values())
        books_touched += len(applied_bids)
        already_restored += chunk_already

    try:
        remaining = d.orders.count_documents({})
    except PyMongoError:
        remaining = 0

    cache_clear("books")
    print(f"[orders-delete-all] deleted={deleted} skipped={skipped} restore={restore} copies={copies} "
          f"books={books_touched} already_restored={already_restored} remaining={remaining} "
          f"skipped_chunks={skipped_chunks} ip={client_ip()}")

    body = {
        "deleted": deleted,
        "skipped": skipped,
        "skipped_chunks": skipped_chunks,
        "remaining": remaining,
        "stock_restored": bool(restore and copies > 0),
        "copies": copies,
        "books": books_touched,
        "already_restored": already_restored,
        "missing_books": missing_books,
    }

    if skipped and not deleted:
        # مفيش حاجة اتحذفت: بنرجع خطأ واضح بدل «تم» كدابة
        body["status"] = "error"
        body["message"] = (f"مفيش طلب اتحذف. المخزون مرجعش لـ{skipped} طلب، "
                           "فسيبتهم زي ما هم والمخزون زي ما هو. جرب تاني بعد شوية.")
        return jsonify(body), 503

    body["status"] = "success"
    if skipped:
        body["message"] = (f"تم حذف {deleted} طلب. {skipped} طلب ما اتحذفوش لأن مخزونهم مرجعش — "
                           "الطلبات دي والمخزون بتاعها زي ما هم، جرب تحذفهم تاني.")
    else:
        body["message"] = f"تم حذف {deleted} طلب" if deleted else "مفيش طلبات اتحذفت"
    return jsonify(body)

@app.route("/admin/orders/<code>", methods=["POST"])
@admin_required
def api_update_order(code):
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "بيانات غير صالحة"}), 400
    o = db().orders.find_one({"code": code})
    if not o:
        return jsonify({"status": "error", "message": "الطلب مش موجود"}), 404

    new_status = data.get("status", o.get("status"))
    new_pay = data.get("payment_status", o.get("payment_status"))
    # الحالة كانت بتتقبل أي نص، فأي غلطة في الـ JS كانت بتخرّب الطلب
    if new_status not in ORDER_STATUSES:
        return jsonify({"status": "error", "message": "حالة الطلب دي مش معروفة"}), 400
    if new_pay not in PAY_STATUSES:
        return jsonify({"status": "error", "message": "حالة الدفع دي مش معروفة"}), 400
    updates = {
        "status": new_status,
        "payment_status": new_pay,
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
        # الرجوع عن الإلغاء بيخصم المخزون تاني، وبس لو المخزون كفاية
        # (المخزون كان بينزل تحت الصفر لو حد اشترى الكتاب في الوقت ده)
        reserved = []
        for it in items:
            try:
                res = db().books.update_one(
                    {"_id": ObjectId(it["book_id"]), "stock": {"$gte": int(it["qty"])}},
                    {"$inc": {"stock": -int(it["qty"])}})
            except Exception:
                res = None
            if res is None or res.matched_count == 0:
                for r in reserved:
                    db().books.update_one({"_id": ObjectId(r["book_id"])}, {"$inc": {"stock": int(r["qty"])}})
                return jsonify({"status": "error",
                                "message": "مخزون كتاب من الطلب مش كفاية للرجوع عن الإلغاء. ظبط المخزون الأول."}), 409
            reserved.append(it)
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
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "بيانات غير صالحة"}), 400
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

# ---- صفحات الأخطاء بالعربي (كانت صفحة بيضا بالإنجليزي) ----
ERROR_TEXT = {
    400: ("طلب غير صالح", "الطلب اللي اتبعت مش مظبوط. حدّث الصفحة وجرب تاني."),
    403: ("مش مسموح", "مش مسموح بالوصول للصفحة دي."),
    404: ("الصفحة مش موجودة", "اللينك اللي فتحته مش موجود أو اتشال. ممكن تبدأ من الرئيسية."),
    405: ("الطلب مش مسموح", "الطريقة دي مش مسموحة على الصفحة دي."),
    413: ("الملف أكبر من المسموح", "الملف اللي بتبعت أكبر من الحجم المسموح. صغّره وجرب تاني."),
    429: ("محاولات كتير", "في محاولات كتيرة من نفس المكان. استنى شوية وجرب تاني."),
    500: ("حصلت مشكلة عندنا", "حصلت مشكلة وإحنا بنجهز الصفحة. حدّث الصفحة، ولو استمرت كلمنا على واتساب."),
}

def _error_page(code):
    title, msg = ERROR_TEXT.get(code, ERROR_TEXT[500])
    if request.path.startswith("/api/") or request.is_json:
        return jsonify({"status": "error", "message": msg}), code
    try:
        html = render_template("error.html", code=code, title=title, msg=msg,
                               support=SUPPORT_WHATSAPP, support_display=SUPPORT_WHATSAPP_DISPLAY)
    except Exception:
        html = ("<!doctype html><html lang='ar' dir='rtl'><meta charset='utf-8'>"
                f"<title>{title}</title><body style='background:#020408;color:#f8fafc;"
                "font-family:Tahoma,sans-serif;text-align:center;padding:60px'>"
                f"<h1>{code}</h1><p>{msg}</p></body></html>")
    resp = app.make_response((html, code))
    resp.headers["Cache-Control"] = "no-store, max-age=0"
    return resp

@app.errorhandler(400)
def err_400(e): return _error_page(400)

@app.errorhandler(403)
def err_403(e): return _error_page(403)

@app.errorhandler(404)
def err_404(e): return _error_page(404)

@app.errorhandler(405)
def err_405(e): return _error_page(405)

@app.errorhandler(413)
def err_413(e): return _error_page(413)

@app.errorhandler(429)
def err_429(e): return _error_page(429)

@app.errorhandler(500)
def err_500(e): return _error_page(500)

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
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 3000)),
            debug=IS_DEBUG)
