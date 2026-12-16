// List of exams for the logged-in student. Refreshes every 15 s so "open" shows up by itself.

/** [label, badge style] per state */
function examState(exam) {
  if (exam.my_status === "submitted") return ["Submitted", "badge-info"];
  if (exam.my_status === "in_progress") return ["In progress", "badge-draft"];
  return exam.session_status === "open" ? ["Ready to start", "badge-success"] : ["Waiting for the Exam Manager", "badge-neutral"];
}

async function loadExams() {
  try {
    const exams = await api("GET", "/student/exams");
    document.getElementById("exam-list").innerHTML = exams.map((exam) => {
      const [label, style] = examState(exam);
      const ready = exam.session_status === "open";
      const action = exam.my_status === "submitted"
        ? '<span class="font-label text-label-md text-on-surface-variant">Completed</span>'
        : `<a class="${ready ? "btn-primary" : "btn-secondary text-primary"} px-gutter-lg" href="/student/prepare.html?session=${exam.session_id}">
            ${exam.my_status === "in_progress" ? "Continue" : "Open"}</a>`;
      return `
        <article class="flex flex-wrap items-center justify-between gap-gutter-md rounded-md border border-outline-variant bg-surface-container-lowest p-gutter-lg">
          <div class="flex flex-col gap-gutter-xs">
            <div class="flex flex-wrap items-center gap-gutter-sm">
              <h2 class="font-headline text-headline-md text-on-surface">${escapeHtml(exam.title)} — Examination ${escapeHtml(exam.exam_number)}</h2>
              <span class="badge ${style}">${label}</span>
            </div>
            <p class="font-body text-body-md tabular-nums text-on-surface-variant">Course code ${escapeHtml(exam.course_code)} ·
              ${exam.question_count} questions · ${formatSeconds(exam.duration_seconds)}</p>
          </div>
          ${action}
        </article>`;
    }).join("") || '<div class="card text-center text-on-surface-variant">You have no exams right now.</div>';
  } catch (error) {
    showMessage(document.getElementById("message"), error.message);
  }
}

initPage("student").then((user) => {
  if (!user) return;
  loadExams();
  setInterval(loadExams, 15000);
});
