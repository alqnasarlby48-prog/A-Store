document.addEventListener("DOMContentLoaded", fetchCart);

async function fetchCart() {
    const cartContainer = document.getElementById("cartContainer");
    const cartSummary = document.getElementById("cartSummary");
    try {
        const res = await fetch('/api/cart');
        const data = await res.json();
        if (data.items.length === 0) {
            cartContainer.innerHTML = `<p style="text-align: center; color: #b0bec5; padding: 20px;">سلة المشتريات فارغة حالياً.</p>`;
            if(cartSummary) cartSummary.style.display = "none";
            return;
        }
        cartContainer.innerHTML = data.items.map((item, index) => `
            <div class="cart-item">
                <div class="cart-item-info">
                    <img src="${item.image_url || '/static/pic/logo.jpeg'}" loading="lazy" decoding="async" alt="صورة" style="width: 60px; height: 80px; object-fit: cover; border-radius: 8px;">
                    <div>
                        <h3>${item.title}</h3>
                        <p style="color: #00e5ff; font-weight: bold;">${item.price} ج.م</p>
                    </div>
                </div>
                <div class="cart-item-actions">
                    <input type="number" min="1" value="${item.qty}" id="qty-${index}" style="width: 50px; padding: 5px; text-align:center; background:#0d1117; color:#fff; border:1px solid #334155; border-radius:5px;">
                    <button onclick="updateQty('${item.id}', document.getElementById('qty-${index}').value)" style="padding: 6px 12px; background: #00bcd4; border: none; border-radius: 5px; cursor:pointer; font-weight:bold;">تحديث</button>
                    <button onclick="removeItem('${item.id}')" style="padding: 6px 12px; background: #ff4d4d; border: none; border-radius: 5px; cursor:pointer; color: white;">حذف</button>
                </div>
            </div>`).join("");

        if(cartSummary) {
            cartSummary.style.display = "block";
            document.getElementById("subTotalDisplay").textContent = data.subtotal;
            document.getElementById("shippingDisplay").textContent = data.shipping;
            document.getElementById("grandTotalDisplay").textContent = data.subtotal + data.shipping;
        }
    } catch (e) {
        cartContainer.innerHTML = `<p style="color: red; text-align: center;">حدث خطأ أثناء تحميل السلة.</p>`;
    }
}

async function removeItem(id) {
    const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
    const res = await fetch('/api/cart', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken }, body: JSON.stringify({ action: 'remove', book_id: id }) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) alert(data.message || "مش قادر أحذف الكتاب. جرب تاني.");
    fetchCart();
}

async function updateQty(id, qty) {
    const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
    const res = await fetch('/api/cart', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken }, body: JSON.stringify({ action: 'set', book_id: id, qty: parseInt(qty) }) });
    const data = await res.json().catch(() => ({}));
    // لو الكمية عدّت الحد الأقصى، السيرفر بيرفض وبيقول السبب — بنعرضه زي ما هو
    if (!res.ok) alert(data.message || "مش قادر أعدّل الكمية. جرب تاني.");
    fetchCart();
}

// زرار "إتمام الطلب" — كان مش متوصل بأي حاجة فمكانه مايعملش
document.addEventListener("DOMContentLoaded", () => {
  const proceedBtn = document.getElementById("proceedCheckoutBtn");
  if (!proceedBtn) return;
  proceedBtn.addEventListener("click", () => {
    window.location.href = "/checkout";
  });
});