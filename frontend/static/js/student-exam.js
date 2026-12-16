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
  const box = document.getElementById("timer-box");
  box.classList.toggle("bg-error", left <= 300); // last 5 minutes in red
  box.classList.toggle("bg-primary-container", left > 300);
  if (left === 0 && !finished) submit(true);
}

// ---------- Number grid ----------
function renderGrid() {
  const groups = [];
  questions.forEach((q, index) => {
    if (!groups.length || groups[groups.length - 1].ata !== q.ata_chapter) groups.push({ ata: q.ata_chapter, items: [] });
    groups[groups.length - 1].items.push({ q, index });
  });
  const onQuestion = !document.getElementById("question-view").hidden;
  document.getElementById("number-grid").innerHTML = groups.map((group) => `
    <div class="flex flex-col gap-gutter-xs">
      <span class="font-label text-label-md text-on-surface-variant">ATA ${escapeHtml(group.ata)}</span>
      <div class="grid grid-cols-5 gap-gutter-xs">
        ${group.items.map(({ q, index }) => {
          const isCurrent = index === current && onQuestion;
          const color = q.selected_answer
            ? "bg-primary text-on-primary"
            : "border border-outline-variant bg-surface-container-lowest text-on-surface hover:bg-surface-container-low";
          const ring = isCurrent ? "ring-2 ring-primary ring-offset-2" : "";
          return `<button type="button" class="h-9 rounded font-mono text-mono-md tabular-nums ${color} ${ring}" data-index="${index}"${isCurrent ? ' aria-current="step"' : ""}>${q.display_number}</button>`;
        }).join("")}
      </div>
    </div>`).join("");
  const answered = questions.filter((q) => q.selected_answer).length;
  document.getElementById("answered-count").textContent = `${answered} / ${questions.length} answered`;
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
  document.getElementById("q-image-box").hidden = !q.image_url;
  if (q.image_url) document.getElementById("q-image").src = q.image_url;

  document.getElementById("q-options").innerHTML = Object.entries(q.options).map(([key, text]) => {
    const chosen = q.selected_answer === key;
    return `<label class="flex cursor-pointer items-start gap-gutter-md rounded p-gutter-md ${chosen
      ? "border-2 border-primary bg-secondary-container"
      : "border border-outline-variant bg-surface-container-lowest hover:bg-surface-container-low"}">
      <input type="radio" name="option" value="${key}" class="mt-1 border-outline text-primary focus:ring-primary" ${chosen ? "checked" : ""}>
      <span class="shrink-0 font-mono text-mono-md ${chosen ? "text-primary" : "text-on-surface-variant"}">${key}.</span>
      <span class="${chosen ? "font-label text-label-lg text-on-secondary-container" : "font-body text-body-lg text-on-surface"}">${escapeHtml(text)}</span>
    </label>`;
  }).join("");

  setSaveStatus("");
  document.getElementById("prev-btn").disabled = index === 0;
  document.getElementById("next-btn").textContent = index === questions.length - 1 ? "Finish" : "Next";
  renderGrid();
}

/** Small status badge next to the question number: "", "saving" or "saved". */
function setSaveStatus(state) {
  const status = document.getElementById("save-status");
  status.hidden = !state;
  status.textContent = state === "saving" ? "Saving…" : "Saved";
  status.className = `badge ${state === "saving" ? "badge-neutral" : "badge-success"}`;
}

// Saving answers. Per question only ONE request is on its way at a time: a click made meanwhile
// waits and is sent next (only the latest one). So the server always ends with the student's last
// click, even when the student clicks A then B quickly. q.selected_answer = what the server has.
const savesInProgress = new Set();  // promises of questions that are still saving

function isShown(q) {
  return questions[current] === q && !document.getElementById("question-view").hidden;
}

/** Re-draw after saving: the options show what the server really has (also after an error). */
function redrawAfterSave(q, state) {
  if (isShown(q)) {
    showQuestion(current);  // this clears the status, so it is set AFTER it
    setSaveStatus(state);
  } else {
    renderGrid();
  }
}

function saveAnswer(letter) {
  const q = questions[current];
  q.nextAnswer = letter;
  setSaveStatus("saving");
  if (!q.saving) {
    q.saving = sendAnswers(q).finally(() => {
      savesInProgress.delete(q.saving);
      q.saving = null;
    });
    savesInProgress.add(q.saving);
  }
}

async function sendAnswers(q) {
  while (q.nextAnswer !== undefined) {
    const letter = q.nextAnswer;
    delete q.nextAnswer;
    try {
      await api("PUT", `/student/exams/${sessionId}/answers/${q.question_id}`, { selected_answer: letter });
      q.selected_answer = letter;
    } catch (error) {
      delete q.nextAnswer;
      redrawAfterSave(q, "");  // un-tick the option that was NOT saved
      handleError(error);
      return;
    }
  }
  redrawAfterSave(q, "saved");
}

/** Wait until every answer that is still on its way is saved (before submitting). */
async function waitForSaves() {
  while (savesInProgress.size) await Promise.allSettled([...savesInProgress]);
}

// ---------- Review & submit ----------
function showReview() {
  document.getElementById("question-view").hidden = true;
  document.getElementById("review-view").hidden = false;
  const unanswered = questions.map((q, index) => ({ q, index })).filter(({ q }) => !q.selected_answer);
  const summary = document.getElementById("review-summary");
  summary.textContent = unanswered.length
    ? `${unanswered.length} of ${questions.length} questions are not answered yet:`
    : `All ${questions.length} questions are answered.`;
  summary.className = `font-body text-body-md ${unanswered.length ? "text-on-warning-container" : "text-on-success-container"}`;
  document.getElementById("unanswered-list").innerHTML = unanswered.map(({ q, index }) =>
    `<button type="button" class="rounded border border-warning bg-warning-container px-gutter-md py-gutter-xs font-mono text-mono-md tabular-nums text-on-warning-container hover:bg-warning hover:text-on-warning" data-index="${index}">Question ${q.display_number}</button>`).join("");
  renderGrid();
}

async function submit(timeIsUp = false) {
  if (!timeIsUp) {
    const unanswered = questions.filter((q) => !q.selected_answer).length;
    const ok = await confirmDialog({
      title: "Submit Examination?",
      message: (unanswered ? `You still have ${unanswered} unanswered question${unanswered === 1 ? "" : "s"}. ` : "") +
        "Once submitted, your answers cannot be changed.",
      confirmLabel: "Submit Exam",
      danger: true,
    });
    if (!ok || finished) return;
  }
  finished = true;
  try {
    await waitForSaves();  // the last click must reach the server before the submit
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
    const button = event.target.closest("[data-index]");
    const index = button && button.dataset.index;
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
