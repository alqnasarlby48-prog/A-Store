//بص ي عم الحاج انا فصلت الجافا اسكربت علشان متتلغبطش وخليت الكتاب يظهر مره واحده بس
//علشان مش كل م المستخدم يدخل علي الرئيسيه انميشن الكتاب ميعدش يكرر ويكون مذعج
window.addEventListener("DOMContentLoaded", () => {
  const book = document.getElementById("book");
  const intro = document.getElementById("book-intro");
  const main = document.getElementById("main-site");

  //هنا الكود بيتأكد هل ديو اول مره للمستخدم ولا لاء
  if (sessionStorage.getItem("visited")) {
    // لو زايره قبل كده نخفي الأنيميشن 
    intro.style.display = "none";
    main.classList.add("show");
  } else {
    // لو أول مرة نسجل إنه زاره ونشغل الأنيميشن
    sessionStorage.setItem("visited", "true");

    setTimeout(() => {
      book.classList.add("open");
    }, 500);

    setTimeout(() => {
      intro.classList.add("hide");
      main.classList.add("show");
    }, 3000);
  }
});

//اهم حاجه متعدلش علي حاجه