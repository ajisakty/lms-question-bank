const sessionId = getParam("id");
const message = document.getElementById("message");
const editForm = document.getElementById("edit-form");
const participantMessage = document.getElementById("participant-message");
let currentSession = null;
let allStudents = [];      // active student accounts
let registeredIds = new Set();

function renderSession(s) {
  const isDraft = s.status === "draft";
  document.title = `${s.title} — LMS Question Bank`;
  document.getElementById("s-title").textContent = `${s.title} — Examination ${s.exam_number}`;
  document.getElementById("s-status").innerHTML = sessionBadge(s.status);
  const strong = (text) => `<strong class="font-semibold text-on-surface">${escapeHtml(text)}</strong>`;
  document.getElementById("s-meta").innerHTML =
    `Course code: ${strong(s.course_code)} · ${s.blueprint_name ? `Blueprint: ${strong(s.blueprint_name)}` : "Manual pick"} · ${escapeHtml(s.aircraft_type)} · ` +
    (s.question_count ? `${s.question_count} questions · ${formatSeconds(s.duration_seconds)}` : "questions not generated yet") +
    ` · ${s.participant_count} participants`;

  editForm.elements.title.value = s.title;
  editForm.elements.exam_number.value = s.exam_number;
  editForm.elements.course_code.value = s.course_code;
  // Only a draft session can be changed
  document.getElementById("edit-section").hidden = !isDraft;
  document.getElementById("generate-btn").hidden = !isDraft || !s.blueprint_id;  // manual-pick exams have no blueprint
  document.getElementById("generator-btn").hidden = !isDraft;
  document.getElementById("generator-btn").href = `/manager/generator.html?session=${s.id}`;
  document.getElementById("generate-btn").textContent = s.question_count ? "Generate Again" : "Generate Questions";
  document.getElementById("delete-btn").hidden = !isDraft;
  document.getElementById("open-btn").hidden = !isDraft;
  document.getElementById("close-btn").hidden = s.status !== "open";
  document.getElementById("add-participants").hidden = !isDraft;
}

// ---------- Participants ----------
const PARTICIPANT_STATUS = {
  registered: ["Registered", "badge-neutral"],
  in_progress: ["In progress", "badge-draft"],
  submitted: ["Submitted", "badge-success"],
};

function participantBadge(p) {
  const [label, style] = PARTICIPANT_STATUS[p.status] || [p.status, "badge-neutral"];
  const how = p.submit_type && p.submit_type !== "manual" ? ` (${p.submit_type.replace("_", " ")})` : "";
  return `<span class="badge ${style}">${label}${escapeHtml(how)}</span>`;
}

const NONE = '<span class="muted">—</span>';

async function loadParticipants() {
  const { summary, participants } = await api("GET", `/exam-sessions/${sessionId}/results`);
  renderSummary(summary);
  registeredIds = new Set(participants.map((p) => p.account_id));
  document.getElementById("p-count").textContent = `(${participants.length})`;
  const isDraft = currentSession.status === "draft";
  document.getElementById("participant-rows").innerHTML = participants.map((p) => {
    const actions = [
      isDraft ? `<button class="btn-secondary btn-sm border-error text-error hover:bg-error-container" data-remove="${p.id}">Remove</button>` : "",
      p.status === "submitted"
        ? `<button class="btn-secondary btn-sm text-primary" data-answers="${p.id}" title="What the student answered (can be downloaded as PDF)">Answers</button>` : "",
      p.status === "in_progress" && p.device_locked
        ? `<button class="btn-secondary btn-sm border-revision text-revision hover:bg-revision-container" data-relogin="${p.id}" title="Let the student continue on another computer">Allow re-login</button>` : "",
    ].join("");
    return `<tr>
      <td class="code">${escapeHtml(p.id_number)}</td>
      <td class="whitespace-nowrap">${escapeHtml(p.name)}</td>
      <td>${participantBadge(p)}</td>
      <td class="whitespace-nowrap tabular-nums muted">${p.started_at ? formatShortDate(p.started_at) : NONE}</td>
      <td class="whitespace-nowrap tabular-nums muted">${p.submitted_at ? formatShortDate(p.submitted_at) : NONE}</td>
      <td class="whitespace-nowrap tabular-nums muted">${p.duration_seconds === null ? NONE : formatSeconds(p.duration_seconds)}</td>
      <td class="whitespace-nowrap font-mono text-mono-md tabular-nums">${p.correct_count === null ? NONE : `${p.correct_count} / ${p.correct_count + p.wrong_count}`}</td>
      <td class="font-mono text-mono-md tabular-nums">${p.score === null ? NONE : p.score}</td>
      <td>${p.passed === null ? NONE : p.passed
        ? '<span class="badge badge-success">PASS</span>'
        : '<span class="badge badge-error">REMEDIAL</span>'}</td>
      <td class="whitespace-nowrap text-right">${actions || NONE}</td>
    </tr>`;
  }).join("") || emptyRow(10, "No participants yet");
  renderStudentList();
  if (summary.submitted) loadAnalysis();
}

function renderSummary(s) {
  const box = document.getElementById("results-summary");
  const exportButton = document.getElementById("export-btn");
  const sheetsButton = document.getElementById("export-sheets-btn");
  box.hidden = exportButton.hidden = currentSession.status === "draft";
  sheetsButton.hidden = !s.submitted;
  sheetsButton.href = `/api/exam-sessions/${sessionId}/answers/pdf`;
  const item = (label, value, color = "") => `<span class="${color}">${label} <strong class="font-semibold">${value}</strong></span>`;
  const items = [
    item("Submitted", `${s.submitted} of ${s.participants}`),
    item("In progress", s.in_progress),
    item("Not started", s.not_started),
    item("PASS", s.passed, "text-on-success-container"),
    item("REMEDIAL", s.remedial, "text-on-error-container"),
  ];
  if (s.average_score !== null) {
    items.push(item("Average", s.average_score), item("Highest", s.highest_score), item("Lowest", s.lowest_score));
  }
  items.push(item("Pass mark", `${s.pass_percent}%`));
  box.innerHTML = items.join(DOT);
  exportButton.href = `/api/exam-sessions/${sessionId}/results/export`;
}

async function loadAnalysis() {
  const rows = await api("GET", `/exam-sessions/${sessionId}/question-analysis`);
  rows.sort((a, b) => a.percent_correct - b.percent_correct);
  document.getElementById("analysis-section").hidden = false;
  document.getElementById("analysis-rows").innerHTML = rows.map((q) => {
    const chosen = Object.entries(q.option_counts).map(([key, count]) =>
      `<span class="${key === q.correct_answer ? "font-semibold text-on-success-container" : ""}">${key}: ${count}</span>`).join(" · ");
    const color = q.percent_correct < 50 ? "text-error" : q.percent_correct >= 75 ? "text-success" : "";
    return `<tr>
      <td class="whitespace-nowrap"><a class="code link" href="/question-detail.html?id=${q.question_id}">${escapeHtml(q.code)}</a></td>
      <td class="tabular-nums">${escapeHtml(q.ata_chapter)}</td>
      <td>${levelBadge(q.level)}</td>
      <td>${escapeHtml(q.question_text.length > 90 ? q.question_text.slice(0, 90) + "…" : q.question_text)}</td>
      <td class="font-mono text-mono-md text-on-success-container">${q.correct_answer}</td>
      <td class="font-mono text-mono-md tabular-nums ${color}">${q.percent_correct}%</td>
      <td class="whitespace-nowrap tabular-nums muted">${chosen}</td>
    </tr>`;
  }).join("");
}

/** Checkbox list of active students that are not registered yet. */
function renderStudentList() {
  const search = document.getElementById("student-search").value.trim().toLowerCase();
  const shown = allStudents.filter((s) => !registeredIds.has(s.id) &&
    (!search || s.id_number.toLowerCase().includes(search) || s.name.toLowerCase().includes(search)));
  document.getElementById("student-list").innerHTML = shown.map((s) => `
    <label class="flex cursor-pointer items-center gap-gutter-sm rounded px-gutter-sm py-gutter-xs hover:bg-surface-container-low">
      <input type="checkbox" value="${s.id}" class="rounded-sm border-outline text-primary focus:ring-primary">
      <span class="code">${escapeHtml(s.id_number)}</span> <span class="truncate">${escapeHtml(s.name)}</span></label>`).join("") ||
    `<p class="px-gutter-sm py-gutter-xs text-on-surface-variant">No students to add. Create student accounts in Accounts.</p>`;
}

async function loadQuestionsAndInstructions(questionCount) {
  const instructions = document.getElementById("instructions");
  document.getElementById("paper-buttons").hidden = !questionCount;
  document.getElementById("paper-a-btn").href = `/api/exam-sessions/${sessionId}/paper/A`;
  document.getElementById("paper-b-btn").href = `/api/exam-sessions/${sessionId}/paper/B`;
  if (!questionCount) {
    instructions.textContent = "Generate the questions first.";
    document.getElementById("question-rows").innerHTML = "";
    document.getElementById("q-count").textContent = "";
    return;
  }
  const [questions, preview] = await Promise.all([
    api("GET", `/exam-sessions/${sessionId}/questions`),
    api("GET", `/exam-sessions/${sessionId}/instructions`),
  ]);
  instructions.textContent = preview.text;
  document.getElementById("q-count").textContent = `(${questions.length})`;
  document.getElementById("question-rows").innerHTML = questions.map((q) => `
    <tr>
      <td class="whitespace-nowrap"><a class="code link" href="/question-detail.html?id=${q.question_id}">${escapeHtml(q.code)}</a></td>
      <td class="tabular-nums">${escapeHtml(q.ata_chapter)}</td><td class="tabular-nums">${q.level}</td><td class="tabular-nums">${q.option_count}</td>
      <td class="min-w-[12rem]">${escapeHtml(q.question_text)}</td>
    </tr>`).join("");
}

async function load() {
  try {
    const s = await api("GET", `/exam-sessions/${sessionId}`);
    currentSession = s;
    renderSession(s);
    await loadParticipants();
    await loadQuestionsAndInstructions(s.question_count);
  } catch (error) {
    showMessage(message, error.message);
  }
}

editForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await api("PUT", `/exam-sessions/${sessionId}`, {
      title: editForm.elements.title.value, exam_number: editForm.elements.exam_number.value, course_code: editForm.elements.course_code.value,
    });
    showMessage(message, "Saved.", "success");
    load();
  } catch (error) {
    showMessage(message, error.message);
  }
});

document.getElementById("generate-btn").addEventListener("click", async () => {
  showMessage(message, "");
  try {
    await api("POST", `/exam-sessions/${sessionId}/generate`);
    showMessage(message, "Questions generated.", "success");
    load();
  } catch (error) {
    showErrorWithDetails(message, error); // lists which ATA/level rows do not have enough questions
  }
});

document.getElementById("delete-btn").addEventListener("click", async () => {
  if (!(await confirmDialog({ title: "Delete exam session?", message: "The session, its questions and participants are removed.", confirmLabel: "Delete", danger: true }))) return;
  try {
    await api("DELETE", `/exam-sessions/${sessionId}`);
    location.href = "/manager/exam-sessions.html";
  } catch (error) {
    showMessage(message, error.message);
  }
});

document.getElementById("student-search").addEventListener("input", renderStudentList);
document.getElementById("select-all-btn").addEventListener("click", () => {
  document.querySelectorAll("#student-list input[type=checkbox]").forEach((box) => { box.checked = true; });
});

document.getElementById("add-participants-btn").addEventListener("click", async () => {
  const ids = [...document.querySelectorAll("#student-list input:checked")].map((box) => Number(box.value));
  if (!ids.length) return showMessage(participantMessage, "Select at least one student");
  try {
    await api("POST", `/exam-sessions/${sessionId}/participants`, { account_ids: ids });
    showMessage(participantMessage, `${ids.length} student(s) added.`, "success");
    load();
  } catch (error) {
    showMessage(participantMessage, error.message);
  }
});

document.getElementById("participant-rows").addEventListener("click", async (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const { remove, relogin, answers } = button.dataset;
  if (answers) return openAnswers(answers);
  if (!remove && !relogin) return;
  try {
    if (remove) {
      await api("DELETE", `/exam-sessions/${sessionId}/participants/${remove}`);
    } else {
      if (!(await confirmDialog({ title: "Allow re-login?", message: "The student can continue on another computer. The timer keeps running.", confirmLabel: "Allow re-login" }))) return;
      await api("POST", `/exam-sessions/${sessionId}/participants/${relogin}/allow-relogin`);
      showMessage(participantMessage, "Re-login allowed. The student can now continue on another computer.", "success");
    }
    load();
  } catch (error) {
    showMessage(participantMessage, error.message);
  }
});

// ---------- Answers of one student ----------
const answersDialog = document.getElementById("answers-dialog");
const ANSWER_STATUS = {
  correct: ["Correct", "badge-success"],
  wrong: ["Incorrect", "badge-error"],
  blank: ["Blank", "badge-neutral"],
};

async function openAnswers(participantId) {
  try {
    const sheet = await api("GET", `/exam-sessions/${sessionId}/participants/${participantId}/answers`);
    document.getElementById("answers-title").textContent = `${sheet.id_number} — ${sheet.name}`;
    document.getElementById("answers-meta").textContent =
      `Started ${formatShortDate(sheet.started_at)} · Submitted ${formatShortDate(sheet.submitted_at)}` +
      (sheet.submit_type && sheet.submit_type !== "manual" ? ` (${sheet.submit_type.replace("_", " ")})` : "") +
      " · Question numbers as the student saw them";
    const item = (label, value, color = "") => `<span class="${color}">${label} <strong class="font-semibold">${value}</strong></span>`;
    document.getElementById("answers-summary").innerHTML = [
      item("Correct", `${sheet.correct_count} / ${sheet.total_questions}`, "text-on-success-container"),
      item("Incorrect", sheet.wrong_count, "text-on-error-container"),
      item("Blank", sheet.blank_count),
      item("Score", sheet.score),
      sheet.passed ? '<span class="badge badge-success">PASS</span>' : '<span class="badge badge-error">REMEDIAL</span>',
    ].join(DOT);
    document.getElementById("answers-rows").innerHTML = sheet.items.map((q) => {
      const [label, style] = ANSWER_STATUS[q.status];
      const options = Object.entries(q.options).map(([key, text]) =>
        `<span class="${key === q.correct_answer ? "font-semibold text-on-success-container" : key === q.selected_answer ? "text-error" : ""}">${key}. ${escapeHtml(text)}</span>`).join("<br>");
      return `<tr class="${q.status === "correct" ? "" : "bg-error-container/30"}">
        <td class="tabular-nums">${q.number}</td>
        <td class="whitespace-nowrap"><a class="code link" href="/question-detail.html?id=${q.question_id}">${escapeHtml(q.code)}</a></td>
        <td class="tabular-nums">${escapeHtml(q.ata_chapter)}</td>
        <td class="min-w-[16rem]">${escapeHtml(q.question_text)}<div class="mt-gutter-xs text-body-md muted">${options}</div></td>
        <td class="font-mono text-mono-md">${q.selected_answer ? escapeHtml(q.selected_answer) : NONE}</td>
        <td class="font-mono text-mono-md text-on-success-container">${escapeHtml(q.correct_answer)}</td>
        <td><span class="badge ${style}">${label}</span></td>
      </tr>`;
    }).join("");
    document.getElementById("answers-pdf-btn").href = `/api/exam-sessions/${sessionId}/participants/${participantId}/answers/pdf`;
    answersDialog.hidden = false;
  } catch (error) {
    showMessage(participantMessage, error.message);
  }
}

answersDialog.addEventListener("click", (event) => {
  if (event.target === answersDialog || event.target.closest("[data-answers-close]")) answersDialog.hidden = true;
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") answersDialog.hidden = true;
});

document.getElementById("open-btn").addEventListener("click", async () => {
  if (!(await confirmDialog({ title: "Open session?", message: "Students can then start the exam. Questions and participants can no longer be changed.", confirmLabel: "Open Session" }))) return;
  try {
    await api("POST", `/exam-sessions/${sessionId}/open`);
    showMessage(message, "Session opened.", "success");
    load();
  } catch (error) {
    showMessage(message, error.message);
  }
});

document.getElementById("close-btn").addEventListener("click", async () => {
  if (!(await confirmDialog({ title: "Close session?", message: "Students who are still working will be submitted automatically.", confirmLabel: "Close Session", danger: true }))) return;
  try {
    await api("POST", `/exam-sessions/${sessionId}/close`);
    showMessage(message, "Session closed.", "success");
    load();
  } catch (error) {
    showMessage(message, error.message);
  }
});

initPage("exam_manager").then(async (user) => {
  if (!user) return;
  allStudents = await api("GET", "/accounts?role=student&active_only=true");
  load();
  // While the session is open, refresh the participant list every 15 s
  setInterval(() => { if (currentSession && currentSession.status === "open") loadParticipants(); }, 15000);
});
