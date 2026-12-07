const MAX = 2;
async function fetchCart() {
  const res = await fetch('/api/cart'); const data = await res.json();
  const c = document.getElementById("cartContainer"), sum = document.getElementById("cartSummary");
  if (data.items.length === 0) { c.innerHTML = `<p style="text-align:center; padding:20px;">السلة فارغة.</p>`; sum.style.display = "none"; return; }
  c.innerHTML = data.items.map((i, idx) => `
    <div class="cart-item">
      <div class="cart-item-info"><img src="${i.image||'/static/pic/logo.png'}"><div><h3>${i.title}</h3><p>${i.price} ج.م</p></div></div>
      <div class="cart-item-actions">
        <input type="number" min="1" max="${MAX}" value="${i.qty}" id="q-${idx}" class="qty-input">
        <button onclick="updateQ('${i.id}', document.getElementById('q-${idx}').value)" class="update-btn">تحديث</button>
        <button onclick="removeItem('${i.id}')" class="remove-btn">حذف</button>
      </div>
    </div>`).join("");
  document.getElementById("subTotalDisplay").textContent = data.subtotal;
  document.getElementById("shippingDisplay").textContent = data.shipping;
  document.getElementById("grandTotalDisplay").textContent = data.subtotal + data.shipping;
  sum.style.display = "block";
  document.getElementById("proceedCheckoutBtn").onclick = () => { window.location.href = "/checkout"; };
}
async function updateQ(id, q) {
  await fetch('/api/cart', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').content }, body: JSON.stringify({ action: 'set', book_id: id, qty: parseInt(q) }) });
  fetchCart();
}
async function removeItem(id) {
  await fetch('/api/cart', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').content }, body: JSON.stringify({ action: 'remove', book_id: id }) });
  fetchCart();
}
document.addEventListener("DOMContentLoaded", fetchCart);