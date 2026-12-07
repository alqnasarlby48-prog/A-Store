let allOrders = [];
document.addEventListener("DOMContentLoaded", async () => {
  allOrders = await (await fetch('/api/admin/orders')).json(); renderOrders();
});
function renderOrders() {
  const c = document.getElementById("adminOrdersList");
  c.innerHTML = allOrders.map(o => `
    <div class="order-row-card" onclick="location.href='/admin/orders/${o.code}'">
      <div class="order-right-info"><span class="order-code-customer">${o.code} &nbsp; ${o.name}</span><span class="order-meta-line">${o.payment_method} • ${o.payment_status}</span></div>
      <div class="order-left-info"><span class="order-price-tag">${o.total} ج.م</span><span class="order-status-tag">${o.status}</span></div>
    </div>`).join("");
}