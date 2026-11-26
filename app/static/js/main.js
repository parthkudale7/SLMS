/**
 * SLMS — Main JavaScript
 * Smart Library Management System
 */

document.addEventListener("DOMContentLoaded", () => {
  initNavbarScroll();
  initSmoothScroll();
  initScrollReveal();
  setActiveNavLink();
});


/* ── Navbar: add shadow on scroll ────────────────────────────────── */
function initNavbarScroll() {
  const navbar = document.querySelector(".navbar-slms");
  if (!navbar) return;

  const toggleClass = () => {
    navbar.classList.toggle("scrolled", window.scrollY > 20);
  };

  window.addEventListener("scroll", toggleClass, { passive: true });
  toggleClass();
}


/* ── Smooth scroll for anchor links ──────────────────────────────── */
function initSmoothScroll() {
  document.querySelectorAll('a[href^="#"]').forEach((link) => {
    link.addEventListener("click", (e) => {
      const target = document.querySelector(link.getAttribute("href"));
      if (!target) return;
      e.preventDefault();

      // Close Bootstrap mobile menu if open
      const navCollapse = document.querySelector(".navbar-collapse.show");
      if (navCollapse) {
        const bsCollapse = bootstrap.Collapse.getInstance(navCollapse);
        if (bsCollapse) bsCollapse.hide();
      }

      target.scrollIntoView({ behavior: "smooth" });
    });
  });
}


/* ── Scroll reveal: fade-in-up elements ──────────────────────────── */
function initScrollReveal() {
  const elements = document.querySelectorAll(".fade-in-up");
  if (!elements.length) return;

  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("visible");
          observer.unobserve(entry.target);
        }
      });
    },
    { threshold: 0.12 }
  );

  elements.forEach((el) => observer.observe(el));
}


/* ── Highlight current nav link based on scroll position ─────────── */
function setActiveNavLink() {
  const sections = document.querySelectorAll("section[id]");
  const navLinks = document.querySelectorAll(".navbar-slms .nav-link");
  if (!sections.length || !navLinks.length) return;

  const onScroll = () => {
    const scrollY = window.scrollY + 120;

    sections.forEach((section) => {
      const top = section.offsetTop;
      const height = section.offsetHeight;
      const id = section.getAttribute("id");

      if (scrollY >= top && scrollY < top + height) {
        navLinks.forEach((link) => {
          link.classList.remove("active");
          if (link.getAttribute("href") === `#${id}`) {
            link.classList.add("active");
          }
        });
      }
    });
  };

  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();
}
