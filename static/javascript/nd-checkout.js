/* صفحة إتمام الطلب: بترسم السلة والإجمالي، بتظهر تعليمات الدفع، وبتبعت الطلب
   مع صورة التحويل (فودافون كاش / إنستا باي). */
document.addEventListener("DOMContentLoaded", async () => {
  const csrfMeta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = csrfMeta ? csrfMeta.content : "";

  const errorBox = document.getElementById("checkoutError");
  const submitBtn = document.getElementById("submitOrderBtn");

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
  const grandTotal = Math.round((subTotal + shippingCost) * 100) / 100;
  const maxProofMb = Number(settings.max_proof_mb) || 3;

  const setText = (id, txt) => {
    const el = document.getElementById(id);
    if (el) el.textContent = txt;
  };
  const money = (v) => {
    const n = Number(v) || 0;
    return (Math.abs(n - Math.round(n)) < 0.005 ? String(Math.round(n)) : n.toFixed(2)) + " ج.م";
  };
  setText("subTotalDisplay", subTotal);
  setText("shippingDisplay", shippingCost === 0 ? "مجاني" : shippingCost);
  setText("grandTotalDisplay", grandTotal);
  setText("finalTotalDisplay", `${grandTotal} ج.م`);

  // سطور الكتب في الملخص: السعر الحالي + السعر القديم مشطوب + نسبة الخصم،
  // بنفس اللي بيظهر في صفحة الكتاب وصفحة الكتب.
  const savedTotal = cart.reduce((sum, it) => {
    const before = Number(it.price_before) || 0;
    const price = Number(it.price) || 0;
    const qty = Number(it.qty) || 0;
    return sum + (before > price && price > 0 ? (before - price) * qty : 0);
  }, 0);

  const recap = document.getElementById("checkoutRecap");
  if (recap) {
    cart.forEach((it) => {
      const row = document.createElement("div");
      row.className = "checkout-recap-row";

      const name = document.createElement("span");
      name.className = "checkout-recap-name";
      name.textContent = `${it.title} × ${it.qty}`;
      row.appendChild(name);

      const prices = document.createElement("span");
      prices.className = "checkout-recap-prices";
      const now = document.createElement("strong");
      now.textContent = money(it.price);
      prices.appendChild(now);

      const before = Number(it.price_before) || 0;
      const price = Number(it.price) || 0;
      if (before > price && price > 0) {
        const old = document.createElement("del");
        old.className = "checkout-recap-old";
        old.textContent = money(before);
        prices.appendChild(old);
        const pct = Number(it.discount) || 0;
        if (pct > 0) {
          const pill = document.createElement("span");
          pill.className = "checkout-recap-pill";
          pill.textContent = `-${Math.round(pct)}%`;
          prices.appendChild(pill);
        }
      }
      row.appendChild(prices);
      recap.appendChild(row);
    });
  }

  const savedLine = document.getElementById("savedLine");
  if (savedLine) {
    setText("savedDisplay", money(savedTotal));
    savedLine.hidden = !(savedTotal > 0);
  }

  const instructionText = document.getElementById("instructionText");
  const transactionGroup = document.getElementById("transactionGroup");
  const transactionInput = document.getElementById("transactionId");
  const proofGroup = document.getElementById("proofGroup");
  const proofInput = document.getElementById("proofFile");
  const proofPreview = document.getElementById("proofPreview");
  const paymentRadios = document.querySelectorAll('input[name="paymentMethod"]');

  function needsTransfer() {
    const sel = document.querySelector('input[name="paymentMethod"]:checked');
    return !!sel && (sel.value === "vodafone" || sel.value === "instapay");
  }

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
        ? `حوّل <strong>${grandTotal} ج.م</strong> على فودافون كاش: <strong class="copy-num">${num}</strong>، وبعدها اكتب رقم العملية وارفع صورة التحويل.`
        : `رقم فودافون كاش مش متسجل في إعدادات المتجر. كلمنا على واتساب قبل التحويل.`;
    } else if (method === "instapay") {
      const addr = settings.instapay_address || "";
      html = addr
        ? `حوّل <strong>${grandTotal} ج.م</strong> عبر إنستا باي إلى: <strong class="copy-num">${addr}</strong>، وبعدها اكتب رقم العملية وارفع صورة التحويل.`
        : `عنوان إنستا باي مش متسجل في إعدادات المتجر. كلمنا على واتساب قبل التحويل.`;
    }

    if (instructionText) instructionText.innerHTML = html;
    if (transactionGroup) transactionGroup.style.display = needsRef ? "block" : "none";
    if (proofGroup) proofGroup.style.display = needsRef ? "block" : "none";
    if (transactionInput) {
      transactionInput.required = needsRef;
      if (!needsRef) transactionInput.value = "";
    }
    if (proofInput) {
      proofInput.required = needsRef;
      if (!needsRef) {
        proofInput.value = "";
        if (proofPreview) {
          proofPreview.hidden = true;
          proofPreview.innerHTML = "";
        }
      }
    }
  }

  updatePaymentInstructions();
  paymentRadios.forEach((radio) => radio.addEventListener("change", updatePaymentInstructions));

  // معاينة الصورة قبل الإرسال + تحقق سريع من النوع والحجم
  if (proofInput) {
    proofInput.addEventListener("change", function () {
      const file = this.files && this.files[0];
      if (proofPreview) {
        proofPreview.hidden = true;
        proofPreview.innerHTML = "";
      }
      if (!file) return;
      if (!/^image\/(jpeg|png|webp)$/.test(file.type)) {
        showError("الملف لازم يكون صورة JPG أو PNG أو WEBP.", this);
        this.value = "";
        return;
      }
      if (file.size > maxProofMb * 1024 * 1024) {
        showError(`حجم الصورة أكبر من ${maxProofMb} ميجا، صغّرها وجرب تاني.`, this);
        this.value = "";
        return;
      }
      clearError();
      if (proofPreview) {
        const img = document.createElement("img");
        img.src = URL.createObjectURL(file);
        img.alt = "صورة التحويل";
        proofPreview.appendChild(img);
        proofPreview.hidden = false;
      }
    });
  }

  // تصغير الصورة في المتصفح قبل الرفع (أسرع بكتير على نت الموبايل)
  function compress(file) {
    return new Promise((resolve) => {
      if (!file || file.size < 400 * 1024) return resolve(file);
      const reader = new FileReader();
      reader.onload = (ev) => {
        const img = new Image();
        img.onload = () => {
          const maxSide = 1400;
          const scale = Math.min(1, maxSide / Math.max(img.width, img.height));
          const canvas = document.createElement("canvas");
          canvas.width = Math.round(img.width * scale);
          canvas.height = Math.round(img.height * scale);
          canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
          canvas.toBlob((blob) => resolve(blob || file), "image/jpeg", 0.82);
        };
        img.onerror = () => resolve(file);
        img.src = ev.target.result;
      };
      reader.onerror = () => resolve(file);
      reader.readAsDataURL(file);
    });
  }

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

      const nameEl = document.getElementById("fullName");
      const phoneEl = document.getElementById("phone");
      const altEl = document.getElementById("phoneAlt");
      const govEl = document.getElementById("governorate");
      const addrEl = document.getElementById("address");
      const notesEl = document.getElementById("notes");

      const payload = {
        name: nameEl.value.trim(),
        phone: phoneEl.value.trim(),
        phone_alt: altEl ? altEl.value.trim() : "",
        governorate: govEl.value.trim(),
        address: addrEl.value.trim(),
        notes: notesEl ? notesEl.value.trim() : "",
        payment_method: selected.value,
        payment_ref: transactionInput ? transactionInput.value.trim() : "",
      };

      if (!payload.name || !payload.phone || !payload.governorate || !payload.address) {
        showError("لازم تكمل الاسم والموبايل والمحافظة والعنوان.");
        return;
      }
      if (!/^01[0-9]{9}$/.test(payload.phone)) {
        showError("رقم الموبايل لازم يبدأ بـ 01 ويكون 11 رقم.", phoneEl);
        return;
      }
      if (payload.phone_alt && !/^01[0-9]{9}$/.test(payload.phone_alt)) {
        showError("الرقم التاني لازم يبدأ بـ 01 ويكون 11 رقم، أو سيبه فاضي.", altEl);
        return;
      }
      if (payload.phone_alt && payload.phone_alt === payload.phone) {
        showError("الرقم التاني لازم يكون مختلف عن الرقم الأساسي.", altEl);
        return;
      }
      if (needsTransfer()) {
        if (!payload.payment_ref) {
          showError("اكتب رقم العملية أو الرقم اللي حوّلت منه.", transactionInput);
          return;
        }
        if (!proofInput || !proofInput.files || !proofInput.files[0]) {
          showError("ارفع صورة التحويل عشان نقدر نأكد الدفع.", proofInput);
          return;
        }
      }

      const oldText = submitBtn ? submitBtn.innerHTML : "";
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.innerHTML = "جاري إرسال الطلب...";
      }

      try {
        const fd = new FormData();
        Object.keys(payload).forEach((k) => fd.append(k, payload[k]));
        fd.append("csrf", csrfToken);
        if (needsTransfer() && proofInput && proofInput.files[0]) {
          const blob = await compress(proofInput.files[0]);
          fd.append("proof", blob, "transfer.jpg");
        }

        const res = await fetch("/checkout", {
          method: "POST",
          headers: { "X-CSRFToken": csrfToken },
          body: fd,
        });

        let resData = {};
        try {
          resData = await res.json();
        } catch (err) {
          resData = {};
        }

        if (res.ok && resData.status === "success" && resData.url) {
          window.location.href = resData.url;
          return;
        }

        if (res.status === 413) {
          showError(`الملف اللي بترفعه أكبر من المسموح. صغّر صورة التحويل (أقصى ${maxProofMb} ميجا) وجرب تاني.`);
        } else {
          showError(resData.message || "مش قادر أكمّل الطلب. جرب تاني.");
        }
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
