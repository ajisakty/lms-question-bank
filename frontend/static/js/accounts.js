const rows = document.getElementById("account-rows");
const searchInput = document.getElementById("search");
let roleFilter = "";
let me = null;  // the logged-in Exam Manager (cannot reset their own login here: use Logout)
const addForm = document.getElementById("add-form");
const addMessage = document.getElementById("add-message");
const listMessage = document.getElementById("list-message");

const ROLE_LABELS = { examiner: "Examiner", exam_manager: "Exam Manager", student: "Student" };

async function loadAccounts() {
  const params = new URLSearchParams();
  if (searchInput.value.trim()) params.set("search", searchInput.value.trim());
  if (roleFilter) params.set("role", roleFilter);

  try {
    const accounts = await api("GET", "/accounts?" + params);
    rows.innerHTML = accounts.map(renderRow).join("") ||
      emptyRow(5, "No accounts found");
  } catch (error) {
    showMessage(listMessage, error.message);
  }
}

function renderRow(account) {

  const status = account.is_active
    ? '<span class="badge badge-success">Active</span>'
    : '<span class="badge badge-neutral">Inactive</span>';
  const signedIn = account.logged_in ? ' <span class="badge badge-info">Signed in</span>' : "";
  const noPassword = account.role === "examiner" && !account.has_password
    ? ' <span class="badge badge-neutral" title="This examiner cannot sign in until a password is set">No password</span>' : "";
  const setPassword = account.role === "examiner"
    ? `<button class="btn-secondary btn-sm text-primary" data-action="password" data-id="${account.id}" data-name="${escapeHtml(account.name)}">${account.has_password ? "Reset password" : "Set password"}</button>` : "";
  const reset = account.logged_in && account.id !== me.id ? `<button class="btn-secondary btn-sm text-revision hover:bg-revision-container" data-action="reset-login" data-id="${account.id}" data-name="${escapeHtml(account.name)}">Reset login</button>` : "";

  // Exam Manager accounts are managed via the setup tool, not here (only Reset login).
  const actions = account.role === "exam_manager" ? (reset || '<span class="muted">—</span>') : `
    <div class="inline-flex items-center gap-gutter-xs">
      ${reset}
      ${setPassword}
      <button class="btn-secondary btn-sm text-primary" data-action="rename" data-id="${account.id}" data-name="${escapeHtml(account.name)}">Edit name</button>
      <button class="btn-secondary btn-sm ${account.is_active ? "text-retired hover:bg-retired-container" : "border-success text-success hover:bg-success-container"}" data-action="toggle" data-id="${account.id}" data-active="${account.is_active}">
        ${account.is_active ? "Deactivate" : "Activate"}
      </button>
    </div>`;

  return `
    <tr>
      <td class="code">${escapeHtml(account.id_number)}</td>
      <td>${escapeHtml(account.name)}</td>
      <td class="font-label text-label-md">${ROLE_LABELS[account.role] || account.role}</td>
      <td>${status}${signedIn}${noPassword}</td>
      <td class="text-right">${actions}</td>
    </tr>`;
}

// Examiners sign in with a password (set here); students have none.
const newRole = document.getElementById("new-role");
const newPassword = document.getElementById("new-password");
function showPasswordField() {
  const examiner = newRole.value === "examiner";
  document.getElementById("new-password-field").hidden = !examiner;
  newPassword.required = examiner;
}
newRole.addEventListener("change", showPasswordField);
addForm.addEventListener("reset", () => setTimeout(showPasswordField));

addForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const account = await api("POST", "/accounts", {
      id_number: document.getElementById("new-id-number").value,
      name: document.getElementById("new-name").value,
      role: newRole.value,
      password: newRole.value === "examiner" ? newPassword.value : null,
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
      const name = await confirmDialog({ title: "Edit name", input: "text", inputLabel: "Name", value: button.dataset.name, confirmLabel: "Save" });
      if (name === null) return;
      await api("PUT", `/accounts/${id}`, { name });
    } else if (button.dataset.action === "toggle") {
      const isActive = button.dataset.active === "true";
      if (isActive && !(await confirmDialog({ title: "Deactivate account?", message: "The user will no longer be able to log in.", confirmLabel: "Deactivate", danger: true }))) return;
      await api("PUT", `/accounts/${id}`, { is_active: !isActive });
    } else if (button.dataset.action === "password") {
      const password = await confirmDialog({
        title: `Password for ${button.dataset.name}`,
        message: "At least 6 characters. Give it to the examiner in person. If they are signed in now, they are signed out.",
        input: "password", inputLabel: "New password", confirmLabel: "Save password",
      });
      if (password === null) return;
      await api("PUT", `/accounts/${id}/password`, { password });
      showMessage(listMessage, `Password saved for ${button.dataset.name}.`, "success");
    } else if (button.dataset.action === "reset-login") {
      if (!(await confirmDialog({
        title: "Reset login?",
        message: `${button.dataset.name} will be signed out on the computer they are using now, and can then sign in on another computer.`,
        confirmLabel: "Reset login", danger: true,
      }))) return;
      await api("POST", `/accounts/${id}/reset-login`);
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
setupSegmented(document.getElementById("role-filter"), (value) => {
  roleFilter = value;
  loadAccounts();
});

initPage("exam_manager").then((user) => {
  me = user;
  if (user) loadAccounts();
});
