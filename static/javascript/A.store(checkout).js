document.addEventListener("DOMContentLoaded", () => {
  // جلب الإعدادات المحفوظة من لوحة الإدارة 
  const settings = JSON.parse(localStorage.getItem("aStoreSettings")) || {
    shippingCost: 60,
    freeShippingThreshold: 0,
    vodafoneActive: true,
    vodafoneNumber: "01098662564",
    instapayActive: true,
    instapayAddress: "ahmedmo7amm3d@instapay",
    cardActive: false
  };

  // جلب السلة والتحقق منها
  let cart = JSON.parse(localStorage.getItem("aStoreCart")) || [];

  if (cart.length === 0) {
    alert("سلة المشتريات فارغة!");
    window.location.href = "A.store(books).html";
    return;
  }

  // حساب المجموع الفرعي للكتب
  let subTotal = 0;
  cart.forEach((item) => {
    const numericPrice = parseFloat(item.price.replace(/[^0-9.]/g, "")) || 0;
    subTotal += numericPrice * item.quantity;
  });

  // حساب الشحن بناء على إعدادات لوحة التحكم (الشحن المجاني أو السعر العادي)
  let shippingCost = settings.shippingCost;
  if (settings.freeShippingThreshold > 0 && subTotal >= settings.freeShippingThreshold) {
    shippingCost = 0;
  }

  const grandTotal = subTotal + shippingCost;

  const subTotalEl = document.getElementById("subTotalDisplay");
  const shippingEl = document.getElementById("shippingDisplay");
  const grandTotalEl = document.getElementById("grandTotalDisplay");
  const finalTotalEl = document.getElementById("finalTotalDisplay");

  if (subTotalEl) subTotalEl.textContent = subTotal;
  if (shippingEl) shippingEl.textContent = shippingCost === 0 ? "مجاني" : shippingCost;
  if (grandTotalEl) grandTotalEl.textContent = grandTotal;
  if (finalTotalEl) finalTotalEl.textContent = `${grandTotal} ج.م`;

  // تحديث أرقام وطرق الدفع حسب إعدادات الأدمن
  const instructionText = document.getElementById("instructionText");
  const paymentRadios = document.querySelectorAll('input[name="paymentMethod"]');

  // تحديث النص الافتراضي لطريقة الدفع المختارة
  updatePaymentInstructions();

  paymentRadios.forEach((radio) => {
    radio.addEventListener("change", () => {
      updatePaymentInstructions();
    });
  });

  function updatePaymentInstructions() {
    const selectedPayment = document.querySelector('input[name="paymentMethod"]:checked');
    if (!selectedPayment) return;

    if (selectedPayment.value === "vodafone") {
      if (instructionText) {
        instructionText.innerHTML = `حوّل <strong>${grandTotal} ج.م</strong> على فودافون كاش: <strong class="copy-num">${settings.vodafoneNumber}</strong> وبعدها اكتب رقم العملية (أو الرقم ال انت حولت منو كامل).`;
      }
    } else if (selectedPayment.value === "instapay") {
      if (instructionText) {
        instructionText.innerHTML = `حوّل <strong>${grandTotal} ج.م</strong> عبر إنستا باي إلى: <strong class="copy-num">${settings.instapayAddress}</strong> وبعدها اكتب رقم العملية (أو الرقم ال انت حولت منو كامل).`;
      }
    }
  }

  // عند الضغط على تأكيد وإرسال الطلب
  const checkoutForm = document.getElementById("checkoutForm");
  if (checkoutForm) {
    checkoutForm.addEventListener("submit", (e) => {
      e.preventDefault();

      const selectedPayment = document.querySelector('input[name="paymentMethod"]:checked').value;

      const newOrder = {
        orderId: "ORD-" + Math.floor(1000 + Math.random() * 9000),
        date: new Date().toLocaleDateString("ar-EG"),
        customerName: document.getElementById("fullName").value.trim(),
        phone: document.getElementById("phone").value.trim(),
        governorate: document.getElementById("governorate").value.trim(),
        address: document.getElementById("address").value.trim(),
        notes: document.getElementById("notes") ? document.getElementById("notes").value.trim() : "",
        paymentMethod: selectedPayment === "vodafone" ? "فودافون كاش" : "إنستا باي",
        transactionId: document.getElementById("transactionId").value.trim(),
        items: cart,
        subTotal: subTotal,
        shipping: shippingCost,
        totalAmount: grandTotal,
        status: "pending"
      };

      // حفظ الطلب في ذاكرة المتصفح لعرضه في لوحة الإدارة
      let allOrders = JSON.parse(localStorage.getItem("aStoreOrders")) || [];
      allOrders.push(newOrder);
      localStorage.setItem("aStoreOrders", JSON.stringify(allOrders));

      // تفريغ السلة بعد نجاح الطلب
      localStorage.removeItem("aStoreCart");

      alert(`تم تأكيد طلبك بنجاح! رقم الطلب: ${newOrder.orderId}`);
      window.location.href = "A.store(home).html";
    });
  }
});