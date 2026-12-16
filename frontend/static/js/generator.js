// Exam Generator (Exam Manager).
// 1. exam data, 2a. rule-based: blueprint rules (aircraft + ATA + level + count) with live stock -> generate
//                2b. manual pick of all questions, 3. preview with Reshuffle / Pick per question.
// The exam is saved as a DRAFT exam session; participants and Open are on the session page.

const message = document.getElementById("message");
const aircraftSelect = document.getElementById("aircraft_type");
const blueprintSelect = document.getElementById("blueprint_id");
const ruleRows = document.getElementById("rule-rows");
let session = null;      // the draft exam session (after the first Generate / manual pick)
let mode = "rules";
let blueprints = [];
let ataOptions = "";
let levelOptions = "";

// ======================= Helpers =======================

function examFields() {
  return {
    title: document.getElementById("title").value,
    exam_number: document.getElementById("exam_number").value,
    course_code: document.getElementById("course_code").value,
  };
}

/** Create the draft session the first time, afterwards only save the exam data. */
async function ensureSession(extra) {
  if (session) {
    session = await api("PUT", `/exam-sessions/${session.id}`, examFields());
  } else {
    session = await api("POST", "/exam-sessions", { ...examFields(), ...extra });
    history.replaceState(null, "", `?session=${session.id}`);
  }
  showSessionState();
}

function showSessionState() {
  const badge = document.getElementById("session-badge");
  badge.hidden = !session;
  if (session) {
    badge.textContent = `${session.status === "draft" ? "Draft" : session.status === "open" ? "Open" : "Closed"} exam #${session.id} (${session.aircraft_type})`;
    badge.className = `badge ${(SESSION_STATUS[session.status] || [])[1] || "badge-draft"}`;
  }
  aircraftSelect.disabled = !!session;  // one exam = one aircraft
  blueprintSelect.disabled = !!(session && session.blueprint_id);
}

function setMode(newMode) {
  mode = newMode;
  document.getElementById("rules-panel").hidden = mode !== "rules";
  document.getElementById("manual-panel").hidden = mode !== "manual";
  document.querySelectorAll(".rule-only").forEach((el) => { el.hidden = mode !== "rules"; });
  document.querySelectorAll("#mode-buttons button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.value === mode)));
}

setupSegmented(document.getElementById("mode-buttons"), setMode);

// ======================= 2a. Rule builder =======================

/** ATA chapters belong to an aircraft: rebuild the ATA options of every row for the chosen aircraft. */
async function loadAtaOptions(aircraft, rowsContainer) {
  const temp = document.createElement("select");
  if (aircraft) await fillMasterSelect(temp, "ata-chapters", "Select…", true, { aircraft_type: aircraft });
  else temp.innerHTML = '<option value="">Select aircraft first</option>';
  ataOptions = temp.innerHTML;
  for (const select of rowsContainer.querySelectorAll('[data-field="ata_chapter"]')) {
    const value = select.value;
    select.innerHTML = ataOptions;
    if (value) selectValue(select, value);
  }
}

function addRuleRow(values = {}) {
  const row = document.getElementById("rule-row-template").content.firstElementChild.cloneNode(true);
  row.querySelector('[data-field="ata_chapter"]').innerHTML = ataOptions;
  row.querySelector('[data-field="level"]').innerHTML = levelOptions;
  if (values.label && values.label !== `ATA ${values.ata_chapter} · Level ${values.level}`) {
    row.querySelector('[data-field="label"]').value = values.label; // keep only custom labels
  }
  if (values.ata_chapter) selectValue(row.querySelector('[data-field="ata_chapter"]'), values.ata_chapter);
  if (values.level) row.querySelector('[data-field="level"]').value = values.level;
  if (values.question_count) row.querySelector('[data-field="question_count"]').value = values.question_count;
  ruleRows.appendChild(row);
}

function readRules() {
  return [...ruleRows.querySelectorAll("tr")].map((row) => ({
    label: row.querySelector('[data-field="label"]').value,
    ata_chapter: row.querySelector('[data-field="ata_chapter"]').value,
    level: Number(row.querySelector('[data-field="level"]').value),
    question_count: Number(row.querySelector('[data-field="question_count"]').value),
  }));
}

/** Live stock counter: approved questions available for every rule. */
let stockTimer;
function refreshStock() {
  clearTimeout(stockTimer);
  stockTimer = setTimeout(async () => {
    const rules = readRules();
    const total = rules.reduce((sum, r) => sum + (r.question_count || 0), 0);
    document.getElementById("rules-total").innerHTML =
      `Total <strong class="font-semibold text-on-surface">${total} questions</strong> · duration <strong class="font-semibold text-on-surface">${formatSeconds(total * 90)}</strong>`;
    if (!aircraftSelect.value || !rules.length) return;
    const stock = await api("POST", "/blueprints/stock-check", { aircraft_type: aircraftSelect.value, details: rules });
    [...ruleRows.querySelectorAll("tr")].forEach((row, i) => {
      const s = stock[i];
      const cell = row.querySelector('[data-field="stock"]');
      cell.innerHTML = `<span class="badge ${s.sufficient ? "badge-success" : "badge-error"} tabular-nums">${s.available} / ${s.question_count}${s.sufficient ? " ✔" : " — not enough"}</span>`;
    });
  }, 250);
}

async function loadBlueprintIntoBuilder() {
  ruleRows.innerHTML = "";
  const bp = blueprints.find((b) => b.id === Number(blueprintSelect.value));
  document.getElementById("blueprint_name").value = bp ? bp.name : "";
  if (bp) {
    if (!session) selectValue(aircraftSelect, bp.aircraft_type);
    await loadAtaOptions(aircraftSelect.value, ruleRows);
    bp.details.forEach(addRuleRow);
  } else {
    addRuleRow();
  }
  refreshStock();
}

async function loadBlueprints() {
  blueprints = await api("GET", "/blueprints?active_only=true");
  blueprintSelect.innerHTML = `<option value="">— New blueprint —</option>` +
    blueprints.map((b) => `<option value="${b.id}">${escapeHtml(b.name)} (${b.aircraft_type})</option>`).join("");
}

document.getElementById("generate-btn").addEventListener("click", async () => {
  showMessage(message, "");
  try {
    if (!aircraftSelect.value) throw new Error("Choose the aircraft type first");
    if (session && !session.blueprint_id) {
      throw new Error("This exam was made with manual pick. Click 'New exam' to generate from rules.");
    }
    // 1. save the rules as a blueprint (create or update)
    const body = {
      name: document.getElementById("blueprint_name").value,
      aircraft_type: aircraftSelect.value,
      details: readRules(),
      is_active: true,
    };
    const blueprint = blueprintSelect.value
      ? await api("PUT", `/blueprints/${blueprintSelect.value}`, body)
      : await api("POST", "/blueprints", body);
    if (session && session.blueprint_id && session.blueprint_id !== blueprint.id) {
      throw new Error("This exam already uses another blueprint. Click 'New exam' to use a different one.");
    }
    await loadBlueprints();
    blueprintSelect.value = blueprint.id;

    // 2. draft exam session + generate
    await ensureSession({ blueprint_id: blueprint.id });
    session = await api("POST", `/exam-sessions/${session.id}/generate`);
    showMessage(message, `${session.question_count} questions generated.`, "success");
    loadPreview();
  } catch (error) {
    showErrorWithDetails(message, error); // e.g. which rules do not have enough questions
  }
});

ruleRows.addEventListener("click", (event) => {
  if (event.target.closest('[data-action="remove-rule"]')) {
    event.target.closest("tr").remove();
    refreshStock();
  }
});
ruleRows.addEventListener("input", refreshStock);
document.getElementById("add-rule").addEventListener("click", () => { addRuleRow(); refreshStock(); });
blueprintSelect.addEventListener("change", loadBlueprintIntoBuilder);
aircraftSelect.addEventListener("change", async () => {
  await loadAtaOptions(aircraftSelect.value, ruleRows);
  refreshStock();
});

// ======================= Question picker (modal) =======================
// multi = manual pick of all questions; single = Pick one replacement.

const picker = { mode: "multi", oldQuestionId: null, items: [], selected: new Set() };
const pickerModal = document.getElementById("picker-modal");

let pickerShown = []; // questions visible after the filters

function renderPicker() {
  const search = document.getElementById("picker-search").value.trim().toLowerCase();
  const ata = document.getElementById("picker-ata").value;
  const level = document.getElementById("picker-level").value;
  pickerShown = picker.items.filter((q) =>
    (!search || q.code.toLowerCase().includes(search) || q.question_text.toLowerCase().includes(search)) &&
    (!ata || q.ata_chapter === ata) && (!level || String(q.level) === level));
  const type = picker.mode === "multi" ? "checkbox" : "radio";
  const inputStyle = type === "checkbox" ? "rounded-sm" : "";
  document.getElementById("picker-list").innerHTML = pickerShown.map((q) => `
    <label class="flex cursor-pointer items-start gap-gutter-md px-gutter-lg py-gutter-md hover:bg-surface-container-low">
      <input type="${type}" name="picker-item" value="${q.question_id}" class="mt-1 ${inputStyle} border-outline text-primary focus:ring-primary" ${picker.selected.has(q.question_id) ? "checked" : ""}>
      <div class="flex min-w-0 flex-1 flex-col gap-gutter-xs">
        <div class="flex flex-wrap items-center gap-gutter-sm">
          <span class="code">${escapeHtml(q.code)}</span>${DOT}
          <span class="font-label text-label-md tabular-nums text-on-surface-variant">ATA ${escapeHtml(q.ata_chapter)}</span>${DOT}
          ${levelBadge(q.level, true)}
        </div>
        <p class="font-body text-body-md text-on-surface">${escapeHtml(q.question_text)}</p>
      </div>
    </label>`).join("") || '<p class="px-gutter-lg py-gutter-xl text-center text-on-surface-variant">No questions available.</p>';
  document.getElementById("picker-shown").textContent = picker.mode === "multi"
    ? `Showing ${pickerShown.length} of ${picker.items.length} approved questions`
    : `${pickerShown.length} candidate(s)`;
  updatePickerCount();
}

function updatePickerCount() {
  const count = document.getElementById("picker-count");
  count.hidden = picker.mode !== "multi";
  count.textContent = `${picker.selected.size} selected`;
  document.getElementById("picker-select-all").checked =
    pickerShown.length > 0 && pickerShown.every((q) => picker.selected.has(q.question_id));
}

function closePicker() {
  pickerModal.hidden = true;
  document.body.classList.remove("overflow-hidden");
}

/** All approved questions of the aircraft (all pages). */
async function loadApprovedQuestions(aircraft) {
  const items = [];
  for (let page = 1; ; page++) {
    const result = await api("GET", `/questions?status=approved&aircraft_type=${encodeURIComponent(aircraft)}&page=${page}&page_size=100`);
    items.push(...result.items.map((q) => ({ ...q, question_id: q.id })));
    if (items.length >= result.total || !result.items.length) return items;
  }
}

async function openPicker(pickerMode, oldQuestionId = null) {
  picker.mode = pickerMode;
  picker.oldQuestionId = oldQuestionId;
  showMessage(document.getElementById("picker-message"), "");
  document.getElementById("picker-select-all-label").hidden = pickerMode !== "multi";
  if (pickerMode === "multi") {
    const aircraft = session ? session.aircraft_type : aircraftSelect.value;
    if (!aircraft) throw new Error("Choose the aircraft type first");
    document.getElementById("picker-title").textContent = `Choose Questions — ${aircraft}`;
    await fillMasterSelect(document.getElementById("picker-ata"), "ata-chapters", "All ATA chapters", false, { aircraft_type: aircraft });
    picker.items = await loadApprovedQuestions(aircraft);
    picker.selected = new Set(session && session.question_count
      ? (await api("GET", `/exam-sessions/${session.id}/questions`)).map((q) => q.question_id) : []);
  } else {
    document.getElementById("picker-title").textContent = "Pick a replacement (same ATA and level)";
    picker.items = await api("GET", `/exam-sessions/${session.id}/questions/${oldQuestionId}/candidates`);
    picker.selected = new Set();
  }
  renderPicker();
  pickerModal.hidden = false;
  document.body.classList.add("overflow-hidden");
}

document.getElementById("picker-list").addEventListener("change", (event) => {
  const id = Number(event.target.value);
  if (picker.mode === "single") picker.selected = new Set([id]);
  else if (event.target.checked) picker.selected.add(id);
  else picker.selected.delete(id);
  updatePickerCount();
});
for (const id of ["picker-search", "picker-ata", "picker-level"]) {
  document.getElementById(id).addEventListener("input", renderPicker);
}
document.getElementById("picker-select-all").addEventListener("change", (event) => {
  pickerShown.forEach((q) => (event.target.checked ? picker.selected.add(q.question_id) : picker.selected.delete(q.question_id)));
  renderPicker();
});
document.getElementById("picker-close").addEventListener("click", closePicker);
document.getElementById("picker-cancel").addEventListener("click", closePicker);
document.addEventListener("keydown", (event) => { if (event.key === "Escape" && !pickerModal.hidden) closePicker(); });

document.getElementById("picker-confirm").addEventListener("click", async () => {
  const pickerMessage = document.getElementById("picker-message");
  if (!picker.selected.size) return showMessage(pickerMessage, "Select at least one question");
  try {
    if (picker.mode === "multi") {
      if (!session) await ensureSession({ aircraft_type: aircraftSelect.value });
      else await ensureSession();
      session = await api("PUT", `/exam-sessions/${session.id}/questions`, { question_ids: [...picker.selected] });
      showMessage(message, `${session.question_count} questions selected.`, "success");
      loadPreview();
    } else {
      const [newId] = picker.selected;
      renderPreview(await api("POST", `/exam-sessions/${session.id}/questions/${picker.oldQuestionId}/replace`, { new_question_id: newId }));
      showMessage(message, "Question replaced.", "success");
    }
    closePicker();
  } catch (error) {
    showMessage(pickerMessage, error.message);
  }
});

document.getElementById("manual-btn").addEventListener("click", async () => {
  showMessage(message, "");
  try {
    await openPicker("multi");
  } catch (error) {
    showMessage(message, error.message);
  }
});

// ======================= 3. Preview =======================

function renderPreview(questions) {
  const editable = session.status === "draft";
  const groups = {};
  questions.forEach((q) => (groups[q.ata_chapter] = groups[q.ata_chapter] || []).push(q));
  document.getElementById("preview-section").hidden = false;
  document.getElementById("preview-count").textContent = `(${questions.length} questions · ${formatSeconds(questions.length * 90)})`;
  document.getElementById("session-link").href = `/manager/exam-session.html?id=${session.id}`;
  document.getElementById("preview-groups").innerHTML = Object.entries(groups).map(([ata, items]) => `
    <div class="flex flex-col gap-gutter-sm">
      <h3 class="w-fit rounded-sm border border-outline-variant bg-surface-container-low px-gutter-sm py-gutter-xs font-label text-label-lg tabular-nums text-primary">ATA ${escapeHtml(ata)} (${items.length})</h3>
      <div class="divide-y divide-outline-variant rounded border border-outline-variant">${items.map((q) => `
        <div class="flex flex-wrap items-center justify-between gap-gutter-md p-gutter-md">
          <div class="flex min-w-0 flex-1 flex-wrap items-center gap-gutter-sm">
            <a class="code link shrink-0" href="/question-detail.html?id=${q.question_id}">${escapeHtml(q.code)}</a>
            ${levelBadge(q.level)}
            <span class="font-body text-body-md text-on-surface">${escapeHtml(q.question_text)}</span>
          </div>
          ${editable ? `<div class="flex shrink-0 items-center gap-gutter-xs">
            <button type="button" class="btn-secondary btn-sm text-primary" data-reshuffle="${q.question_id}" title="Replace with another random question (same ATA and level)">Reshuffle</button>
            <button type="button" class="btn-secondary btn-sm text-primary" data-pick="${q.question_id}" title="Choose the replacement yourself">Pick</button>
          </div>` : ""}
        </div>`).join("")}
      </div>
    </div>`).join("");
}

async function loadPreview() {
  if (!session || !session.question_count) return;
  renderPreview(await api("GET", `/exam-sessions/${session.id}/questions`));
}

document.getElementById("preview-groups").addEventListener("click", async (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const { reshuffle, pick } = button.dataset;
  if (!reshuffle && !pick) return;
  showMessage(message, "");
  try {
    if (reshuffle) {
      renderPreview(await api("POST", `/exam-sessions/${session.id}/questions/${reshuffle}/replace`, {}));
      showMessage(message, "Question replaced.", "success");
    } else {
      await openPicker("single", Number(pick));
    }
  } catch (error) {
    showMessage(message, error.message);
  }
});

// ======================= Start =======================

async function setup() {
  if (!(await initPage("exam_manager"))) return;
  const temp = document.createElement("select");
  fillLevelSelect(temp, "Select…");
  levelOptions = temp.innerHTML;
  await Promise.all([
    fillMasterSelect(aircraftSelect, "aircraft-types", "Select…"),
    fillMasterSelect(document.getElementById("picker-ata"), "ata-chapters", "All ATA chapters", false),
    loadBlueprints(),
  ]);
  fillLevelSelect(document.getElementById("picker-level"), "All levels");

  const sessionId = getParam("session");
  if (sessionId) {
    session = await api("GET", `/exam-sessions/${sessionId}`);
    document.getElementById("title").value = session.title;
    document.getElementById("exam_number").value = session.exam_number;
    document.getElementById("course_code").value = session.course_code;
    selectValue(aircraftSelect, session.aircraft_type);
    await loadAtaOptions(session.aircraft_type, ruleRows);
    if (session.blueprint_id) {
      blueprintSelect.value = session.blueprint_id;
      await loadBlueprintIntoBuilder();
    } else {
      addRuleRow();
    }
    setMode(session.blueprint_id ? "rules" : "manual");
    showSessionState();
    if (session.status !== "draft") {
      showMessage(message, `This exam is already ${session.status}. Its questions can no longer be changed.`);
    }
    loadPreview();
  } else {
    setMode("rules");
    await loadAtaOptions("", ruleRows);
    addRuleRow();
    refreshStock();
  }
}

setup();
