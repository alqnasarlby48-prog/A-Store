document.addEventListener("DOMContentLoaded", async () => {
  const code = decodeURIComponent(window.location.pathname.split("/").filter(Boolean).pop());
  const customerBox = document.getElementById("customerInfoBox");
  const itemsBox = document.getElementById("orderItemsBox");
  const summaryBox = document.getElementById("orderSummaryBox");

  // بنجيب تفاصيل الطلب من السيرفر (كانت الصفحة فاضية لأن مفيش API وكان مفيش بيانات بتتحفظ)
  try {
    const res = await fetch("/api/admin/orders/" + encodeURIComponent(code));
    const o = await res.json();
    if (!res.ok) throw new Error(o.message || "error");

    document.getElementById("orderTitle").textContent = "تفاصيل الطلب " + o.code;

    const rows = [
      ["الاسم", o.name],
      ["الموبايل", o.phone],
      ["المحافظة", o.governorate],
      ["العنوان", o.address],
      ["ملاحظات", o.notes || "-"],
      ["طريقة الدفع", o.payment_method],
      ["رقم العملية", o.payment_ref || "-"],
      ["وقت الطلب", o.created_at_text || "-"]
    ];
    customerBox.innerHTML = rows
      .map(([k, v]) => `<div class="order-info-row"><span>${k}</span><strong>${v || "-"}</strong></div>`)
      .join("");

    const items = o.items || [];
    itemsBox.innerHTML = items.length
      ? items.map(it => `<div class="order-item-line"><span>${it.title}${it.teacher ? ` <small>(${it.teacher})</small>` : ""}</span><span>${it.qty} × ${it.price} ج.م</span></div>`).join("")
      : "<span>مفيش تفاصيل كتب محفوظة للطلب ده.</span>";

    summaryBox.innerHTML = `
      <div class="order-info-row"><span>المجموع</span><strong>${o.subtotal} ج.م</strong></div>
      <div class="order-info-row"><span>الشحن</span><strong>${o.shipping} ج.م</strong></div>
      <div class="order-info-row"><span>الإجمالي</span><strong>${o.total} ج.م</strong></div>
      <div class="order-info-row"><span>حالة الطلب</span><strong>${o.status}</strong></div>
      <div class="order-info-row"><span>حالة الدفع</span><strong>${o.payment_status}</strong></div>`;

    const statusSelect = document.getElementById("orderStatusSelect");
    const paySelect = document.getElementById("paymentStatusSelect");
    if (statusSelect && o.status) statusSelect.value = o.status;
    if (paySelect && o.payment_status) paySelect.value = o.payment_status;
  } catch (e) {
    customerBox.innerHTML = "مش قادر أجيب تفاصيل الطلب. حدّث الصفحة.";
  }

  document.getElementById("updateStatusForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const res = await fetch(window.location.pathname, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": document.querySelector('meta[name="csrf-token"]').content },
      body: JSON.stringify({
        status: document.getElementById("orderStatusSelect").value,
        payment_status: document.getElementById("paymentStatusSelect").value
      })
    });
    if (!res.ok) { alert("حصلت مشكلة في التحديث."); return; }
    alert("تم التحديث!");
    window.location.href = "/admin/orders";
  });
});