document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("bookForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const submitBtn = e.target.querySelector('button[type="submit"]');
    submitBtn.disabled = true; submitBtn.textContent = "جاري الحفظ...";

    const fd = new FormData();
    ["title", "teacher", "grade", "subject", "price", "stock", "description"].forEach(k => {
      const input = document.getElementById(`book${k.charAt(0).toUpperCase() + k.slice(1)}`);
      if (input) fd.append(k, input.value);
    });
    
    fd.append("featured", document.getElementById("bookFeatured").checked ? "1" : "0");
    const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
    fd.append("csrf", csrfToken);
    const file = document.getElementById("bookImageFile").files[0]; 
    
    async function processAndSave(imageFile) {
        if (imageFile) {
            const reader = new FileReader();
            reader.onload = (event) => {
                const img = new Image();
                img.onload = async () => {
                    const canvas = document.createElement('canvas');
                    const MAX_WIDTH = 400; 
                    const scaleSize = MAX_WIDTH / img.width;
                    canvas.width = MAX_WIDTH; canvas.height = img.height * scaleSize;
                    const ctx = canvas.getContext('2d');
                    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
                    canvas.toBlob(async (blob) => {
                        fd.append("image", blob, "compressed.jpg");
                        await sendData(fd, csrfToken, submitBtn);
                    }, 'image/jpeg', 0.7); 
                };
                img.src = event.target.result;
            };
            reader.readAsDataURL(imageFile);
        } else { await sendData(fd, csrfToken, submitBtn); }
    }

    async function sendData(formData, token, btn) {
        const url = window.location.pathname.includes('/edit/') ? window.location.pathname : '/admin/books/new';
        try {
            const res = await fetch(url, { method: 'POST', body: formData, headers: { 'X-CSRFToken': token } });
            if (res.ok) { alert("تم حفظ الكتاب بنجاح!"); window.location.href = "/admin/books"; } 
            else { alert("حدث خطأ."); btn.disabled = false; btn.textContent = "حفظ"; }
        } catch (error) { alert("فشل الاتصال."); btn.disabled = false; btn.textContent = "حفظ"; }
    }
    processAndSave(file);
  });
});