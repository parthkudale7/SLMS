/**
 * SLMS Phase 9.2 — AI Smart Book Search Client Controller
 * - Live autocomplete suggestions from real catalog titles, authors & categories
 * - Instant Clear Search button
 * - Recent searches history (session + localStorage sync) & clear history
 * - Live AJAX search with loading indicator on Student Browse Books
 */

document.addEventListener("DOMContentLoaded", () => {
  const input = document.getElementById("stuBookSearch") || document.getElementById("bookSearchInput");
  const suggestionsBox = document.getElementById("smartSuggestionsDropdown");
  const clearBtn = document.getElementById("clearSmartSearchBtn");
  const searchForm = document.getElementById("smartSearchForm");
  const spinner = document.getElementById("smartSearchSpinner");
  const clearHistoryBtn = document.getElementById("clearRecentSearchesBtn");
  const recentBar = document.getElementById("recentSearchesBar");

  if (!input) return;

  const suggestionsUrl = input.getAttribute("data-suggestions-url");
  const clearHistoryUrl = clearHistoryBtn ? clearHistoryBtn.getAttribute("data-clear-url") : null;
  let debounceTimer = null;

  const toggleClearBtn = () => {
    if (!clearBtn) return;
    clearBtn.classList.toggle("d-none", !input.value.trim());
  };
  toggleClearBtn();

  if (clearBtn) {
    clearBtn.addEventListener("click", () => {
      input.value = "";
      toggleClearBtn();
      if (suggestionsBox) suggestionsBox.classList.add("d-none");
      if (searchForm) {
        if (spinner) spinner.classList.remove("d-none");
        searchForm.submit();
      }
    });
  }

  if (searchForm) {
    searchForm.addEventListener("submit", () => {
      if (spinner) spinner.classList.remove("d-none");
      if (suggestionsBox) suggestionsBox.classList.add("d-none");
    });
  }

  // Clickable prompt or recent-search chips
  document.querySelectorAll(".js-smart-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const val = chip.getAttribute("data-query") || chip.textContent.trim();
      input.value = val;
      toggleClearBtn();
      if (searchForm) {
        if (spinner) spinner.classList.remove("d-none");
        searchForm.submit();
      }
    });
  });

  if (clearHistoryBtn && clearHistoryUrl) {
    clearHistoryBtn.addEventListener("click", async () => {
      const csrfMeta = document.querySelector('meta[name="csrf-token"]');
      const csrfInput = document.querySelector('input[name="csrf_token"]');
      const csrfToken = csrfInput ? csrfInput.value : (csrfMeta ? csrfMeta.content : "");
      try {
        await fetch(clearHistoryUrl, {
          method: "POST",
          headers: csrfToken ? { "X-CSRFToken": csrfToken } : {},
          credentials: "same-origin",
        });
        if (recentBar) recentBar.classList.add("d-none");
      } catch (_) {
        if (recentBar) recentBar.classList.add("d-none");
      }
    });
  }

  if (suggestionsBox && suggestionsUrl) {
    const renderSuggestions = (items) => {
      if (!items || !items.length) {
        suggestionsBox.classList.add("d-none");
        suggestionsBox.replaceChildren();
        return;
      }

      const list = document.createElement("div");
      list.className = "list-group list-group-flush";

      for (const item of items) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "list-group-item list-group-item-action d-flex justify-content-between align-items-center small py-2";

        const textSpan = document.createElement("span");
        textSpan.className = "text-dark fw-medium text-truncate pe-2";
        textSpan.textContent = item.text;

        const badgeSpan = document.createElement("span");
        badgeSpan.className = "badge bg-light text-secondary border";
        badgeSpan.textContent = item.type;

        btn.append(textSpan, badgeSpan);
        btn.addEventListener("mousedown", (e) => {
          e.preventDefault();
          input.value = item.text;
          suggestionsBox.classList.add("d-none");
          if (searchForm) {
            if (spinner) spinner.classList.remove("d-none");
            searchForm.submit();
          }
        });
        list.appendChild(btn);
      }

      suggestionsBox.replaceChildren(list);
      suggestionsBox.classList.remove("d-none");
    };

    const fetchSuggestions = async () => {
      const q = input.value.trim();
      try {
        const res = await fetch(`${suggestionsUrl}?q=${encodeURIComponent(q)}`, {
          headers: { Accept: "application/json" },
          credentials: "same-origin",
        });
        if (!res.ok) return;
        const data = await res.json();
        renderSuggestions(data.suggestions || []);
      } catch (_) {
        suggestionsBox.classList.add("d-none");
      }
    };

    input.addEventListener("input", () => {
      toggleClearBtn();
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(fetchSuggestions, 180);
    });

    input.addEventListener("focus", () => {
      if (input.value.trim().length >= 1) fetchSuggestions();
    });

    document.addEventListener("click", (e) => {
      if (!suggestionsBox.contains(e.target) && e.target !== input) {
        suggestionsBox.classList.add("d-none");
      }
    });
  }
});
