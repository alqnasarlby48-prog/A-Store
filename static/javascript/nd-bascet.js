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

  function savings(items) {
    return (items || []).reduce(function (a, it) {
      var before = Number(it.price_before) || 0;
      var price = Number(it.price) || 0;
      var q = Number(it.qty) || 0;
      return a + (before > price && price > 0 ? (before - price) * q : 0);
    }, 0);
  }

  function paintSaved(total) {
    setText("saved-price", money(total));
    var row = document.getElementById("saved-row");
    if (row) row.hidden = !(total > 0);
  }

  function paint(st) {
    if (document.getElementById("checkout-modal-overlay")) { try { fillSnapshot(st); } catch (e) {} }
    setText("subtotal-price", money(st.subtotal));
    setText("delivery-price", money(st.shipping));
    setText("total-price", money(st.total));
    paintSaved(savings(st.items));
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

  /* ---------- نافذة تأكيد الطلب (من تصميمه) ---------- */
  var overlay = document.getElementById("checkout-modal-overlay");
  var form = document.getElementById("checkout-order-form");
  var errEl = document.getElementById("checkout-error-msg");
  var okEl = document.getElementById("checkout-success-msg");
  var submitBtn = document.getElementById("confirm-order-btn");
  var checkoutData = null;
  var selected = "";

  function hideMsgs() {
    if (errEl) { errEl.hidden = true; errEl.textContent = ""; }
    if (okEl) { okEl.hidden = true; okEl.textContent = ""; }
  }
  function showErr(m, el) {
    if (okEl) okEl.hidden = true;
    if (errEl) { errEl.textContent = m; errEl.hidden = false; }
    if (el && el.focus) { el.focus({ preventScroll: true }); return; }
    // رفض من السيرفر (زي حد الطلبات): ننزّل الرسالة في وش العميل، لأنها في آخر النافذة
    if (errEl && errEl.scrollIntoView) {
      try { errEl.scrollIntoView({ block: "center" }); } catch (e) {}
    }
  }
  function fillSnapshot(c) {
    var qty = c.items.reduce(function (a, i) { return a + Number(i.qty); }, 0);
    setText("modal-books-count", qty + " كتاب");
    setText("modal-subtotal", money(c.subtotal));
    var saved = savings(c.items);
    setText("modal-saved", money(saved));
    var savedRow = document.getElementById("modal-saved-row");
    if (savedRow) savedRow.hidden = !(saved > 0);
    setText("modal-shipping", money(c.shipping));
    setText("modal-grand-total", money(Number(c.subtotal) + Number(c.shipping)));
  }
  function syncPay() {
    var vb = document.getElementById("vodafone-cash-box");
    var ib = document.getElementById("instapay-box");
    if (vb) vb.hidden = selected !== "vodafone";
    if (ib) ib.hidden = selected !== "instapay";
  }
  function selectFirstPay() {
    var pills = document.querySelectorAll("#payment-pills .pay-pill");
    pills.forEach(function (p, i) { p.classList.toggle("active", i === 0); });
    selected = pills.length ? pills[0].getAttribute("data-pay") : "";
    syncPay();
  }
  function openCheckout() {
    hideMsgs();
    fetch("/api/checkout-data", { headers: { "Cache-Control": "no-cache" } })
      .then(function (r) { if (!r.ok) throw new Error(); return r.json(); })
      .then(function (d) {
        if (!d.cart.items.length) { window.alert("السلة فارغة؛ أضف كتاباً واحداً على الأقل قبل إتمام الطلب."); return; }
        checkoutData = d;
        var s = d.settings || {};
        setText("vodafone-number", s.vodafone_number || "غير متاح");
        setText("instapay-address", s.instapay_address || "غير متاح");
        fillSnapshot(d.cart);
        if (!selected) selectFirstPay();
        overlay.hidden = false;
        document.body.style.overflow = "hidden";
      })
      .catch(function () { window.alert("مش قادر أجيب بيانات السلة. حدّث الصفحة وجرب تاني."); });
  }
  function closeCheckout() {
    if (overlay) overlay.hidden = true;
    document.body.style.overflow = "";
  }
  if (overlay) {
    selectFirstPay();
    // معاينة صورة التحويل قبل الإرسال
    ["vodafone-proof", "instapay-proof"].forEach(function (id) {
      var input = document.getElementById(id);
      var box = document.getElementById(id + "-preview");
      if (!input || !box) return;
      input.addEventListener("change", function () {
        box.innerHTML = "";
        if (!input.files || !input.files[0]) { box.hidden = true; return; }
        var img = document.createElement("img");
        img.src = URL.createObjectURL(input.files[0]);
        img.alt = "صورة التحويل";
        box.appendChild(img);
        box.hidden = false;
      });
    });
    document.getElementById("close-checkout-btn").addEventListener("click", closeCheckout);
    overlay.addEventListener("click", function (e) { if (e.target === overlay) closeCheckout(); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !overlay.hidden) closeCheckout(); });
    document.querySelectorAll("#payment-pills .pay-pill").forEach(function (p) {
      p.addEventListener("click", function () {
        document.querySelectorAll("#payment-pills .pay-pill").forEach(function (x) { x.classList.remove("active"); });
        p.classList.add("active");
        selected = p.getAttribute("data-pay");
        syncPay();
      });
    });
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      hideMsgs();
      var v = function (id) { var el = document.getElementById(id); return el ? el.value.trim() : ""; };
      var name = v("buyer-name"), phone = v("buyer-phone"), alt = v("buyer-phone-alt");
      var address = v("buyer-area"), note = v("buyer-note");
      if (!name) return showErr("برجاء إدخال الاسم الكامل.", document.getElementById("buyer-name"));
      if (!phone) return showErr("برجاء إدخال رقم الهاتف.", document.getElementById("buyer-phone"));
      if (!/^01[0-9]{9}$/.test(phone)) return showErr("رقم الموبايل لازم يبدأ بـ 01 ويكون 11 رقم.", document.getElementById("buyer-phone"));
      if (alt && !/^01[0-9]{9}$/.test(alt)) return showErr("الرقم التاني لازم يبدأ بـ 01 ويكون 11 رقم، أو سيبه فاضي.", document.getElementById("buyer-phone-alt"));
      if (alt && alt === phone) return showErr("الرقم التاني لازم يكون مختلف عن الرقم الأساسي.", document.getElementById("buyer-phone-alt"));
      if (!address) return showErr("برجاء إدخال العنوان.", document.getElementById("buyer-area"));
      if (!selected) return showErr("اختار طريقة دفع الأول.");

      var ref = "";
      var proofInput = null;
      if (selected === "vodafone") {
        ref = v("vodafone-sender-phone");
        if (!ref) return showErr("برجاء إدخال الرقم الذي تم التحويل منه إلى فودافون كاش.", document.getElementById("vodafone-sender-phone"));
        proofInput = document.getElementById("vodafone-proof");
      } else if (selected === "instapay") {
        ref = v("instapay-ref-number");
        if (!ref) return showErr("برجاء إدخال رقم العملية لتحويل إنستا باي.", document.getElementById("instapay-ref-number"));
        proofInput = document.getElementById("instapay-proof");
      }
      if (proofInput && (!proofInput.files || !proofInput.files[0])) {
        return showErr("لازم ترفع صورة التحويل عشان نقدر نأكد الدفع.", proofInput);
      }

      var old = submitBtn.innerHTML;
      submitBtn.disabled = true;
      submitBtn.innerHTML = "<span>جاري إرسال الطلب...</span>";

      function send(blob) {
        var fd = new FormData();
        fd.append("name", name);
        fd.append("phone", phone);
        fd.append("phone_alt", alt || "");
        fd.append("governorate", document.getElementById("buyer-governorate").value.trim());
        fd.append("address", address);
        fd.append("notes", note || "");
        fd.append("payment_method", selected);
        fd.append("payment_ref", ref);
        fd.append("csrf", form.getAttribute("data-csrf") || "");
        if (blob) fd.append("proof", blob, "transfer.jpg");

        fetch("/checkout", {
          method: "POST",
          headers: { "X-CSRFToken": form.getAttribute("data-csrf") || "" },
          body: fd
        }).then(function (r) {
          return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, status: r.status, d: d }; });
        }).then(function (res) {
          if (res.ok && res.d.status === "success" && res.d.url) {
            if (okEl) { okEl.textContent = "تم إرسال طلبك بنجاح."; okEl.hidden = false; }
            window.location.href = res.d.url;
            return;
          }
          if (res.status === 413) {
            showErr("الملف اللي بترفعه أكبر من المسموح. صغّر صورة التحويل وجرب تاني.");
          } else {
            showErr(res.d.message || "مش قادر أكمّل الطلب. جرب تاني.");
          }
          submitBtn.disabled = false; submitBtn.innerHTML = old;
        }).catch(function () {
          showErr("فشل الاتصال بالسيرفر. اتأكد إن النت شغال وجرب تاني.");
          submitBtn.disabled = false; submitBtn.innerHTML = old;
        });
      }

      // تصغير الصورة قبل الرفع (أسرع بكتير على نت الموبايل)
      var file = proofInput && proofInput.files ? proofInput.files[0] : null;
      if (file && file.size > 400 * 1024) {
        var reader = new FileReader();
        reader.onload = function (ev) {
          var img = new Image();
          img.onload = function () {
            var maxSide = 1400;
            var scale = Math.min(1, maxSide / Math.max(img.width, img.height));
            var canvas = document.createElement("canvas");
            canvas.width = Math.round(img.width * scale);
            canvas.height = Math.round(img.height * scale);
            canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
            canvas.toBlob(function (blob) { send(blob || file); }, "image/jpeg", 0.82);
          };
          img.onerror = function () { send(file); };
          img.src = ev.target.result;
        };
        reader.onerror = function () { send(file); };
        reader.readAsDataURL(file);
      } else {
        send(file);
      }
    });
  }

  document.addEventListener("click", function (e) {
    var inc = e.target.closest(".inc-btn");
    var dec = e.target.closest(".dec-btn");
    var rm = e.target.closest(".remove-item-btn");
    var clear = e.target.closest("#clear-cart-btn");
    var go = e.target.closest("#open-checkout-btn");

    if (go) {
      openCheckout();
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
