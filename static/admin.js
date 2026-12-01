/* Admin interactions: password visibility, print, delete dialog and live alerts. */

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

/* Re-run after a silent panel swap so fresh buttons and dialogs stay usable. */
function initPanelInteractions() {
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

  document.querySelectorAll(".duplicates-toggle").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("aria-controls");
      const detailRow = document.getElementById(targetId);
      if (!detailRow) return;
      const isOpen = btn.getAttribute("aria-expanded") === "true";
      btn.setAttribute("aria-expanded", String(!isOpen));
      btn.textContent = isOpen ? "Show submissions" : "Hide submissions";
      detailRow.hidden = isOpen;
    });
  });

  cancel.addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
}

initPanelInteractions();

(() => {
  const POLL_MS = 5000;
  const TOAST_MS = 6000;
  const content = document.getElementById("adminContent");
  if (!content) return;

  const parsedBaseline = Number.parseInt(content.dataset.latestId || "0", 10);
  let latestId = Number.isFinite(parsedBaseline) && parsedBaseline > 0 ? parsedBaseline : 0;
  let toastTimer = null;
  let refreshing = false;

  function dismiss(toast) {
    if (!toast || !toast.parentNode) return;
    toast.parentNode.removeChild(toast);
    if (toastTimer !== null) {
      clearTimeout(toastTimer);
      toastTimer = null;
    }
  }

  function showToast(division) {
    const existing = document.getElementById("liveSubmissionToast");
    if (existing) dismiss(existing);

    const toast = document.createElement("div");
    toast.id = "liveSubmissionToast";
    toast.className = "admin-toast";
    toast.setAttribute("role", "status");
    toast.setAttribute("aria-live", "polite");

    const icon = document.createElement("span");
    icon.className = "admin-toast-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = "✓";

    const message = document.createElement("span");
    message.className = "admin-toast-message";
    message.textContent = `${division} just submitted`;

    const close = document.createElement("button");
    close.type = "button";
    close.className = "admin-toast-close";
    close.setAttribute("aria-label", "Dismiss notification");
    close.textContent = "×";
    close.addEventListener("click", () => dismiss(toast));

    toast.appendChild(icon);
    toast.appendChild(message);
    toast.appendChild(close);
    document.body.appendChild(toast);
    toastTimer = setTimeout(() => dismiss(toast), TOAST_MS);
  }

  function captureFocus() {
    const active = document.activeElement;
    if (!active || !content.contains(active)) return null;
    if (active.tagName !== "INPUT" && active.tagName !== "TEXTAREA") return null;
    return {
      name: active.name,
      value: active.value,
      start: active.selectionStart,
      end: active.selectionEnd,
    };
  }

  function restoreFocus(state) {
    if (!state) return;
    const fields = content.querySelectorAll("input, textarea");
    for (const field of fields) {
      if (field.name !== state.name) continue;
      field.value = state.value;
      field.focus();
      if (
        state.start !== null &&
        state.end !== null &&
        typeof field.setSelectionRange === "function"
      ) {
        field.setSelectionRange(state.start, state.end);
      }
      return;
    }
  }

  async function refreshPanel() {
    if (refreshing) return;
    refreshing = true;
    const focusState = captureFocus();
    try {
      const response = await fetch(window.location.href, {
        credentials: "same-origin",
        headers: { "X-Requested-With": "fetch" },
      });
      if (!response.ok) return;
      const html = await response.text();
      const parsed = new DOMParser().parseFromString(html, "text/html");
      const fresh = parsed.getElementById("adminContent");
      if (!fresh) return;
      content.innerHTML = fresh.innerHTML;
      content.dataset.latestId = fresh.dataset.latestId || String(latestId);
      const next = Number.parseInt(content.dataset.latestId || "0", 10);
      if (Number.isFinite(next) && next >= latestId) latestId = next;
      restoreFocus(focusState);
      initPanelInteractions();
    } catch (_) {
      /* Silent by design: a failed refresh must not disturb the admin. */
    } finally {
      refreshing = false;
    }
  }

  async function poll() {
    try {
      const response = await fetch(`/admin/api/submissions?since=${latestId}`, {
        credentials: "same-origin",
        headers: { "X-Requested-With": "fetch" },
      });
      if (!response.ok) return;
      const data = await response.json();
      if (!data || !data.ok || !Array.isArray(data.items) || data.items.length === 0) return;

      if (Number.isFinite(data.latest_id) && data.latest_id > latestId) {
        latestId = data.latest_id;
      }
      const newest = data.items[data.items.length - 1];
      showToast((newest && newest.division) || "A division");
      await refreshPanel();
    } catch (_) {
      /* Silent by design: polling must never surface an error to the admin. */
    }
  }

  setInterval(poll, POLL_MS);
})();
