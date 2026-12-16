// Shared helpers for every page. Load this file BEFORE the page's own JS file.

/**
 * Call the backend API.
 *   api("GET", "/accounts")
 *   api("POST", "/accounts", { id_number: "E001", name: "Budi" })
 *   api("POST", "/questions/1/image", formData)
 * Returns the JSON body. Throws Error(message) when the request fails.
 */
async function api(method, url, body) {
  const options = { method, credentials: "same-origin", headers: {} };
  if (body instanceof FormData) {
    options.body = body;
  } else if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }

  const response = await fetch("/api" + url, options);
  if (response.status === 204) return null;

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    // Not logged in (or the session ended) -> back to login page, with the reason
    if (response.status === 401 && !location.pathname.endsWith("/login.html")) {
      location.href = "/login.html" + (data && data.message && data.message !== "Please log in"
        ? "?reason=" + encodeURIComponent(data.message) : "");
    }
    const error = new Error((data && data.message) || "Request failed");
    error.code = data && data.code;       // e.g. "EXAM_FINISHED", "DEVICE_LOCKED"
    error.details = data && data.details; // e.g. list of row errors from an Excel import
    throw error;
  }
  return data;
}

/** Start page of each role. */
function homePageFor(role) {
  if (role === "exam_manager") return "/question-bank.html";
  if (role === "examiner") return "/question-bank.html";
  if (role === "student") return "/student/exams.html";
  return "/login.html";
}

/** Sidebar icons (inline SVG paths, from the Stitch design). */
const NAV_ICONS = {
  "question-bank": '<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"></path><path d="M8 7h6"></path><path d="M8 11h8"></path>',
  excel: '<path d="M14.5 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7.5L14.5 2z"></path><polyline points="14 2 14 8 20 8"></polyline><path d="M8 13h2"></path><path d="M8 17h2"></path><path d="M14 13h2"></path><path d="M14 17h2"></path>',
  generator: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><path d="M9 15h6"></path><path d="M12 18v-6"></path>',
  sessions: '<rect width="18" height="18" x="3" y="4" rx="2" ry="2"></rect><line x1="16" x2="16" y1="2" y2="6"></line><line x1="8" x2="8" y1="2" y2="6"></line><line x1="3" x2="21" y1="10" y2="10"></line><path d="m9 16 2 2 4-4"></path>',
  blueprints: '<rect width="7" height="7" x="3" y="3" rx="1"></rect><rect width="7" height="7" x="14" y="3" rx="1"></rect><rect width="7" height="7" x="14" y="14" rx="1"></rect><rect width="7" height="7" x="3" y="14" rx="1"></rect>',
  accounts: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"></path><circle cx="9" cy="7" r="4"></circle><path d="M22 21v-2a4 4 0 0 0-3-3.87"></path><path d="M16 3.13a4 4 0 0 1 0 7.75"></path>',
  courses: '<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"></path>',
  analysis: '<path d="M3 3v18h18"></path><path d="m19 9-5 5-4-4-3 3"></path>',
  access: '<rect width="20" height="14" x="2" y="3" rx="2"></rect><path d="M8 21h8M12 17v4"></path>',
  master: '<ellipse cx="12" cy="5" rx="9" ry="3"></ellipse><path d="M3 5v14a9 3 0 0 0 18 0V5"></path><path d="M3 12a9 3 0 0 0 18 0"></path>',
};

/** Menu links per role, shown in <nav id="nav-links">: [label, url, icon, extra urls that also mark it active] */
const NAV_LINKS = {
  exam_manager: [
    ["Question Bank", "/question-bank.html", "question-bank", ["/question-detail.html"]],
    ["Excel", "/excel.html", "excel"],
    ["Exam Generator", "/manager/generator.html", "generator"],
    ["Exam Sessions", "/manager/exam-sessions.html", "sessions", ["/manager/exam-session.html"]],
    ["Exam Analysis", "/manager/exam-analysis.html", "analysis"],
    ["Courses", "/manager/courses.html", "courses", ["/manager/course.html"]],
    ["Blueprints", "/manager/blueprints.html", "blueprints"],
    ["Accounts", "/manager/accounts.html", "accounts"],
    ["Lab Access", "/manager/access.html", "access"],
    ["Master Data", "/manager/master-data.html", "master"],
  ],
  examiner: [
    ["Question Bank", "/question-bank.html", "question-bank", ["/question-detail.html"]],
    ["Excel", "/excel.html", "excel"],
  ],
  student: [["My Courses", "/student/courses.html", null, ["/student/course.html"]], ["My Exams", "/student/exams.html"]],
};

/**
 * Call at the top of every protected page.
 * Checks login + role, fills the sidebar and header, and wires the Logout button.
 * requiredRole = null allows every logged-in role.
 */
async function initPage(requiredRole) {
  const user = await api("GET", "/auth/me");
  if (requiredRole && user.role !== requiredRole) {
    location.href = homePageFor(user.role);
    return null;
  }
  const nav = document.getElementById("nav-links");
  if (nav) {
    nav.innerHTML = (NAV_LINKS[user.role] || [])
      .map(([label, url, icon, alsoActive]) => {
        const active = location.pathname === url || (alsoActive || []).includes(location.pathname);
        const svg = icon
          ? `<svg class="h-5 w-5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${NAV_ICONS[icon]}</svg>`
          : "";
        return `<a href="${url}" title="${label}" class="nav-link${active ? " nav-link-active" : ""}"${active ? ' aria-current="page"' : ""}>${svg}<span class="sidebar-label whitespace-nowrap">${label}</span></a>`;
      })
      .join("");
  }
  setupSidebarToggle();
  const userName = document.getElementById("user-name");
  if (userName) userName.textContent = user.name;
  const userId = document.getElementById("user-id");
  if (userId) userId.textContent = user.id_number;
  // Keep this login alive while the page is open (one login per account; it ends
  // 5 minutes after the last page is closed). Also notices a Reset login quickly.
  if (!window.loginPing) window.loginPing = setInterval(() => api("GET", "/auth/me").catch(() => {}), 60000);
  if (user.role === "exam_manager") {
    api("GET", "/server/status").then((s) => setAccessPill(s.student_access)).catch(() => {});
  }
  const logoutButton = document.getElementById("logout-btn"); // the exam page has no logout button
  if (logoutButton) {
    logoutButton.addEventListener("click", async () => {
      await api("POST", "/auth/logout");
      location.href = "/login.html";
    });
  }
  return user;
}

/** Exam Manager header: "Students: Open/Closed" pill, links to Lab Access. state = "open" | "closed". */
function setAccessPill(state) {
  const userName = document.getElementById("user-name");
  if (!userName) return;
  let pill = document.getElementById("access-pill");
  if (!pill) {
    pill = document.createElement("a");
    pill.id = "access-pill";
    pill.href = "/manager/access.html";
    userName.before(pill);
  }
  const open = state === "open";
  pill.className = `badge ${open ? "badge-success" : "badge-error"} whitespace-nowrap hover:underline`;
  pill.textContent = `Students: ${open ? "Open" : "Closed"}`;
  pill.title = "Student access — click to change";
}

/** Expand / collapse the sidebar (<aside id="app-sidebar">). The choice is remembered in this browser. */
function setupSidebarToggle() {
  const sidebar = document.getElementById("app-sidebar");
  const toggle = document.getElementById("sidebar-toggle");
  if (!sidebar || !toggle) return;
  const apply = (expanded) => {
    toggle.setAttribute("aria-expanded", String(expanded));
    sidebar.classList.toggle("w-64", expanded);
    sidebar.classList.toggle("w-16", !expanded);
    sidebar.querySelectorAll(".sidebar-label, .sidebar-logo").forEach((el) => { el.hidden = !expanded; });
  };
  apply(localStorage.getItem("sidebar") !== "collapsed");
  toggle.addEventListener("click", () => {
    const expanded = toggle.getAttribute("aria-expanded") !== "true";
    localStorage.setItem("sidebar", expanded ? "expanded" : "collapsed");
    apply(expanded);
  });
}

/** ALWAYS use this when putting user data inside innerHTML. */
function escapeHtml(value) {
  return String(value === null || value === undefined ? "" : value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

/** Show a message in an element. type = "error" | "success". Empty text hides it. */
function showMessage(element, text, type = "error") {
  element.textContent = text;
  element.className = type === "error" ? "alert-error" : "alert-success";
  element.hidden = !text;
}

/** Read a value from the page URL, e.g. getParam("id") for /question-detail.html?id=5 */
function getParam(name) {
  return new URLSearchParams(location.search).get(name);
}

/** Format an ISO datetime from the API (UTC) in the local time zone. */
function formatDate(value) {
  return value ? new Date(value).toLocaleString() : "";
}

const STATUS_STYLES = {
  draft: "badge-draft",
  needs_revision: "badge-revision",
  approved: "badge-success",
  retired: "badge-neutral",
};

const STATUS_LABELS = { draft: "Draft", needs_revision: "Needs revision", approved: "Approved", retired: "Retired" };

function statusBadge(status) {
  return `<span class="badge ${STATUS_STYLES[status] || "badge-neutral"}">${escapeHtml(STATUS_LABELS[status] || status)}</span>`;
}

/**
 * Fill a <select> with master data. firstOption = label for an empty choice (optional).
 * params = parent filter, e.g. { aircraft_type: "A330" } or { aircraft_type: "A330", ata_chapter: "21" }.
 * The same code can exist under several parents (ATA "21" per aircraft): it is listed once.
 */
async function fillMasterSelect(select, masterType, firstOption, activeOnly = true, params = {}) {
  const query = new URLSearchParams({ active_only: activeOnly });
  Object.entries(params).forEach(([key, value]) => { if (value) query.set(key, value); });
  const items = await api("GET", `/master/${masterType}?${query}`);
  const seen = new Set();
  const unique = items.filter((i) => !seen.has(i.code) && seen.add(i.code));
  select.innerHTML =
    (firstOption ? `<option value="">${escapeHtml(firstOption)}</option>` : "") +
    unique.map((i) => `<option value="${escapeHtml(i.code)}">${escapeHtml(i.code)} — ${escapeHtml(i.name)}</option>`).join("");
}

/** Select a value; if it is not in the list (e.g. inactive master data) add it as an extra option. */
function selectValue(select, value) {
  if (value && ![...select.options].some((o) => o.value === value)) {
    select.add(new Option(`${value} (inactive)`, value));
  }
  select.value = value || "";
}

/**
 * Link the Aircraft -> ATA chapter -> ATA sub-chapter selects (sub is optional):
 * the ATA list only shows the chapters of the chosen aircraft, the sub-chapter list only
 * those of the chosen chapter. requireParent = child stays disabled until its parent is chosen
 * (forms); otherwise an empty parent lists every child (filters).
 * Returns { setValues(aircraft, ata, sub) } to fill the three selects in order.
 */
function linkMasterSelects({ aircraft, ata, sub = null, ataLabel = "Select…", subLabel = "Select…", activeOnly = true,
  requireParent = true, onChange = null }) {
  async function loadAta() {
    ata.disabled = requireParent && !aircraft.value;
    if (ata.disabled) {
      ata.innerHTML = `<option value="">Select aircraft first</option>`;
      return;
    }
    await fillMasterSelect(ata, "ata-chapters", ataLabel, activeOnly, { aircraft_type: aircraft.value });
  }
  async function loadSub() {
    if (!sub) return;
    sub.disabled = requireParent && !ata.value;
    if (sub.disabled) {
      sub.innerHTML = `<option value="">Select ATA chapter first</option>`;
      return;
    }
    await fillMasterSelect(sub, "ata-sub-chapters", subLabel, activeOnly,
      { aircraft_type: aircraft.value, ata_chapter: ata.value });
  }
  aircraft.addEventListener("change", async () => {
    await loadAta();
    await loadSub();
    if (onChange) onChange();
  });
  ata.addEventListener("change", async () => {
    await loadSub();
    if (onChange) onChange();
  });
  if (sub && onChange) sub.addEventListener("change", onChange);
  return {
    async setValues(aircraftValue, ataValue, subValue) {
      selectValue(aircraft, aircraftValue);
      await loadAta();
      selectValue(ata, ataValue);
      await loadSub();
      if (sub) selectValue(sub, subValue);
    },
  };
}

/** A question's code, or a placeholder while it has none (the Exam Manager adds it when approving). */
function questionLabel(q) {
  return q.code || `No code yet · #${q.id}`;
}

/** Show an error message plus an optional list of details (e.g. rows from an import or generate). */
function showErrorWithDetails(element, error) {
  showMessage(element, error.message);
  if (error.details && error.details.length) {
    element.insertAdjacentHTML("beforeend",
      `<ul class="mt-gutter-sm list-disc pl-5">${error.details
        .map((d) => `<li>${d.row ? `Row ${d.row}: ` : ""}${escapeHtml(d.message)}</li>`).join("")}</ul>`);
  }
}

/** Short date + time for tables, e.g. "10 Dec 16:36". */
function formatShortDate(value) {
  if (!value) return "";
  const d = new Date(value);
  return `${d.toLocaleDateString([], { day: "2-digit", month: "short" })} ${d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false })}`;
}

/** 2790 -> "46 min 30 s" */
function formatSeconds(seconds) {
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  return `${minutes} min${rest ? ` ${rest} s` : ""}`;
}

/** Question levels are fixed (not master data). */
const LEVELS = { 1: "Easy", 2: "Medium", 3: "Hard" };

/** "Level 2 (Medium)" */
function levelLabel(level) {
  return `Level ${level} (${LEVELS[level] || "?"})`;
}

/** Fill a <select> with the 3 levels. firstOption = label for an empty choice (optional). */
function fillLevelSelect(select, firstOption) {
  select.innerHTML = (firstOption ? `<option value="">${escapeHtml(firstOption)}</option>` : "") +
    Object.entries(LEVELS).map(([value, name]) => `<option value="${value}">${value} — ${name}</option>`).join("");
}

/** Exam session status badge: draft / open / closed */
const SESSION_STATUS = {
  draft: ["Draft", "badge-draft"],
  open: ["Open", "badge-success"],
  closed: ["Closed", "badge-neutral"],
};

function sessionBadge(status) {
  const [label, style] = SESSION_STATUS[status] || [status, "badge-neutral"];
  return `<span class="badge ${style}">${escapeHtml(label)}</span>`;
}

/** Segmented filter buttons (<div class="segmented"> with <button data-value>). Calls onChange(value). */
function setupSegmented(group, onChange) {
  group.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-value]");
    if (!button) return;
    group.querySelectorAll("button[data-value]").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
    onChange(button.dataset.value);
  });
}

/** One row spanning the whole table, for "no data" / "loading" text. */
function emptyRow(colspan, text) {
  return `<tr><td colspan="${colspan}" class="py-gutter-xl text-center text-on-surface-variant">${escapeHtml(text)}</td></tr>`;
}

/** Level badge: Level 1 green, Level 2 amber, Level 3 red. full = "Level 2 (Medium)" instead of "Level 2". */
function levelBadge(level, full = false) {
  const style = { 1: "badge-success", 2: "badge-draft", 3: "badge-error" }[level] || "badge-neutral";
  return `<span class="badge ${style}">${full ? levelLabel(level) : `Level ${level}`}</span>`;
}

/** Summary separator dot */
const DOT = '<span class="text-outline-variant" aria-hidden="true">·</span>';

/**
 * Styled replacement for confirm() / prompt(). Returns a Promise.
 *   await confirmDialog({ title: "Retire question?", message: "...", confirmLabel: "Retire", danger: true }) -> true / false
 *   await confirmDialog({ title: "Request revision", input: "textarea", inputLabel: "Revision note" })   -> text / null
 * With `input` ("text" or "textarea") the dialog asks for a value; `value` = starting text, `required` = cannot be empty.
 */
function confirmDialog({ title, message = "", confirmLabel = "OK", cancelLabel = "Cancel", danger = false,
  input = null, inputLabel = "", value = "", required = true }) {
  return new Promise((resolve) => {
    const box = document.createElement("div");
    box.className = "fixed inset-0 z-50 flex items-center justify-center bg-inverse-surface/50 p-gutter-lg";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-modal", "true");
    box.dataset.confirmDialog = "";
    const field = input === "textarea"
      ? `<textarea rows="4" class="input" data-dialog-input></textarea>`
      : `<input type="${input === "password" ? "password" : "text"}" class="input" data-dialog-input${input === "password" ? ' autocomplete="new-password"' : ""}>`;
    box.innerHTML = `
      <form class="flex w-full max-w-md flex-col gap-gutter-md rounded-md border border-outline-variant bg-surface-container-lowest p-gutter-lg shadow-xl">
        <div class="flex items-start justify-between gap-gutter-sm">
          <h2 class="font-headline text-headline-md text-on-surface">${escapeHtml(title)}</h2>
          <button type="button" data-dialog-cancel aria-label="Close dialog" class="rounded p-gutter-xs text-on-surface-variant hover:bg-surface-container-low">
            <svg class="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"></path></svg>
          </button>
        </div>
        ${message ? `<p class="whitespace-pre-line font-body text-body-md text-on-surface-variant">${escapeHtml(message)}</p>` : ""}
        ${input ? `<label class="flex flex-col gap-gutter-xs">${inputLabel ? `<span class="font-label text-label-md text-on-surface">${escapeHtml(inputLabel)}</span>` : ""}${field}</label>` : ""}
        <div class="flex items-center justify-end gap-gutter-sm border-t border-outline-variant pt-gutter-sm">
          <button type="button" data-dialog-cancel class="btn-secondary">${escapeHtml(cancelLabel)}</button>
          <button type="submit" class="${danger ? "btn-danger" : "btn-primary"}">${escapeHtml(confirmLabel)}</button>
        </div>
      </form>`;
    const form = box.querySelector("form");
    const field_ = box.querySelector("[data-dialog-input]");
    const submit = box.querySelector("button[type=submit]");
    const close = (result) => {
      document.removeEventListener("keydown", onKey);
      box.remove();
      resolve(result);
    };
    const onKey = (event) => { if (event.key === "Escape") close(input ? null : false); };
    if (field_) {
      field_.value = value;
      const check = () => { submit.disabled = required && !field_.value.trim(); };
      field_.addEventListener("input", check);
      check();
    }
    box.querySelectorAll("[data-dialog-cancel]").forEach((b) => b.addEventListener("click", () => close(input ? null : false)));
    box.addEventListener("click", (event) => { if (event.target === box) close(input ? null : false); });
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      // a password is kept exactly as typed (spaces included)
      close(input ? (input === "password" ? field_.value : field_.value.trim()) : true);
    });
    document.addEventListener("keydown", onKey);
    document.body.appendChild(box);
    (field_ || submit).focus();
  });
}

let grammarChecklistCache = null;

/**
 * Approve dialog for the Exam Manager: every grammar checklist item must be ticked and the
 * question code filled in. A new version keeps the code of the question it replaces (read-only).
 * Resolves to { code, grammar_checklist } or null when cancelled.
 */
async function approveDialog(question) {
  grammarChecklistCache = grammarChecklistCache || await api("GET", "/questions/grammar-checklist");
  const checklist = grammarChecklistCache;
  const locked = question.previous_version_id !== null && question.previous_version_id !== undefined;
  return new Promise((resolve) => {
    const box = document.createElement("div");
    box.className = "fixed inset-0 z-50 flex items-center justify-center bg-inverse-surface/50 p-gutter-lg";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-modal", "true");
    box.setAttribute("aria-labelledby", "approve-title");
    box.dataset.confirmDialog = "";
    box.innerHTML = `
      <form class="flex w-full max-w-lg flex-col gap-gutter-md rounded-md border border-outline-variant bg-surface-container-lowest p-gutter-lg shadow-xl">
        <div class="flex items-start justify-between gap-gutter-sm">
          <div class="flex flex-col gap-gutter-xs">
            <h2 id="approve-title" class="font-headline text-headline-md text-on-surface">Approve question</h2>
            <p class="font-body text-body-md text-on-surface-variant">${escapeHtml(questionLabel(question))} · ${escapeHtml(question.aircraft_type)} · ATA ${escapeHtml(question.ata_chapter)} › ${escapeHtml(question.ata_sub_chapter || "")}</p>
          </div>
          <button type="button" data-dialog-cancel aria-label="Close dialog" class="rounded p-gutter-xs text-on-surface-variant hover:bg-surface-container-low">
            <svg class="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"></path></svg>
          </button>
        </div>
        <fieldset class="flex flex-col gap-gutter-sm rounded border border-outline-variant p-gutter-md">
          <legend class="px-gutter-xs font-label text-label-md text-on-surface">Grammar checklist (all items required)</legend>
          ${checklist.map((item) => `
            <label class="flex cursor-pointer items-start gap-gutter-sm font-body text-body-md text-on-surface">
              <input type="checkbox" value="${escapeHtml(item.key)}" data-check class="mt-1 h-4 w-4 rounded-sm border-outline text-primary focus:ring-primary">
              <span>${escapeHtml(item.label)}</span>
            </label>`).join("")}
        </fieldset>
        <label class="flex flex-col gap-gutter-xs">
          <span class="font-label text-label-md text-on-surface">Question Code</span>
          <input type="text" maxlength="50" data-code autocomplete="off" placeholder="e.g. A330-21-1-001"
            class="input font-mono text-mono-md read-only:bg-surface-container-low">
          <span class="helper">${locked ? "A new version keeps the code of the question it replaces." : "Required and must be unique."}</span>
        </label>
        <div class="flex items-center justify-end gap-gutter-sm border-t border-outline-variant pt-gutter-sm">
          <button type="button" data-dialog-cancel class="btn-secondary">Cancel</button>
          <button type="submit" class="btn-success">Approve</button>
        </div>
      </form>`;
    const form = box.querySelector("form");
    const code = box.querySelector("[data-code]");
    const checks = [...box.querySelectorAll("[data-check]")];
    const submit = box.querySelector("button[type=submit]");
    code.value = question.code || "";
    code.readOnly = locked;
    const update = () => { submit.disabled = !code.value.trim() || checks.some((c) => !c.checked); };
    form.addEventListener("input", update);
    form.addEventListener("change", update);
    update();

    const close = (result) => {
      document.removeEventListener("keydown", onKey);
      box.remove();
      resolve(result);
    };
    const onKey = (event) => { if (event.key === "Escape") close(null); };
    box.querySelectorAll("[data-dialog-cancel]").forEach((b) => b.addEventListener("click", () => close(null)));
    box.addEventListener("click", (event) => { if (event.target === box) close(null); });
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      close({ code: code.value.trim(), grammar_checklist: checks.map((c) => c.value) });
    });
    document.addEventListener("keydown", onKey);
    document.body.appendChild(box);
    (locked ? checks[0] : code).focus();
  });
}
