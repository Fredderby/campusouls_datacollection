/* Admin interactions: password visibility, report printing and delete confirmation. */

(() => {
  const input = document.getElementById("password");
  const toggle = document.getElementById("passwordToggle");
  if (!input || !toggle) return;

  toggle.addEventListener("click", () => {
    const start = input.selectionStart;
    const end = input.selectionEnd;
    const revealing = input.type === "password";
    input.type = revealing ? "text" : "password";
    toggle.textContent = revealing ? "Hide" : "Show";
    toggle.setAttribute("aria-pressed", String(revealing));
    toggle.setAttribute("aria-label", revealing ? "Hide password" : "Show password");
    input.focus();
    if (start !== null && end !== null) input.setSelectionRange(start, end);
  });
})();

(() => {
  const printButton = document.getElementById("printReportBtn");
  if (printButton) printButton.addEventListener("click", () => window.print());

  const dialog = document.getElementById("deleteDialog");
  if (!dialog) return;

  const form = document.getElementById("deleteForm");
  const target = document.getElementById("deleteTarget");
  const cancel = document.getElementById("cancelDeleteBtn");
  const confirm = document.getElementById("confirmDeleteBtn");

  document.querySelectorAll(".delete-trigger").forEach((trigger) => {
    trigger.addEventListener("click", () => {
      const label = trigger.dataset.deleteLabel || "this division";
      form.action = trigger.dataset.deleteAction;
      target.textContent = label;

      if (typeof dialog.showModal === "function") {
        dialog.showModal();
        confirm.focus();
      } else if (window.confirm(`Permanently delete the report for ${label}?`)) {
        form.submit();
      }
    });
  });

  cancel.addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
})();
