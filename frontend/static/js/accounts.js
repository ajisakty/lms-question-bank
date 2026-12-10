const rows = document.getElementById("account-rows");
const searchInput = document.getElementById("search");
const roleFilter = document.getElementById("role-filter");
const addForm = document.getElementById("add-form");
const addMessage = document.getElementById("add-message");
const listMessage = document.getElementById("list-message");

const ROLE_LABELS = { examiner: "Examiner", exam_manager: "Exam Manager", student: "Student" };

async function loadAccounts() {
  const params = new URLSearchParams();
  if (searchInput.value.trim()) params.set("search", searchInput.value.trim());
  if (roleFilter.value) params.set("role", roleFilter.value);

  try {
    const accounts = await api("GET", "/accounts?" + params);
    rows.innerHTML = accounts.map(renderRow).join("") ||
      `<tr><td colspan="5" class="py-6 text-center text-gray-500">No accounts found</td></tr>`;
  } catch (error) {
    showMessage(listMessage, error.message);
  }
}

function renderRow(account) {
  const status = account.is_active
    ? `<span class="badge bg-green-100 text-green-800">Active</span>`
    : `<span class="badge bg-gray-200 text-gray-700">Inactive</span>`;

  // Exam Manager accounts are managed via the setup tool, not here.
  const actions = account.role === "exam_manager" ? "" : `
    <button class="btn-secondary btn-sm" data-action="rename" data-id="${account.id}" data-name="${escapeHtml(account.name)}">Edit name</button>
    <button class="${account.is_active ? "btn-danger" : "btn-primary"} btn-sm" data-action="toggle" data-id="${account.id}" data-active="${account.is_active}">
      ${account.is_active ? "Deactivate" : "Activate"}
    </button>`;

  return `
    <tr>
      <td class="font-mono">${escapeHtml(account.id_number)}</td>
      <td>${escapeHtml(account.name)}</td>
      <td>${ROLE_LABELS[account.role] || account.role}</td>
      <td>${status}</td>
      <td class="space-x-1 text-right">${actions}</td>
    </tr>`;
}

addForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const account = await api("POST", "/accounts", {
      id_number: document.getElementById("new-id-number").value,
      name: document.getElementById("new-name").value,
      role: document.getElementById("new-role").value,
    });
    showMessage(addMessage, `${ROLE_LABELS[account.role]} ${account.name} (${account.id_number}) added.`, "success");
    addForm.reset();
    loadAccounts();
  } catch (error) {
    showMessage(addMessage, error.message);
  }
});

// One click handler for all buttons in the table
rows.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  const id = button.dataset.id;
  showMessage(listMessage, "");

  try {
    if (button.dataset.action === "rename") {
      const name = prompt("New name:", button.dataset.name);
      if (name === null) return;
      await api("PUT", `/accounts/${id}`, { name });
    } else if (button.dataset.action === "toggle") {
      const isActive = button.dataset.active === "true";
      if (isActive && !confirm("Deactivate this account? The user will no longer be able to log in.")) return;
      await api("PUT", `/accounts/${id}`, { is_active: !isActive });
    }
    loadAccounts();
  } catch (error) {
    showMessage(listMessage, error.message);
  }
});

// ---------- Import students ----------
document.getElementById("import-btn").addEventListener("click", async () => {
  const importMessage = document.getElementById("import-message");
  const file = document.getElementById("import-file").files[0];
  if (!file) return showMessage(importMessage, "Choose an .xlsx file first");
  const data = new FormData();
  data.append("file", file);
  try {
    const result = await api("POST", "/accounts/import-students", data);
    showMessage(importMessage, `${result.imported} student(s) imported.`, "success");
    document.getElementById("import-file").value = "";
    loadAccounts();
  } catch (error) {
    showErrorWithDetails(importMessage, error);
  }
});

let searchTimer;
searchInput.addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(loadAccounts, 300);
});
roleFilter.addEventListener("change", loadAccounts);

initPage("exam_manager").then((user) => user && loadAccounts());
