/**
 * SLMS — Admin Dashboard Client Interactions (Phase 3.1)
 */

document.addEventListener("DOMContentLoaded", () => {
  initAdminSidebar();
});

function initAdminSidebar() {
  const shell = document.getElementById("adminShell");
  const toggleBtn = document.getElementById("sidebarToggleBtn");
  const closeBtn = document.getElementById("sidebarCloseBtn");
  const backdrop = document.getElementById("adminSidebarBackdrop");

  if (!shell || !toggleBtn) return;

  const isDesktop = () => window.innerWidth >= 992;

  // Restore desktop collapsed preference
  if (isDesktop() && localStorage.getItem("slms_admin_sidebar_collapsed") === "true") {
    shell.classList.add("sidebar-collapsed");
  }

  const closeMobileSidebar = () => {
    shell.classList.remove("sidebar-mobile-open");
    if (backdrop) backdrop.classList.remove("show");
  };

  toggleBtn.addEventListener("click", () => {
    if (isDesktop()) {
      shell.classList.toggle("sidebar-collapsed");
      localStorage.setItem(
        "slms_admin_sidebar_collapsed",
        shell.classList.contains("sidebar-collapsed")
      );
    } else {
      const opening = !shell.classList.contains("sidebar-mobile-open");
      shell.classList.toggle("sidebar-mobile-open", opening);
      if (backdrop) backdrop.classList.toggle("show", opening);
    }
  });

  if (closeBtn) {
    closeBtn.addEventListener("click", closeMobileSidebar);
  }

  if (backdrop) {
    backdrop.addEventListener("click", closeMobileSidebar);
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && shell.classList.contains("sidebar-mobile-open")) {
      closeMobileSidebar();
    }
  });

  window.addEventListener("resize", () => {
    if (isDesktop()) {
      closeMobileSidebar();
    }
  });
}

function initSearchPlaceholder() {
  const form = document.getElementById("adminSearchForm");
  const feedback = document.getElementById("adminSearchFeedback");
  if (!form) return;

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    if (feedback) {
      feedback.classList.remove("d-none");
      setTimeout(() => feedback.classList.add("d-none"), 3500);
    }
  });
}
