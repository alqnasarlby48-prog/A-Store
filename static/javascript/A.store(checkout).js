document.addEventListener("DOMContentLoaded", async () => {
  const res = await fetch('/api/checkout-data'); const data = await res.json();
  if (data.cart.items.length === 0) { alert("السلة فارغة!"); window.location.href = "/books"; return; }
  document.getElementById("subTotalDisplay").textContent = data.cart.subtotal;
  document.getElementById("shippingDisplay").textContent = data.cart.shipping;
  document.getElementById("grandTotalDisplay").textContent = data.cart.subtotal + data.cart.shipping;
  document.getElementById("finalTotalDisplay").textContent = `${data.cart.subtotal + data.cart.shipping} ج.م`;
  
  document.getElementById("checkoutForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      name: document.getElementById("fullName").value.trim(), phone: document.getElementById("phone").value.trim(),
      governorate: document.getElementById("governorate").value.trim(), address: document.getElementById("address").value.trim(),
      notes: document.getElementById("notes")?.value.trim() || "", payment_method: document.querySelector('input[name="paymentMethod"]:checked').value,
      payment_ref: document.getElementById("transactionId").value.trim(), csrf: document.querySelector('meta[name="csrf-token"]').content
    };
    const req = await fetch('/checkout', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': payload.csrf }, body: JSON.stringify(payload) });
    if (req.redirected) window.location.href = req.url; else alert("حدث خطأ.");
  });
});