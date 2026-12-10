const MAX_IMAGE_BYTES = 3 * 1024 * 1024; // same limit as the backend
const ALLOWED_IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp"];

const editId = getParam("id");   // edit mode
const fromId = getParam("from"); // new version mode
const form = document.getElementById("question-form");
const message = document.getElementById("message");
const optionCount = document.getElementById("option_count");
const imageInput = document.getElementById("image");
let currentQuestion = null;

function showOptionD() {
  const useFour = optionCount.value === "4";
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

function fillForm(q) {
  form.code.value = q.code;
  selectValue(form.aircraft_type, q.aircraft_type);
  selectValue(form.ata_chapter, q.ata_chapter);
  selectValue(form.level, q.level);
  form.question_text.value = q.question_text;
  optionCount.value = String(q.option_count);
  for (const [key, text] of Object.entries(q.options)) {
    document.getElementById(`option-${key}`).value = text;
  }
  form.correct_answer.value = q.correct_answer;
  showOptionD();

  if (q.image_url) {
    document.getElementById("current-image").hidden = false;
    document.getElementById("current-image-preview").src = q.image_url;
  }
}

function readForm() {
  const keys = optionCount.value === "4" ? ["A", "B", "C", "D"] : ["A", "B", "C"];
  const options = {};
  for (const key of keys) options[key] = document.getElementById(`option-${key}`).value;
  return {
    code: form.code.value,
    question_text: form.question_text.value,
    options,
    correct_answer: form.correct_answer.value,
    aircraft_type: form.aircraft_type.value,
    ata_chapter: form.ata_chapter.value,
    level: form.level.value,
  };
}

/** Returns an error message, or "" when the chosen image is OK. */
function checkImage(file) {
  if (!file) return "";
  if (!ALLOWED_IMAGE_TYPES.includes(file.type)) return "Only JPEG, PNG and WEBP images are allowed";
  if (file.size > MAX_IMAGE_BYTES) return "Image must be 3 MB or smaller";
  return "";
}

imageInput.addEventListener("change", () => showMessage(message, checkImage(imageInput.files[0])));
optionCount.addEventListener("change", showOptionD);

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const file = imageInput.files[0];
  const imageError = checkImage(file);
  if (imageError) return showMessage(message, imageError);

  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    // 1. Save the question
    let question;
    if (editId) {
      question = await api("PUT", `/questions/${editId}`, readForm());
    } else {
      question = await api("POST", "/questions", { ...readForm(), previous_version_id: fromId ? Number(fromId) : null });
    }

    // 2. Image changes (separate requests)
    if (document.getElementById("remove-image").checked && question.image && !file) {
      await api("DELETE", `/questions/${question.id}/image`);
    }
    if (file) {
      const data = new FormData();
      data.append("file", file);
      await api("POST", `/questions/${question.id}/image`, data);
    }

    location.href = `/question-detail.html?id=${question.id}`;
  } catch (error) {
    showMessage(message, error.message);
    button.disabled = false;
  }
});

async function setup() {
  const user = await initPage("examiner");
  if (!user) return;

  await Promise.all([
    fillMasterSelect(form.aircraft_type, "aircraft-types", "Select…"),
    fillMasterSelect(form.ata_chapter, "ata-chapters", "Select…"),
    fillMasterSelect(form.level, "levels", "Select…"),
  ]);

  const sourceId = editId || fromId;
  if (!sourceId) return;

  currentQuestion = await api("GET", `/questions/${sourceId}`);
  fillForm(currentQuestion);
  document.getElementById("cancel-link").href = `/question-detail.html?id=${sourceId}`;

  // A new version always keeps the code of the question it replaces.
  if (fromId || currentQuestion.previous_version_id) {
    form.code.readOnly = true;
    form.code.classList.add("bg-gray-100");
    document.getElementById("code-hint").textContent = "A new version keeps the same code as the question it replaces.";
  }

  if (editId) {
    document.getElementById("page-title").textContent = `Edit ${currentQuestion.code}`;
    if (currentQuestion.status === "needs_revision") {
      showMessage(document.getElementById("revision-note"), `Revision note: ${currentQuestion.revision_note}`);
    }
  } else {
    document.getElementById("page-title").textContent = `New version of ${currentQuestion.code}`;
    // The new version reuses the old image; hide "remove" until it is saved.
    document.getElementById("remove-image").parentElement.hidden = true;
  }
}

setup();
