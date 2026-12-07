window.addEventListener("DOMContentLoaded", () => {
  const book = document.getElementById("book");
  const intro = document.getElementById("book-intro");
  const main = document.getElementById("main-site");

  if (sessionStorage.getItem("visited")) {
    intro.style.display = "none";
    main.classList.add("show");
  } else {
    sessionStorage.setItem("visited", "true");
    setTimeout(() => { book.classList.add("open"); }, 500);
    setTimeout(() => {
      intro.classList.add("hide");
      main.classList.add("show");
    }, 3000);
  }
});