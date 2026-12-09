document.addEventListener("DOMContentLoaded", () => {
  const header = document.querySelector(".raya-header");
  const scrollTopBtn = document.getElementById("scroll-top-btn");
  let scrollTicking = false;

  const handleScroll = () => {
    const y = window.scrollY;
    if (header) {
      header.classList.toggle("scrolled", y > 20);
    }
    if (scrollTopBtn) {
      scrollTopBtn.hidden = y < 220;
    }
    scrollTicking = false;
  };

  window.addEventListener(
    "scroll",
    () => {
      if (!scrollTicking) {
        window.requestAnimationFrame(handleScroll);
        scrollTicking = true;
      }
    },
    { passive: true },
  );
  handleScroll();

  scrollTopBtn?.addEventListener("click", () => {
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  // تبديل الوضع الداكن والفاتح
  const themeBtn = document.getElementById("theme-toggle-btn");
  themeBtn?.addEventListener("click", () => {
    const isLight = document.documentElement.classList.toggle("light-theme");
    try {
      localStorage.setItem("astore_theme_v1", isLight ? "light" : "dark");
    } catch {}
  });

  // زرار الجرس وقائمة الإشعارات
  const notifBtn = document.getElementById("notif-toggle-btn");
  const notifDropdown = document.getElementById("notif-dropdown");
  const notifBadge = document.getElementById("notif-badge-count");
  const markAllReadBtn = document.getElementById("mark-all-read-btn");

  const syncNotifBadge = () => {
    if (!notifBadge) return;
    const unreadCount = document.querySelectorAll("#notif-list .notif-item.unread").length;
    notifBadge.textContent = String(unreadCount);
    notifBadge.classList.toggle("hidden-badge", unreadCount === 0);
  };
  syncNotifBadge();

  notifBtn?.addEventListener("click", (e) => {
    e.stopPropagation();
    if (!notifDropdown) return;
    const willOpen = notifDropdown.hidden;
    notifDropdown.hidden = !willOpen;
    notifBtn.setAttribute("aria-expanded", String(willOpen));
  });

  markAllReadBtn?.addEventListener("click", () => {
    document.querySelectorAll("#notif-list .notif-item.unread").forEach((item) => {
      item.classList.remove("unread");
    });
    syncNotifBadge();
  });

  document.addEventListener("click", (e) => {
    if (notifDropdown && !notifDropdown.hidden && !e.target.closest(".notif-wrap")) {
      notifDropdown.hidden = true;
      notifBtn?.setAttribute("aria-expanded", "false");
    }
  });

  // القائمة الجانبية للموبايل
  const menuBtn = document.getElementById("menu-toggle-btn");
  const closeBtn = document.getElementById("close-sidebar-btn");
  const sidebar = document.getElementById("mobile-sidebar");
  const overlay = document.getElementById("sidebar-overlay");

  if (menuBtn && sidebar && overlay) {
    menuBtn.addEventListener("click", () => {
      sidebar.classList.add("active");
      overlay.classList.add("active");
    });

    const closeMenu = () => {
      sidebar.classList.remove("active");
      overlay.classList.remove("active");
    };

    if (closeBtn) closeBtn.addEventListener("click", closeMenu);
    overlay.addEventListener("click", closeMenu);
  }

  // نموذج إرسال رسالة واتساب
  const form = document.getElementById("whatsapp-contact-form");
  if (form) {
    form.addEventListener("submit", (e) => {
      e.preventDefault();

      const name = document.getElementById("sender-name")?.value.trim() || "";
      const phone = document.getElementById("sender-phone")?.value.trim() || "";
      const topic = document.getElementById("message-topic")?.value.trim() || "";
      const body = document.getElementById("message-body")?.value.trim() || "";

      const lines = [
        "السلام عليكم، تواصل من موقع A Store:",
        `الاسم: ${name}`,
      ];

      if (phone) lines.push(`رقم الهاتف: ${phone}`);
      if (topic) lines.push(`الموضوع: ${topic}`);
      if (body) lines.push(`الرسالة: ${body}`);

      const encodedText = encodeURIComponent(lines.join("\n"));
      const waPhone = (form.getAttribute("data-wa") || "").replace(/\D/g, "");
      const channel = form.getAttribute("data-channel") || "";
      const waUrl = waPhone
        ? `https://wa.me/${waPhone}?text=${encodedText}`
        : channel || `https://wa.me/?text=${encodedText}`;

      window.open(waUrl, "_blank", "noopener,noreferrer");
    });
  }

  if (window.AStoreCart && typeof window.AStoreCart.updateAllBadges === "function") {
    window.AStoreCart.updateAllBadges();
  }
});