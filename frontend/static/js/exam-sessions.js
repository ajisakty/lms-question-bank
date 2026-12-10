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
        <td>${escapeHtml(s.blueprint_name || "manual pick")} (${escapeHtml(s.aircraft_type)})</td>
        <td>${s.question_count || "<em>not generated</em>"}</td>
        <td>${s.participant_count}</td>
        <td><span class="badge ${SESSION_STATUS_STYLES[s.status]}">${s.status}</span></td>
        <td class="text-right"><a class="btn-secondary btn-sm" href="/manager/exam-session.html?id=${s.id}">Open</a></td>
      </tr>`).join("") || `<tr><td colspan="8" class="py-6 text-center text-gray-500">No exam sessions yet</td></tr>`;
  } catch (error) {
    showMessage(document.getElementById("list-message"), error.message);
  }
}

filterStatus.addEventListener("change", loadSessions);

async function setup() {
  if (!(await initPage("exam_manager"))) return;
  loadSessions();
}

setup();
