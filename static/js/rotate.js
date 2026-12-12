// The headline word changes unless motion is reduced. Hover or the button holds it.
const word = document.querySelector("[data-rotate]");
const toggle = document.querySelector("[data-rotate-toggle]");

const reduced = matchMedia("(prefers-reduced-motion: reduce)");

if (word && toggle && !reduced.matches) {
  const words = word.dataset.rotate.split("|");
  let index = 0;
  let hovered = false;
  let paused = false;
  word.parentElement.addEventListener("pointerenter", () => { hovered = true; });
  word.parentElement.addEventListener("pointerleave", () => { hovered = false; });
  toggle.hidden = false;
  toggle.addEventListener("click", () => {
    paused = !paused;
    toggle.textContent = paused ? "Play words" : "Pause words";
  });
  setInterval(() => {
    if (!hovered && !paused && !reduced.matches) word.textContent = words[(index = (index + 1) % words.length)];
  }, 2500);
}
