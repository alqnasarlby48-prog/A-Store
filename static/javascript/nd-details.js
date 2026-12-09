document.addEventListener("DOMContentLoaded", () => {
  // الهيدر والمظهر والإشعارات والقائمة والسهم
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

  const themeBtn = document.getElementById("theme-toggle-btn");
  themeBtn?.addEventListener("click", () => {
    const isLight = document.documentElement.classList.toggle("light-theme");
    try {
      localStorage.setItem("astore_theme_v1", isLight ? "light" : "dark");
    } catch {}
  });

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

  // 1. القائمة الجانبية للموبايل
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

  // 2. بيانات الكتب الموحدة (محمود رضوان = إنجلشاوي) بدون عدد الصفحات
  const booksCatalog = [
    {
      id: "1",
      title: "كتاب التاريخ - الصف الثاني الثانوي",
      grade: "تانية ثانوي",
      subject: "التاريخ",
      teacher: "مستر أحمد عادل",
      price: 265,
      rating: 4.8,
      reviews: 42,
      copies: 18,
      edition: "2026",
      type: "شرح وتدريبات",
      img: "pic/books/book-cover.jpeg",
      description:
        "كتاب شامل لمنهج التاريخ للصف الثاني الثانوي بأسلوب منظم وخرائط ومقارنات تساعدك على الفهم السريع وحل الأسئلة المتنوعة."
    },
    {
      id: "2",
      title: "كتاب اللغة العربية - الثانوية العامة",
      grade: "ثالثة ثانوي / بكالوريا",
      subject: "اللغة العربية",
      teacher: "مستر محمد صلاح",
      price: 290,
      rating: 5.0,
      reviews: 89,
      copies: 35,
      edition: "2026",
      type: "كتاب معتمد",
      img: "pic/books/book-cover.jpeg",
      description:
        "إصدار متكامل يغطي فروع اللغة العربية للثانوية العامة مع تدريبات تطبيقية مكثفة ونماذج امتحانات بنظام حديث."
    },
    {
      id: "3",
      title: "ملازم اللغة الإنجليزية - الصف الأول الثانوي",
      grade: "أولى ثانوي",
      subject: "اللغة الإنجليزية",
      teacher: "إنجلشاوي (محمود رضوان)",
      price: 220,
      rating: 4.5,
      reviews: 31,
      copies: 24,
      edition: "2026",
      type: "ملازم وتمارين",
      img: "pic/books/book-cover.jpeg",
      description:
        "ملازم اللغة الإنجليزية للصف الأول الثانوي من إعداد محمود رضوان (إنجلشاوي) لتأسيس القواعد والمفردات والترجمة خطوة بخطوة."
    },
    {
      id: "4",
      title: "كتاب الشرح والتدريبات - الصف الثالث الثانوي",
      grade: "ثالثة ثانوي / بكالوريا",
      subject: "اللغة الإنجليزية",
      teacher: "إنجلشاوي (محمود رضوان)",
      price: 275,
      rating: 4.7,
      reviews: 64,
      copies: 15,
      edition: "2026",
      type: "شرح ومراجعة",
      img: "pic/books/book-cover.jpeg",
      description:
        "كتاب شرح وتدريبات متكامل من محمود رضوان (إنجلشاوي) يركز على نقاط الامتحانات والمهارات اللغوية للثانوية العامة."
    },
    {
      id: "5",
      title: "كتاب النحو والبلاغة - الصف الثاني الثانوي",
      grade: "تانية ثانوي",
      subject: "اللغة العربية",
      teacher: "مستر محمد صلاح",
      price: 240,
      rating: 4.4,
      reviews: 27,
      copies: 21,
      edition: "2026",
      type: "شرح وتدريبات",
      img: "pic/books/book-cover.jpeg",
      description:
        "شرح مبسط لقواعد النحو والبلاغة للصف الثاني الثانوي مع تدريبات متدرجة من السهل إلى مستويات التفكير العليا."
    },
    {
      id: "6",
      title: "كتاب التاريخ والحضارة - الصف الأول الثانوي",
      grade: "أولى ثانوي",
      subject: "التاريخ",
      teacher: "مستر أحمد عادل",
      price: 210,
      rating: 4.6,
      reviews: 19,
      copies: 29,
      edition: "2026",
      type: "كتاب معتمد",
      img: "pic/books/book-cover.jpeg",
      description:
        "محتوى منظم لمادة التاريخ للصف الأول الثانوي يربط الأحداث التاريخية بالصور والملخصات المركزة."
    },
    {
      id: "7",
      title: "كتاب المنهج والمهارات - الثانوية العامة",
      grade: "ثالثة ثانوي / بكالوريا",
      subject: "اللغة الإنجليزية",
      teacher: "إنجلشاوي (محمود رضوان)",
      price: 310,
      rating: 4.9,
      reviews: 53,
      copies: 12,
      edition: "2026",
      type: "منهج ومهارات",
      img: "pic/books/book-cover.jpeg",
      description:
        "مرجع متكامل من محمود رضوان (إنجلشاوي) يجمع بين شرح المنهج وتدريبات القطع والمقال والمهارات للثانوية العامة."
    },
    {
      id: "8",
      title: "كتاب المراجعة والأسئلة - الصف الثاني الثانوي",
      grade: "تانية ثانوي",
      subject: "اللغة الإنجليزية",
      teacher: "إنجلشاوي (محمود رضوان)",
      price: 250,
      rating: 4.3,
      reviews: 16,
      copies: 20,
      edition: "2026",
      type: "مراجعة وأسئلة",
      img: "pic/books/book-cover.jpeg",
      description:
        "بنك أسئلة ومراجعة من محمود رضوان (إنجلشاوي) للصف الثاني الثانوي لتثبيت المعلومات قبل الاختبارات."
    }
  ];

  // قراءة رقم الكتاب من الرابط مثل: A.store(book-details).html?id=2
  const params = new URLSearchParams(window.location.search);
  const bookId = params.get("id");
  const book = booksCatalog.find((item) => item.id === bookId) || booksCatalog[0];

  document.title = `A Store | ${book.title}`;

  const setText = (id, value) => {
    const el = document.getElementById(id);
    if (el) el.textContent = value;
  };

  setText("breadcrumb-title", book.title);
  setText("detail-grade", book.grade);
  setText("detail-subject", book.subject);
  setText("detail-title", book.title);
  setText("detail-description", book.description);
  setText("detail-price", `${book.price} ج.م`);
  setText("detail-copies", `${book.copies} نسخة متوفرة`);
  setText("detail-edition", book.edition);
  setText("detail-type", book.type);
  setText("detail-stock-count", `${book.copies} نسخة`);
  setText("detail-rating-text", `${book.rating} (${book.reviews} تقييم)`);

  const detailImg = document.getElementById("detail-img");
  if (detailImg) {
    detailImg.src = book.img;
    detailImg.alt = book.title;
  }

  const detailTeacher = document.getElementById("detail-teacher");
  if (detailTeacher) {
    detailTeacher.textContent = `المدرس: ${book.teacher}`;
  }

  // رسم النجوم بـ SVG ثابت بدون مربعات
  const starsContainer = document.getElementById("detail-stars");
  if (starsContainer) {
    const fullStars = Math.floor(book.rating);
    const starSvg = `<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" style="display:inline-block;vertical-align:middle;"><polygon points="12 2.5 15.05 8.68 21.87 9.67 16.93 14.48 18.1 21.26 12 18.06 5.9 21.26 7.07 14.48 2.13 9.67 8.95 8.68 12 2.5" fill="currentColor" stroke="currentColor"/></svg>`;
    starsContainer.innerHTML = Array.from({ length: 5 }, (_, idx) => {
      const active = idx < fullStars;
      return `<span style="color:${active ? "#fbbf24" : "#475569"};margin-left:2px;">${starSvg}</span>`;
    }).join("");
  }

  // تحديث عداد السلة عند فتح الصفحة
  if (window.AStoreCart) {
    window.AStoreCart.updateAllBadges();
  }

  // التحكم في الكمية وإضافة للسلة والمفضلة
  let qty = 1;
  const qtyValueEl = document.getElementById("qty-value");
  const qtyPlus = document.getElementById("qty-plus");
  const qtyMinus = document.getElementById("qty-minus");

  if (qtyPlus && qtyValueEl) {
    qtyPlus.addEventListener("click", () => {
      if (qty < book.copies) {
        qty++;
        qtyValueEl.textContent = String(qty);
      }
    });
  }

  if (qtyMinus && qtyValueEl) {
    qtyMinus.addEventListener("click", () => {
      if (qty > 1) {
        qty--;
        qtyValueEl.textContent = String(qty);
      }
    });
  }

  const addBtn = document.getElementById("detail-add-btn");
  if (addBtn) {
    addBtn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopImmediatePropagation();

      if (window.AStoreCart) {
        window.AStoreCart.addToCart({
          id: `book-${book.id}`,
          title: book.title,
          teacher: book.teacher,
          subject: book.subject,
          price: book.price,
          image: book.img,
          qty,
        });
      }

      if (!addBtn.dataset.originalHtml) {
        addBtn.dataset.originalHtml = addBtn.innerHTML;
      }
      addBtn.classList.add("added");
      addBtn.textContent = `✓ تمت إضافة (${qty}) للسلة`;

      clearTimeout(addBtn._addTimer);
      addBtn._addTimer = setTimeout(() => {
        addBtn.classList.remove("added");
        addBtn.innerHTML = addBtn.dataset.originalHtml;
      }, 1300);
    });
  }

  const favBtn = document.getElementById("detail-fav-btn");
  if (favBtn) {
    favBtn.addEventListener("click", () => {
      favBtn.classList.toggle("active");
    });
  }
});