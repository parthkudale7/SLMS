/**
 * SLMS — Account Management Interactions (Students & Librarians)
 * Handles activation/deactivation confirmation modal and password visibility toggles.
 */

document.addEventListener("DOMContentLoaded", () => {
  initToggleStatusModal();
  initPasswordToggles();
});

function initToggleStatusModal() {
  const modalEl = document.getElementById("toggleStatusModal");
  const formEl = document.getElementById("toggleStatusForm");
  const msgEl = document.getElementById("toggleStatusMessage");
  const subtextEl = document.getElementById("toggleStatusSubtext");
  const confirmBtn = document.getElementById("toggleStatusConfirmBtn");

  if (!modalEl || !formEl || typeof bootstrap === "undefined") return;

  const modal = new bootstrap.Modal(modalEl);

  document.querySelectorAll(".js-toggle-status-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const actionUrl = btn.getAttribute("data-action-url");
      const targetName =
        btn.getAttribute("data-target-name") || btn.getAttribute("data-student-name");
      const accountType = btn.getAttribute("data-account-type") || "student";
      const currentStatus = btn.getAttribute("data-current-status");

      formEl.setAttribute("action", actionUrl);

      if (currentStatus === "active") {
        msgEl.textContent = `Are you sure you want to deactivate the ${accountType} account for "${targetName}"?`;
        subtextEl.textContent =
          `The ${accountType} will no longer be able to log in, while all profile and historical records remain preserved.`;
        confirmBtn.className = "btn btn-sm btn-danger";
        confirmBtn.textContent = "Deactivate Account";
      } else {
        msgEl.textContent = `Activate the ${accountType} account for "${targetName}"?`;
        subtextEl.textContent =
          `The ${accountType} will immediately regain access to sign in and use library services.`;
        confirmBtn.className = "btn btn-sm btn-success";
        confirmBtn.textContent = "Activate Account";
      }

      modal.show();
    });
  });
}

function initPasswordToggles() {
  document.querySelectorAll(".js-pwd-toggle").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-target");
      const input = document.getElementById(targetId);
      if (!input) return;

      const isPwd = input.getAttribute("type") === "password";
      input.setAttribute("type", isPwd ? "text" : "password");
      const icon = btn.querySelector("i");
      if (icon) {
        icon.setAttribute("data-lucide", isPwd ? "eye-off" : "eye");
        if (typeof lucide !== "undefined") lucide.createIcons();
      }
    });
  });
}
