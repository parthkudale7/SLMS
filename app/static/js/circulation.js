/**
 * SLMS Phase 5 — Circulation UI Behaviors
 * - Auto-populates Student & Book preview cards on Issue Book page
 * - Auto-calculates default Due Date when Issue Date changes
 * - Populates Return Confirmation & Fine Payment Bootstrap modals
 */

document.addEventListener("DOMContentLoaded", () => {
  // 1. Issue Book Auto-Population
  const studentSelect = document.getElementById("student_id");
  const bookSelect = document.getElementById("book_id");
  const issueDateInput = document.getElementById("issue_date");
  const dueDateInput = document.getElementById("due_date");

  const studentsMetaEl = document.getElementById("studentsMetaJson");
  const booksMetaEl = document.getElementById("booksMetaJson");

  if (studentsMetaEl && studentSelect) {
    let studentsMeta = {};
    try {
      studentsMeta = JSON.parse(studentsMetaEl.textContent || "{}");
    } catch (_) {
      studentsMeta = {};
    }

    const updateStudentCard = () => {
      const info = studentsMeta[studentSelect.value];
      const idEl = document.getElementById("previewStudentId");
      const nameEl = document.getElementById("previewStudentName");
      const emailEl = document.getElementById("previewStudentEmail");
      const loansEl = document.getElementById("previewStudentLoans");
      if (!idEl || !nameEl || !emailEl) return;

      if (info) {
        idEl.value = info.student_id || "";
        nameEl.value = info.full_name || "";
        emailEl.value = info.email || "";
        if (loansEl) loansEl.textContent = `${info.active_loans ?? 0} active loan(s) (${info.department || ""})`;
      } else {
        idEl.value = "";
        nameEl.value = "";
        emailEl.value = "";
        if (loansEl) loansEl.textContent = "Select a student above to inspect details.";
      }
    };

    studentSelect.addEventListener("change", updateStudentCard);
    updateStudentCard();
  }

  if (booksMetaEl && bookSelect) {
    let booksMeta = {};
    try {
      booksMeta = JSON.parse(booksMetaEl.textContent || "{}");
    } catch (_) {
      booksMeta = {};
    }

    const updateBookCard = () => {
      const info = booksMeta[bookSelect.value];
      const titleEl = document.getElementById("previewBookTitle");
      const isbnEl = document.getElementById("previewBookIsbn");
      const stockEl = document.getElementById("previewBookStock");
      if (!titleEl || !isbnEl) return;

      if (info) {
        titleEl.value = info.title || "";
        isbnEl.value = info.isbn || "";
        if (stockEl) stockEl.textContent = `${info.available_copies} of ${info.total_copies} copies available · Author: ${info.author}`;
      } else {
        titleEl.value = "";
        isbnEl.value = "";
        if (stockEl) stockEl.textContent = "Select an available book above to inspect details.";
      }
    };

    bookSelect.addEventListener("change", updateBookCard);
    updateBookCard();
  }

  if (issueDateInput && dueDateInput) {
    const defaultDays = parseInt(issueDateInput.getAttribute("data-default-days") || "14", 10);
    let dueManuallyEdited = false;

    dueDateInput.addEventListener("change", () => {
      dueManuallyEdited = true;
    });

    issueDateInput.addEventListener("change", () => {
      if (dueManuallyEdited || !issueDateInput.value) return;
      const base = new Date(`${issueDateInput.value}T00:00:00`);
      if (Number.isNaN(base.getTime())) return;
      base.setDate(base.getDate() + (Number.isNaN(defaultDays) ? 14 : defaultDays));
      const yyyy = base.getFullYear();
      const mm = String(base.getMonth() + 1).padStart(2, "0");
      const dd = String(base.getDate()).padStart(2, "0");
      dueDateInput.value = `${yyyy}-${mm}-${dd}`;
    });
  }

  // 2. Return Confirmation Modal
  const returnModal = document.getElementById("returnBookModal");
  if (returnModal) {
    returnModal.addEventListener("show.bs.modal", (event) => {
      const btn = event.relatedTarget;
      if (!btn) return;

      const form = document.getElementById("returnBookModalForm");
      const titleEl = document.getElementById("returnModalBookTitle");
      const studentEl = document.getElementById("returnModalStudent");
      const txnEl = document.getElementById("returnModalTxn");
      const fineEl = document.getElementById("returnModalFineWarning");

      if (form) form.action = btn.getAttribute("data-return-url") || "";
      if (titleEl) titleEl.textContent = btn.getAttribute("data-book-title") || "this book";
      if (studentEl) studentEl.textContent = btn.getAttribute("data-student-name") || "";
      if (txnEl) txnEl.textContent = btn.getAttribute("data-txn-code") || "";

      const estFine = parseFloat(btn.getAttribute("data-fine-estimate") || "0");
      if (fineEl) {
        if (estFine > 0) {
          fineEl.textContent = `Overdue notice: An overdue fine of ${estFine.toFixed(2)} applies for this return.`;
          fineEl.classList.remove("d-none");
        } else {
          fineEl.classList.add("d-none");
        }
      }
    });
  }

  // 3. Collect Fine Modal
  const payFineModal = document.getElementById("collectFineModal");
  if (payFineModal) {
    payFineModal.addEventListener("show.bs.modal", (event) => {
      const btn = event.relatedTarget;
      if (!btn) return;

      const form = document.getElementById("collectFineForm");
      const txnEl = document.getElementById("payModalTxn");
      const stuEl = document.getElementById("payModalStudent");
      const amtInput = document.getElementById("payModalAmount");
      const maxHint = document.getElementById("payModalOutstandingHint");

      const outstanding = btn.getAttribute("data-outstanding") || "0.00";
      if (form) form.action = btn.getAttribute("data-pay-url") || "";
      if (txnEl) txnEl.textContent = btn.getAttribute("data-txn-code") || "";
      if (stuEl) stuEl.textContent = btn.getAttribute("data-student-name") || "";
      if (amtInput) {
        amtInput.value = outstanding;
        amtInput.max = outstanding;
      }
      if (maxHint) maxHint.textContent = `Outstanding fine balance: ${outstanding}`;
    });
  }
});
