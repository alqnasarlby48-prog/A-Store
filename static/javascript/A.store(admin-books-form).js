/* إضافة/تعديل كتاب: بيقرا بيانات الكتاب في وضع التعديل، بيصغّر الغلاف، وبيحفظ */
(function () {
  "use strict";

  function $(id) { return document.getElementById(id); }

  document.addEventListener("DOMContentLoaded", function () {
    var fileInput = $("bookImageFile");
    var preview = $("imgPreviewBox");

    /* ---------- حاسبة الخصم ----------
       السعر الأصلي إجباري، وبعده:
         • تكتب السعر بعد الخصم  → النسبة تتحسب لوحدها
         • أو تكتب النسبة         → السعر يتحسب لوحده
       ونفس الأرقام اللي بتظهر هنا هي اللي السيرفر بيحسبها ويحفظها. */
    var oldEl = $("bookOldPrice"), priceEl = $("bookPrice"), discEl = $("bookDiscount");
    var previewText = $("discountPreviewText");

    function numOf(el) {
      var v = el ? parseFloat(el.value) : NaN;
      return isNaN(v) ? null : v;
    }
    function round2(n) { return Math.round(n * 100) / 100; }

    function updateDiscount(source) {
      if (!previewText) return;
      var old = numOf(oldEl), price = numOf(priceEl), pct = numOf(discEl);

      if (old === null || old <= 0) {
        previewText.textContent = "اكتب السعر الأصلي الأول (سعر الكتاب قبل الخصم).";
        return;
      }
      if (source === "pct" && pct !== null) {
        pct = Math.max(0, Math.min(100, pct));
        var calc = round2(old * (1 - pct / 100));
        if (priceEl && calc > 0) priceEl.value = calc;
        price = calc;
      } else if (price !== null) {
        if (price > old) {
          previewText.textContent = "السعر بعد الخصم أكبر من السعر الأصلي — راجع الأرقام.";
          return;
        }
        pct = old > price ? Math.round(((old - price) / old) * 100) : 0;
        if (discEl) discEl.value = pct;
      }

      if (price === null || price <= 0) {
        previewText.textContent = "اكتب السعر بعد الخصم أو نسبة الخصم.";
        return;
      }
      if (!pct) {
        previewText.textContent = "الكتاب هيظهر بسعره الأصلي من غير خصم (ومش هيظهر في صفحة العروض).";
        return;
      }
      previewText.textContent = "العميل هيدفع " + price + " ج.م بدل " + old +
        " ج.م — خصم " + pct + "% (هيوفر " + round2(old - price) + " ج.م).";
    }

    [oldEl, priceEl].forEach(function (el) {
      if (el) el.addEventListener("input", function () { updateDiscount("price"); });
    });
    if (discEl) discEl.addEventListener("input", function () { updateDiscount("pct"); });

    if (fileInput && preview) {
      fileInput.addEventListener("change", function () {
        if (this.files && this.files[0]) {
          preview.innerHTML = '<img src="' + URL.createObjectURL(this.files[0]) + '" alt="" />';
        }
      });
    }

    // وضع التعديل: بنجيب بيانات الكتاب ونملا الفورم
    var editMatch = window.location.pathname.match(/\/admin\/books\/edit\/([^/]+)/);
    if (editMatch) {
      var titleEl = $("formTitle");
      if (titleEl) titleEl.textContent = "تعديل كتاب";
      fetch("/api/admin/books/" + editMatch[1], { cache: "no-store" })
        .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
        .then(function (b) {
          var set = function (id, v) { var el = $(id); if (el && v !== undefined && v !== null) el.value = v; };
          set("bookTitle", b.title); set("bookTeacher", b.teacher); set("bookGrade", b.grade);
          set("bookSubject", b.subject); set("bookPrice", b.price); set("bookOldPrice", b.old_price);
          set("bookStock", b.stock); set("bookDescription", b.description);
          set("bookDiscount", b.discount === undefined || b.discount === null ? 0 : b.discount);
          var feat = $("bookFeatured");
          if (feat) feat.checked = String(b.featured) === "1";
          if (preview && b.id) preview.innerHTML = '<img src="/img/' + b.id + '" alt="" onerror="this.remove()" />';
          updateDiscount("price");
        })
        .catch(function () { /* لو فشل، الفورم بيفضل زي ما هو */ });
    }

    var form = $("bookForm");
    if (!form) return;

    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var submitBtn = form.querySelector('button[type="submit"]');
      var oldText = submitBtn.textContent;
      submitBtn.disabled = true;
      submitBtn.textContent = "بيتحفظ…";

      var fd = new FormData();
      ["title", "teacher", "grade", "subject", "price", "stock", "description", "discount"].forEach(function (k) {
        var input = $("book" + k.charAt(0).toUpperCase() + k.slice(1));
        if (input) fd.append(k, input.value);
      });
      var oldPrice = $("bookOldPrice");
      if (oldPrice && oldPrice.value) fd.append("old_price", oldPrice.value);
      fd.append("featured", $("bookFeatured").checked ? "1" : "0");

      var token = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
      fd.append("csrf", token);
      var file = fileInput && fileInput.files ? fileInput.files[0] : null;

      function send(blob) {
        if (blob) fd.append("image", blob, "compressed.jpg");
        var url = window.location.pathname.indexOf("/edit/") !== -1 ? window.location.pathname : "/admin/books/new";
        fetch(url, { method: "POST", body: fd, headers: { "X-CSRFToken": token } })
          .then(function (res) {
            if (!res.ok) throw new Error("HTTP " + res.status);
            window.location.href = "/admin/books";
          })
          .catch(function () {
            alert("حصلت مشكلة وإحنا بنحفظ الكتاب. جرب تاني.");
            submitBtn.disabled = false;
            submitBtn.textContent = oldText;
          });
      }

      // بنصغّر صورة الغلاف قبل الرفع (أقصى عرض 400px) عشان الحجم يفضل صغير
      if (file) {
        var reader = new FileReader();
        reader.onload = function (ev) {
          var img = new Image();
          img.onload = function () {
            var canvas = document.createElement("canvas");
            var MAX_WIDTH = 400;
            var scale = Math.min(1, MAX_WIDTH / img.width);
            canvas.width = Math.round(img.width * scale);
            canvas.height = Math.round(img.height * scale);
            canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
            canvas.toBlob(function (blob) { send(blob); }, "image/jpeg", 0.7);
          };
          img.onerror = function () { send(null); };
          img.src = ev.target.result;
        };
        reader.readAsDataURL(file);
      } else {
        send(null);
      }
    });
  });
})();
