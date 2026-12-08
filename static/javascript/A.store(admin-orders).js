/* صفحة الطلبات: بحث وفلترة وترتيب فوري + حذف بتأكيد، من غير ريفريش */
(function () {
  "use strict";

  var STATUS_ORDER = ["جديد", "مؤكد", "تم الشحن", "تم التسليم", "ملغي"];
  var BADGES = {
    "جديد": "a-badge--new",
    "مؤكد": "a-badge--confirmed",
    "تم الشحن": "a-badge--shipped",
    "تم التسليم": "a-badge--done",
    "ملغي": "a-badge--cancelled"
  };

  var state = { all: [], status: "", pay: "", q: "", sort: "newest" };
  var pendingDelete = null;
  var toastTimer = null;

  function $(id) { return document.getElementById(id); }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function fmt(n) {
    n = Number(n || 0);
    if (Math.abs(n - Math.round(n)) < 0.005) return Math.round(n).toLocaleString("en-US");
    return n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function money(n) { return fmt(n) + " ج.م"; }

  function toast(msg, isError) {
    var wrap = $("toast"), box = $("toastBox");
    if (!wrap || !box) return;
    wrap.hidden = false;
    box.textContent = msg;
    box.classList.toggle("is-error", !!isError);
    requestAnimationFrame(function () { box.classList.add("is-on"); });
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      box.classList.remove("is-on");
      setTimeout(function () { wrap.hidden = true; }, 260);
    }, 3200);
  }

  /* ---------- الفلترة والترتيب ---------- */
  function matches(o) {
    if (state.status && o.status !== state.status) return false;
    if (state.pay && (o.payment_method_key || "") !== state.pay) return false;
    var q = state.q.trim().toLowerCase();
    if (q) {
      var digits = q.replace(/\s+/g, "");
      var hay = [o.code, o.name, o.phone, o.governorate, o.items_brief].join(" ").toLowerCase();
      if (hay.indexOf(q) === -1 && String(o.phone || "").indexOf(digits) === -1) return false;
    }
    return true;
  }

  function sorted(list) {
    var arr = list.slice();
    if (state.sort === "oldest") arr.sort(function (a, b) { return a.created_ts - b.created_ts; });
    else if (state.sort === "total_desc") arr.sort(function (a, b) { return b.total - a.total; });
    else if (state.sort === "total_asc") arr.sort(function (a, b) { return a.total - b.total; });
    else if (state.sort === "status") arr.sort(function (a, b) {
      return (STATUS_ORDER.indexOf(a.status) - STATUS_ORDER.indexOf(b.status)) || (b.created_ts - a.created_ts);
    });
    else arr.sort(function (a, b) { return b.created_ts - a.created_ts; });
    return arr;
  }

  /* ---------- الرسم ---------- */
  function card(o) {
    var items = o.items_brief || "";
    var more = (o.items_count > 2) ? ' <span class="more">+' + (o.items_count - 2) + " كمان</span>" : "";
    return '<article class="order-card" data-code="' + esc(o.code) + '">' +
      '<div class="order-card__head">' +
        '<div class="order-card__id">' +
          '<span class="order-code">' + esc(o.code) + "</span>" +
          '<span class="a-badge ' + (BADGES[o.status] || "a-badge--muted") + '">' + esc(o.status) + "</span>" +
        "</div>" +
        '<span class="order-card__date">' + esc(o.created_at_text) + "</span>" +
      "</div>" +
      '<div class="order-card__body">' +
        '<div class="order-customer">' +
          "<strong>" + esc(o.name) + "</strong>" +
          '<a class="a-ltr" href="tel:' + esc(o.phone) + '">' + esc(o.phone) + "</a>" +
          '<span class="a-muted">' + esc(o.governorate) + " · " + esc(o.device_label) + "</span>" +
        "</div>" +
        '<div class="order-items-line">' +
          '<span class="order-items-title">' + esc(items) + more + "</span>" +
          '<span class="a-muted a-small">' + fmt(o.qty_total) + " نسخة في " + fmt(o.items_count) + " كتاب</span>" +
        "</div>" +
      "</div>" +
      '<div class="order-card__foot">' +
        '<div class="order-pay">' +
          '<span class="pay-pill">' + esc(o.payment_method_label) + "</span>" +
          '<span class="a-badge a-badge--muted">' + esc(o.payment_status) + "</span>" +
        "</div>" +
        '<span class="order-total">' + fmt(o.total) + " <small>ج.م</small></span>" +
        '<div class="order-card__actions">' +
          '<a class="a-btn a-btn--ghost a-btn--sm" href="/admin/orders/' + encodeURIComponent(o.code) + '">التفاصيل</a>' +
          '<button type="button" class="a-btn a-btn--danger a-btn--sm js-del" data-code="' + esc(o.code) + '">حذف</button>' +
        "</div>" +
      "</div>" +
    "</article>";
  }

  function render() {
    var list = sorted(state.all.filter(matches));
    var box = $("ordersList");

    if (!state.all.length) {
      box.innerHTML = '<div class="a-empty">' +
        '<svg viewBox="0 0 24 24"><path d="M6 2h12v20l-3-2-3 2-3-2-3 2z"/><path d="M9 7h6M9 11h6"/></svg>' +
        "<strong>لسه مفيش طلبات</strong><p>أول ما حد يطلب من المتجر، الطلب هيظهر هنا.</p></div>";
    } else if (!list.length) {
      box.innerHTML = '<div class="a-empty">' +
        '<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>' +
        "<strong>مفيش نتايج للفلتر ده</strong><p>جرّب كلمة بحث تانية أو امسح الفلاتر.</p></div>";
    } else {
      box.innerHTML = list.map(card).join("");
    }

    var sum = list.reduce(function (t, o) { return t + Number(o.total || 0); }, 0);
    $("ordersMeta").innerHTML = "بيظهر <strong>" + fmt(list.length) + "</strong> من <strong>" +
      fmt(state.all.length) + "</strong> طلب · إجمالي المعروض <strong>" + money(sum) + "</strong>";

    var counts = { all: state.all.length };
    state.all.forEach(function (o) { counts[o.status] = (counts[o.status] || 0) + 1; });
    document.querySelectorAll("#statusChips .a-chip__count").forEach(function (sp) {
      var k = sp.getAttribute("data-count");
      sp.textContent = fmt(counts[k] || 0);
    });
  }

  /* ---------- الحذف ---------- */
  function openDelete(code) {
    var o = state.all.filter(function (x) { return x.code === code; })[0];
    if (!o) return;
    pendingDelete = o;
    $("delSummary").innerHTML =
      "الطلب <strong class='a-ltr'>" + esc(o.code) + "</strong> — " + esc(o.name) + "<br />" +
      fmt(o.items_count) + " كتاب · " + money(o.total) + "<br />" +
      '<span class="a-muted">' + esc(o.created_at_text) + "</span>";
    $("deleteModal").hidden = false;
    $("delConfirm").disabled = false;
    $("delConfirm").textContent = "أيوة، احذف الطلب";
    $("delCancel").focus();
  }

  function closeDelete() {
    $("deleteModal").hidden = true;
    pendingDelete = null;
  }

  function confirmDelete() {
    if (!pendingDelete) return;
    var code = pendingDelete.code;
    var btn = $("delConfirm");
    btn.disabled = true;
    btn.textContent = "بيتم الحذف…";
    var token = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";

    fetch("/admin/orders/" + encodeURIComponent(code) + "/delete", {
      method: "POST",
      headers: { "X-CSRFToken": token, "Accept": "application/json" }
    }).then(function (r) { return r.json().then(function (d) { return { ok: r.ok, data: d }; }); })
      .then(function (res) {
        if (!res.ok || res.data.status !== "success") throw new Error(res.data.message || "فشل الحذف");
        state.all = state.all.filter(function (o) { return o.code !== code; });
        closeDelete();
        render();
        toast("تم حذف الطلب " + code + (res.data.stock_restored ? " والكتب رجعت للمخزون" : ""));
      })
      .catch(function (err) {
        btn.disabled = false;
        btn.textContent = "أيوة، احذف الطلب";
        toast(err.message || "مش قادر أحذف الطلب", true);
      });
  }

  /* ---------- التحميل ---------- */
  function loadFromServer() {
    return fetch("/api/admin/orders", { cache: "no-store", headers: { "Accept": "application/json" } })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(function (list) { state.all = list; render(); });
  }

  document.addEventListener("DOMContentLoaded", function () {
    var embedded = $("ordersData");
    try { state.all = JSON.parse(embedded.textContent || "[]"); } catch (e) { state.all = []; }
    render();

    $("orderSearch").addEventListener("input", function (e) {
      state.q = e.target.value;
      clearTimeout(e.target._t);
      e.target._t = setTimeout(render, 120);
    });

    $("orderSort").addEventListener("change", function (e) { state.sort = e.target.value; render(); });
    $("orderPayFilter").addEventListener("change", function (e) { state.pay = e.target.value; render(); });

    $("statusChips").addEventListener("click", function (e) {
      var chip = e.target.closest(".a-chip");
      if (!chip) return;
      state.status = chip.getAttribute("data-status") || "";
      document.querySelectorAll("#statusChips .a-chip").forEach(function (c) { c.classList.remove("is-active"); });
      chip.classList.add("is-active");
      render();
    });

    $("clearFilters").addEventListener("click", function () {
      state.status = ""; state.pay = ""; state.q = ""; state.sort = "newest";
      $("orderSearch").value = "";
      $("orderSort").value = "newest";
      $("orderPayFilter").value = "";
      document.querySelectorAll("#statusChips .a-chip").forEach(function (c) {
        c.classList.toggle("is-active", (c.getAttribute("data-status") || "") === "");
      });
      render();
    });

    $("ordersList").addEventListener("click", function (e) {
      var btn = e.target.closest(".js-del");
      if (!btn) return;
      e.preventDefault();
      openDelete(btn.getAttribute("data-code"));
    });

    $("delCancel").addEventListener("click", closeDelete);
    $("delConfirm").addEventListener("click", confirmDelete);
    $("deleteModal").addEventListener("click", function (e) { if (e.target === this) closeDelete(); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !$("deleteModal").hidden) closeDelete(); });

    $("refreshOrders").addEventListener("click", function () {
      var b = this;
      b.disabled = true;
      loadFromServer().catch(function () { toast("مش قادر أحدّث الطلبات", true); })
        .then(function () { b.disabled = false; });
    });
  });
})();
