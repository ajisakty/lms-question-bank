const typeSelect = document.getElementById("master-type");
const rows = document.getElementById("rows");
const addForm = document.getElementById("add-form");
const addMessage = document.getElementById("add-message");
const listMessage = document.getElementById("list-message");

async function loadItems() {
  try {
    const items = await api("GET", `/master/${typeSelect.value}?active_only=false`);
    rows.innerHTML = items.map((item) => `
      <tr>
        <td class="code">${escapeHtml(item.code)}</td>
        <td>${escapeHtml(item.name)}</td>
        <td>${item.is_active
          ? '<span class="badge badge-success">Active</span>'
          : '<span class="badge badge-neutral">Inactive</span>'}</td>
        <td class="text-right">
          <div class="inline-flex items-center gap-gutter-xs">
            <button class="btn-secondary btn-sm text-primary" data-action="rename" data-id="${item.id}" data-name="${escapeHtml(item.name)}">Edit name</button>
            <button class="btn-secondary btn-sm ${item.is_active ? "text-retired hover:bg-retired-container" : "border-success text-success hover:bg-success-container"}" data-action="toggle" data-id="${item.id}" data-active="${item.is_active}">
              ${item.is_active ? "Deactivate" : "Activate"}
            </button>
          </div>
        </td>
      </tr>`).join("") || emptyRow(4, "No data yet");
  } catch (error) {
    showMessage(listMessage, error.message);
  }
}

addForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const item = await api("POST", `/master/${typeSelect.value}`, {
      code: document.getElementById("new-code").value,
      name: document.getElementById("new-name").value,
    });
    showMessage(addMessage, `${item.code} added.`, "success");
    addForm.reset();
    loadItems();
  } catch (error) {
    showMessage(addMessage, error.message);
  }
});

rows.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  const url = `/master/${typeSelect.value}/${button.dataset.id}`;
  showMessage(listMessage, "");
  try {
    if (button.dataset.action === "rename") {
      const name = await confirmDialog({ title: "Edit name", input: "text", inputLabel: "Name", value: button.dataset.name, confirmLabel: "Save" });
      if (name === null) return;
      await api("PUT", url, { name });
    } else {
      await api("PUT", url, { is_active: button.dataset.active !== "true" });
    }
    loadItems();
  } catch (error) {
    showMessage(listMessage, error.message);
  }
});

const PLACEHOLDERS = {
  "aircraft-types": ["Add Aircraft Type", "e.g. A330", "e.g. Airbus A330-300"],
  "ata-chapters": ["Add ATA Chapter", "e.g. 21", "e.g. Air Conditioning"],
};

typeSelect.addEventListener("change", () => {
  showMessage(addMessage, "");
  const [title, codeHint, nameHint] = PLACEHOLDERS[typeSelect.value];
  document.getElementById("add-master-heading").textContent = title;
  document.getElementById("new-code").placeholder = codeHint;
  document.getElementById("new-name").placeholder = nameHint;
  loadItems();
});

initPage("exam_manager").then((user) => user && loadItems());
