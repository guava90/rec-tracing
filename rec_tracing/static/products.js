const setPageUnavailable = (unavailable) => {
  document.body.classList.toggle("modal-open", unavailable);
};

const setupDialog = (
  dialogSelector,
  openButtonSelector,
  cancelButtonSelector,
  prepareDialog = () => {},
) => {
  const dialog = document.querySelector(dialogSelector);
  const openButtons = document.querySelectorAll(openButtonSelector);
  const cancelButton = document.querySelector(cancelButtonSelector);

  if (dialog instanceof HTMLDialogElement && openButtons.length && cancelButton) {
    const openDialog = (source) => {
      prepareDialog(dialog, source);
      dialog.showModal();
      setPageUnavailable(true);
    };

    openButtons.forEach((openButton) => {
      openButton.addEventListener("click", () => openDialog(openButton));
    });
    cancelButton.addEventListener("click", () => dialog.close());
    dialog.addEventListener("close", () => setPageUnavailable(false));

    if (dialog.dataset.openOnLoad === "true") {
      openDialog(dialog);
    }
  }
};

setupDialog(
  "[data-create-product-dialog]",
  "[data-open-create-product]",
  "[data-cancel-create-product]",
);
setupDialog(
  "[data-create-item-dialog]",
  "[data-open-create-item]",
  "[data-cancel-create-item]",
);
setupDialog(
  "[data-create-requirement-dialog]",
  "[data-open-create-requirement]",
  "[data-cancel-create-requirement]",
);
setupDialog(
  "[data-rename-product-dialog]",
  "[data-open-rename-product]",
  "[data-cancel-rename-product]",
  (dialog, source) => {
    const form = dialog.querySelector("form");
    const input = dialog.querySelector("input[name='name']");
    form.action = source.dataset.renameUrl;
    input.value = source.dataset.productName;
  },
);
setupDialog(
  "[data-delete-product-dialog]",
  "[data-open-delete-product]",
  "[data-cancel-delete-product]",
  (dialog, source) => {
    dialog.querySelector("form").action = source.dataset.deleteUrl;
    dialog.querySelector("[data-delete-product-name]").textContent =
      source.dataset.productName;
  },
);
setupDialog(
  "[data-delete-requirement-dialog]",
  "[data-open-delete-requirement]",
  "[data-cancel-delete-requirement]",
  (dialog, source) => {
    dialog.querySelector("form").action = source.dataset.deleteUrl;
    dialog.querySelector("[data-delete-requirement-id]").textContent =
      source.dataset.requirementId;
    dialog.querySelector("[data-delete-requirement-title]").textContent =
      source.dataset.requirementTitle;
  },
);

document.querySelectorAll("[data-tree-toggle]").forEach((button) => {
  button.addEventListener("click", () => {
    const children = document.getElementById(button.getAttribute("aria-controls"));
    const expanded = button.getAttribute("aria-expanded") === "true";
    button.setAttribute("aria-expanded", String(!expanded));
    button.setAttribute(
      "aria-label",
      `${expanded ? "Expand" : "Collapse"} ${button.dataset.branchLabel}`,
    );
    children.hidden = expanded;
  });
});
