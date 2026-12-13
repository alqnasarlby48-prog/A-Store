/* صفحة تفاصيل الكتاب: زرار الكمية + و − بس.
   الإضافة للسلة بتاعت A.store(cart-store).js (بتقرا data-book-id و #qty-value).
   مفيش أي بيانات كتب في الملف ده: السعر والمخزون جايين من السيرفر. */
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", function () {
    var stepper = document.querySelector(".qty-stepper");
    var valueEl = document.getElementById("qty-value");
    var plus = document.getElementById("qty-plus");
    var minus = document.getElementById("qty-minus");
    var addBtn = document.getElementById("detail-add-btn");
    if (!stepper || !valueEl) return;

    var stock = parseInt(stepper.getAttribute("data-stock"), 10);
    if (isNaN(stock) || stock < 0) stock = 0;
    var maxOrder = parseInt(stepper.getAttribute("data-max"), 10) || 0;
    var max = stock;
    if (maxOrder > 0 && maxOrder < max) max = maxOrder;
    var qty = 1;

    if (stock <= 0) {
      qty = 0;
      valueEl.textContent = "0";
      if (addBtn) {
        addBtn.disabled = true;
        var label = addBtn.querySelector("span");
        if (label) label.textContent = "خلص من المخزون";
      }
      if (plus) plus.disabled = true;
      if (minus) minus.disabled = true;
      return;
    }

    function paint() {
      valueEl.textContent = String(qty);
      if (minus) minus.disabled = qty <= 1;
      if (plus) plus.disabled = qty >= max;
    }
    paint();

    if (plus) {
      plus.addEventListener("click", function () {
        if (qty < max) {
          qty += 1;
          paint();
        }
      });
    }
    if (minus) {
      minus.addEventListener("click", function () {
        if (qty > 1) {
          qty -= 1;
          paint();
        }
      });
    }
  });
})();
