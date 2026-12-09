/* صفحة العروض
   كل حاجة بتيجي من /api/offers: السيرفر هو اللي بيفلتر ويرتب ويقسّم الصفحات،
   والصفحة بتعرض صفحة واحدة بس — مش بنحمّل كل الكتب ونفلتر في المتصفح. */
(function () {
  "use strict";

  var state = { min: 0, sort: "discount-desc", page: 1 };
  var controller = null;

  function $(id) { return document.getElementById(id); }

  function csrf() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.content : "";
  }

  // بنهرّب النصوص اللي جاية من الداتابيز قبل ما نحطها في HTML
  function esc(v) {
    return String(v === undefined || v === null ? "" : v)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function money(v) {
    var n = Number(v) || 0;
    if (Math.abs(n - Math.round(n)) < 0.005) return String(Math.round(n));
    return n.toFixed(2);
  }

  function cardHtml(b) {
    var img = b.image_url || "/static/pic/logo.jpeg";
    var old = Number(b.price_before) > Number(b.price)
      ? '<del class="old-price">' + money(b.price_before) + " ج.م</del>"
      : "";
    return (
      '<div class="book-card">' +
        '<span class="discount-badge">-' + esc(b.discount) + "%</span>" +
        '<img src="' + esc(img) + '" loading="lazy" decoding="async" alt="' + esc(b.title) + '">' +
        "<h3>" + esc(b.title) + "</h3>" +
        "<p>المدرس: " + esc(b.teacher) + "</p>" +
        '<div class="price-row">' +
          '<span class="price">' + money(b.price) + " ج.م</span>" + old +
        "</div>" +
        '<button type="button" data-book-id="' + esc(b.id) + '">' +
          '<i class="fa-solid fa-cart-shopping"></i> أضف للسلة' +
        "</button>" +
      "</div>"
    );
  }

  function renderPages(data) {
    var bar = $("offersPagination");
    var pages = $("offersPages");
    if (!bar || !pages) return;

    if (!data.pages || data.pages <= 1) {
      bar.hidden = true;
      pages.innerHTML = "";
      return;
    }

    bar.hidden = false;
    var html = "";
    for (var i = 1; i <= data.pages; i++) {
      html += '<button type="button" class="page-num' + (i === data.page ? " is-active" : "") +
        '" data-page="' + i + '"' + (i === data.page ? ' aria-current="page"' : "") + ">" + i + "</button>";
    }
    pages.innerHTML = html;

    var prev = $("offersPrev");
    var next = $("offersNext");
    if (prev) prev.disabled = data.page <= 1;
    if (next) next.disabled = data.page >= data.pages;
  }

  function render(data) {
    var box = $("offersContainer");
    var empty = $("offersEmpty");
    var count = $("offersCount");
    if (!box) return;

    var items = data.items || [];
    box.innerHTML = items.map(cardHtml).join("");

    if (empty) empty.hidden = items.length > 0;
    if (count) {
      count.innerHTML = data.total
        ? "عرض <strong>" + esc(data.total) + "</strong> عرض متاح"
        : "";
    }
    renderPages(data);
  }

  function load() {
    var box = $("offersContainer");
    var count = $("offersCount");
    if (!box) return;

    if (controller) controller.abort();
    controller = ("AbortController" in window) ? new AbortController() : null;

    if (count && !box.children.length) count.textContent = "بيحمّل العروض...";

    var url = "/api/offers?min_discount=" + encodeURIComponent(state.min) +
      "&sort=" + encodeURIComponent(state.sort) +
      "&page=" + encodeURIComponent(state.page);

    fetch(url, {
      headers: { Accept: "application/json" },
      cache: "no-store",
      signal: controller ? controller.signal : undefined
    })
      .then(function (res) {
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.json();
      })
      .then(function (data) {
        if (!data || data.status !== "ok") throw new Error("bad payload");
        state.page = data.page || state.page;
        render(data);
      })
      .catch(function (err) {
        if (err && err.name === "AbortError") return;
        box.innerHTML = "";
        if (count) count.textContent = "";
        var empty = $("offersEmpty");
        if (empty) {
          empty.hidden = false;
          var h3 = empty.querySelector("h3");
          if (h3) h3.textContent = "مش قادر أجيب العروض دلوقتي";
        }
        var pag = $("offersPagination");
        if (pag) pag.hidden = true;
      });
  }

  function addToCart(btn) {
    var id = btn.getAttribute("data-book-id");
    if (!id) return;
    btn.disabled = true;
    fetch("/api/cart", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
      body: JSON.stringify({ action: "add", book_id: id })
    })
      .then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (data) {
          return { ok: res.ok, data: data };
        });
      })
      .then(function (r) {
        // رسالة السيرفر بتظهر زي ما هي (نجاح أو الحد الأقصى للكتب)
        alert(r.data.message || (r.ok ? "تمت الإضافة للسلة" : "حدث خطأ، جرب تاني"));
      })
      .catch(function () {
        alert("مشكلة في الاتصال بالسيرفر");
      })
      .then(function () {
        btn.disabled = false;
      });
  }

  function setPill(min) {
    state.min = min;
    var pills = document.querySelectorAll(".disc-pill");
    for (var i = 0; i < pills.length; i++) {
      pills[i].classList.toggle("is-active", Number(pills[i].getAttribute("data-min")) === min);
    }
  }

  function init() {
    var box = $("offersContainer");
    if (!box) return;

    document.querySelectorAll(".disc-pill").forEach(function (pill) {
      pill.addEventListener("click", function () {
        setPill(Number(pill.getAttribute("data-min")) || 0);
        state.page = 1;
        load();
      });
    });

    var sort = $("offersSort");
    if (sort) {
      sort.addEventListener("change", function () {
        state.sort = sort.value;
        state.page = 1;
        load();
      });
    }

    var reset = $("offersReset");
    if (reset) {
      reset.addEventListener("click", function () {
        setPill(0);
        state.sort = "discount-desc";
        state.page = 1;
        if (sort) sort.value = "discount-desc";
        var empty = $("offersEmpty");
        if (empty) {
          var h3 = empty.querySelector("h3");
          if (h3) h3.textContent = "مفيش عروض مطابقة للفلتر ده دلوقتي";
        }
        load();
      });
    }

    var prev = $("offersPrev");
    if (prev) prev.addEventListener("click", function () {
      if (state.page > 1) { state.page -= 1; load(); }
    });

    var next = $("offersNext");
    if (next) next.addEventListener("click", function () {
      state.page += 1;
      load();
    });

    var pages = $("offersPages");
    if (pages) pages.addEventListener("click", function (e) {
      var btn = e.target.closest(".page-num");
      if (!btn) return;
      state.page = Number(btn.getAttribute("data-page")) || 1;
      load();
    });

    // زرار الإضافة للسلة (واحد لكل الكروت)
    box.addEventListener("click", function (e) {
      var btn = e.target.closest("button[data-book-id]");
      if (btn) addToCart(btn);
    });

    load();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
