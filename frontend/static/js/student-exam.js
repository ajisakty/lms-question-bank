// The exam itself: one question at a time, number grid, timer, review, submit.
// Every answer is saved to the server immediately. The server decides when time is up.

const sessionId = getParam("session");
const message = document.getElementById("message");
let questions = [];   // from the API, in display order
let current = 0;      // index in questions
let deadline = 0;     // timestamp (ms) when time is up, based on the server's remaining_seconds
let finished = false;

function goToFinished() {
  finished = true;
  location.href = "/student/finished.html";
}

/** Errors that end the exam page: already submitted, or opened on another computer. */
function handleError(error) {
  if (error.code === "EXAM_FINISHED") return goToFinished();
  showMessage(message, error.message);
}

// ---------- Timer ----------
function updateTimer() {
  const left = Math.max(0, Math.round((deadline - Date.now()) / 1000));
  const minutes = String(Math.floor(left / 60)).padStart(2, "0");
  const seconds = String(left % 60).padStart(2, "0");
  const timer = document.getElementById("timer");
  timer.textContent = `${minutes}:${seconds}`;
  timer.classList.toggle("text-red-600", left <= 300); // last 5 minutes in red
  if (left === 0 && !finished) submit(true);
}

// ---------- Number grid ----------
function renderGrid() {
  const groups = [];
  questions.forEach((q, index) => {
    if (!groups.length || groups[groups.length - 1].ata !== q.ata_chapter) groups.push({ ata: q.ata_chapter, items: [] });
    groups[groups.length - 1].items.push({ q, index });
  });
  document.getElementById("number-grid").innerHTML = groups.map((group) => `
    <div>
      <p class="mb-1 text-xs text-gray-500">ATA ${escapeHtml(group.ata)}</p>
      <div class="grid grid-cols-5 gap-1">
        ${group.items.map(({ q, index }) => {
          const style = index === current && !document.getElementById("question-view").hidden
            ? "ring-2 ring-blue-900" : "";
          const color = q.selected_answer ? "bg-blue-600 text-white" : "bg-gray-100 text-gray-800";
          return `<button class="rounded py-1 text-sm ${color} ${style}" data-index="${index}">${q.display_number}</button>`;
        }).join("")}
      </div>
    </div>`).join("");
}

// ---------- One question ----------
function showQuestion(index) {
  current = index;
  const q = questions[index];
  document.getElementById("review-view").hidden = true;
  document.getElementById("question-view").hidden = false;
  document.getElementById("q-number").textContent = `Question ${q.display_number} of ${questions.length}`;
  document.getElementById("q-ata").textContent = q.ata_chapter;
  document.getElementById("q-text").textContent = q.question_text;
  const image = document.getElementById("q-image");
  image.hidden = !q.image_url;
  if (q.image_url) image.src = q.image_url;

  document.getElementById("q-options").innerHTML = Object.entries(q.options).map(([key, text]) => `
    <label class="flex cursor-pointer items-start gap-3 rounded border px-3 py-2 hover:bg-blue-50
                  ${q.selected_answer === key ? "border-blue-600 bg-blue-50" : "border-gray-200"}">
      <input type="radio" name="option" value="${key}" class="mt-1" ${q.selected_answer === key ? "checked" : ""}>
      <span><span class="font-semibold">${key}.</span> ${escapeHtml(text)}</span>
    </label>`).join("");

  document.getElementById("save-status").textContent = "";
  document.getElementById("prev-btn").disabled = index === 0;
  document.getElementById("next-btn").textContent = index === questions.length - 1 ? "Finish" : "Next";
  renderGrid();
}

async function saveAnswer(letter) {
  const q = questions[current];
  const status = document.getElementById("save-status");
  status.textContent = "Saving…";
  try {
    await api("PUT", `/student/exams/${sessionId}/answers/${q.question_id}`, { selected_answer: letter });
    q.selected_answer = letter;
    showQuestion(current);         // re-draw (highlight + number grid); this clears the status text,
    status.textContent = "Saved";  // so "Saved" must be set AFTER it
  } catch (error) {
    status.textContent = "";
    handleError(error);
  }
}

// ---------- Review & submit ----------
function showReview() {
  document.getElementById("question-view").hidden = true;
  document.getElementById("review-view").hidden = false;
  const unanswered = questions.map((q, index) => ({ q, index })).filter(({ q }) => !q.selected_answer);
  document.getElementById("review-summary").textContent = unanswered.length
    ? `${unanswered.length} of ${questions.length} questions are not answered yet:`
    : `All ${questions.length} questions are answered.`;
  document.getElementById("unanswered-list").innerHTML = unanswered.map(({ q, index }) =>
    `<button class="btn-secondary btn-sm" data-index="${index}">${q.display_number}</button>`).join("");
  renderGrid();
}

async function submit(timeIsUp = false) {
  if (!timeIsUp && !confirm("Submit your answers now? You cannot change them afterwards.")) return;
  finished = true;
  try {
    await api("POST", `/student/exams/${sessionId}/submit`);
  } catch (error) {
    // even if this fails, the server submits automatically when the time is up
  }
  goToFinished();
}

// ---------- Events ----------
document.getElementById("q-options").addEventListener("change", (event) => saveAnswer(event.target.value));
document.getElementById("prev-btn").addEventListener("click", () => showQuestion(current - 1));
document.getElementById("next-btn").addEventListener("click", () => {
  if (current === questions.length - 1) showReview();
  else showQuestion(current + 1);
});
document.getElementById("review-btn").addEventListener("click", showReview);
document.getElementById("back-btn").addEventListener("click", () => showQuestion(current));
document.getElementById("submit-btn").addEventListener("click", () => submit(false));
for (const id of ["number-grid", "unanswered-list"]) {
  document.getElementById(id).addEventListener("click", (event) => {
    const index = event.target.dataset.index;
    if (index !== undefined) showQuestion(Number(index));
  });
}

async function setup() {
  if (!(await initPage("student"))) return;
  try {
    await api("POST", `/student/exams/${sessionId}/start`); // also continues an exam already started
    const data = await api("GET", `/student/exams/${sessionId}/questions`);
    questions = data.questions;
    document.getElementById("exam-title").textContent = data.title;
    deadline = Date.now() + data.remaining_seconds * 1000;
    updateTimer();
    setInterval(updateTimer, 1000);
    showQuestion(0);
  } catch (error) {
    handleError(error);
  }
}

setup();
