/* لوحة التحكم: بترسم الأرقام والفترات وأكتر الكتب مبيعاً من /api/admin/stats */
(function () {
  "use strict";

  var STATUS_COLORS = {
    "جديد": "#00e5ff",
    "مؤكد": "#9b8cff",
    "تم الشحن": "#ffc043",
    "تم التسليم": "#2ee06a",
    "ملغي": "#ff5f5f"
  };
  var BADGES = {
    "جديد": "a-badge--new",
    "مؤكد": "a-badge--confirmed",
    "تم الشحن": "a-badge--shipped",
    "تم التسليم": "a-badge--done",
    "ملغي": "a-badge--cancelled"
  };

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

  function deltaHtml(d) {
    if (d === null || d === undefined) return '<span class="delta delta--flat">مفيش مقارنة</span>';
    if (Math.abs(d) < 0.5) return '<span class="delta delta--flat">زي الفترة اللي فاتت</span>';
    var up = d > 0;
    return '<span class="delta ' + (up ? "delta--up" : "delta--down") + '">' +
      (up ? "▲ " : "▼ ") + Math.abs(d).toFixed(0) + "%</span>";
  }

  function emptyBox(title, text) {
    return '<div class="a-empty"><strong>' + esc(title) + "</strong><p>" + esc(text) + "</p></div>";
  }

  function renderKpis(s) {
    $("kpiOrders").textContent = fmt(s.orders.total);
    $("kpiOrdersSub").innerHTML = s.orders.total
      ? fmt(s.orders.need_action) + " محتاج متابعة · " + fmt(s.orders.cancelled) + " ملغي"
      : "لسه مفيش طلبات";

    $("kpiRevenue").textContent = money(s.revenue.paid_total);
    $("kpiRevenueSub").innerHTML = "قيمة كل الطلبات: <strong>" + money(s.revenue.orders_total) + "</strong>";

    var today = s.periods[0] || {};
    $("kpiToday").textContent = fmt(today.orders || 0);
    $("kpiTodaySub").innerHTML = deltaHtml(today.delta_orders) + " عن أمس · " + money(today.revenue || 0);

    var month = s.periods[2] || {};
    $("kpiMonth").textContent = money(month.revenue || 0);
    $("kpiMonthSub").innerHTML = deltaHtml(month.delta_revenue) + " عن الشهر اللي فات";
  }

  function renderPeriods(s) {
    var box = $("periodList");
    if (!s.periods || !s.periods.length) { box.innerHTML = emptyBox("مفيش بيانات", "لسه محصلش أي طلب."); return; }
    box.innerHTML = s.periods.map(function (p) {
      return '<div class="period">' +
        '<div><div class="period__label">' + esc(p.label) + "</div>" +
        '<div class="period__meta">قبلها: ' + fmt(p.prev_orders) + " طلب</div></div>" +
        '<div class="period__value"><strong>' + money(p.revenue) + "</strong>" +
        "<span>" + fmt(p.orders) + " طلب · " + deltaHtml(p.delta_orders) + "</span></div>" +
        "</div>";
    }).join("");
  }

  function renderStatuses(s) {
    var box = $("statusList");
    $("statusHint").textContent = fmt(s.orders.total) + " طلب إجمالي";
    if (!s.orders.total) { box.innerHTML = emptyBox("مفيش طلبات", "أول طلب هيظهر هنا أول ما حد يشتري."); return; }
    box.innerHTML = s.orders.by_status.map(function (r) {
      var color = STATUS_COLORS[r.status] || "#00e5ff";
      return '<div class="status-row">' +
        '<div class="status-row__top"><span class="status-row__name">' +
        '<span class="status-row__dot" style="background:' + color + '"></span>' + esc(r.status) + "</span>" +
        '<span class="status-row__count">' + fmt(r.count) + " طلب · " + r.pct + "%</span></div>" +
        '<div class="a-bar"><i style="width:' + r.pct + "%;background:" + color + '"></i></div>' +
        "</div>";
    }).join("");
  }

  function renderTopBooks(s) {
    var box = $("topBooks");
    if (!s.top_books || !s.top_books.length) {
      box.innerHTML = emptyBox("لسه مفيش مبيعات", "أول ما تتباع كتب، أكتر الكتب مبيعاً هتظهر هنا.");
      return;
    }
    box.innerHTML = s.top_books.map(function (b) {
      return '<div class="rank-row">' +
        '<div class="rank-row__top"><span class="rank-row__title">' + esc(b.title) +
        (b.teacher ? " <small>" + esc(b.teacher) + "</small>" : "") + "</span>" +
        '<span class="rank-row__qty">' + fmt(b.qty) + " نسخة</span></div>" +
        '<div class="a-bar"><i style="width:' + b.pct + '%"></i></div>' +
        "</div>";
    }).join("");
  }

  function renderCatalog(s) {
    var b = s.books || {};
    $("catalogBox").innerHTML =
      '<div class="catalog-item"><strong>' + fmt(b.total) + "</strong><span>كتاب في الكتالوج</span></div>" +
      '<div class="catalog-item"><strong>' + fmt(b.units) + "</strong><span>نسخة في المخزون</span></div>" +
      '<div class="catalog-item catalog-item--warn"><strong>' + fmt(b.low) + "</strong><span>مخزون قليل (3 أو أقل)</span></div>" +
      '<div class="catalog-item catalog-item--danger"><strong>' + fmt(b.out) + "</strong><span>خلص من المخزون</span></div>";
  }

  function renderRecent(s) {
    var box = $("recentOrders");
    if (!s.recent || !s.recent.length) {
      box.innerHTML = emptyBox("مفيش طلبات لسه", "لما أول عميل يطلب، الطلب هيظهر هنا.");
      return;
    }
    box.innerHTML = s.recent.map(function (o) {
      return '<a class="recent-row" href="/admin/orders/' + encodeURIComponent(o.code) + '">' +
        '<span class="recent-row__code">' + esc(o.code) + "</span>" +
        '<span class="recent-row__main"><span class="recent-row__name">' + esc(o.name) + "</span>" +
        '<span class="recent-row__meta">' + esc(o.created_at_text) + " · " + fmt(o.qty_total) + " نسخة</span></span>" +
        '<span class="a-badge ' + (BADGES[o.status] || "a-badge--muted") + '">' + esc(o.status) + "</span>" +
        '<span class="recent-row__total">' + money(o.total) + "</span>" +
        "</a>";
    }).join("");
  }

  function renderNotify(s) {
    var n = s.notifications || {};
    var hint = $("notifyHint");
    if (n.telegram_ready || n.whatsapp_ready || n.ntfy_ready) { hint.hidden = true; return; }
    hint.hidden = false;
    hint.innerHTML = "<span>إشعارات الطلبات مش متظبطة لسه، يعني مش هيوصلك أي رسالة لما حد يطلب. " +
      '<a href="/admin/settings">ظبطها من الإعدادات</a></span>';
  }

  function render(s) {
    renderKpis(s);
    renderPeriods(s);
    renderStatuses(s);
    renderTopBooks(s);
    renderCatalog(s);
    renderRecent(s);
    renderNotify(s);
  }

  function fail(msg) {
    $("periodList").innerHTML = emptyBox("مش قادر أجيب الأرقام", msg || "حدّث الصفحة وجرب تاني.");
  }

  function load() {
    fetch("/api/admin/stats", { headers: { "Accept": "application/json" }, cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(render)
      .catch(function () { fail("مش قادر أوصل للسيرفر. اتأكد من النت وجرب تاني."); });
  }

  document.addEventListener("DOMContentLoaded", function () {
    load();
    var btn = $("refreshStats");
    if (btn) btn.addEventListener("click", function () {
      btn.disabled = true;
      load();
      setTimeout(function () { btn.disabled = false; }, 900);
    });
  });
})();
