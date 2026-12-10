const sessionId = getParam("id");
const message = document.getElementById("message");
const editForm = document.getElementById("edit-form");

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
    `Course code ${s.course_code} · Blueprint: ${s.blueprint_name} (${s.aircraft_type}) · ` +
    (s.question_count ? `${s.question_count} questions · ${formatSeconds(s.duration_seconds)}` : "questions not generated yet") +
    ` · ${s.participant_count} participants`;

  editForm.elements.title.value = s.title;
  editForm.elements.exam_number.value = s.exam_number;
  editForm.elements.course_code.value = s.course_code;
  // Only a draft session can be changed
  for (const element of editForm.elements) element.disabled = !isDraft;
  document.getElementById("generate-btn").hidden = !isDraft;
  document.getElementById("generate-btn").textContent = s.question_count ? "Generate Again" : "Generate Questions";
  document.getElementById("delete-btn").hidden = !isDraft;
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
      <td>${escapeHtml(q.ata_chapter)}</td><td>${escapeHtml(q.level)}</td><td>${q.option_count}</td>
      <td>${escapeHtml(q.question_text)}</td>
    </tr>`).join("");
}

async function load() {
  try {
    const s = await api("GET", `/exam-sessions/${sessionId}`);
    renderSession(s);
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

initPage("exam_manager").then((user) => user && load());
