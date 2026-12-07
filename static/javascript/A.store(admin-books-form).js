document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("bookForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData();
    ["title","teacher","grade","subject","price","stock","description"].forEach(k => fd.append(k, document.getElementById(`book${k.charAt(0).toUpperCase()+k.slice(1)}`).value));
    fd.append("featured", document.getElementById("bookFeatured").checked ? "1" : "0");
    fd.append("csrf", document.querySelector('meta[name="csrf-token"]').content);
    const img = document.getElementById("bookImageFile").files[0]; if (img) fd.append("image", img);
    const url = window.location.pathname.includes('/edit/') ? window.location.pathname : '/admin/books/new';
    const res = await fetch(url, { method: 'POST', body: fd, headers: { 'X-CSRFToken': fd.get("csrf") } });
    if (res.redirected) { alert("تم الحفظ!"); window.location.href = "/admin/books"; }
  });
});