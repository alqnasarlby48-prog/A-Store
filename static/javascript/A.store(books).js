let allBooks = [];
async function fetchBooks() {
  const response = await fetch('/api/books'); allBooks = await response.json(); displayBooks(allBooks);
}
function displayBooks(books) {
  const c = document.getElementById("booksContainer"); if (!c) return;
  if (books.length === 0) { c.innerHTML = `<div style="grid-column: 1/-1; text-align: center; padding: 40px;">لا توجد كتب.</div>`; return; }
  c.innerHTML = books.map(b => `
    <div class="book-card">
      <img src="${b.image || '/static/pic/logo.png'}" />
      <h3>${b.title}</h3><p>المدرس: ${b.teacher}</p><p class="price">${b.price} ج.م</p>
      <button onclick="addToCart('${b.id}')"><i class="fa-solid fa-cart-shopping"></i> أضف للسلة</button>
    </div>`).join("");
}
function applyFilters() {
  const s = document.getElementById("searchInput").value.toLowerCase().trim();
  const g = document.getElementById("gradeFilter").value, sub = document.getElementById("subjectFilter").value, t = document.getElementById("teacherFilter").value;
  displayBooks(allBooks.filter(b => ((b.title||"").toLowerCase().includes(s) || (b.teacher||"").toLowerCase().includes(s)) && (g==="all"||b.grade===g) && (sub==="all"||b.subject===sub) && (t==="all"||b.teacher===t)));
}
async function addToCart(id) {
  const res = await fetch('/api/cart', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').content }, body: JSON.stringify({ action: 'add', book_id: id }) });
  alert((await res.json()).message);
}
document.addEventListener("DOMContentLoaded", () => { fetchBooks(); document.getElementById("applyFilterBtn")?.addEventListener("click", applyFilters); });