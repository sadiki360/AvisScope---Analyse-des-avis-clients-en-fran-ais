document.querySelector("[data-copy-reply]")?.addEventListener("click", async () => {
  const field = document.querySelector("#edited") || document.querySelector("#proposed");
  const status = document.querySelector("[data-copy-status]");
  try {
    await navigator.clipboard.writeText(field.value);
    status.textContent = "Réponse copiée.";
  } catch {
    field.focus();
    field.select();
    status.textContent = "Utilisez Ctrl+C pour copier la réponse sélectionnée.";
  }
});
