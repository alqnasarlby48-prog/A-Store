/* سلة التصميم الجديد — كل التعديلات بتروح للسلة على السيرفر */
(function () {
  "use strict";

  function money(v) {
    var n = Number(v) || 0;
    return (Math.abs(n - Math.round(n)) < 0.005 ? String(Math.round(n)) : n.toFixed(2)) + " ج.م";
  }

  function setText(id, txt) {
    var el = document.getElementById(id);
    if (el) el.textContent = txt;
  }

  function paint(st) {
    setText("subtotal-price", money(st.subtotal));
    setText("delivery-price", money(st.shipping));
    setText("total-price", money(st.total));
    setText("basket-items-label", st.items.length + " كتب");
    setText("basket-subtitle-count", st.items.length + " منتج في سلتك");
    var empty = document.getElementById("empty-basket-state");
    if (empty) empty.hidden = st.items.length > 0;
    st.items.forEach(function (it) {
      var card = document.querySelector('.basket-item-card[data-id="' + it.id + '"]');
      if (!card) return;
      var q = card.querySelector(".qty-value");
      if (q) q.textContent = it.qty;
      var tot = card.querySelector(".basket-item-total");
      if (tot) tot.textContent = money(Number(it.price) * Number(it.qty));
    });
  }

  document.addEventListener("click", function (e) {
    var inc = e.target.closest(".inc-btn");
    var dec = e.target.closest(".dec-btn");
    var rm = e.target.closest(".remove-item-btn");
    var clear = e.target.closest("#clear-cart-btn");
    var go = e.target.closest("#open-checkout-btn");

    if (go) {
      window.location.href = "/checkout";
      return;
    }
    if (clear) {
      if (!window.confirm("تحب تفرّغ السلة كلها؟")) return;
      window.AStoreCart.clearCart().then(function (st) {
        window.location.reload();
      });
      return;
    }
    var card = (inc || dec || rm) && e.target.closest(".basket-item-card");
    if (!card) return;
    var id = card.getAttribute("data-id");
    var qtyEl = card.querySelector(".qty-value");
    var qty = parseInt(qtyEl ? qtyEl.textContent : "1", 10) || 1;

    if (rm || (dec && qty <= 1)) {
      window.AStoreCart.removeFromCart(id).then(paint).then(function () {
        card.remove();
        var list = document.getElementById("basket-list");
        if (list && !list.querySelector(".basket-item-card")) {
          var empty = document.getElementById("empty-basket-state");
          if (empty) empty.hidden = false;
        }
      });
      return;
    }
    var next = inc ? qty + 1 : qty - 1;
    window.AStoreCart.updateQty(id, next).then(paint);
  });

  window.AStoreCart.refresh();
})();
