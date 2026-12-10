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
        <td class="font-mono">${escapeHtml(item.code)}</td>
        <td>${escapeHtml(item.name)}</td>
        <td>${item.is_active
          ? `<span class="badge bg-green-100 text-green-800">Active</span>`
          : `<span class="badge bg-gray-200 text-gray-700">Inactive</span>`}</td>
        <td class="space-x-1 text-right">
          <button class="btn-secondary btn-sm" data-action="rename" data-id="${item.id}" data-name="${escapeHtml(item.name)}">Edit name</button>
          <button class="${item.is_active ? "btn-danger" : "btn-primary"} btn-sm" data-action="toggle" data-id="${item.id}" data-active="${item.is_active}">
            ${item.is_active ? "Deactivate" : "Activate"}
          </button>
        </td>
      </tr>`).join("") || `<tr><td colspan="4" class="py-6 text-center text-gray-500">No data yet</td></tr>`;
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
      const name = prompt("New name:", button.dataset.name);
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

typeSelect.addEventListener("change", () => {
  showMessage(addMessage, "");
  loadItems();
});

initPage("exam_manager").then((user) => user && loadItems());
