// Lab Access (Exam Manager): open / close student sign-in, client addresses, who is online.

const ROLES = { exam_manager: ["Exam Manager", "badge-info"], examiner: ["Examiner", "badge-neutral"], student: ["Student", "badge-success"] };
const message = document.getElementById("message");
let me = null;
let status = null;

function renderAccess() {
  const open = status.student_access === "open";
  document.getElementById("access-badge").innerHTML = open
    ? '<span class="badge badge-success">Open</span>' : '<span class="badge badge-error">Closed</span>';
  const box = document.getElementById("access-box");
  box.className = `flex flex-wrap items-center justify-between gap-gutter-md rounded border px-gutter-md py-gutter-md ${
    open ? "border-success bg-success-container text-on-success-container" : "border-outline-variant bg-surface-container-low text-on-surface"}`;
  document.getElementById("access-text").textContent = open
    ? "Students can sign in now."
    : "Students cannot sign in. They see: \"Student access is closed. Please wait for the Exam Manager.\"";
  const button = document.getElementById("access-btn");
  button.textContent = open ? "Close student access" : "Open student access";
  button.className = `${open ? "btn-danger" : "btn-success"} px-gutter-lg`;

  document.getElementById("addresses").innerHTML = status.addresses.map((url) =>
    `<li class="rounded-sm bg-surface-container-low px-gutter-sm py-gutter-xs font-mono text-mono-md text-primary">${escapeHtml(url)}</li>`).join("") ||
    '<li class="font-body text-body-md text-error">No LAN address found. Check the network cable / settings.</li>';
}

function renderOnline() {
  const rows = status.online;
  document.getElementById("online-count").textContent = `${rows.length} signed in`;
  document.getElementById("online-rows").innerHTML = rows.map((o) => {
    const [role, style] = ROLES[o.role] || [o.role, "badge-neutral"];
    const reset = o.id === me.id ? '<span class="muted">this is you</span>'
      : `<button class="btn-secondary btn-sm text-revision hover:bg-revision-container" data-reset="${o.id}" data-name="${escapeHtml(o.name)}">Reset login</button>`;
    return `
      <tr>
        <td class="code">${escapeHtml(o.id_number)}</td>
        <td>${escapeHtml(o.name)}</td>
        <td><span class="badge ${style}">${role}</span></td>
        <td class="font-mono text-mono-md">${escapeHtml(o.ip || "—")}</td>
        <td class="tabular-nums text-on-surface-variant">${formatShortDate(o.last_seen_at)}</td>
        <td>${o.in_exam ? '<span class="badge badge-draft">In exam</span>' : ""}</td>
        <td class="text-right">${reset}</td>
      </tr>`;
  }).join("") || emptyRow(7, "Nobody is signed in");
}

// ---------- Activity log (audit) ----------
const AUDIT_EVENTS = {
  login: ["Signed in", "badge-success"],
  login_failed: ["Wrong sign-in", "badge-error"],
  login_locked: ["Locked (too many wrong)", "badge-error"],
  login_refused: ["Sign-in refused", "badge-draft"],
  logout: ["Signed out", "badge-neutral"],
  reset_login: ["Reset login", "badge-draft"],
  allow_relogin: ["Allow re-login", "badge-draft"],
  password_set: ["Password set", "badge-info"],
  student_access_open: ["Student access opened", "badge-info"],
  student_access_close: ["Student access closed", "badge-info"],
};
const auditSearch = document.getElementById("audit-search");
const auditAction = document.getElementById("audit-action");
auditAction.innerHTML += Object.entries(AUDIT_EVENTS).map(([value, [label]]) =>
  `<option value="${value}">${label}</option>`).join("");

async function loadAudit() {
  const params = new URLSearchParams({ limit: "200" });
  if (auditSearch.value.trim()) params.set("search", auditSearch.value.trim());
  if (auditAction.value) params.set("action", auditAction.value);
  const rows = await api("GET", "/server/audit-log?" + params);
  document.getElementById("audit-rows").innerHTML = rows.map((e) => {
    const [label, style] = AUDIT_EVENTS[e.action] || [e.action, "badge-neutral"];
    const account = e.id_number
      ? `<span class="code">${escapeHtml(e.id_number)}</span>${e.name ? ` ${escapeHtml(e.name)}` : ""}` : '<span class="muted">—</span>';
    return `
      <tr>
        <td class="tabular-nums text-on-surface-variant">${formatShortDate(e.at)}</td>
        <td><span class="badge ${style}">${label}</span></td>
        <td>${account}</td>
        <td>${e.by_name ? escapeHtml(e.by_name) : '<span class="muted">—</span>'}</td>
        <td class="font-mono text-mono-md">${escapeHtml(e.ip || "—")}</td>
        <td class="text-on-surface-variant">${escapeHtml(e.detail || "")}</td>
      </tr>`;
  }).join("") || emptyRow(6, "No activity found");
}

async function load() {
  try {
    status = await api("GET", "/server/status");
    renderAccess();
    renderOnline();
    await loadAudit();
  } catch (error) {
    showMessage(message, error.message);
  }
}

let auditTimer;
auditSearch.addEventListener("input", () => {
  clearTimeout(auditTimer);
  auditTimer = setTimeout(() => loadAudit().catch((error) => showMessage(message, error.message)), 300);
});
auditAction.addEventListener("change", () => loadAudit().catch((error) => showMessage(message, error.message)));

document.getElementById("access-btn").addEventListener("click", async () => {
  const open = status.student_access === "open";
  if (open && !(await confirmDialog({
    title: "Close student access?",
    message: "New student sign-ins will be refused. Students who are already signed in (for example during an exam) keep working.",
    confirmLabel: "Close access", danger: true,
  }))) return;
  try {
    status = await api("PUT", "/server/student-access", { open: !open });
    renderAccess();
    renderOnline();
    setAccessPill(status.student_access);
  } catch (error) {
    showMessage(message, error.message);
  }
});

document.getElementById("online-rows").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-reset]");
  if (!button) return;
  if (!(await confirmDialog({
    title: "Reset login?",
    message: `${button.dataset.name} will be signed out on the computer they are using now, and can then sign in on another computer.`,
    confirmLabel: "Reset login", danger: true,
  }))) return;
  try {
    await api("POST", `/accounts/${button.dataset.reset}/reset-login`);
    load();
  } catch (error) {
    showMessage(message, error.message);
  }
});

initPage("exam_manager").then((user) => {
  me = user;
  if (!user) return;
  load();
  setInterval(load, 15000);
});
