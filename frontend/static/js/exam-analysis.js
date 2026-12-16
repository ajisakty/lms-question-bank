// Exam Analysis: success rate per question code over all closed exam sessions (see question_stats.py).
const message = document.getElementById("message");
const filters = {
  search: document.getElementById("filter-search"),
  aircraft_type: document.getElementById("filter-aircraft"),
  ata_chapter: document.getElementById("filter-ata"),
  status: document.getElementById("filter-status"),
};
const detailDialog = document.getElementById("detail-dialog");
const evaluateForm = document.getElementById("evaluate-form");
const evaluateMessage = document.getElementById("evaluate-message");
const NONE = '<span class="muted">—</span>';
let currentCode = null;

const STATUS = {
  need_evaluation: '<span class="badge badge-revision">Need Evaluation</span>',
  normal: '<span class="badge badge-neutral">Normal</span>',
};
const DECISION = { keep: "Kept as it is", revise: "Revise" };

function rateCell(rate, highlight) {
  if (rate === null) return NONE;
  const color = highlight === "low" ? "text-error" : highlight === "high" ? "text-on-success-container" : "";
  return `<span class="font-mono text-mono-md tabular-nums ${color}">${rate.toFixed(2)}%</span>`;
}

function rowColor(highlight) {
  return highlight === "low" ? "bg-error-container/50" : highlight === "high" ? "bg-success-container/60" : "";
}

function shortDate(value) {
  return value ? new Date(value).toLocaleDateString([], { day: "2-digit", month: "short", year: "numeric" }) : "";
}

async function load() {
  const params = new URLSearchParams();
  for (const [key, field] of Object.entries(filters)) if (field.value.trim()) params.set(key, field.value.trim());
  try {
    const rows = await api("GET", `/question-analysis?${params}`);
    const need = rows.filter((r) => r.status === "need_evaluation").length;
    document.getElementById("summary").textContent =
      `${rows.length} question code(s) shown · ${need} need evaluation`;
    document.getElementById("analysis-rows").innerHTML = rows.map((r) => `
      <tr class="cursor-pointer hover:bg-surface-container-low ${rowColor(r.highlight)}" data-code="${escapeHtml(r.code)}" tabindex="0">
        <td class="whitespace-nowrap code">${escapeHtml(r.code)}</td>
        <td class="tabular-nums">${escapeHtml(r.ata_chapter)}</td>
        <td>${levelBadge(r.level)}</td>
        <td>${escapeHtml(r.question_text.length > 90 ? r.question_text.slice(0, 90) + "…" : r.question_text)}</td>
        <td class="tabular-nums">${r.times_appeared}${r.total_appearances !== r.times_appeared
          ? ` <span class="muted" title="All appearances, also before the last evaluation">(${r.total_appearances} total)</span>` : ""}</td>
        <td>${rateCell(r.cumulative_rate, r.highlight)}</td>
        <td class="whitespace-nowrap tabular-nums muted">${shortDate(r.last_appeared)}</td>
        <td class="whitespace-nowrap">${STATUS[r.status] || escapeHtml(r.status)}${r.last_evaluated_at
          ? `<div class="muted">evaluated ${shortDate(r.last_evaluated_at)}</div>` : ""}</td>
      </tr>`).join("") || emptyRow(8, "No question has appeared in a closed exam session yet");
  } catch (error) {
    showMessage(message, error.message);
  }
}

async function openDetail(code) {
  try {
    const d = await api("GET", `/question-analysis/detail?code=${encodeURIComponent(code)}`);
    currentCode = d.code;
    document.getElementById("detail-title").textContent = d.code;
    document.getElementById("detail-meta").innerHTML = [
      `ATA ${escapeHtml(d.ata_chapter)}`, levelLabel(d.level), escapeHtml(d.aircraft_type),
      `Appeared ${d.times_appeared}× since the last evaluation (${d.total_appearances}× in total)`,
      `Cumulative rate ${d.cumulative_rate === null ? "—" : d.cumulative_rate.toFixed(2) + "%"}`,
    ].join(" · ");
    const options = Object.entries(d.options).map(([key, text]) =>
      `<div class="${key === d.correct_answer ? "font-semibold text-on-success-container" : ""}">${key}. ${escapeHtml(text)}</div>`).join("");
    document.getElementById("detail-question").innerHTML = `
      <div class="whitespace-pre-line">${escapeHtml(d.question_text)}</div>
      <div class="mt-gutter-sm">${options}</div>
      <div class="mt-gutter-sm"><a class="link" href="/question-detail.html?id=${d.question_id}">Open question (${escapeHtml(d.question_status)})</a>
        ${d.versions.length > 1 ? `<span class="muted"> · ${d.versions.length} versions with this code</span>` : ""}</div>`;

    evaluateForm.hidden = d.status !== "need_evaluation";
    evaluateForm.reset();
    showMessage(evaluateMessage, "");
    document.getElementById("revise-hint").hidden = true;

    document.getElementById("appearance-rows").innerHTML = d.appearances.map((a) => `
      <tr class="${a.counted ? "" : "opacity-60"}">
        <td class="whitespace-nowrap tabular-nums">${shortDate(a.date)}</td>
        <td><a class="link" href="/manager/exam-session.html?id=${a.session_id}">${escapeHtml(a.title)} — Examination ${escapeHtml(a.exam_number)}</a></td>
        <td class="code">${escapeHtml(a.course_code)}</td>
        <td class="tabular-nums">${a.submitted}</td>
        <td class="tabular-nums">${a.correct}</td>
        <td>${rateCell(a.rate, a.rate < d.low_rate ? "low" : a.rate > d.high_rate ? "high" : null)}</td>
        <td>${a.counted ? "Yes" : '<span class="muted">Before evaluation</span>'}</td>
      </tr>`).join("") || emptyRow(7, "—");
    document.getElementById("evaluation-rows").innerHTML = d.evaluations.map((e) => `
      <tr>
        <td class="whitespace-nowrap tabular-nums">${formatShortDate(e.evaluated_at)}</td>
        <td class="whitespace-nowrap">${escapeHtml(e.evaluated_by_name)}</td>
        <td class="whitespace-nowrap">${DECISION[e.decision] || escapeHtml(e.decision)}</td>
        <td>${e.rate_at_evaluation === null ? NONE : `${e.rate_at_evaluation.toFixed(2)}%`}</td>
        <td class="tabular-nums">${e.appearances_at_evaluation}</td>
        <td class="whitespace-pre-line">${escapeHtml(e.note)}</td>
      </tr>`).join("") || emptyRow(6, "Not evaluated yet");
    detailDialog.hidden = false;
  } catch (error) {
    showMessage(message, error.message);
  }
}

evaluateForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const decision = evaluateForm.elements.decision.value;
  const note = document.getElementById("evaluate-note").value;
  if (!note.trim()) return showMessage(evaluateMessage, "Write a note: what was checked and what was decided");
  try {
    await api("POST", "/question-analysis/evaluations", { code: currentCode, decision, note });
    await openDetail(currentCode);
    if (decision === "revise") {
      const hint = document.getElementById("revise-hint");
      hint.innerHTML = 'Evaluation saved. Now open the question and use <strong>Create New Version</strong> to change it; the new version keeps the code.';
      hint.hidden = false;
    }
    load();
  } catch (error) {
    showMessage(evaluateMessage, error.message);
  }
});

document.getElementById("analysis-rows").addEventListener("click", (event) => {
  const row = event.target.closest("tr[data-code]");
  if (row) openDetail(row.dataset.code);
});
document.getElementById("analysis-rows").addEventListener("keydown", (event) => {
  const row = event.target.closest("tr[data-code]");
  if (row && event.key === "Enter") openDetail(row.dataset.code);
});
detailDialog.addEventListener("click", (event) => {
  if (event.target === detailDialog || event.target.closest("[data-detail-close]")) detailDialog.hidden = true;
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") detailDialog.hidden = true;
});

let searchTimer = null;
filters.search.addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(load, 300);
});
filters.status.addEventListener("change", load);

initPage("exam_manager").then(async (user) => {
  if (!user) return;
  await fillMasterSelect(filters.aircraft_type, "aircraft-types", "All aircraft", false);
  linkMasterSelects({ aircraft: filters.aircraft_type, ata: filters.ata_chapter, ataLabel: "All ATA chapters",
    activeOnly: false, onChange: load });
  filters.ata_chapter.innerHTML = `<option value="">Select aircraft first</option>`;
  filters.ata_chapter.disabled = true;
  load();
});
