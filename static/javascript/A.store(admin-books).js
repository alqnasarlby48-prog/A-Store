document.addEventListener("DOMContentLoaded", async () => {
  const c = document.getElementById("adminBooksContainer");
  const books = await (await fetch('/api/books')).json();
  c.innerHTML = books.map(b => `
    <div class="admin-book-card">
      <div class="book-card-details"><span class="book-card-title">${b.title}</span><span class="book-card-meta">${b.grade} • ${b.subject}</span><span class="book-card-stock">${b.price} ج.م • مخزون: ${b.stock}</span></div>
      <div style="display:flex; gap:10px;">
        <button class="edit-book-btn" onclick="location.href='/admin/books/edit/${b.id}'">تعديل</button>
        <button class="edit-book-btn" style="background:#ff4d4d; color:#fff;" onclick="del('${b.id}')">حذف</button>
      </div>
    </div>`).join("");
});
async function del(id) {
  if(!confirm("تأكيد الحذف؟")) return;
  await fetch(`/admin/books/delete/${id}`, { method: 'POST', headers: { 'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').content } }); location.reload();
}