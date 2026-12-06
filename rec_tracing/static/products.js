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
  "[data-create-child-dialog]",
  "[data-open-create-requirement]",
  "[data-cancel-create-requirement]",
);
const childKind = document.querySelector("[data-child-kind]");
const childComponentFields = document.querySelector('[data-child-fields="component"]');
const childShortName = document.querySelector("#child-short-name");
const childRequirementFields = document.querySelector('[data-child-fields="requirement"]');
if (
  childKind instanceof HTMLSelectElement &&
  childComponentFields instanceof HTMLElement &&
  childShortName instanceof HTMLInputElement &&
  childRequirementFields instanceof HTMLElement
) {
  const updateChildFields = () => {
    const isComponent = childKind.value === "component";
    childComponentFields.hidden = !isComponent;
    childRequirementFields.hidden = isComponent;
    childShortName.required = isComponent;
  };
  childKind.addEventListener("change", updateChildFields);
  updateChildFields();
}
setupDialog(
  "[data-edit-product-dialog]",
  "[data-open-edit-product]",
  "[data-cancel-edit-product]",
  (dialog, source) => {
    const form = dialog.querySelector("form");
    form.action = source.dataset.editUrl;
    dialog.querySelector("input[name='name']").value = source.dataset.productName;
    dialog.querySelector("textarea[name='description']").value =
      source.dataset.productDescription;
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
setupDialog(
  "[data-edit-requirement-dialog]",
  "[data-open-edit-requirement]",
  "[data-cancel-edit-requirement]",
  (dialog, source) => {
    dialog.querySelector("form").action = source.dataset.editUrl;
    dialog.querySelector("[name='function_name']").value =
      source.dataset.functionName;
    dialog.querySelector("[name='allocated_to']").value =
      source.dataset.allocatedTo;
    dialog.querySelector("[name='verification_method']").value =
      source.dataset.verificationMethod;
    dialog.querySelector("[name='result']").value = source.dataset.result;
    const traceTargetIds = new Set(
      (source.dataset.traceTargetIds || "").split(",").filter(Boolean),
    );
    dialog.querySelectorAll("[data-trace-target-option]").forEach((option) => {
      const isSelf = option.value === source.dataset.requirementId;
      option.checked = !isSelf && traceTargetIds.has(option.value);
      option.disabled = isSelf;
      const optionLabel = option.closest("label");
      if (optionLabel) {
        optionLabel.hidden = isSelf;
      }
    });
  },
);
setupDialog(
  "[data-delete-component-dialog]",
  "[data-open-delete-component]",
  "[data-cancel-delete-component]",
  (dialog, source) => {
    dialog.querySelector("form").action = source.dataset.deleteUrl;
    dialog.querySelector("[data-delete-component-title]").textContent =
      source.dataset.componentTitle;
  },
);
setupDialog(
  "[data-edit-component-dialog]",
  "[data-open-edit-component]",
  "[data-cancel-edit-component]",
  (dialog, source) => {
    dialog.querySelector("form").action = source.dataset.editUrl;
    const parentSelect = dialog.querySelector("[name='parent_id']");
    parentSelect.value = source.dataset.parentId || "";
    parentSelect.querySelectorAll("option").forEach((option) => {
      option.disabled =
        source !== dialog && option.value === source.dataset.componentId;
    });
    dialog.querySelector("[name='title']").value = source.dataset.title;
    dialog.querySelector("[name='short_name']").value = source.dataset.shortName;
    dialog.querySelector("[name='subtype']").value = source.dataset.subtype;
    dialog.querySelector("[name='focus']").value = source.dataset.focus;
  },
);
