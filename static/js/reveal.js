// One fade-up as each tile scrolls in. Content is visible by default: only what starts below the
// screen is hidden, and only once an observer exists to show it again.
if ("IntersectionObserver" in window && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
  const observer = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.remove("reveal-wait");
      observer.unobserve(entry.target);
    }
  }, { rootMargin: "0px 0px -80px 0px" });

  for (const element of document.querySelectorAll("[data-reveal]")) {
    if (element.getBoundingClientRect().top < innerHeight) continue;
    element.classList.add("reveal-wait");
    observer.observe(element);
  }
}
