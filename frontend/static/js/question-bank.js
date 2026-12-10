// Question Bank: dashboard cards, filters, question cards and the question form (modal).
// Examiner = own questions (create / edit / duplicate / delete / new version).
// Exam Manager = all questions (approve / request revision / retire).

const PAGE_SIZE = 20;
const MAX_IMAGE_BYTES = 3 * 1024 * 1024;
const ALLOWED_IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp"];

let user = null;
let page = 1;
let level = "";            // level filter from the segmented buttons
let questions = [];        // current page
let modal = null;          // { mode: "new" | "edit" | "duplicate" | "version", question }

const message = document.getElementById("message");
const filters = {
  search: document.getElementById("filter-search"),
  aircraft_type: document.getElementById("filter-aircraft"),
  ata_chapter: document.getElementById("filter-ata"),
  status: document.getElementById("filter-status"),
  created_by: document.getElementById("filter-examiner"),
};

// ======================= Loading =======================

function filterParams(includeLevelAndStatus = true) {
  const params = new URLSearchParams();
  for (const [name, element] of Object.entries(filters)) {
    if (!includeLevelAndStatus && name === "status") continue;
    if (element.value.trim()) params.set(name, element.value.trim());
  }
  if (includeLevelAndStatus && level) params.set("level", level);
  return params;
}

async function loadStats() {
  const stats = await api("GET", "/questions/stats?" + filterParams(false));
  document.getElementById("stat-total").textContent = stats.total;
  for (const n of [1, 2, 3]) document.getElementById(`stat-level-${n}`).textContent = stats.by_level[n];
  const s = stats.by_status;
  document.getElementById("stat-status").textContent =
    `Draft ${s.draft} · Needs revision ${s.needs_revision} · Approved ${s.approved} · Retired ${s.retired}`;
}

async function loadQuestions() {
  const params = filterParams();
  params.set("page", page);
  params.set("page_size", PAGE_SIZE);
  try {
    const result = await api("GET", "/questions?" + params);
    questions = result.items;
    document.getElementById("question-cards").innerHTML = questions.map(renderCard).join("") ||
      `<div class="card text-center text-gray-500">No questions found. Change the filters or add a question.</div>`;
    const lastPage = Math.max(1, Math.ceil(result.total / PAGE_SIZE));
    document.getElementById("page-info").textContent = `Page ${page} of ${lastPage} (${result.total} questions)`;
    document.getElementById("prev-page").disabled = page <= 1;
    document.getElementById("next-page").disabled = page >= lastPage;
  } catch (error) {
    showMessage(message, error.message);
  }
}

function reload() {
  page = 1;
  loadStats();
  loadQuestions();
}

// ======================= Question card =======================

function actionButtons(q) {
  const b = (action, label, style = "btn-secondary") =>
    `<button class="${style} btn-sm" data-action="${action}" data-id="${q.id}">${label}</button>`;
  const buttons = [];
  if (user.role === "examiner") {
    if (["draft", "needs_revision"].includes(q.status)) buttons.push(b("edit", "Edit", "btn-primary"));
    buttons.push(b("duplicate", "Duplicate"));
    if (q.status === "approved") buttons.push(b("version", "New Version"));
    if (q.status === "draft") buttons.push(b("delete", "Delete", "btn-danger"));
  } else if (user.role === "exam_manager") {
    if (q.status === "draft") {
      buttons.push(b("approve", "Approve", "btn-primary"));
      buttons.push(b("revision", "Request Revision"));
    }
    if (q.status === "approved") buttons.push(b("retire", "Retire", "btn-danger"));
  }
  buttons.push(`<a class="btn-secondary btn-sm" href="/question-detail.html?id=${q.id}">History</a>`);
  return buttons.join("");
}

function renderCard(q) {
  const options = Object.entries(q.options).map(([key, text]) => {
    const correct = key === q.correct_answer;
    return `<li class="rounded border px-3 py-1 ${correct ? "border-green-500 bg-green-50" : "border-gray-200"}">
      <span class="font-semibold">${key}.</span> ${escapeHtml(text)} ${correct ? `<span class="text-xs font-semibold text-green-700">(Key)</span>` : ""}</li>`;
  }).join("");
  const by = user.role === "exam_manager" ? ` · by ${escapeHtml(q.created_by_name)}` : "";
  return `
    <article class="card space-y-3 p-4">
      <div class="flex flex-wrap items-center gap-2 border-b border-gray-100 pb-2 text-sm text-gray-600">
        <span class="font-mono font-semibold text-gray-900">${escapeHtml(q.code)}</span>
        <span>· ${levelLabel(q.level)} · ${escapeHtml(q.aircraft_type)} · ATA ${escapeHtml(q.ata_chapter)} · ${q.option_count} options${by}</span>
        ${statusBadge(q.status)}
        <div class="ml-auto flex flex-wrap gap-1">${actionButtons(q)}</div>
      </div>
      ${q.status === "needs_revision" ? `<p class="alert-error">Revision note: ${escapeHtml(q.revision_note)}</p>` : ""}
      <p class="whitespace-pre-wrap text-gray-900">${escapeHtml(q.question_text)}</p>
      ${q.image_url ? `<img src="${q.image_url}" class="h-40 w-full rounded border bg-gray-50 object-contain" alt="Question image">` : ""}
      <ul class="space-y-1 text-sm">${options}</ul>
      ${q.reference ? `
        <button class="text-sm text-blue-700 underline" data-action="toggle-reference" data-id="${q.id}">Show reference</button>
        <p class="text-sm text-gray-600" data-reference="${q.id}" hidden>Reference: ${escapeHtml(q.reference)}</p>` : ""}
    </article>`;
}

// ======================= Card actions =======================

document.getElementById("question-cards").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const id = Number(button.dataset.id);
  const q = questions.find((item) => item.id === id);
  showMessage(message, "");

  try {
    switch (button.dataset.action) {
      case "toggle-reference": {
        const ref = document.querySelector(`[data-reference="${id}"]`);
        ref.hidden = !ref.hidden;
        button.textContent = ref.hidden ? "Show reference" : "Hide reference";
        return;
      }
      case "edit": return openModal("edit", q);
      case "duplicate": return openModal("duplicate", q);
      case "version": return openModal("version", q);
      case "delete":
        if (!confirm(`Delete question ${q.code} permanently?`)) return;
        await api("DELETE", `/questions/${id}`);
        break;
      case "approve":
        await api("PUT", `/questions/${id}/approve`);
        break;
      case "revision": {
        const note = prompt(`Revision note for ${q.code}:`);
        if (note === null) return;
        await api("PUT", `/questions/${id}/request-revision`, { revision_note: note });
        break;
      }
      case "retire":
        if (!confirm(`Retire question ${q.code}? It will no longer be used in exams.`)) return;
        await api("PUT", `/questions/${id}/retire`);
        break;
    }
    loadStats();
    loadQuestions();
  } catch (error) {
    showMessage(message, error.message);
  }
});

// ======================= Question form (modal) =======================

const form = document.getElementById("question-form");
const modalBox = document.getElementById("question-modal");
const modalMessage = document.getElementById("modal-message");
const imageInput = document.getElementById("image");

function showOptionD() {
  const useFour = form.elements.option_count.value === "4";
  document.querySelector('[data-option="D"]').hidden = !useFour;
  if (!useFour && form.correct_answer.value === "D") form.correct_answer.value = "";
}

/** Make sure a <select> contains the value (e.g. master data that was deactivated later). */
function selectValue(select, value) {
  if (![...select.options].some((o) => o.value === value)) {
    select.insertAdjacentHTML("beforeend", `<option value="${escapeHtml(value)}">${escapeHtml(value)} (inactive)</option>`);
  }
  select.value = value;
}

const MODAL_TITLES = { new: "New Question", edit: "Edit", duplicate: "Duplicate of", version: "New version of" };

function openModal(mode, q = null) {
  modal = { mode, question: q };
  form.reset();
  showMessage(modalMessage, "");
  document.getElementById("current-image").hidden = true;
  form.elements.code.readOnly = false;
  form.elements.code.classList.remove("bg-gray-100");
  document.getElementById("code-hint").textContent = "Required and must be unique.";
  document.getElementById("modal-title").textContent = q ? `${MODAL_TITLES[mode]} ${q.code}` : MODAL_TITLES.new;
  showMessage(document.getElementById("modal-note"),
    mode === "edit" && q.status === "needs_revision" ? `Revision note: ${q.revision_note}` : "");

  if (q) {
    form.elements.code.value = mode === "duplicate" ? "" : q.code;
    selectValue(form.elements.aircraft_type, q.aircraft_type);
    selectValue(form.elements.ata_chapter, q.ata_chapter);
    form.elements.level.value = String(q.level);
    form.elements.question_text.value = q.question_text;
    form.elements.reference.value = q.reference || "";
    form.elements.option_count.value = String(q.option_count);
    for (const [key, text] of Object.entries(q.options)) document.getElementById(`option-${key}`).value = text;
    form.correct_answer.value = q.correct_answer;
    // Duplicate = a new question without the image. Edit / new version show the current image.
    if (q.image_url && mode !== "duplicate") {
      document.getElementById("current-image").hidden = false;
      document.getElementById("current-image-preview").src = q.image_url;
      document.getElementById("remove-image-label").hidden = mode !== "edit";
    }
  }
  if (mode === "version" || (mode === "edit" && q.previous_version_id)) {
    form.elements.code.readOnly = true;
    form.elements.code.classList.add("bg-gray-100");
    document.getElementById("code-hint").textContent = "A new version keeps the same code as the question it replaces.";
  }
  showOptionD();
  modalBox.hidden = false;
}

function closeModal() {
  modalBox.hidden = true;
  modal = null;
  history.replaceState(null, "", location.pathname); // drop ?edit= / ?version=
}

function readForm() {
  const keys = form.elements.option_count.value === "4" ? ["A", "B", "C", "D"] : ["A", "B", "C"];
  const options = {};
  for (const key of keys) options[key] = document.getElementById(`option-${key}`).value;
  return {
    code: form.elements.code.value,
    question_text: form.elements.question_text.value,
    options,
    correct_answer: form.correct_answer.value,
    aircraft_type: form.elements.aircraft_type.value,
    ata_chapter: form.elements.ata_chapter.value,
    level: Number(form.elements.level.value),
    reference: form.elements.reference.value,
  };
}

function checkImage(file) {
  if (!file) return "";
  if (!ALLOWED_IMAGE_TYPES.includes(file.type)) return "Only JPEG, PNG and WEBP images are allowed";
  if (file.size > MAX_IMAGE_BYTES) return "Image must be 3 MB or smaller";
  return "";
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const file = imageInput.files[0];
  const imageError = checkImage(file);
  if (imageError) return showMessage(modalMessage, imageError);

  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    let saved;
    if (modal.mode === "edit") {
      saved = await api("PUT", `/questions/${modal.question.id}`, readForm());
    } else {
      const previous = modal.mode === "version" ? modal.question.id : null;
      saved = await api("POST", "/questions", { ...readForm(), previous_version_id: previous });
    }
    if (document.getElementById("remove-image").checked && saved.image && !file) {
      await api("DELETE", `/questions/${saved.id}/image`);
    }
    if (file) {
      const data = new FormData();
      data.append("file", file);
      await api("POST", `/questions/${saved.id}/image`, data);
    }
    closeModal();
    showMessage(message, `Question ${saved.code} saved.`, "success");
    loadStats();
    loadQuestions();
  } catch (error) {
    showMessage(modalMessage, error.message);
  } finally {
    button.disabled = false;
  }
});

form.elements.option_count.addEventListener("change", showOptionD);
imageInput.addEventListener("change", () => showMessage(modalMessage, checkImage(imageInput.files[0])));
document.getElementById("modal-close").addEventListener("click", closeModal);
document.getElementById("modal-cancel").addEventListener("click", closeModal);
document.getElementById("new-btn").addEventListener("click", () => openModal("new"));

// ======================= Filters & paging =======================

function highlightLevelButtons() {
  document.querySelectorAll("#level-buttons button").forEach((b) => {
    const active = b.dataset.level === level;
    b.classList.toggle("bg-blue-700", active);
    b.classList.toggle("text-white", active);
  });
}

document.getElementById("level-buttons").addEventListener("click", (event) => {
  if (event.target.dataset.level === undefined) return;
  level = event.target.dataset.level;
  highlightLevelButtons();
  reload();
});

let searchTimer;
for (const element of Object.values(filters)) {
  element.addEventListener(element.tagName === "INPUT" ? "input" : "change", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(reload, element.tagName === "INPUT" ? 300 : 0);
  });
}
document.getElementById("prev-page").addEventListener("click", () => { page--; loadQuestions(); });
document.getElementById("next-page").addEventListener("click", () => { page++; loadQuestions(); });

// ======================= Start =======================

async function setup() {
  user = await initPage(null);
  if (!user) return;
  if (user.role === "student") return (location.href = homePageFor(user.role));

  const isExaminer = user.role === "examiner";
  document.getElementById("new-btn").hidden = !isExaminer;
  document.getElementById("generator-link").hidden = isExaminer;
  if (!isExaminer) {
    filters.status.value = "draft"; // Exam Manager starts with the review queue
    filters.created_by.hidden = false;
    const examiners = await api("GET", "/accounts?role=examiner");
    filters.created_by.innerHTML = `<option value="">All examiners</option>` +
      examiners.map((e) => `<option value="${e.id}">${escapeHtml(e.name)}</option>`).join("");
  }

  await Promise.all([
    fillMasterSelect(filters.aircraft_type, "aircraft-types", "All aircraft", false),
    fillMasterSelect(filters.ata_chapter, "ata-chapters", "All ATA chapters", false),
    fillMasterSelect(form.elements.aircraft_type, "aircraft-types", "Select…"),
    fillMasterSelect(form.elements.ata_chapter, "ata-chapters", "Select…"),
  ]);
  fillLevelSelect(form.elements.level, "Select…");
  highlightLevelButtons();
  reload();

  // Links from the question detail page: ?edit=ID or ?version=ID
  const editId = getParam("edit") || getParam("version");
  if (editId && isExaminer) {
    const q = await api("GET", `/questions/${editId}`);
    openModal(getParam("edit") ? "edit" : "version", q);
  }
}

setup();
