/**
 * SLMS Phase 4 — Book & Category Management UI Behaviors
 * - Delete Book confirmation modal population
 * - Edit Category modal population
 * - Cover image client-side preview & file-size validation hint
 */

document.addEventListener("DOMContentLoaded", () => {
  // 1. Delete Book Confirmation Modal
  const deleteBookModal = document.getElementById("deleteBookModal");
  if (deleteBookModal) {
    deleteBookModal.addEventListener("show.bs.modal", (event) => {
      const trigger = event.relatedTarget;
      if (!trigger) return;

      const actionUrl = trigger.getAttribute("data-delete-url");
      const bookTitle = trigger.getAttribute("data-book-title") || "this book";
      const bookIsbn = trigger.getAttribute("data-book-isbn") || "";

      const form = document.getElementById("deleteBookForm");
      const titleEl = document.getElementById("deleteBookTitle");
      const isbnEl = document.getElementById("deleteBookIsbn");

      if (form && actionUrl) form.action = actionUrl;
      if (titleEl) titleEl.textContent = bookTitle;
      if (isbnEl) isbnEl.textContent = bookIsbn ? `ISBN: ${bookIsbn}` : "";
    });
  }

  // 2. Edit Category Modal
  const editCategoryModal = document.getElementById("editCategoryModal");
  if (editCategoryModal) {
    editCategoryModal.addEventListener("show.bs.modal", (event) => {
      const trigger = event.relatedTarget;
      if (!trigger) return;

      const updateUrl = trigger.getAttribute("data-update-url");
      const catName = trigger.getAttribute("data-cat-name") || "";
      const catDesc = trigger.getAttribute("data-cat-description") || "";

      const form = document.getElementById("editCategoryForm");
      const nameInput = document.getElementById("editCatName");
      const descInput = document.getElementById("editCatDescription");

      if (form && updateUrl) form.action = updateUrl;
      if (nameInput) nameInput.value = catName;
      if (descInput) descInput.value = catDesc;
    });
  }

  // 3. Cover Image Live Preview
  const coverInput = document.getElementById("cover_image");
  const coverPreviewImg = document.getElementById("coverPreviewImg");
  const coverPreviewPlaceholder = document.getElementById("coverPreviewPlaceholder");
  const coverClientError = document.getElementById("coverClientError");

  if (coverInput && coverPreviewImg) {
    const allowedExt = ["jpg", "jpeg", "png", "webp"];
    const maxBytes = 2 * 1024 * 1024;

    coverInput.addEventListener("change", () => {
      if (coverClientError) {
        coverClientError.classList.add("d-none");
        coverClientError.textContent = "";
      }

      const file = coverInput.files && coverInput.files[0];
      if (!file) return;

      const parts = file.name.split(".");
      const ext = parts.length > 1 ? parts.pop().toLowerCase() : "";

      if (!allowedExt.includes(ext)) {
        if (coverClientError) {
          coverClientError.textContent = "Unsupported file type. Please select JPG, JPEG, PNG, or WEBP.";
          coverClientError.classList.remove("d-none");
        }
        coverInput.value = "";
        return;
      }

      if (file.size > maxBytes) {
        if (coverClientError) {
          coverClientError.textContent = "File size exceeds 2 MB limit. Please select a smaller image.";
          coverClientError.classList.remove("d-none");
        }
        coverInput.value = "";
        return;
      }

      const reader = new FileReader();
      reader.onload = (e) => {
        coverPreviewImg.src = e.target.result;
        coverPreviewImg.classList.remove("d-none");
        if (coverPreviewPlaceholder) coverPreviewPlaceholder.classList.add("d-none");
      };
      reader.readAsDataURL(file);
    });
  }
});
