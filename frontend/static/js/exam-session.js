const sessionId = getParam("id");
const message = document.getElementById("message");
const editForm = document.getElementById("edit-form");
const participantMessage = document.getElementById("participant-message");
let currentSession = null;
let allStudents = [];      // active student accounts
let registeredIds = new Set();

const SESSION_STATUS_STYLES = {
  draft: "bg-yellow-100 text-yellow-800",
  open: "bg-green-100 text-green-800",
  closed: "bg-gray-200 text-gray-700",
};

function renderSession(s) {
  const isDraft = s.status === "draft";
  document.title = `${s.title} — LMS Question Bank`;
  document.getElementById("s-title").textContent = `${s.title} — Examination ${s.exam_number}`;
  document.getElementById("s-status").innerHTML = `<span class="badge ${SESSION_STATUS_STYLES[s.status]}">${s.status}</span>`;
  document.getElementById("s-meta").textContent =
    `Course code ${s.course_code} · ${s.blueprint_name ? `Blueprint: ${s.blueprint_name}` : "Manual pick"} (${s.aircraft_type}) · ` +
    (s.question_count ? `${s.question_count} questions · ${formatSeconds(s.duration_seconds)}` : "questions not generated yet") +
    ` · ${s.participant_count} participants`;

  editForm.elements.title.value = s.title;
  editForm.elements.exam_number.value = s.exam_number;
  editForm.elements.course_code.value = s.course_code;
  // Only a draft session can be changed
  for (const element of editForm.elements) element.disabled = !isDraft;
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
const PARTICIPANT_STATUS_STYLES = {
  registered: "bg-gray-100 text-gray-700",
  in_progress: "bg-blue-100 text-blue-800",
  submitted: "bg-green-100 text-green-800",
};

async function loadParticipants() {
  const { summary, participants } = await api("GET", `/exam-sessions/${sessionId}/results`);
  renderSummary(summary);
  registeredIds = new Set(participants.map((p) => p.account_id));
  document.getElementById("p-count").textContent = `(${participants.length})`;
  const isDraft = currentSession.status === "draft";
  document.getElementById("participant-rows").innerHTML = participants.map((p) => `
    <tr>
      <td class="font-mono">${escapeHtml(p.id_number)}</td>
      <td>${escapeHtml(p.name)}</td>
      <td><span class="badge ${PARTICIPANT_STATUS_STYLES[p.status]}">${p.status.replace("_", " ")}</span>
          ${p.submit_type && p.submit_type !== "manual" ? `<span class="text-xs text-gray-500">(${p.submit_type.replace("_", " ")})</span>` : ""}</td>
      <td class="whitespace-nowrap">${formatDate(p.started_at)}</td>
      <td class="whitespace-nowrap">${formatDate(p.submitted_at)}</td>
      <td>${p.duration_seconds === null ? "" : formatSeconds(p.duration_seconds)}</td>
      <td>${p.correct_count === null ? "" : `${p.correct_count} / ${p.correct_count + p.wrong_count}`}</td>
      <td class="font-semibold">${p.score === null ? "" : p.score}</td>
      <td>${p.passed === null ? "" : p.passed
        ? `<span class="badge bg-green-100 text-green-800">PASS</span>`
        : `<span class="badge bg-red-100 text-red-800">REMEDIAL</span>`}</td>
      <td class="text-right">
        ${isDraft ? `<button class="btn-danger btn-sm" data-remove="${p.id}">Remove</button>` : ""}
        ${p.status === "in_progress" && p.device_locked
          ? `<button class="btn-secondary btn-sm" data-relogin="${p.id}" title="Let the student continue on another computer">Allow re-login</button>` : ""}
      </td>
    </tr>`).join("") || `<tr><td colspan="10" class="py-6 text-center text-gray-500">No participants yet</td></tr>`;
  renderStudentList();
  if (summary.submitted) loadAnalysis();
}

function renderSummary(s) {
  const box = document.getElementById("results-summary");
  box.hidden = currentSession.status === "draft";
  document.getElementById("summary-text").textContent =
    `Submitted ${s.submitted} of ${s.participants} · In progress ${s.in_progress} · Not started ${s.not_started} · ` +
    `PASS ${s.passed} · REMEDIAL ${s.remedial}` +
    (s.average_score === null ? "" : ` · Average ${s.average_score} · Highest ${s.highest_score} · Lowest ${s.lowest_score}`) +
    ` · Pass mark ${s.pass_percent}%`;
  document.getElementById("export-btn").href = `/api/exam-sessions/${sessionId}/results/export`;
}

async function loadAnalysis() {
  const rows = await api("GET", `/exam-sessions/${sessionId}/question-analysis`);
  rows.sort((a, b) => a.percent_correct - b.percent_correct);
  document.getElementById("analysis-section").hidden = false;
  document.getElementById("analysis-rows").innerHTML = rows.map((q) => {
    const chosen = Object.entries(q.option_counts).map(([key, count]) =>
      `<span class="${key === q.correct_answer ? "font-semibold text-green-700" : ""}">${key}: ${count}</span>`).join(" · ");
    const low = q.percent_correct < 50 ? "text-red-700 font-semibold" : "";
    return `<tr>
      <td class="whitespace-nowrap font-mono"><a class="text-blue-700 underline" href="/question-detail.html?id=${q.question_id}">${escapeHtml(q.code)}</a></td>
      <td>${escapeHtml(q.ata_chapter)}</td><td>${q.level}</td>
      <td>${escapeHtml(q.question_text.length > 70 ? q.question_text.slice(0, 70) + "…" : q.question_text)}</td>
      <td>${q.correct_answer}</td>
      <td class="${low}">${q.percent_correct}%</td>
      <td class="whitespace-nowrap text-xs">${chosen}</td>
    </tr>`;
  }).join("");
}

/** Checkbox list of active students that are not registered yet. */
function renderStudentList() {
  const search = document.getElementById("student-search").value.trim().toLowerCase();
  const shown = allStudents.filter((s) => !registeredIds.has(s.id) &&
    (!search || s.id_number.toLowerCase().includes(search) || s.name.toLowerCase().includes(search)));
  document.getElementById("student-list").innerHTML = shown.map((s) => `
    <label class="flex items-center gap-2"><input type="checkbox" value="${s.id}">
      <span class="font-mono">${escapeHtml(s.id_number)}</span> ${escapeHtml(s.name)}</label>`).join("") ||
    `<p class="text-gray-500">No students to add. Create student accounts in Accounts.</p>`;
}

async function loadQuestionsAndInstructions(questionCount) {
  const instructions = document.getElementById("instructions");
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
      <td class="whitespace-nowrap font-mono"><a class="text-blue-700 underline" href="/question-detail.html?id=${q.question_id}">${escapeHtml(q.code)}</a></td>
      <td>${escapeHtml(q.ata_chapter)}</td><td>${q.level}</td><td>${q.option_count}</td>
      <td>${escapeHtml(q.question_text)}</td>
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
  if (!confirm("Delete this exam session?")) return;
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
  const { remove, relogin } = event.target.dataset;
  if (!remove && !relogin) return;
  try {
    if (remove) {
      await api("DELETE", `/exam-sessions/${sessionId}/participants/${remove}`);
    } else {
      if (!confirm("Allow this student to continue on another computer? The timer keeps running.")) return;
      await api("POST", `/exam-sessions/${sessionId}/participants/${relogin}/allow-relogin`);
      showMessage(participantMessage, "Re-login allowed. The student can now continue on another computer.", "success");
    }
    load();
  } catch (error) {
    showMessage(participantMessage, error.message);
  }
});

document.getElementById("open-btn").addEventListener("click", async () => {
  if (!confirm("Open this session? Students can then start the exam. Questions and participants can no longer be changed.")) return;
  try {
    await api("POST", `/exam-sessions/${sessionId}/open`);
    showMessage(message, "Session opened.", "success");
    load();
  } catch (error) {
    showMessage(message, error.message);
  }
});

document.getElementById("close-btn").addEventListener("click", async () => {
  if (!confirm("Close this session? Students who are still working will be submitted automatically.")) return;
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
