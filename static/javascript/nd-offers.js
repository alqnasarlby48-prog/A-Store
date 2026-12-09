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

  const jumpSearchBtn = document.getElementById("jump-to-search");
  const searchInput = document.getElementById("book-search-input");
  if (jumpSearchBtn && searchInput) {
    jumpSearchBtn.addEventListener("click", () => {
      searchInput.scrollIntoView({ behavior: "smooth", block: "center" });
      setTimeout(() => searchInput.focus(), 300);
    });
  }

  // الفلترة والبحث والترتيب والترقيم
  const filterForm = document.getElementById("books-filter-form");
  const gradeSelect = document.getElementById("filter-grade");
  const subjectSelect = document.getElementById("filter-subject");
  const teacherSelect = document.getElementById("filter-teacher");
  const sortSelect = document.getElementById("sort-books");
  const discPills = Array.from(document.querySelectorAll(".disc-pill"));
  const booksGrid = document.getElementById("books-grid");
  const allCards = Array.from(document.querySelectorAll(".book-card"));
  const resultsCountEl = document.getElementById("results-count");
  const emptyStateEl = document.getElementById("empty-state");
  const resetFilterBtn = document.getElementById("reset-filter-btn");
  const paginationBar = document.getElementById("pagination-bar");
  const pageNumbersEl = document.getElementById("page-numbers");
  const prevPageBtn = document.getElementById("prev-page-btn");
  const nextPageBtn = document.getElementById("next-page-btn");

  const booksPerPage = 6;
  let currentPage = 1;
  let minDiscount = 0;

  function normalizeArabic(text) {
    return (text || "")
      .toLowerCase()
      .replace(/[أإآ]/g, "ا")
      .replace(/ى/g, "ي")
      .replace(/ة/g, "ه")
      .replace(/[\u064B-\u065F]/g, "")
      .replace(/\s+/g, " ")
      .trim();
  }

  discPills.forEach((pill) => {
    pill.addEventListener("click", () => {
      discPills.forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      minDiscount = Number(pill.dataset.minDiscount || 0);
      currentPage = 1;
      renderOffers();
    });
  });

  function getFilteredAndSortedOffers() {
    const query = normalizeArabic(searchInput ? searchInput.value : "");
    const grade = gradeSelect ? gradeSelect.value : "all";
    const subject = subjectSelect ? subjectSelect.value : "all";
    const teacher = teacherSelect ? teacherSelect.value : "all";
    const sortBy = sortSelect ? sortSelect.value : "discount-desc";

    const filtered = allCards.filter((card) => {
      const discountVal = Number(card.dataset.discount || 0);
      if (discountVal <= 0) return false;

      const titleText = normalizeArabic(card.querySelector("h3")?.textContent || "");
      const teacherText = normalizeArabic(card.dataset.teacher || "");
      const subjectText = normalizeArabic(
        card.querySelector(".book-subject-tag")?.textContent || "",
      );
      const cardAllText = `${titleText} ${teacherText} ${subjectText}`;

      const selectedTeacherNorm = normalizeArabic(teacher);
      const matchesQuery = !query || cardAllText.includes(query);
      const matchesGrade = grade === "all" || card.dataset.grade === grade;
      const matchesSubject = subject === "all" || card.dataset.subject === subject;
      const matchesTeacher =
        teacher === "all" ||
        card.dataset.teacher === teacher ||
        teacherText.includes(selectedTeacherNorm);
      const matchesDiscount = discountVal >= minDiscount;

      return (
        matchesQuery &&
        matchesGrade &&
        matchesSubject &&
        matchesTeacher &&
        matchesDiscount
      );
    });

    filtered.sort((a, b) => {
      const priceA = Number(a.dataset.price || 0);
      const priceB = Number(b.dataset.price || 0);
      const discA = Number(a.dataset.discount || 0);
      const discB = Number(b.dataset.discount || 0);
      const orderA = Number(a.dataset.order || 0);
      const orderB = Number(b.dataset.order || 0);

      if (sortBy === "discount-desc") return discB - discA;
      if (sortBy === "price-asc") return priceA - priceB;
      if (sortBy === "price-desc") return priceB - priceA;
      return orderA - orderB;
    });

    return filtered;
  }

  function renderOffers() {
    if (!booksGrid) return;
    const matchedCards = getFilteredAndSortedOffers();
    const totalMatched = matchedCards.length;
    const totalPages = Math.max(1, Math.ceil(totalMatched / booksPerPage));

    if (currentPage > totalPages) currentPage = totalPages;

    matchedCards.forEach((card) => booksGrid.appendChild(card));
    allCards.forEach((card) => {
      card.style.display = "none";
    });

    const startIndex = (currentPage - 1) * booksPerPage;
    matchedCards.slice(startIndex, startIndex + booksPerPage).forEach((card) => {
      card.style.display = "flex";
    });

    if (resultsCountEl) {
      resultsCountEl.innerHTML = `عرض <strong>${totalMatched}</strong> ${
        totalMatched === 1 ? "عرض متاح" : "عروض متاحة"
      }`;
    }

    if (emptyStateEl) {
      emptyStateEl.style.display = totalMatched === 0 ? "block" : "none";
    }

    if (paginationBar) {
      paginationBar.style.display = totalMatched > booksPerPage ? "flex" : "none";
    }

    if (pageNumbersEl) {
      pageNumbersEl.innerHTML = "";
      for (let i = 1; i <= totalPages; i++) {
        const pageBtn = document.createElement("button");
        pageBtn.type = "button";
        pageBtn.className = `page-num-btn ${i === currentPage ? "active" : ""}`;
        pageBtn.textContent = String(i);
        pageBtn.addEventListener("click", () => {
          currentPage = i;
          renderOffers();
          booksGrid.scrollIntoView({ behavior: "smooth", block: "start" });
        });
        pageNumbersEl.appendChild(pageBtn);
      }
    }

    if (prevPageBtn) prevPageBtn.disabled = currentPage <= 1;
    if (nextPageBtn) nextPageBtn.disabled = currentPage >= totalPages;
  }

  if (filterForm) {
    filterForm.addEventListener("submit", (e) => {
      e.preventDefault();
      currentPage = 1;
      renderOffers();
    });
  }

  [searchInput, gradeSelect, subjectSelect, teacherSelect, sortSelect].forEach((el) => {
    if (!el) return;
    el.addEventListener("input", () => {
      currentPage = 1;
      renderOffers();
    });
    el.addEventListener("change", () => {
      currentPage = 1;
      renderOffers();
    });
  });

  if (prevPageBtn) {
    prevPageBtn.addEventListener("click", () => {
      if (currentPage > 1) {
        currentPage--;
        renderOffers();
        booksGrid.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
  }

  if (nextPageBtn) {
    nextPageBtn.addEventListener("click", () => {
      const totalPages = Math.ceil(
        getFilteredAndSortedOffers().length / booksPerPage,
      );
      if (currentPage < totalPages) {
        currentPage++;
        renderOffers();
        booksGrid.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
  }

  if (resetFilterBtn) {
    resetFilterBtn.addEventListener("click", () => {
      if (searchInput) searchInput.value = "";
      if (gradeSelect) gradeSelect.value = "all";
      if (subjectSelect) subjectSelect.value = "all";
      if (teacherSelect) teacherSelect.value = "all";
      if (sortSelect) sortSelect.value = "discount-desc";
      minDiscount = 0;
      discPills.forEach((p, idx) => p.classList.toggle("active", idx === 0));
      currentPage = 1;
      renderOffers();
    });
  }

  // المفضلة وإضافة للسلة
  document.querySelectorAll(".fav-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      btn.classList.toggle("active");
    });
  });

  if (window.AStoreCart && typeof window.AStoreCart.updateAllBadges === "function") {
    window.AStoreCart.updateAllBadges();
  }

  renderOffers();
});