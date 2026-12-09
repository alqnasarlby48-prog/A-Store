/* ============================================================
   جرس تحديثات الطلبات
   ------------------------------------------------------------
   العميل مش بيعمل حساب، فإحنا بنعتمد على كود الطلب:
   - أول ما الطلب يتعمل، الكود بيتحفظ على الجهاز (localStorage).
   - الجرس بيسأل السيرفر عن حالة كل الأكواد في طلب واحد صغير
     (/api/orders/status) ولو الحالة اتغيرت (اتأكد / اتشحن / اتسلم /
     اتلغى / الدفع فشل) بيظهر عدّاد أحمر.
   - الضغط على الجرس بيفتح اللوحة وبيعلّم التحديثات كمقروءة.

   عشان الموقع يفضل سريع على الاستضافة المجانية:
   - طلب واحد لكل الأكواد، مش طلب لكل كود.
   - مفيش أي سؤال للسيرفر وإحنا في تاب تاني (document.hidden).
   - لو مفيش أي جديد، الفترة بين السؤالات بتزيد لوحدها لحد 5 دقايق،
     وأول ما يحصل جديد بترجع دقيقة.

   الملف ده مستقل تماماً عن لوحة الإدارة.
   ============================================================ */
(function () {
  "use strict";

  var STORAGE_KEY = "astore_orders_v1";
  var POLL_MIN_MS = 60000;   // أول فترة: دقيقة
  var POLL_MAX_MS = 300000;  // أقصى فترة لو مفيش أي جديد: 5 دقايق
  var MAX_ORDERS = 8;

  var STATE_CLASS = {
    "جديد": "bell-state-new",
    "مؤكد": "bell-state-confirmed",
    "تم الشحن": "bell-state-shipped",
    "تم التسليم": "bell-state-delivered",
    "ملغي": "bell-state-cancelled"
  };

  // نصوص اللوحة مشتقة من الحالة — مش بنطلبها من السيرفر في كل سؤال
  var STATE_HINT = {
    "جديد": "طلبك وصلنا وهو في انتظار المراجعة.",
    "مؤكد": "تم تأكيد طلبك وهنبدأ نجهزه ليك.",
    "تم الشحن": "طلبك اتشحن وهو في الطريق ليك.",
    "تم التسليم": "طلبك اتسلم. شكراً ليك.",
    "ملغي": "الطلب ده اتلغى. لو مش متوقع كده كلمنا على واتساب."
  };
  var PAY_HINT = {
    "في انتظار التأكيد": "الدفع لسه في انتظار التأكيد.",
    "مدفوع": "تم تأكيد الدفع.",
    "فشل": "الدفع فشل. لو المبلغ اتخصم منك كلمنا على واتساب."
  };

  var els = {};
  var busy = false;
  var lastCheck = 0;
  var pollDelay = POLL_MIN_MS;
  var timer = null;

  /* ---------- التخزين على الجهاز ---------- */

  function readOrders() {
    try {
      var raw = localStorage.getItem(STORAGE_KEY);
      var list = raw ? JSON.parse(raw) : [];
      return Array.isArray(list) ? list : [];
    } catch (e) {
      return [];
    }
  }

  function writeOrders(list) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(list.slice(0, MAX_ORDERS)));
    } catch (e) {
      /* المتصفح ممكن يكون قافل التخزين — بنكمل من غير حفظ */
    }
  }

  function cleanCode(code) {
    return String(code || "").trim().toUpperCase();
  }

  /* ---------- إضافة كود طلب (من صفحة نجاح الطلب أو من الشيك أوت) ---------- */

  function addOrder(code, status, pay) {
    code = cleanCode(code);
    if (!code) return;

    var list = readOrders();
    var found = null;
    for (var i = 0; i < list.length; i++) {
      if (list[i].code === code) {
        found = list[i];
        break;
      }
    }

    if (found) {
      // لو الحالة اتقالت لنا من السيرفر بنعتبرها آخر حاجة شافها العميل
      if (status) {
        found.seenStatus = found.seenStatus || status;
        found.status = found.status || status;
      }
      if (pay) {
        found.seenPay = found.seenPay || pay;
        found.pay = found.pay || pay;
      }
    } else {
      list.unshift({
        code: code,
        seenStatus: status || null,
        seenPay: pay || null,
        status: status || null,
        pay: pay || null,
        hint: "",
        payHint: "",
        checkedAt: 0,
        missing: false
      });
    }

    writeOrders(list);
  }

  function removeOrder(code) {
    var list = readOrders().filter(function (o) {
      return o.code !== cleanCode(code);
    });
    writeOrders(list);
    render();
  }

  /* ---------- قراءة الحالة من السيرفر (طلب واحد لكل الأكواد) ---------- */

  function fetchStatuses(codes) {
    var url = "/api/orders/status?codes=" + encodeURIComponent(codes.join(","));
    return fetch(url, {
      headers: { Accept: "application/json" },
      cache: "no-store"
    })
      .then(function (res) {
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.json();
      })
      .then(function (data) {
        var map = {};
        (data.orders || []).forEach(function (o) {
          map[cleanCode(o.code)] = o;
        });
        return map;
      })
      .catch(function () {
        return null; // مشكلة نت: بنسيب آخر حالة معروفة زي ما هي
      });
  }

  function refresh() {
    if (busy) return Promise.resolve(false);
    var list = readOrders();
    if (!list.length) {
      lastCheck = Date.now();
      render();
      return Promise.resolve(false);
    }

    busy = true;
    setLoading(true);

    var codes = list.map(function (o) { return o.code; }).slice(0, MAX_ORDERS);

    return fetchStatuses(codes)
      .then(function (map) {
        if (!map) return false;

        var fresh = readOrders();
        var changed = false;

        fresh.forEach(function (o) {
          var d = map[o.code];
          if (!d) return;
          if (d.missing) {
            if (!o.missing) changed = true;
            o.missing = true;
            o.hint = "الطلب ده مش موجود دلوقتي.";
            return;
          }
          if (o.missing) changed = true;
          o.missing = false;

          var newStatus = d.status || o.status;
          var newPay = d.pay || o.pay;
          if (newStatus !== o.status || newPay !== o.pay) changed = true;

          o.status = newStatus;
          o.pay = newPay;
          o.hint = STATE_HINT[o.status] || "";
          o.payHint = PAY_HINT[o.pay] || "";
          o.checkedAt = Date.now();
          // أول مرة نشوف الطلب: بنعتبر الحالة دي هي اللي شافها العميل
          if (!o.seenStatus) {
            o.seenStatus = o.status;
            o.seenPay = o.pay;
          }
        });

        writeOrders(fresh);
        lastCheck = Date.now();
        render();
        syncOrderPage();

        // لو في حاجة جديدة مستنية العميل يشوفها، بنفضل نسأل بسرعة عادي
        return changed || unreadCount(fresh) > 0;
      })
      .then(function (hasNews) {
        busy = false;
        setLoading(false);
        return !!hasNews;
      });
  }

  /* ---------- شكل اللوحة ---------- */

  function stateClass(status) {
    return STATE_CLASS[status] || "bell-state-new";
  }

  function unreadCount(list) {
    var n = 0;
    list.forEach(function (o) {
      if (o.missing || !o.status) return;
      if (o.status !== o.seenStatus || (o.pay || "") !== (o.seenPay || "")) n++;
    });
    return n;
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function buildItem(o) {
    var card = el("div", "bell-item " + stateClass(o.status));
    var isNew = !o.missing && o.status && (o.status !== o.seenStatus || (o.pay || "") !== (o.seenPay || ""));
    if (isNew) card.className += " is-new";

    var head = el("div", "bell-item-head");
    head.appendChild(el("span", "bell-code", o.code));
    var stateText = o.missing ? "مش موجود" : o.status || "بيانات قديمة";
    var stateCls = o.missing ? "bell-state-cancelled" : stateClass(o.status);
    head.appendChild(el("span", "bell-state " + stateCls, stateText));
    card.appendChild(head);

    if (o.hint) card.appendChild(el("p", "bell-hint", o.hint));

    var meta = el("div", "bell-meta");
    var payText = "الدفع: " + (o.pay || "—");
    var payCls = "bell-pay";
    if (o.pay === "فشل") payCls += " bell-pay-failed";
    else if (o.pay === "مدفوع") payCls += " bell-pay-ok";
    meta.appendChild(el("span", payCls, payText));

    if (!o.missing) {
      var link = el("a", "bell-link", "تفاصيل الطلب");
      link.href = "/order/" + encodeURIComponent(o.code);
      meta.appendChild(link);
    }
    card.appendChild(meta);

    var rm = el("button", "bell-remove", "×");
    rm.type = "button";
    rm.title = "مسح الطلب من الجرس";
    rm.setAttribute("aria-label", "مسح الطلب " + o.code);
    rm.addEventListener("click", function () {
      removeOrder(o.code);
    });
    card.appendChild(rm);

    return card;
  }

  function render() {
    if (!els.body) return;
    var list = readOrders();

    els.body.innerHTML = "";

    if (!list.length) {
      var empty = el("p", "bell-empty");
      empty.appendChild(document.createTextNode("لسه مفيش طلبات على الجهاز ده."));
      empty.appendChild(document.createElement("br"));
      empty.appendChild(document.createTextNode("أول ما تعمل طلب، تحديثاته هتظهر هنا."));
      els.body.appendChild(empty);
    } else {
      list.forEach(function (o) {
        els.body.appendChild(buildItem(o));
      });
    }

    var n = unreadCount(list);
    if (els.badge) {
      els.badge.hidden = n === 0;
      els.badge.textContent = n > 0 ? String(n) : "";
    }
    if (els.btn) {
      els.btn.setAttribute(
        "aria-label",
        n > 0 ? "تحديثات طلباتك — في " + n + " تحديث جديد" : "تحديثات طلباتك"
      );
    }
    if (els.foot) {
      els.foot.textContent = lastCheck
        ? "آخر تحديث: " + clockText(new Date(lastCheck))
        : "الطلبات بتتحدّث لوحدها";
    }
  }

  function clockText(d) {
    var h = d.getHours() % 12 || 12;
    var m = d.getMinutes();
    var suffix = d.getHours() >= 12 ? "م" : "ص";
    return h + ":" + (m < 10 ? "0" + m : m) + " " + suffix;
  }

  /* ---------- تحديث الشيب في صفحة الطلب نفسها ---------- */

  function syncOrderPage() {
    var chip = document.getElementById("orderStatusChip");
    var pageCode = cleanCode(document.body.getAttribute("data-order-code"));
    if (!chip || !pageCode) return;
    var list = readOrders();
    for (var i = 0; i < list.length; i++) {
      if (list[i].code === pageCode && list[i].status) {
        chip.textContent = list[i].status + " • " + (list[i].pay || "");
        return;
      }
    }
  }

  /* ---------- فتح وقفل اللوحة ---------- */

  function setLoading(on) {
    if (!els.refresh) return;
    els.refresh.classList.toggle("is-loading", !!on);
  }

  function markSeen() {
    var list = readOrders();
    list.forEach(function (o) {
      if (o.missing || !o.status) return;
      o.seenStatus = o.status;
      o.seenPay = o.pay;
    });
    writeOrders(list);
    render();
  }

  function openPanel() {
    if (!els.panel) return;
    els.panel.hidden = false;
    if (els.btn) els.btn.setAttribute("aria-expanded", "true");
    refresh().then(markSeen);
  }

  function closePanel() {
    if (!els.panel) return;
    els.panel.hidden = true;
    if (els.btn) els.btn.setAttribute("aria-expanded", "false");
  }

  function togglePanel() {
    if (!els.panel) return;
    if (els.panel.hidden) openPanel();
    else closePanel();
  }

  /* ---------- دورة السؤال عن الحالة ---------- */

  function scheduleNext() {
    if (timer) clearTimeout(timer);
    timer = setTimeout(tick, pollDelay);
  }

  function tick() {
    if (document.hidden) {
      scheduleNext();
      return;
    }
    refresh().then(function (hasNews) {
      // مفيش جديد؟ بنبطّئ السؤال شوية لحد 5 دقايق، وأول ما يحصل جديد بنرجع لدقيقة
      pollDelay = hasNews ? POLL_MIN_MS : Math.min(POLL_MAX_MS, pollDelay * 2);
      scheduleNext();
    });
  }

  /* ---------- التشغيل ---------- */

  function init() {
    // حفظ كود الطلب لو إحنا واقفين على صفحة الطلب نفسها
    var body = document.body;
    var pageCode = body.getAttribute("data-order-code");
    if (pageCode) {
      addOrder(
        pageCode,
        body.getAttribute("data-order-status") || "",
        body.getAttribute("data-order-pay") || ""
      );
    }

    els.wrap = document.getElementById("orderBell");
    els.btn = document.getElementById("bellBtn");
    els.panel = document.getElementById("bellPanel");
    els.body = document.getElementById("bellBody");
    els.badge = document.getElementById("bellBadge");
    els.foot = document.getElementById("bellFoot");
    els.refresh = document.getElementById("bellRefresh");

    if (!els.btn || !els.panel) return; // الصفحة دي مفيهاش جرس

    els.btn.addEventListener("click", function (e) {
      e.stopPropagation();
      togglePanel();
    });

    if (els.refresh) {
      els.refresh.addEventListener("click", function (e) {
        e.stopPropagation();
        pollDelay = POLL_MIN_MS;
        refresh().then(function () {
          if (els.panel && !els.panel.hidden) markSeen();
          scheduleNext();
        });
      });
    }

    document.addEventListener("click", function (e) {
      if (!els.wrap || els.panel.hidden) return;
      if (!els.wrap.contains(e.target)) closePanel();
    });

    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && els.panel && !els.panel.hidden) {
        closePanel();
        els.btn.focus();
      }
    });

    render();
    refresh().then(scheduleNext);

    document.addEventListener("visibilitychange", function () {
      if (document.hidden) return;
      // رجع للتاب: نسأل على طول ونرجّع الفترة العادية
      pollDelay = POLL_MIN_MS;
      refresh().then(scheduleNext);
    });
  }

  // بنكشف دالة إضافة الطلب عشان صفحة الشيك أوت تستخدمها قبل التحويل
  window.AStoreBell = { add: addOrder, refresh: refresh };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
