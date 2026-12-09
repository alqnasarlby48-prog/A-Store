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

    closeBtn?.addEventListener("click", closeMenu);
    overlay.addEventListener("click", closeMenu);
  }

  // الفلترة والترتيب والترقيم (Pagination)
  const grid = document.getElementById("books-grid");
  const filterForm = document.getElementById("books-filter-form");
  const searchInput = document.getElementById("book-search-input");
  const gradeSelect = document.getElementById("filter-grade");
  const subjectSelect = document.getElementById("filter-subject");
  const teacherSelect = document.getElementById("filter-teacher");
  const sortSelect = document.getElementById("sort-books");
  const resultsCountEl = document.getElementById("results-count");
  const emptyStateEl = document.getElementById("empty-state");
  const resetFilterBtn = document.getElementById("reset-filter-btn");
  const paginationBar = document.getElementById("pagination-bar");
  const pageNumbersEl = document.getElementById("page-numbers");
  const prevPageBtn = document.getElementById("prev-page-btn");
  const nextPageBtn = document.getElementById("next-page-btn");

  const allCards = Array.from(grid?.querySelectorAll(".book-card") || []);
  const perPage = 6;
  let currentPage = 1;

  const getFilteredAndSorted = () => {
    const q = (searchInput?.value || "").trim().toLowerCase();
    const grade = gradeSelect?.value || "all";
    const subject = subjectSelect?.value || "all";
    const teacher = teacherSelect?.value || "all";
    const sort = sortSelect?.value || "featured";

    const filtered = allCards.filter((card) => {
      const title = (card.querySelector("h3 a")?.textContent || "").toLowerCase();
      const cardTeacher = (card.dataset.teacher || "").toLowerCase();
      const cardGrade = card.dataset.grade || "";
      const cardSubject = card.dataset.subject || "";

      const matchQuery = !q || title.includes(q) || cardTeacher.includes(q);
      const matchGrade = grade === "all" || cardGrade === grade;
      const matchSubject = subject === "all" || cardSubject === subject;
      const matchTeacher = teacher === "all" || card.dataset.teacher === teacher;

      return matchQuery && matchGrade && matchSubject && matchTeacher;
    });

    filtered.sort((a, b) => {
      if (sort === "price-asc") {
        return Number(a.dataset.price || 0) - Number(b.dataset.price || 0);
      }
      if (sort === "price-desc") {
        return Number(b.dataset.price || 0) - Number(a.dataset.price || 0);
      }
      return Number(a.dataset.order || 0) - Number(b.dataset.order || 0);
    });

    return filtered;
  };

  const renderCatalog = () => {
    if (!grid) return;
    const list = getFilteredAndSorted();
    const totalPages = Math.max(1, Math.ceil(list.length / perPage));
    if (currentPage > totalPages) currentPage = 1;

    const start = (currentPage - 1) * perPage;
    const visibleSet = new Set(list.slice(start, start + perPage));

    list.forEach((card) => grid.appendChild(card));
    allCards.forEach((card) => {
      card.style.display = visibleSet.has(card) ? "" : "none";
    });

    if (resultsCountEl) {
      resultsCountEl.innerHTML = `عرض <strong>${list.length}</strong> ${list.length === 1 ? "كتاب متاح" : "كتب متاحة"}`;
    }

    if (emptyStateEl) {
      emptyStateEl.style.display = list.length === 0 ? "block" : "none";
    }

    if (paginationBar) {
      paginationBar.style.display = list.length > perPage ? "flex" : "none";
    }

    if (pageNumbersEl) {
      pageNumbersEl.innerHTML = "";
      for (let p = 1; p <= totalPages; p += 1) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `page-num-btn${p === currentPage ? " active" : ""}`;
        btn.textContent = String(p);
        btn.addEventListener("click", () => {
          currentPage = p;
          renderCatalog();
          grid.scrollIntoView({ behavior: "smooth", block: "start" });
        });
        pageNumbersEl.appendChild(btn);
      }
    }

    if (prevPageBtn) prevPageBtn.disabled = currentPage <= 1;
    if (nextPageBtn) nextPageBtn.disabled = currentPage >= totalPages;
  };

  filterForm?.addEventListener("submit", (e) => {
    e.preventDefault();
    currentPage = 1;
    renderCatalog();
  });

  [searchInput, gradeSelect, subjectSelect, teacherSelect, sortSelect].forEach((el) => {
    el?.addEventListener("input", () => {
      currentPage = 1;
      renderCatalog();
    });
    el?.addEventListener("change", () => {
      currentPage = 1;
      renderCatalog();
    });
  });

  resetFilterBtn?.addEventListener("click", () => {
    if (searchInput) searchInput.value = "";
    if (gradeSelect) gradeSelect.value = "all";
    if (subjectSelect) subjectSelect.value = "all";
    if (teacherSelect) teacherSelect.value = "all";
    if (sortSelect) sortSelect.value = "featured";
    currentPage = 1;
    renderCatalog();
  });

  prevPageBtn?.addEventListener("click", () => {
    if (currentPage > 1) {
      currentPage -= 1;
      renderCatalog();
    }
  });

  nextPageBtn?.addEventListener("click", () => {
    const totalPages = Math.ceil(getFilteredAndSorted().length / perPage);
    if (currentPage < totalPages) {
      currentPage += 1;
      renderCatalog();
    }
  });

  // المفضلة وإضافة للسلة
  document.querySelectorAll(".book-card .fav-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      btn.classList.toggle("active");
    });
  });

  if (window.AStoreCart && typeof window.AStoreCart.updateAllBadges === "function") {
    window.AStoreCart.updateAllBadges();
  }

  renderCatalog();
});