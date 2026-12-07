document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("updateStatusForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    await fetch(window.location.pathname, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').content }, body: JSON.stringify({ status: document.getElementById("orderStatusSelect").value, payment_status: document.getElementById("paymentStatusSelect").value }) });
    alert("تم التحديث!"); window.location.href = "/admin/orders";
  });
});