/**
 * SLMS Phase 9.4 — AI Library Assistant Chat Controller
 * Handles live chat submissions, quick suggested prompts, book result rendering,
 * loading/typing indicators, and session conversation clearing.
 */

document.addEventListener("DOMContentLoaded", () => {
  const feed = document.getElementById("assistantChatFeed");
  const form = document.getElementById("assistantChatForm");
  const input = document.getElementById("assistantMessageInput");
  const sendBtn = document.getElementById("assistantSendBtn");
  const typingBar = document.getElementById("assistantTypingIndicator");
  const clearBtn = document.getElementById("clearAssistantChatBtn");

  if (!feed || !form || !input) return;

  const askUrl = form.getAttribute("data-ask-url");
  const clearUrl = clearBtn ? clearBtn.getAttribute("data-clear-url") : null;
  const csrfInput = form.querySelector('input[name="csrf_token"]');
  const csrfToken = csrfInput ? csrfInput.value : "";

  const scrollToBottom = () => {
    feed.scrollTop = feed.scrollHeight;
  };
  scrollToBottom();

  const appendUserBubble = (text) => {
    const row = document.createElement("div");
    row.className = "chat-message-row chat-row-student";

    const bubble = document.createElement("div");
    bubble.className = "chat-bubble chat-bubble-student";

    const p = document.createElement("p");
    p.className = "mb-0 small";
    p.textContent = text;

    bubble.appendChild(p);
    row.appendChild(bubble);
    feed.appendChild(row);
    scrollToBottom();
  };

  const buildBookCard = (book) => {
    const col = document.createElement("div");
    col.className = "col-12 col-sm-6";

    const card = document.createElement("div");
    card.className = "chat-book-mini-card p-2 border rounded-3 bg-white d-flex gap-2 align-items-start";

    const thumb = document.createElement("div");
    thumb.className = "chat-book-thumb flex-shrink-0";
    if (book.cover_image) {
      const img = document.createElement("img");
      img.src = `/static/${encodeURI(book.cover_image)}`;
      img.alt = book.title || "Book cover";
      thumb.appendChild(img);
    } else {
      thumb.innerHTML = `<i data-lucide="book-open" style="width:18px;height:18px;opacity:0.6;"></i>`;
    }

    const meta = document.createElement("div");
    meta.className = "min-w-0 flex-grow-1";

    const titleEl = document.createElement("div");
    titleEl.className = "fw-semibold text-dark small text-truncate";
    titleEl.textContent = book.title || "";

    const authorEl = document.createElement("div");
    authorEl.className = "text-muted text-truncate";
    authorEl.style.fontSize = "0.74rem";
    authorEl.textContent = `${book.author || ""} \u2022 ${book.category || "General"}`;

    const footer = document.createElement("div");
    footer.className = "d-flex justify-content-between align-items-center mt-1 gap-1";

    const badge = document.createElement("span");
    badge.style.fontSize = "0.68rem";
    if (book.is_available) {
      badge.className = "badge bg-success-subtle text-success border border-success-subtle";
      badge.textContent = `Available (${Number(book.available_copies)}/${Number(book.total_copies)})`;
    } else {
      badge.className = "badge bg-danger-subtle text-danger border border-danger-subtle";
      badge.textContent = `Unavailable (0/${Number(book.total_copies)})`;
    }

    const link = document.createElement("a");
    link.href = `/student/books/${Number(book.id)}`;
    link.className = "small fw-semibold text-decoration-none";
    link.style.fontSize = "0.74rem";
    link.textContent = "View";

    footer.appendChild(badge);
    footer.appendChild(link);
    meta.appendChild(titleEl);
    meta.appendChild(authorEl);
    meta.appendChild(footer);
    card.appendChild(thumb);
    card.appendChild(meta);
    col.appendChild(card);
    return col;
  };

  const appendAssistantBubble = (replyText, books = []) => {
    const row = document.createElement("div");
    row.className = "chat-message-row chat-row-assistant";

    const avatar = document.createElement("div");
    avatar.className = "chat-avatar chat-avatar-bot";
    avatar.setAttribute("aria-hidden", "true");
    avatar.innerHTML = `<i data-lucide="bot" style="width:16px;height:16px;"></i>`;

    const bubble = document.createElement("div");
    bubble.className = "chat-bubble chat-bubble-assistant";

    const label = document.createElement("div");
    label.className = "small fw-semibold text-primary mb-1";
    label.textContent = "AI Library Assistant";

    const p = document.createElement("p");
    p.className = "mb-0 small";
    p.textContent = replyText;

    bubble.appendChild(label);
    bubble.appendChild(p);

    if (Array.isArray(books) && books.length > 0) {
      const grid = document.createElement("div");
      grid.className = "row g-2 mt-2";
      for (const b of books) {
        grid.appendChild(buildBookCard(b));
      }
      bubble.appendChild(grid);
    }

    row.appendChild(avatar);
    row.appendChild(bubble);
    feed.appendChild(row);
    if (typeof lucide !== "undefined") lucide.createIcons();
    scrollToBottom();
  };

  const sendMessage = async (rawText) => {
    const message = (rawText || "").trim();
    if (!message || !askUrl) return;

    appendUserBubble(message);
    input.value = "";
    input.disabled = true;
    if (sendBtn) sendBtn.disabled = true;
    if (typingBar) typingBar.classList.remove("d-none");

    try {
      const headers = { "Content-Type": "application/json", Accept: "application/json" };
      if (csrfToken) headers["X-CSRFToken"] = csrfToken;

      const res = await fetch(askUrl, {
        method: "POST",
        headers,
        credentials: "same-origin",
        body: JSON.stringify({ message }),
      });
      const data = await res.json();
      if (!res.ok) {
        appendAssistantBubble(data.message || "Unable to process your question right now.");
      } else {
        appendAssistantBubble(data.reply, data.books || []);
      }
    } catch (_) {
      appendAssistantBubble("Connection interrupted while checking library records. Please try again.");
    } finally {
      if (typingBar) typingBar.classList.add("d-none");
      input.disabled = false;
      if (sendBtn) sendBtn.disabled = false;
      input.focus();
    }
  };

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    sendMessage(input.value);
  });

  document.querySelectorAll(".js-assistant-prompt").forEach((btn) => {
    btn.addEventListener("click", () => {
      const promptText = btn.getAttribute("data-prompt") || btn.textContent.trim();
      sendMessage(promptText);
    });
  });

  if (clearBtn && clearUrl) {
    clearBtn.addEventListener("click", async () => {
      try {
        const headers = { Accept: "application/json" };
        if (csrfToken) headers["X-CSRFToken"] = csrfToken;
        await fetch(clearUrl, { method: "POST", headers, credentials: "same-origin" });
      } catch (_) {
        // Ignore network errors while clearing UI transcript
      }
      const welcomeRow = feed.querySelector('[data-welcome-bubble="true"]');
      if (welcomeRow) {
        feed.replaceChildren(welcomeRow);
      } else {
        feed.replaceChildren();
      }
    });
  }
});
