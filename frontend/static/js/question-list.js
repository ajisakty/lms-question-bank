// Used by examiner/questions.html AND manager/review.html (see <body data-role="...">).
const role = document.body.dataset.role;
const isManager = role === "exam_manager";
const PAGE_SIZE = 20;
let page = 1;

const rows = document.getElementById("rows");
const message = document.getElementById("message");
const filters = {
  status: document.getElementById("filter-status"),
  aircraft_type: document.getElementById("filter-aircraft"),
  ata_chapter: document.getElementById("filter-ata"),
  level: document.getElementById("filter-level"),
  created_by: document.getElementById("filter-examiner"), // manager page only
  search: document.getElementById("filter-search"),
};

/** Current filter values as URL parameters (used by the list AND the export). */
function filterParams() {
  const params = new URLSearchParams();
  for (const [name, element] of Object.entries(filters)) {
    if (element && element.value.trim()) params.set(name, element.value.trim());
  }
  return params;
}

async function loadQuestions() {
  const params = filterParams();
  params.set("page", page);
  params.set("page_size", PAGE_SIZE);

  try {
    const result = await api("GET", "/questions?" + params);
    rows.innerHTML = result.items.map(renderRow).join("") ||
      `<tr><td colspan="6" class="py-6 text-center text-gray-500">No questions found</td></tr>`;

    const lastPage = Math.max(1, Math.ceil(result.total / PAGE_SIZE));
    document.getElementById("page-info").textContent = `Page ${page} of ${lastPage} (${result.total} questions)`;
    document.getElementById("prev-page").disabled = page <= 1;
    document.getElementById("next-page").disabled = page >= lastPage;
  } catch (error) {
    showMessage(message, error.message);
  }
}

function renderRow(q) {
  const text = q.question_text.length > 80 ? q.question_text.slice(0, 80) + "…" : q.question_text;
  const fourthColumn = isManager
    ? escapeHtml(q.created_by_name)
    : `<span class="text-orange-700">${escapeHtml(q.status === "needs_revision" ? q.revision_note : "")}</span>`;
  return `
    <tr>
      <td class="whitespace-nowrap font-mono">${escapeHtml(q.code)}</td>
      <td>${escapeHtml(text)}</td>
      <td>${statusBadge(q.status)}</td>
      <td>${fourthColumn}</td>
      <td class="whitespace-nowrap">${formatDate(q.updated_at)}</td>
      <td class="text-right"><a class="btn-secondary btn-sm" href="/question-detail.html?id=${q.id}">Open</a></td>
    </tr>`;
}

function reload() {
  page = 1;
  loadQuestions();
}

// ---------- Excel import / export ----------
const importFile = document.getElementById("import-file");
const importMessage = document.getElementById("import-message");

async function importExcel() {
  const file = importFile.files[0];
  if (!file) return showMessage(importMessage, "Choose an .xlsx file first");

  const data = new FormData();
  data.append("file", file);
  try {
    const result = await api("POST", "/questions/import", data);
    showMessage(importMessage, `${result.imported} question(s) imported as ${result.status}.`, "success");
    importFile.value = "";
    reload();
  } catch (error) {
    showMessage(importMessage, error.message);
    if (error.details) {
      // One line per wrong row, e.g. "Row 5: Option text cannot be empty"
      importMessage.insertAdjacentHTML("beforeend",
        `<ul class="mt-2 list-disc pl-5">${error.details
          .map((d) => `<li>Row ${d.row}: ${escapeHtml(d.message)}</li>`).join("")}</ul>`);
    }
  }
}

document.getElementById("import-btn").addEventListener("click", importExcel);
document.getElementById("export-btn").addEventListener("click", () => {
  location.href = "/api/questions/export?" + filterParams();
});

async function setup() {
  const user = await initPage(role);
  if (!user) return;

  await Promise.all([
    fillMasterSelect(filters.aircraft_type, "aircraft-types", "All aircraft", false),
    fillMasterSelect(filters.ata_chapter, "ata-chapters", "All ATA chapters", false),
    fillMasterSelect(filters.level, "levels", "All levels", false),
  ]);
  if (filters.created_by) {
    const examiners = await api("GET", "/accounts?role=examiner");
    filters.created_by.innerHTML = `<option value="">All examiners</option>` +
      examiners.map((e) => `<option value="${e.id}">${escapeHtml(e.name)}</option>`).join("");
  }

  for (const element of Object.values(filters)) {
    if (!element) continue;
    element.addEventListener(element.tagName === "INPUT" ? "input" : "change", reload);
  }
  document.getElementById("prev-page").addEventListener("click", () => { page--; loadQuestions(); });
  document.getElementById("next-page").addEventListener("click", () => { page++; loadQuestions(); });

  loadQuestions();
}

setup();
