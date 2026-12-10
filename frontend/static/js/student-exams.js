// List of exams for the logged-in student. Refreshes every 15 s so "open" shows up by itself.

const STATE_LABELS = {
  registered: (exam) => exam.session_status === "open" ? "Ready to start" : "Waiting for the Exam Manager",
  in_progress: () => "In progress",
  submitted: () => "Submitted",
};

async function loadExams() {
  try {
    const exams = await api("GET", "/student/exams");
    document.getElementById("exam-list").innerHTML = exams.map((exam) => {
      const action = exam.my_status === "submitted" ? "" :
        `<a class="btn-primary" href="/student/prepare.html?session=${exam.session_id}">
          ${exam.my_status === "in_progress" ? "Continue" : "Open"}</a>`;
      return `
        <div class="card flex items-center gap-4">
          <div>
            <p class="font-semibold text-gray-900">${escapeHtml(exam.title)} — Examination ${escapeHtml(exam.exam_number)}</p>
            <p class="text-sm text-gray-500">Course code ${escapeHtml(exam.course_code)} ·
              ${exam.question_count} questions · ${formatSeconds(exam.duration_seconds)}</p>
            <p class="mt-1 text-sm font-medium text-blue-800">${STATE_LABELS[exam.my_status](exam)}</p>
          </div>
          <div class="ml-auto">${action}</div>
        </div>`;
    }).join("") || `<div class="card text-gray-500">You have no exams right now.</div>`;
  } catch (error) {
    showMessage(document.getElementById("message"), error.message);
  }
}

initPage("student").then((user) => {
  if (!user) return;
  loadExams();
  setInterval(loadExams, 15000);
});
