document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("settingsForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    await fetch('/admin/settings', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').content }, body: JSON.stringify({
      store_name: document.getElementById("storeName").value, shipping: document.getElementById("shippingCost").value, free_shipping_over: document.getElementById("freeShippingThreshold").value,
      vodafone_number: document.getElementById("vodafoneNumber").value, instapay_address: document.getElementById("instapayAddress").value,
      pay_vodafone: document.getElementById("vodafoneActive").checked ? "1" : "0", pay_instapay: document.getElementById("instapayActive").checked ? "1" : "0", pay_card: document.getElementById("cardActive").checked ? "1" : "0"
    })}); alert("تم الحفظ!");
  });
});