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
  document.getElementById("session-badge").textContent = session
    ? `Draft exam #${session.id} (${session.aircraft_type})` : "";
  aircraftSelect.disabled = !!session;  // one exam = one aircraft
  blueprintSelect.disabled = !!(session && session.blueprint_id);
}

function setMode(newMode) {
  mode = newMode;
  document.getElementById("rules-panel").hidden = mode !== "rules";
  document.getElementById("manual-panel").hidden = mode !== "manual";
  document.querySelectorAll("#mode-buttons button").forEach((b) => {
    b.classList.toggle("bg-blue-700", b.dataset.mode === mode);
    b.classList.toggle("text-white", b.dataset.mode === mode);
  });
}

document.getElementById("mode-buttons").addEventListener("click", (event) => {
  if (event.target.dataset.mode) setMode(event.target.dataset.mode);
});

// ======================= 2a. Rule builder =======================

function addRuleRow(values = {}) {
  const row = document.getElementById("rule-row-template").content.firstElementChild.cloneNode(true);
  row.querySelector('[data-field="ata_chapter"]').innerHTML = ataOptions;
  row.querySelector('[data-field="level"]').innerHTML = levelOptions;
  if (values.label && values.label !== `ATA ${values.ata_chapter} · Level ${values.level}`) {
    row.querySelector('[data-field="label"]').value = values.label; // keep only custom labels
  }
  if (values.ata_chapter) row.querySelector('[data-field="ata_chapter"]').value = values.ata_chapter;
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
    document.getElementById("rules-total").textContent =
      `Total ${total} questions · duration ${formatSeconds(total * 90)}`;
    if (!aircraftSelect.value || !rules.length) return;
    const stock = await api("POST", "/blueprints/stock-check", { aircraft_type: aircraftSelect.value, details: rules });
    [...ruleRows.querySelectorAll("tr")].forEach((row, i) => {
      const s = stock[i];
      const cell = row.querySelector('[data-field="stock"]');
      cell.textContent = `${s.available} / ${s.question_count}` + (s.sufficient ? " ✔" : " — not enough");
      cell.className = `whitespace-nowrap text-sm ${s.sufficient ? "text-green-700" : "font-semibold text-red-700"}`;
    });
  }, 250);
}

function loadBlueprintIntoBuilder() {
  ruleRows.innerHTML = "";
  const bp = blueprints.find((b) => b.id === Number(blueprintSelect.value));
  document.getElementById("blueprint_name").value = bp ? bp.name : "";
  if (bp) {
    if (!session) aircraftSelect.value = bp.aircraft_type;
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
  if (event.target.dataset.action === "remove-rule") {
    event.target.closest("tr").remove();
    refreshStock();
  }
});
ruleRows.addEventListener("input", refreshStock);
document.getElementById("add-rule").addEventListener("click", () => { addRuleRow(); refreshStock(); });
blueprintSelect.addEventListener("change", loadBlueprintIntoBuilder);
aircraftSelect.addEventListener("change", refreshStock);

// ======================= Question picker (modal) =======================
// multi = manual pick of all questions; single = Pick one replacement.

const picker = { mode: "multi", oldQuestionId: null, items: [], selected: new Set() };
const pickerModal = document.getElementById("picker-modal");

function renderPicker() {
  const search = document.getElementById("picker-search").value.trim().toLowerCase();
  const ata = document.getElementById("picker-ata").value;
  const level = document.getElementById("picker-level").value;
  const shown = picker.items.filter((q) =>
    (!search || q.code.toLowerCase().includes(search) || q.question_text.toLowerCase().includes(search)) &&
    (!ata || q.ata_chapter === ata) && (!level || String(q.level) === level));
  const type = picker.mode === "multi" ? "checkbox" : "radio";
  document.getElementById("picker-list").innerHTML = shown.map((q) => `
    <label class="flex cursor-pointer items-start gap-2 rounded px-2 py-1 hover:bg-blue-50">
      <input type="${type}" name="picker-item" value="${q.question_id}" class="mt-1" ${picker.selected.has(q.question_id) ? "checked" : ""}>
      <span><span class="font-mono font-semibold">${escapeHtml(q.code)}</span>
        <span class="text-gray-500">· ATA ${escapeHtml(q.ata_chapter)} · ${levelLabel(q.level)}</span><br>${escapeHtml(q.question_text)}</span>
    </label>`).join("") || `<p class="text-gray-500">No questions available.</p>`;
  document.getElementById("picker-count").textContent =
    picker.mode === "multi" ? `${picker.selected.size} selected` : "";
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
  document.getElementById("picker-select-all").hidden = pickerMode !== "multi";
  if (pickerMode === "multi") {
    const aircraft = session ? session.aircraft_type : aircraftSelect.value;
    if (!aircraft) throw new Error("Choose the aircraft type first");
    document.getElementById("picker-title").textContent = `Choose questions (${aircraft}, approved only)`;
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
}

document.getElementById("picker-list").addEventListener("change", (event) => {
  const id = Number(event.target.value);
  if (picker.mode === "single") picker.selected = new Set([id]);
  else if (event.target.checked) picker.selected.add(id);
  else picker.selected.delete(id);
  document.getElementById("picker-count").textContent = picker.mode === "multi" ? `${picker.selected.size} selected` : "";
});
for (const id of ["picker-search", "picker-ata", "picker-level"]) {
  document.getElementById(id).addEventListener("input", renderPicker);
}
document.getElementById("picker-select-all").addEventListener("click", () => {
  document.querySelectorAll("#picker-list input").forEach((box) => picker.selected.add(Number(box.value)));
  renderPicker();
});
document.getElementById("picker-close").addEventListener("click", () => { pickerModal.hidden = true; });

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
    pickerModal.hidden = true;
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
    <div>
      <p class="mb-1 text-sm font-semibold text-gray-700">ATA ${escapeHtml(ata)} (${items.length})</p>
      <table class="table">
        <tbody>${items.map((q) => `
          <tr>
            <td class="whitespace-nowrap font-mono"><a class="text-blue-700 underline" href="/question-detail.html?id=${q.question_id}">${escapeHtml(q.code)}</a></td>
            <td class="whitespace-nowrap">${levelLabel(q.level)}</td>
            <td>${escapeHtml(q.question_text)}</td>
            <td class="whitespace-nowrap text-right">${editable ? `
              <button class="btn-secondary btn-sm" data-reshuffle="${q.question_id}" title="Replace with another random question (same ATA and level)">Reshuffle</button>
              <button class="btn-secondary btn-sm" data-pick="${q.question_id}" title="Choose the replacement yourself">Pick</button>` : ""}</td>
          </tr>`).join("")}
        </tbody>
      </table>
    </div>`).join("");
}

async function loadPreview() {
  if (!session || !session.question_count) return;
  renderPreview(await api("GET", `/exam-sessions/${session.id}/questions`));
}

document.getElementById("preview-groups").addEventListener("click", async (event) => {
  const { reshuffle, pick } = event.target.dataset;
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
  await fillMasterSelect(temp, "ata-chapters", "Select…");
  ataOptions = temp.innerHTML;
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
    aircraftSelect.value = session.aircraft_type;
    if (session.blueprint_id) {
      blueprintSelect.value = session.blueprint_id;
      loadBlueprintIntoBuilder();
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
    addRuleRow();
    refreshStock();
  }
}

setup();
