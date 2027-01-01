// Says that a search is under way. The length of the wait is unknown, so no percentage.
const form = document.querySelector("form[data-finding]");

if (form) {
  const label = form.querySelector(".finding__label");
  form.addEventListener("submit", () => {
    // Not the ARIA busy state: screen readers may hold back messages inside a busy element.
    form.setAttribute("data-busy", "");
    label.textContent = "Finding roles...";
  });
  // The back button can restore the page mid-search.
  window.addEventListener("pageshow", () => {
    form.removeAttribute("data-busy");
    label.textContent = "";
  });
}

// Example degrees: a tap fills the box. Hidden without JavaScript, where they could do nothing.
const chips = document.querySelector("[data-chips]");

if (chips) {
  chips.hidden = false;
  chips.addEventListener("click", (event) => {
    const chip = event.target.closest("button");
    if (chip) document.getElementById("id_degree").value = chip.textContent;
  });
}
