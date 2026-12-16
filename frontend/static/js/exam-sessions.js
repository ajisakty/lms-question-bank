const rows = document.getElementById("rows");
const rowCount = document.getElementById("row-count");
let statusFilter = "";

async function loadSessions() {
  try {
    const params = statusFilter ? `?status=${statusFilter}` : "";
    const sessions = await api("GET", "/exam-sessions" + params);
    rowCount.textContent = `Showing ${sessions.length} exam session${sessions.length === 1 ? "" : "s"}`;
    rows.innerHTML = sessions.map((s) => `
      <tr>
        <td class="font-label text-label-lg">${escapeHtml(s.title)}</td>
        <td class="font-mono text-mono-md tabular-nums">${escapeHtml(s.exam_number)}</td>
        <td class="code">${escapeHtml(s.course_code)}</td>
        <td>${escapeHtml(s.blueprint_name || "manual pick")} · <span class="muted">${escapeHtml(s.aircraft_type)}</span></td>
        <td class="tabular-nums">${s.question_count || '<em class="muted">not generated</em>'}</td>
        <td class="tabular-nums">${s.participant_count}</td>
        <td>${sessionBadge(s.status)}</td>
        <td class="text-right"><a class="btn-secondary btn-sm text-primary" href="/manager/exam-session.html?id=${s.id}">Open</a></td>
      </tr>`).join("") || emptyRow(8, "No exam sessions yet");
  } catch (error) {
    showMessage(document.getElementById("list-message"), error.message);
  }
}

setupSegmented(document.getElementById("filter-status"), (value) => {
  statusFilter = value;
  loadSessions();
});

async function setup() {
  if (!(await initPage("exam_manager"))) return;
  loadSessions();
}

setup();
