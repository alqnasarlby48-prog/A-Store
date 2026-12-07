document.addEventListener("DOMContentLoaded", async () => {
  // 1. جلب بيانات السلة أول ما الصفحة تفتح عشان نعرض الإجمالي
  try {
    const res = await fetch('/api/checkout-data'); 
    const data = await res.json();
    
    if (!data.cart || data.cart.items.length === 0) { 
        alert("السلة فارغة! سيتم توجيهك للكتب."); 
        window.location.href = "/books"; 
        return; 
    }
    
    // عرض الإجماليات في الصفحة
    document.getElementById("subTotalDisplay").textContent = data.cart.subtotal;
    document.getElementById("shippingDisplay").textContent = data.cart.shipping;
    document.getElementById("grandTotalDisplay").textContent = data.cart.subtotal + data.cart.shipping;
    document.getElementById("finalTotalDisplay").textContent = `${data.cart.subtotal + data.cart.shipping} ج.م`;
  } catch (e) {
    console.error("Error fetching cart:", e);
  }
  
  // 2. التعامل مع زرار "تأكيد وإرسال الطلب"
  document.getElementById("checkoutForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    
    const submitBtn = document.getElementById("submitOrderBtn"); // تأكد إن الزرار في الـ HTML اسمه كده
    submitBtn.disabled = true;
    submitBtn.textContent = "جاري إرسال الطلب...";

    try {
        // تجميع البيانات من الفورم
        const payload = {
          name: document.getElementById("fullName").value.trim(), 
          phone: document.getElementById("phone").value.trim(),
          governorate: document.getElementById("governorate").value.trim(), 
          address: document.getElementById("address").value.trim(),
          notes: document.getElementById("notes")?.value.trim() || "", 
          payment_method: document.querySelector('input[name="paymentMethod"]:checked').value,
          payment_ref: document.getElementById("transactionId").value.trim(), 
          csrf: document.querySelector('meta[name="csrf-token"]').content
        };
        
        // إرسال البيانات للسيرفر
        const req = await fetch('/checkout', { 
            method: 'POST', 
            headers: { 
                'Content-Type': 'application/json', 
                'X-CSRFToken': payload.csrf 
            }, 
            body: JSON.stringify(payload) 
        });
        
        // قراءة رد السيرفر (الكود اللي إنت لزقته)
        const resData = await req.json();
        
        if (req.ok && resData.status === "success") {
            // بنحوله لصفحة النجاح
            window.location.href = resData.url; 
        } else {
            alert("حدث خطأ: " + (resData.message || "تأكد من البيانات."));
            submitBtn.disabled = false;
            submitBtn.textContent = "تأكيد وإرسال الطلب";
        }
    } catch (error) {
        console.error("Fetch error:", error);
        alert("فشل الاتصال بالسيرفر. تأكد من الإنترنت.");
        submitBtn.disabled = false;
        submitBtn.textContent = "تأكيد وإرسال الطلب";
    }
  });
});