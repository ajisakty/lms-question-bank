const createForm = document.getElementById("create-form");
const filterStatus = document.getElementById("filter-status");
const rows = document.getElementById("rows");

const SESSION_STATUS_STYLES = {
  draft: "bg-yellow-100 text-yellow-800",
  open: "bg-green-100 text-green-800",
  closed: "bg-gray-200 text-gray-700",
};

async function loadSessions() {
  try {
    const params = filterStatus.value ? `?status=${filterStatus.value}` : "";
    const sessions = await api("GET", "/exam-sessions" + params);
    rows.innerHTML = sessions.map((s) => `
      <tr>
        <td>${escapeHtml(s.title)}</td>
        <td>${escapeHtml(s.exam_number)}</td>
        <td class="font-mono">${escapeHtml(s.course_code)}</td>
        <td>${escapeHtml(s.blueprint_name)}</td>
        <td>${s.question_count || "<em>not generated</em>"}</td>
        <td>${s.participant_count}</td>
        <td><span class="badge ${SESSION_STATUS_STYLES[s.status]}">${s.status}</span></td>
        <td class="text-right"><a class="btn-secondary btn-sm" href="/manager/exam-session.html?id=${s.id}">Open</a></td>
      </tr>`).join("") || `<tr><td colspan="8" class="py-6 text-center text-gray-500">No exam sessions yet</td></tr>`;
  } catch (error) {
    showMessage(document.getElementById("list-message"), error.message);
  }
}

createForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const exam = await api("POST", "/exam-sessions", {
      blueprint_id: Number(createForm.elements.blueprint_id.value),
      title: createForm.elements.title.value,
      exam_number: createForm.elements.exam_number.value,
      course_code: createForm.elements.course_code.value,
    });
    location.href = `/manager/exam-session.html?id=${exam.id}`;
  } catch (error) {
    showMessage(document.getElementById("create-message"), error.message);
  }
});

filterStatus.addEventListener("change", loadSessions);

async function setup() {
  if (!(await initPage("exam_manager"))) return;
  const blueprints = await api("GET", "/blueprints?active_only=true");
  createForm.elements.blueprint_id.innerHTML = `<option value="">Select…</option>` +
    blueprints.map((b) => `<option value="${b.id}">${escapeHtml(b.name)} (${b.total_questions} questions)</option>`).join("");
  loadSessions();
}

setup();
