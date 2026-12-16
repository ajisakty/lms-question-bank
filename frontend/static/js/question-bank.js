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
  const item = (color, label, count) => `<span class="inline-flex items-center gap-gutter-xs font-body text-body-md tabular-nums text-on-surface">
    <span class="h-2 w-2 rounded-full ${color}" aria-hidden="true"></span>${label}: <strong class="font-semibold">${count}</strong></span>`;
  document.getElementById("stat-status").innerHTML =
    '<span class="font-label text-label-md text-on-surface-variant">By status:</span>' +
    [item("bg-warning", "Draft", s.draft), item("bg-revision", "Needs revision", s.needs_revision),
      item("bg-success", "Approved", s.approved), item("bg-retired", "Retired", s.retired)].join(DOT);
}

async function loadQuestions() {
  const params = filterParams();
  params.set("page", page);
  params.set("page_size", PAGE_SIZE);
  try {
    const result = await api("GET", "/questions?" + params);
    questions = result.items;
    document.getElementById("question-cards").innerHTML = questions.map(renderCard).join("") ||
      '<div class="card text-center text-on-surface-variant">No questions found. Change the filters or add a question.</div>';
    const lastPage = Math.max(1, Math.ceil(result.total / PAGE_SIZE));
    document.getElementById("page-info").innerHTML =
      `Page <strong class="font-semibold text-on-surface">${page}</strong> of <strong class="font-semibold text-on-surface">${lastPage}</strong> (${result.total} questions)`;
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
  const b = (action, label, style) => `<button type="button" class="${style} btn-sm" data-action="${action}" data-id="${q.id}">${label}</button>`;
  const outline = "btn-secondary";
  const buttons = [];
  if (user.role === "examiner") {
    if (["draft", "needs_revision"].includes(q.status)) buttons.push(b("edit", "Edit", "btn-primary"));
    buttons.push(b("duplicate", "Duplicate", `${outline} text-primary`));
    if (q.status === "approved") buttons.push(b("version", "New Version", `${outline} text-primary`));
    if (q.status === "draft") buttons.push(b("delete", "Delete", `${outline} border-error text-error hover:bg-error-container`));
  } else if (user.role === "exam_manager") {
    if (q.status === "draft") {
      buttons.push(b("approve", "Approve", "btn-success"));
      buttons.push(b("revision", "Request Revision", `${outline} border-revision text-revision hover:bg-revision-container`));
    }
    if (q.status === "approved") buttons.push(b("retire", "Retire", `${outline} text-retired hover:bg-retired-container`));
  }
  buttons.push(`<a class="${outline} btn-sm" href="/question-detail.html?id=${q.id}">History</a>`);
  return buttons.join("");
}

/** Answer options A–D; the key is highlighted green. */
function optionList(q) {
  return Object.entries(q.options).map(([key, text]) => {
    if (key === q.correct_answer) {
      return `<li class="flex items-start justify-between gap-gutter-sm rounded border border-success bg-success-container px-gutter-md py-gutter-sm">
        <div class="flex items-start gap-gutter-sm">
          <span class="shrink-0 font-mono text-mono-md text-on-success-container">${key}.</span>
          <span class="font-label text-label-lg text-on-success-container">${escapeHtml(text)}</span>
        </div>
        <span class="shrink-0 font-label text-label-md text-on-success-container">(Key)</span>
      </li>`;
    }
    return `<li class="flex items-start gap-gutter-sm rounded border border-outline-variant bg-surface-container-lowest px-gutter-md py-gutter-sm">
      <span class="shrink-0 font-mono text-mono-md text-on-surface-variant">${key}.</span>
      <span class="font-body text-body-md text-on-surface">${escapeHtml(text)}</span>
    </li>`;
  }).join("");
}

function renderCard(q) {
  const meta = [
    `<a href="/question-detail.html?id=${q.id}" class="code link">${escapeHtml(q.code)}</a>`,
    levelBadge(q.level, true),
    `<span class="font-label text-label-md text-on-surface">${escapeHtml(q.aircraft_type)}</span>`,
    `<span class="font-label text-label-md tabular-nums text-on-surface-variant">ATA ${escapeHtml(q.ata_chapter)}</span>`,
    `<span class="font-body text-body-md tabular-nums text-on-surface-variant">${q.option_count} options</span>`,
    statusBadge(q.status),
  ];
  if (user.role === "exam_manager") meta.push(`<span class="font-body text-body-md text-on-surface-variant">by ${escapeHtml(q.created_by_name)}</span>`);
  return `
    <article class="card flex flex-col gap-gutter-md">
      <header class="flex flex-wrap items-center justify-between gap-gutter-md border-b border-outline-variant pb-gutter-sm">
        <div class="flex flex-wrap items-center gap-gutter-sm">${meta.join(DOT)}</div>
        <div class="flex flex-wrap items-center gap-gutter-xs">${actionButtons(q)}</div>
      </header>
      ${q.status === "needs_revision" ? `
        <div role="note" class="flex items-start gap-gutter-sm rounded border border-revision bg-revision-container px-gutter-md py-gutter-sm text-on-revision-container">
          <svg class="mt-0.5 h-4 w-4 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"></circle><line x1="12" x2="12" y1="8" y2="12"></line><line x1="12" x2="12.01" y1="16" y2="16"></line></svg>
          <p class="font-body text-body-md"><strong class="font-semibold">Revision note:</strong> ${escapeHtml(q.revision_note)}</p>
        </div>` : ""}
      <div class="flex flex-col items-start gap-gutter-lg md:flex-row">
        <p class="max-w-prose flex-1 whitespace-pre-wrap text-pretty font-body text-body-lg text-on-surface">${escapeHtml(q.question_text)}</p>
        ${q.image_url ? `<a href="${q.image_url}" target="_blank" class="flex h-36 w-full shrink-0 items-center justify-center rounded border border-outline-variant bg-surface-container-low p-gutter-sm md:w-64">
          <img src="${q.image_url}" class="h-full w-full object-contain" alt="Question image"></a>` : ""}
      </div>
      <ul class="flex flex-col gap-gutter-xs" aria-label="Answer options">${optionList(q)}</ul>
      ${q.reference ? `
        <footer class="flex flex-wrap items-center gap-gutter-md pt-gutter-xs">
          <button type="button" class="font-label text-label-md text-primary hover:underline" data-action="toggle-reference" data-id="${q.id}" aria-expanded="false">Show reference</button>
          <span class="rounded-sm border border-outline-variant bg-surface-container-low px-gutter-sm py-gutter-xs font-mono text-mono-md text-on-surface-variant" data-reference="${q.id}" hidden>Reference: ${escapeHtml(q.reference)}</span>
        </footer>` : ""}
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
        button.setAttribute("aria-expanded", String(!ref.hidden));
        return;
      }
      case "edit": return openModal("edit", q);
      case "duplicate": return openModal("duplicate", q);
      case "version": return openModal("version", q);
      case "delete":
        if (!(await confirmDialog({ title: "Delete question?", message: `Question ${q.code} will be deleted permanently.`, confirmLabel: "Delete", danger: true }))) return;
        await api("DELETE", `/questions/${id}`);
        break;
      case "approve":
        await api("PUT", `/questions/${id}/approve`);
        break;
      case "revision": {
        const note = await confirmDialog({ title: "Request revision", message: `Tell the examiner what to change in ${q.code}.`, input: "textarea", inputLabel: "Revision note", confirmLabel: "Request Revision" });
        if (note === null) return;
        await api("PUT", `/questions/${id}/request-revision`, { revision_note: note });
        break;
      }
      case "retire":
        if (!(await confirmDialog({ title: "Retire question?", message: `Question ${q.code} will no longer be used in new exams. Its history is kept.`, confirmLabel: "Retire Question", danger: true }))) return;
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
  document.getElementById("code-hint").textContent = "Required and must be unique.";
  document.getElementById("modal-title").textContent = q ? `${MODAL_TITLES[mode]} ${q.code}` : MODAL_TITLES.new;
  document.getElementById("modal-status").innerHTML = mode === "edit" ? statusBadge(q.status) : "";
  document.getElementById("modal-note").hidden = !(mode === "edit" && q.status === "needs_revision");
  document.getElementById("modal-note-text").textContent = q ? q.revision_note || "" : "";
  document.getElementById("remove-image-label").hidden = true;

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
    document.getElementById("code-hint").textContent = "A new version keeps the same code as the question it replaces.";
  }
  showOptionD();
  modalBox.hidden = false;
  document.body.classList.add("overflow-hidden");
  modalBox.scrollTop = 0;
}

function closeModal() {
  modalBox.hidden = true;
  document.body.classList.remove("overflow-hidden");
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

setupSegmented(document.getElementById("level-buttons"), (value) => {
  level = value;
  reload();
});

function setLevelButton(value) {
  document.querySelectorAll("#level-buttons button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.value === value)));
}

document.getElementById("reset-filters-btn").addEventListener("click", () => {
  for (const element of Object.values(filters)) element.value = "";
  level = "";
  setLevelButton("");
  reload();
});

// Close the modal with Escape
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !modalBox.hidden && !document.querySelector("[data-confirm-dialog]")) closeModal();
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
    document.getElementById("filter-examiner-label").hidden = false;
    document.getElementById("filter-grid").classList.replace("lg:grid-cols-4", "lg:grid-cols-5");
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
  reload();

  // Links from the question detail page: ?edit=ID or ?version=ID
  const editId = getParam("edit") || getParam("version");
  if (editId && isExaminer) {
    const q = await api("GET", `/questions/${editId}`);
    openModal(getParam("edit") ? "edit" : "version", q);
  }
}

setup();
