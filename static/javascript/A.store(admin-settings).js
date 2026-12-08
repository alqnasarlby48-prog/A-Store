/* الإعدادات: بيقرا المحفوظ من السيرفر، بيحفظ، وبيبعت رسائل تجريبية للإشعارات */
(function () {
  "use strict";

  function $(id) { return document.getElementById(id); }

  document.addEventListener("DOMContentLoaded", function () {
    var form = $("settingsForm");
    if (!form) return;

    var csrf = function () {
      var meta = document.querySelector('meta[name="csrf-token"]');
      return meta ? meta.content : "";
    };

    // كل خانة في الفورم واسمها في الداتابيز
    var FIELDS = [
      ["storeName", "store_name"],
      ["shippingCost", "shipping"],
      ["freeShippingThreshold", "free_shipping_over"],
      ["vodafoneNumber", "vodafone_number"],
      ["instapayAddress", "instapay_address"],
      ["tgToken", "notify_tg_token"],
      ["tgChatId", "notify_tg_chatid"],
      ["waPhone", "notify_wa_phone"],
      ["waApiKey", "notify_wa_apikey"]
    ];
    var TOGGLES = [
      ["codActive", "pay_cod"],
      ["vodafoneActive", "pay_vodafone"],
      ["instapayActive", "pay_instapay"],
      ["cardActive", "pay_card"],
      ["tgActive", "notify_telegram"],
      ["waActive", "notify_whatsapp"]
    ];

    // بنملا الفورم من القيم المحفوظة اللي جاية من السيرفر
    // (قبل كده الفورم كان بيترندر بقيم ثابتة في الـ HTML، فالحفظ كان بيتم
    //  وبعد الريفريش القيم القديمة ترجع تاني.)
    function fill(s) {
      if (!s) return;
      FIELDS.forEach(function (pair) {
        var el = $(pair[0]);
        if (el && s[pair[1]] !== undefined && s[pair[1]] !== null) el.value = s[pair[1]];
      });
      TOGGLES.forEach(function (pair) {
        var el = $(pair[0]);
        if (el) el.checked = String(s[pair[1]]) === "1";
      });
      syncCards();
    }

    function collect() {
      var payload = {};
      FIELDS.forEach(function (pair) {
        var el = $(pair[0]);
        if (el) payload[pair[1]] = el.value.trim();
      });
      TOGGLES.forEach(function (pair) {
        var el = $(pair[0]);
        if (el) payload[pair[1]] = el.checked ? "1" : "0";
      });
      return payload;
    }

    // كارت القناة بيتفتح ويتقفل مع التوغل (طرق الدفع وقنوات الإشعارات)
    function syncCards() {
      TOGGLES.forEach(function (pair) {
        var box = $(pair[0]);
        var card = box ? box.closest(".channel-card") : null;
        if (box && card) card.classList.toggle("is-on", box.checked);
      });
    }
    TOGGLES.forEach(function (pair) {
      var el = $(pair[0]);
      if (el) el.addEventListener("change", syncCards);
    });
    syncCards();

    // بنقرا الإعدادات المحفوظة من الـ API بعد التحميل، عشان لو الصفحة جاية
    // من كاش المتصفح تتعرض القيم الحقيقية مش نسخة قديمة.
    function loadSettings() {
      return fetch("/api/admin/settings", { cache: "no-store", headers: { "Cache-Control": "no-cache" } })
        .then(function (res) { if (res.ok) return res.json(); })
        .then(function (data) { fill(data); })
        .catch(function () { /* الفورم بيفضل على القيم اللي السيرفر رندرها */ });
    }
    loadSettings();

    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var btn = form.querySelector('button[type="submit"]');
      var hint = $("saveHint");
      var oldText = btn ? btn.textContent : "";
      if (btn) { btn.disabled = true; btn.textContent = "جاري الحفظ..."; }

      fetch("/admin/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
        body: JSON.stringify(collect())
      }).then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (data) { return { ok: res.ok, data: data }; });
      }).then(function (res) {
        if (!res.ok || res.data.status !== "success") {
          alert(res.data.message || "الحفظ ماحصلش. جرب تاني.");
          return;
        }
        // بنعرض القيم اللي اتخزنوا فعلاً في السيرفر، مش اللي في الخانات بس
        if (res.data.settings) fill(res.data.settings);
        if (hint) hint.textContent = "تم الحفظ ✅ القيم دي هي المحفوظة في قاعدة البيانات دلوقتي.";
      }).catch(function () {
        alert("فشل الاتصال بالسيرفر. اتأكد إن النت شغال وجرب تاني.");
      }).then(function () {
        if (btn) { btn.disabled = false; btn.textContent = oldText || "حفظ الإعدادات"; }
      });
    });

    // زرار «رسالة تجريبية» لكل قناة
    document.querySelectorAll("[data-test]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var ch = btn.getAttribute("data-test");
        var out = $(ch === "telegram" ? "tgResult" : "waResult");
        btn.disabled = true;
        if (out) { out.className = "test-result"; out.textContent = "بيتبعت…"; }

        var payload = collect();
        payload.channel = ch;

        fetch("/admin/settings/test-notify", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
          body: JSON.stringify(payload)
        }).then(function (res) {
          return res.json().catch(function () { return {}; }).then(function (data) { return { ok: res.ok, data: data }; });
        }).then(function (res) {
          var item = ((res.data.results || []).filter(function (r) { return r.channel === ch; })[0]) || {};
          if (item.ok) {
            if (out) { out.className = "test-result is-ok"; out.textContent = "تم الإرسال ✅ بص على تيليجرام/واتساب، المفروض الرسالة وصلت."; }
          } else {
            if (out) {
              out.className = "test-result is-err";
              out.textContent = "مابعتتش: " + (item.message || res.data.message || "خطأ غير معروف") + " — اتأكد من البيانات فوق.";
            }
          }
        }).catch(function () {
          if (out) { out.className = "test-result is-err"; out.textContent = "فشل الاتصال بالسيرفر."; }
        }).then(function () { btn.disabled = false; });
      });
    });
  });
})();
