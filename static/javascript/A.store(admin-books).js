/* صفحة الكتب: بحث وترتيب + حذف بتأكيد */
(function () {
  "use strict";

  var state = { all: [], q: "", sort: "newest" };
  var pending = null;

  function $(id) { return document.getElementById(id); }
  function csrf() { var m = document.querySelector('meta[name="csrf-token"]'); return m ? m.content : ""; }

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

  var toastTimer = null;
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
    }, 3000);
  }

  function stockInfo(b) {
    var s = Number(b.stock || 0);
    if (s <= 0) return { cls: "is-out", text: "خلص من المخزون" };
    if (s <= 3) return { cls: "is-low", text: "آخر " + fmt(s) + " نسخة" };
    return { cls: "", text: "مخزون " + fmt(s) };
  }

  function card(b) {
    var st = stockInfo(b);
    var cover = b.has_image
      ? '<img src="' + esc(b.image_url) + '" alt="" loading="lazy" onerror="this.remove()" />'
      : "";
    return '<article class="book-admin-card">' +
      '<div class="book-admin-card__cover">' + cover +
        '<svg class="book-admin-card__ph" viewBox="0 0 24 24"><path d="M4 19V6a3 3 0 0 1 3-3h12v16H7a3 3 0 0 0-3 3z"/><path d="M4 19a3 3 0 0 0 3 3h12"/></svg>' +
        '<span class="book-admin-card__stock ' + st.cls + '">' + esc(st.text) + "</span>" +
      "</div>" +
      '<div class="book-admin-card__body">' +
        '<h3 class="book-admin-card__title">' + esc(b.title) + "</h3>" +
        '<p class="book-admin-card__meta">' + esc(b.teacher) + " · " + esc(b.grade) + " · " + esc(b.subject) + "</p>" +
        '<div class="book-admin-card__price">' + fmt(b.price) + " ج.م" +
          (b.old_price ? " <s>" + fmt(b.old_price) + "</s>" : "") + "</div>" +
      "</div>" +
      '<div class="book-admin-card__actions">' +
        '<a class="a-btn a-btn--ghost a-btn--sm" href="/admin/books/edit/' + encodeURIComponent(b.id) + '">تعديل</a>' +
        '<button type="button" class="a-btn a-btn--danger a-btn--sm js-del-book" data-id="' + esc(b.id) + '" data-title="' + esc(b.title) + '">حذف</button>' +
      "</div>" +
    "</article>";
  }

  function render() {
    var q = state.q.trim().toLowerCase();
    var list = state.all.filter(function (b) {
      if (!q) return true;
      return [b.title, b.teacher, b.grade, b.subject].join(" ").toLowerCase().indexOf(q) !== -1;
    });

    if (state.sort === "low_stock") list.sort(function (a, b) { return Number(a.stock || 0) - Number(b.stock || 0); });
    else if (state.sort === "price_desc") list.sort(function (a, b) { return Number(b.price || 0) - Number(a.price || 0); });
    else if (state.sort === "price_asc") list.sort(function (a, b) { return Number(a.price || 0) - Number(b.price || 0); });

    var box = $("adminBooksContainer");
    if (!state.all.length) {
      box.innerHTML = '<div class="a-empty" style="grid-column:1/-1">' +
        '<svg viewBox="0 0 24 24"><path d="M4 19V6a3 3 0 0 1 3-3h12v16H7a3 3 0 0 0-3 3z"/><path d="M4 19a3 3 0 0 0 3 3h12"/></svg>' +
        "<strong>مفيش كتب لسه</strong><p>ابدأ بإضافة أول كتاب من زرار «إضافة كتاب».</p></div>";
    } else if (!list.length) {
      box.innerHTML = '<div class="a-empty" style="grid-column:1/-1"><strong>مفيش نتايج</strong><p>جرّب كلمة بحث تانية.</p></div>';
    } else {
      box.innerHTML = list.map(card).join("");
    }

    var lowCount = state.all.filter(function (b) { return Number(b.stock || 0) <= 3; }).length;
    $("booksMeta").innerHTML = "بيظهر <strong>" + fmt(list.length) + "</strong> من <strong>" +
      fmt(state.all.length) + "</strong> كتاب · <strong>" + fmt(lowCount) + "</strong> محتاجين مراجعة مخزون";
  }

  function load() {
    return fetch("/api/books", { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(function (list) { state.all = list; render(); });
  }

  document.addEventListener("DOMContentLoaded", function () {
    load().catch(function () {
      $("adminBooksContainer").innerHTML = '<div class="a-empty" style="grid-column:1/-1"><strong>مش قادر أجيب الكتب</strong><p>حدّث الصفحة وجرب تاني.</p></div>';
    });

    $("bookSearch").addEventListener("input", function (e) {
      state.q = e.target.value;
      clearTimeout(e.target._t);
      e.target._t = setTimeout(render, 120);
    });
    $("bookSort").addEventListener("change", function (e) { state.sort = e.target.value; render(); });

    $("adminBooksContainer").addEventListener("click", function (e) {
      var btn = e.target.closest(".js-del-book");
      if (!btn) return;
      pending = { id: btn.getAttribute("data-id"), title: btn.getAttribute("data-title") };
      $("delSummary").innerHTML = "الكتاب: <strong>" + esc(pending.title) + "</strong>";
      $("deleteModal").hidden = false;
      $("delConfirm").focus();
    });

    $("delCancel").addEventListener("click", function () { $("deleteModal").hidden = true; pending = null; });
    $("deleteModal").addEventListener("click", function (e) { if (e.target === this) { this.hidden = true; pending = null; } });

    $("delConfirm").addEventListener("click", function () {
      if (!pending) return;
      var btn = this;
      btn.disabled = true;
      btn.textContent = "بيتم الحذف…";
      fetch("/admin/books/delete/" + encodeURIComponent(pending.id), {
        method: "POST",
        headers: { "X-CSRFToken": csrf(), "Accept": "application/json" }
      }).then(function (r) {
        if (!r.ok) throw new Error("فشل الحذف");
        state.all = state.all.filter(function (b) { return b.id !== pending.id; });
        $("deleteModal").hidden = true;
        render();
        toast("تم حذف الكتاب");
      }).catch(function () {
        toast("مش قادر أحذف الكتاب", true);
      }).then(function () {
        btn.disabled = false;
        btn.textContent = "أيوة، احذف الكتاب";
        pending = null;
      });
    });
  });
})();
