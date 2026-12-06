const dialog = document.querySelector("[data-create-product-dialog]");
const openButton = document.querySelector("[data-open-create-product]");
const cancelButton = document.querySelector("[data-cancel-create-product]");

if (dialog instanceof HTMLDialogElement && openButton && cancelButton) {
  const setPageUnavailable = (unavailable) => {
    document.body.classList.toggle("modal-open", unavailable);
  };

  openButton.addEventListener("click", () => {
    dialog.showModal();
    setPageUnavailable(true);
  });
  cancelButton.addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => setPageUnavailable(false));

  if (dialog.dataset.openOnLoad === "true") {
    dialog.showModal();
    setPageUnavailable(true);
  }
}
