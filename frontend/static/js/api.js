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
    // Not logged in (or session expired) -> back to login page
    if (response.status === 401 && !location.pathname.endsWith("/login.html")) {
      location.href = "/login.html";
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

/** Menu links per role, shown in <nav id="nav-links"> */
const NAV_LINKS = {
  exam_manager: [
    ["Question Bank", "/question-bank.html"],
    ["Excel", "/excel.html"],
    ["Exam Generator", "/manager/generator.html"],
    ["Exam Sessions", "/manager/exam-sessions.html"],
    ["Blueprints", "/manager/blueprints.html"],
    ["Accounts", "/manager/accounts.html"],
    ["Master Data", "/manager/master-data.html"],
  ],
  examiner: [
    ["Question Bank", "/question-bank.html"],
    ["Excel", "/excel.html"],
  ],
  student: [["My Exams", "/student/exams.html"]],
};

/**
 * Call at the top of every protected page.
 * Checks login + role, fills the header, and wires the Logout button.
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
      .map(([label, url]) => {
        const active = location.pathname === url ? " bg-blue-800 text-white" : "";
        return `<a href="${url}" class="nav-link${active}">${label}</a>`;
      })
      .join("");
  }
  const userName = document.getElementById("user-name");
  if (userName) userName.textContent = `${user.name} (${user.id_number})`;
  const logoutButton = document.getElementById("logout-btn"); // the exam page has no logout button
  if (logoutButton) {
    logoutButton.addEventListener("click", async () => {
      await api("POST", "/auth/logout");
      location.href = "/login.html";
    });
  }
  return user;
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
  draft: "bg-yellow-100 text-yellow-800",
  needs_revision: "bg-orange-100 text-orange-800",
  approved: "bg-green-100 text-green-800",
  retired: "bg-gray-200 text-gray-700",
};

function statusBadge(status) {
  return `<span class="badge ${STATUS_STYLES[status] || ""}">${escapeHtml(status.replace("_", " "))}</span>`;
}

/** Fill a <select> with master data. firstOption = label for an empty choice (optional). */
async function fillMasterSelect(select, masterType, firstOption, activeOnly = true) {
  const items = await api("GET", `/master/${masterType}?active_only=${activeOnly}`);
  select.innerHTML =
    (firstOption ? `<option value="">${escapeHtml(firstOption)}</option>` : "") +
    items.map((i) => `<option value="${escapeHtml(i.code)}">${escapeHtml(i.code)} — ${escapeHtml(i.name)}</option>`).join("");
}

/** Show an error message plus an optional list of details (e.g. rows from an import or generate). */
function showErrorWithDetails(element, error) {
  showMessage(element, error.message);
  if (error.details && error.details.length) {
    element.insertAdjacentHTML("beforeend",
      `<ul class="mt-2 list-disc pl-5">${error.details
        .map((d) => `<li>${d.row ? `Row ${d.row}: ` : ""}${escapeHtml(d.message)}</li>`).join("")}</ul>`);
  }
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
