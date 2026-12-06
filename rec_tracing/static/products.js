const setupCreateDialog = (dialogSelector, openButtonSelector, cancelButtonSelector) => {
  const dialog = document.querySelector(dialogSelector);
  const openButton = document.querySelector(openButtonSelector);
  const cancelButton = document.querySelector(cancelButtonSelector);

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
};

setupCreateDialog(
  "[data-create-product-dialog]",
  "[data-open-create-product]",
  "[data-cancel-create-product]",
);
setupCreateDialog(
  "[data-create-item-dialog]",
  "[data-open-create-item]",
  "[data-cancel-create-item]",
);
