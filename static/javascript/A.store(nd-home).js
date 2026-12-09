document.addEventListener("DOMContentLoaded", () => {
  const main = document.getElementById("main-site");
  if (main) {
    main.classList.add("show");
    main.style.opacity = "1";
  }

  const header = document.querySelector(".raya-header");
  if (header && header.dataset.activePage) {
    const pageKey = header.dataset.activePage;
    header.querySelectorAll(".center-nav a[data-nav]").forEach((link) => {
      link.classList.toggle("active", link.dataset.nav === pageKey);
    });
  }

  // حركة الهيدر العائم عند السكرول + إظهار سهم العودة للأعلى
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

  // عومان بسيط ومريح + تتبع الماوس لقسم مِن هُم؟ A STORE
  const whoStage = document.getElementById("who-float-stage");
  const whoBox = document.getElementById("who-tilt-box");

  if (whoStage && whoBox) {
    let phase = 0;
    let pointerX = 0;
    let pointerY = 0;

    function renderWhoMotion() {
      phase += 0.018;
      const driftX = Math.cos(phase * 0.8) * 5;
      const driftY = Math.sin(phase) * 6;

      const tx = (driftX + pointerX * 9).toFixed(1);
      const ty = (driftY + pointerY * 7).toFixed(1);
      const ry = (pointerX * 7).toFixed(2);
      const rx = (-pointerY * 5.5).toFixed(2);

      whoBox.style.transform = `translate3d(${tx}px, ${ty}px, 0) rotateX(${rx}deg) rotateY(${ry}deg)`;
      requestAnimationFrame(renderWhoMotion);
    }

    whoStage.addEventListener("mousemove", (e) => {
      const r = whoStage.getBoundingClientRect();
      pointerX = (e.clientX - r.left) / r.width - 0.5;
      pointerY = (e.clientY - r.top) / r.height - 0.5;
    });

    whoStage.addEventListener("mouseleave", () => {
      pointerX = 0;
      pointerY = 0;
    });

    requestAnimationFrame(renderWhoMotion);
  }

  // فتح وإغلاق القائمة الجانبية للموبايل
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

  // فتح وغلق الأسئلة الشائعة
  const faqItems = document.querySelectorAll(".faq-item");
  faqItems.forEach((item) => {
    const questionBtn = item.querySelector(".faq-question");
    if (questionBtn) {
      questionBtn.addEventListener("click", () => {
        faqItems.forEach((otherItem) => {
          if (otherItem !== item) {
            otherItem.classList.remove("active");
          }
        });
        item.classList.toggle("active");
      });
    }
  });

  // تفعيل زر المفضلة وتحديث عداد السلة
  document.querySelectorAll(".featured-books .fav-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      btn.classList.toggle("active");
    });
  });

  if (window.AStoreCart) {
    window.AStoreCart.updateAllBadges();
  }
});