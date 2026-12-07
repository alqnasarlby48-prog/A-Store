document.addEventListener("DOMContentLoaded", async () => {
  const res = await fetch('/api/admin/stats'); const s = await res.json();
  document.getElementById("totalBooksCount").textContent = s.books;
  document.getElementById("newOrdersCount").textContent = s.new;
  document.getElementById("pendingPaymentsCount").textContent = s.pending;
  document.getElementById("lowStockCount").textContent = s.low;
  document.getElementById("totalRevenue").textContent = `${s.revenue} ج.م`;
});