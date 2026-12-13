/* تفاصيل الطلب: تحديث الحالة + حذف الطلب بتأكيد */
(function () {
  "use strict";

  var BADGES = {
    "جديد": "a-badge--new",
    "مؤكد": "a-badge--confirmed",
    "تم الشحن": "a-badge--shipped",
    "تم التسليم": "a-badge--done",
    "ملغي": "a-badge--cancelled"
  };

  function $(id) { return document.getElementById(id); }
  function csrf() { var m = document.querySelector('meta[name="csrf-token"]'); return m ? m.content : ""; }
  function code() { return decodeURIComponent(window.location.pathname.split("/").filter(Boolean).pop()); }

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

  document.addEventListener("DOMContentLoaded", function () {
    var form = $("updateStatusForm");
    if (form) {
      form.addEventListener("submit", function (e) {
        e.preventDefault();
        var btn = form.querySelector('button[type="submit"]');
        var old = btn.textContent;
        btn.disabled = true;
        btn.textContent = "بيتحفظ…";
        fetch(window.location.pathname, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
          body: JSON.stringify({
            status: $("orderStatusSelect").value,
            payment_status: $("paymentStatusSelect").value
          })
        }).then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
          .then(function (res) {
            if (!res.ok || res.d.status !== "success") throw new Error(res.d.message || "فشل التحديث");
            var badges = document.querySelectorAll(".order-hero__badges .a-badge");
            if (badges[0]) {
              badges[0].className = "a-badge " + (BADGES[$("orderStatusSelect").value] || "a-badge--muted");
              badges[0].textContent = $("orderStatusSelect").value;
            }
            if (badges[1]) badges[1].textContent = $("paymentStatusSelect").value;
            toast("تم تحديث حالة الطلب ✅");
          })
          .catch(function (err) { toast(err.message || "مش قادر أحدّث الطلب", true); })
          .then(function () { btn.disabled = false; btn.textContent = old; });
      });
    }

    var delBtn = $("deleteOrderBtn");
    if (delBtn) {
      delBtn.addEventListener("click", function () {
        $("deleteModal").hidden = false;
        $("delConfirm").focus();
      });
    }

    var cancel = $("delCancel");
    if (cancel) cancel.addEventListener("click", function () { $("deleteModal").hidden = true; });

    // صورة التحويل: مصغّرة في الكارت، والضغط عليها بيفتحها بالحجم الكامل
    // في طبقة فوق الصفحة. بتتقفل بالضغط في أي مكان أو بمفتاح Esc،
    // وممكن تتفتح وتتقفل بالكيبورد، والتركيز بيرجع للمصغّرة بعد الإغلاق.
    var proofThumb = $("proofThumb");
    var lightbox = $("proofLightbox");
    var lightboxImg = $("proofLightboxImg");
    var lightboxClose = $("proofLightboxClose");
    if (proofThumb && lightbox && lightboxImg) {
      var proofFocusBack = null;

      var openProof = function () {
        proofFocusBack = proofThumb;
        lightboxImg.src = proofThumb.getAttribute("href");
        lightbox.hidden = false;
        document.body.classList.add("proof-lightbox-open");
        if (lightboxClose) lightboxClose.focus();
      };

      var closeProof = function () {
        if (lightbox.hidden) return;
        lightbox.hidden = true;
        lightboxImg.removeAttribute("src");
        document.body.classList.remove("proof-lightbox-open");
        if (proofFocusBack && proofFocusBack.focus) proofFocusBack.focus();
        proofFocusBack = null;
      };

      proofThumb.addEventListener("click", function (e) {
        e.preventDefault();   // بنفتحها هنا في طبقة، مش في تاب جديد
        openProof();
      });

      // الضغط في أي مكان جوه الطبقة (الصورة أو الخلفية) بيقفلها
      lightbox.addEventListener("click", closeProof);

      document.addEventListener("keydown", function (e) {
        if (lightbox.hidden) return;
        if (e.key === "Escape" || e.key === "Esc") {
          e.preventDefault();
          closeProof();
          return;
        }
        if (e.key === "Tab") {
          // الصورة مش جواها غير زر الإغلاق، فالتركيز يفضل عليه
          e.preventDefault();
          if (lightboxClose) lightboxClose.focus();
        }
      });
    }

    var modal = $("deleteModal");
    if (modal) modal.addEventListener("click", function (e) { if (e.target === modal) modal.hidden = true; });

    var confirm = $("delConfirm");
    if (confirm) confirm.addEventListener("click", function () {
      confirm.disabled = true;
      confirm.textContent = "بيتم الحذف…";
      fetch("/admin/orders/" + encodeURIComponent(code()) + "/delete", {
        method: "POST",
        headers: { "X-CSRFToken": csrf(), "Accept": "application/json" }
      }).then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
        .then(function (res) {
          if (!res.ok || res.d.status !== "success") throw new Error(res.d.message || "فشل الحذف");
          window.location.href = "/admin/orders";
        })
        .catch(function (err) {
          confirm.disabled = false;
          confirm.textContent = "أيوة، احذف الطلب";
          toast(err.message || "مش قادر أحذف الطلب", true);
        });
    });
  });
})();
