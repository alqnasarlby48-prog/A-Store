let allBooks = [];
async function fetchBooks() {
  try {
    const response = await fetch('/api/books'); 
    allBooks = await response.json(); 
    displayBooks(allBooks);
  } catch (e) { console.error("Error:", e); }
}
function displayBooks(books) {
  const c = document.getElementById("booksContainer"); if (!c) return;
  if (books.length === 0) { c.innerHTML = `<div style="grid-column: 1/-1; text-align: center; padding: 40px;">لا توجد كتب.</div>`; return; }
  c.innerHTML = books.map(b => `
    <div class="book-card">
      <img src="${b.image_url || '/static/pic/logo.jpeg'}" loading="lazy" decoding="async" alt="${b.title}" />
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
  try {
    const csrfMeta = document.querySelector('meta[name="csrf-token"]');
    const res = await fetch('/api/cart', { 
        method: 'POST', 
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfMeta.content }, 
        body: JSON.stringify({ action: 'add', book_id: id }) 
    });
    const data = await res.json().catch(() => ({}));
    if (res.ok) {
        alert(data.message || "تمت الإضافة بنجاح!");
    } else {
        // رسالة السيرفر زي ما هي (مثلاً الحد الأقصى لعدد الكتب)
        alert(data.message || "حدث خطأ في السيرفر");
    }
  } catch (e) { alert("مشكلة في الاتصال بالسيرفر"); }
}
document.addEventListener("DOMContentLoaded", () => { 
  fetchBooks(); 
  document.getElementById("applyFilterBtn")?.addEventListener("click", applyFilters); 
});