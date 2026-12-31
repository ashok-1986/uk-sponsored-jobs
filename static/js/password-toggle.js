// A "Show password" button beside each new-password field. Without JavaScript the field stays hidden as normal.
for (const input of document.querySelectorAll('input[type="password"][autocomplete="new-password"]')) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "password-toggle";
  button.textContent = "Show password";
  button.setAttribute("aria-controls", input.id);
  button.addEventListener("click", () => {
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    button.textContent = show ? "Hide password" : "Show password";
  });
  input.after(button);
}
