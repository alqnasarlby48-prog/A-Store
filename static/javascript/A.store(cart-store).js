/* سلة السيرفر — نفس واجهة AStoreCart القديمة بالظبط، بس البيانات من /api/cart
   (السلة متخزنة في جلسة السيرفر، مش في المتصفح). */
(function () {
  "use strict";

  var DEFAULT_IMG = "book-cover.jpeg";
  var state = { items: [], subtotal: 0, shipping: 0, total: 0 };

  function csrf() {
    var m = document.querySelector('meta[name="csrf-token"]');
    return m ? m.content : "";
  }

  function qtyOf(items) {
    return (items || []).reduce(function (n, it) {
      return n + (parseInt(it.qty, 10) || 0);
    }, 0);
  }

  function emit() {
    try {
      window.dispatchEvent(new CustomEvent("astore:cart-updated", { detail: { cart: state.items } }));
    } catch (e) {}
  }

  function apply(data) {
    state.items = (data && data.items) || [];
    state.subtotal = (data && data.subtotal) || 0;
    state.shipping = (data && data.shipping) || 0;
    state.total = (data && data.total) || 0;
    updateAllBadges();
    emit();
    return state;
  }

  function updateAllBadges() {
    var qty = qtyOf(state.items);
    document.querySelectorAll("#header-cart-count").forEach(function (b) {
      b.textContent = qty;
      b.hidden = qty === 0;
    });
  }

  function refresh() {
    return fetch("/api/cart", { headers: { Accept: "application/json" }, cache: "no-store" })
      .then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      })
      .then(apply)
      .catch(function () {
        return state;
      });
  }

  function post(payload) {
    return fetch("/api/cart", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
      body: JSON.stringify(payload),
    })
      .then(function (r) {
        return r.json().catch(function () {
          return {};
        }).then(function (d) {
          return { ok: r.ok, data: d || {} };
        });
      })
      .then(function (res) {
        if (!res.ok) {
          // رسالة السيرفر زي ما هي (مثلاً الحد الأقصى للكتب)
          alert(res.data.message || "مش قادر أضيف الكتاب. جرب تاني.");
        }
        return refresh();
      })
      .catch(function () {
        alert("فشل الاتصال بالسيرفر. اتأكد إن النت شغال.");
        return state;
      });
  }

  function bookIdFrom(el) {
    var node = el.closest ? el.closest("[data-book-id]") : null;
    if (node) return node.getAttribute("data-book-id");
    return el.getAttribute && el.getAttribute("data-book-id");
  }

  function addToCart(book, qty) {
    var id = typeof book === "string" ? book : book && (book.id || book.book_id);
    if (!id) return Promise.resolve(state);
    var n = parseInt(qty, 10) || 1;
    if (n <= 1) return post({ action: "add", book_id: id });
    return post({ action: "add", book_id: id }).then(function () {
      return post({ action: "set", book_id: id, qty: n });
    });
  }

  function updateQty(id, qty) {
    return post({ action: "set", book_id: id, qty: parseInt(qty, 10) || 0 });
  }

  function removeFromCart(id) {
    return post({ action: "remove", book_id: id });
  }

  function clearCart() {
    return refresh().then(function (st) {
      var items = st.items.slice();
      return items.reduce(function (p, it) {
        return p.then(function () {
          return post({ action: "remove", book_id: it.id });
        });
      }, Promise.resolve());
    });
  }

  function bindAddButtons() {
    document.addEventListener("click", function (e) {
      var btn = e.target.closest && e.target.closest(".add-cart-btn");
      if (!btn || btn.disabled) return;
      var id = bookIdFrom(btn);
      if (!id) return;
      e.preventDefault();
      var qtyEl = document.getElementById("qty-value");
      var qty = btn.classList.contains("add-to-cart-cta") && qtyEl ? parseInt(qtyEl.textContent, 10) || 1 : 1;
      btn.disabled = true;
      addToCart(id, qty).then(function () {
        btn.disabled = false;
      });
    });
  }

  window.AStoreCart = {
    getCart: function () {
      return state.items.slice();
    },
    saveCart: function () {
      /* السلة على السيرفر — مفيش حفظ محلي */
    },
    addToCart: addToCart,
    updateQty: updateQty,
    removeFromCart: removeFromCart,
    clearCart: clearCart,
    getTotalQty: function () {
      return qtyOf(state.items);
    },
    updateAllBadges: updateAllBadges,
    refresh: refresh,
    getState: function () {
      return state;
    },
    DEFAULT_IMG: DEFAULT_IMG,
  };

  function boot() {
    bindAddButtons();
    refresh();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
