document.addEventListener("DOMContentLoaded", async () => {
  const csrfMeta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = csrfMeta ? csrfMeta.content : "";

  const errorBox = document.getElementById("checkoutError");
  const submitBtn = document.getElementById("submitOrderBtn");

  // رسالة الخطأ بتظهر جوه الصفحة في صندوق أحمر بدل الـ alert
  function clearError() {
    if (!errorBox) return;
    errorBox.hidden = true;
    errorBox.textContent = "";
  }

  function showError(message, focusEl) {
    if (!errorBox) {
      alert(message);
      return;
    }
    errorBox.textContent = message;
    errorBox.hidden = false;
    errorBox.scrollIntoView({ behavior: "smooth", block: "center" });
    if (focusEl && focusEl.focus) focusEl.focus({ preventScroll: true });
  }

  // 1) بنجيب السلة والإعدادات من السيرفر (السلة متخزنة في الجلسة مش في المتصفح)
  let data;
  try {
    const res = await fetch("/api/checkout-data", { headers: { "Cache-Control": "no-cache" } });
    if (!res.ok) throw new Error("HTTP " + res.status);
    data = await res.json();
  } catch (e) {
    showError("مش قادر أجيب بيانات السلة. اتأكد إن النت شغال وحدّث الصفحة.");
    if (submitBtn) submitBtn.disabled = true;
    return;
  }

  const cart = (data.cart && data.cart.items) || [];
  if (cart.length === 0) {
    // مفيش alert هنا: بنعرض رسالة في الصفحة نفسها بدل ما نعلّق المستخدم
    const section = document.querySelector(".checkout-section");
    const form = document.getElementById("checkoutForm");
    if (form) form.style.display = "none";
    const box = document.createElement("div");
    box.className = "notice-box";
    box.innerHTML = 'سلة المشتريات فارغة. <a href="/books" style="color:#00e5ff; font-weight:bold;">اختار كتاب من هنا</a>';
    if (section) section.appendChild(box);
    return;
  }

  const settings = data.settings || {};
  const subTotal = Number(data.cart.subtotal) || 0;
  const shippingCost = Number(data.cart.shipping) || 0;
  const grandTotal = subTotal + shippingCost;

  const subTotalEl = document.getElementById("subTotalDisplay");
  const shippingEl = document.getElementById("shippingDisplay");
  const grandTotalEl = document.getElementById("grandTotalDisplay");
  const finalTotalEl = document.getElementById("finalTotalDisplay");

  if (subTotalEl) subTotalEl.textContent = subTotal;
  if (shippingEl) shippingEl.textContent = shippingCost === 0 ? "مجاني" : shippingCost;
  if (grandTotalEl) grandTotalEl.textContent = grandTotal;
  if (finalTotalEl) finalTotalEl.textContent = `${grandTotal} ج.م`;

  // 2) تعليمات الدفع حسب الطريقة المختارة والإعدادات
  const instructionText = document.getElementById("instructionText");
  const transactionGroup = document.getElementById("transactionGroup");
  const transactionInput = document.getElementById("transactionId");
  const paymentRadios = document.querySelectorAll('input[name="paymentMethod"]');

  function updatePaymentInstructions() {
    const selected = document.querySelector('input[name="paymentMethod"]:checked');
    if (!selected) return;

    const method = selected.value;
    const needsRef = method === "vodafone" || method === "instapay";
    let html = "";

    if (method === "cod") {
      html = `هتدفع <strong>${grandTotal} ج.م</strong> كاش للمندوب وقت الاستلام. مش محتاج تحوّل أي حاجة.`;
    } else if (method === "vodafone") {
      const num = settings.vodafone_number || "";
      html = num
        ? `حوّل <strong>${grandTotal} ج.م</strong> على فودافون كاش: <strong class="copy-num">${num}</strong> وبعدها اكتب رقم العملية (أو الرقم ال انت حولت منو كامل).`
        : `رقم فودافون كاش مش متسجل في إعدادات المتجر. كلمنا على واتساب قبل التحويل.`;
    } else if (method === "instapay") {
      const addr = settings.instapay_address || "";
      html = addr
        ? `حوّل <strong>${grandTotal} ج.م</strong> عبر إنستا باي إلى: <strong class="copy-num">${addr}</strong> وبعدها اكتب رقم العملية (أو الرقم ال انت حولت منو كامل).`
        : `عنوان إنستا باي مش متسجل في إعدادات المتجر. كلمنا على واتساب قبل التحويل.`;
    }

    if (instructionText) instructionText.innerHTML = html;
    if (transactionGroup) transactionGroup.style.display = needsRef ? "block" : "none";
    if (transactionInput) {
      transactionInput.required = needsRef;
      if (!needsRef) transactionInput.value = "";
    }
  }

  updatePaymentInstructions();
  paymentRadios.forEach((radio) => radio.addEventListener("change", updatePaymentInstructions));

  // 3) إرسال الطلب للسيرفر
  const checkoutForm = document.getElementById("checkoutForm");

  if (checkoutForm) {
    checkoutForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      clearError();

      const selected = document.querySelector('input[name="paymentMethod"]:checked');
      if (!selected) {
        showError("اختار طريقة دفع الأول.");
        return;
      }

      const payload = {
        name: document.getElementById("fullName").value.trim(),
        phone: document.getElementById("phone").value.trim(),
        governorate: document.getElementById("governorate").value.trim(),
        address: document.getElementById("address").value.trim(),
        notes: document.getElementById("notes") ? document.getElementById("notes").value.trim() : "",
        payment_method: selected.value,
        payment_ref: transactionInput ? transactionInput.value.trim() : ""
      };

      if (!payload.name || !payload.phone || !payload.governorate || !payload.address) {
        showError("لازم تكمل الاسم والموبايل والمحافظة والعنوان.");
        return;
      }
      if (!/^01[0-9]{9}$/.test(payload.phone)) {
        showError("رقم الموبايل لازم يبدأ بـ 01 ويكون 11 رقم.", document.getElementById("phone"));
        return;
      }

      const oldText = submitBtn ? submitBtn.innerHTML : "";
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.innerHTML = "جاري إرسال الطلب...";
      }

      try {
        const res = await fetch("/checkout", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
          body: JSON.stringify(payload)
        });

        let resData = {};
        try { resData = await res.json(); } catch (err) { resData = {}; }

        if (res.ok && resData.status === "success" && resData.url) {
          window.location.href = resData.url;
          return;
        }

        showError(resData.message || "مش قادر أكمّل الطلب. جرب تاني.");
      } catch (err) {
        showError("فشل الاتصال بالسيرفر. اتأكد إن النت شغال وجرب تاني.");
      }

      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.innerHTML = oldText;
      }
    });
  }
});
