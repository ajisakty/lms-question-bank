const form = document.getElementById("blueprint-form");
const detailRows = document.getElementById("detail-rows");
const rowTemplate = document.getElementById("detail-row-template");
const formMessage = document.getElementById("form-message");
const listMessage = document.getElementById("list-message");
const rows = document.getElementById("rows");
let editingId = null;
let blueprints = [];
let ataOptions = "";
let levelOptions = "";

function addDetailRow(values = {}) {
  const row = rowTemplate.content.firstElementChild.cloneNode(true);
  row.querySelector('[data-field="ata_chapter"]').innerHTML = ataOptions;
  row.querySelector('[data-field="level"]').innerHTML = levelOptions;
  if (values.ata_chapter) row.querySelector('[data-field="ata_chapter"]').value = values.ata_chapter;
  if (values.level) row.querySelector('[data-field="level"]').value = values.level;
  // A label equal to the default ("ATA 21 · Level 2") stays empty, so it follows ATA/level changes.
  if (values.label && values.label !== `ATA ${values.ata_chapter} · Level ${values.level}`) {
    row.querySelector('[data-field="label"]').value = values.label;
  }
  if (values.question_count) row.querySelector('[data-field="question_count"]').value = values.question_count;
  detailRows.appendChild(row);
}

function readForm() {
  return {
    name: form.elements.name.value,
    aircraft_type: form.elements.aircraft_type.value,
    is_active: form.elements.is_active.checked,
    details: [...detailRows.querySelectorAll("tr")].map((row) => ({
      label: row.querySelector('[data-field="label"]').value.trim() || null,
      ata_chapter: row.querySelector('[data-field="ata_chapter"]').value,
      level: Number(row.querySelector('[data-field="level"]').value),
      question_count: Number(row.querySelector('[data-field="question_count"]').value),
    })),
  };
}

function resetForm() {
  editingId = null;
  form.reset();
  detailRows.innerHTML = "";
  addDetailRow();
  document.getElementById("form-title").textContent = "New Blueprint";
  document.getElementById("cancel-edit").hidden = true;
  showMessage(formMessage, "");
}

function startEdit(blueprint) {
  editingId = blueprint.id;
  form.elements.name.value = blueprint.name;
  form.elements.aircraft_type.value = blueprint.aircraft_type;
  form.elements.is_active.checked = blueprint.is_active;
  detailRows.innerHTML = "";
  blueprint.details.forEach(addDetailRow);
  document.getElementById("form-title").textContent = `Edit Blueprint: ${blueprint.name}`;
  document.getElementById("cancel-edit").hidden = false;
  form.scrollIntoView({ behavior: "smooth" });
}

async function loadBlueprints() {
  try {
    blueprints = await api("GET", "/blueprints");
    rows.innerHTML = blueprints.map((b) => {
      const details = b.details.map((d) => {
        const short = d.available < d.question_count ? "font-semibold text-error" : "";
        return `<div class="${short}">${escapeHtml(d.label)} <span class="muted">(ATA ${escapeHtml(d.ata_chapter)} / ${levelLabel(d.level)})</span>: ${d.question_count} / ${d.available}</div>`;
      }).join("");
      const status = b.is_active
        ? '<span class="badge badge-success">Active</span>'
        : '<span class="badge badge-neutral">Inactive</span>';
      return `<tr>
        <td class="font-label text-label-lg">${escapeHtml(b.name)}</td><td>${escapeHtml(b.aircraft_type)}</td>
        <td class="tabular-nums">${details}</td>
        <td class="font-mono text-mono-md tabular-nums">${b.total_questions}</td><td>${status}</td>
        <td class="text-right"><button class="btn-secondary btn-sm text-primary" data-edit="${b.id}">Edit</button></td>
      </tr>`;
    }).join("") || emptyRow(6, "No blueprints yet");
  } catch (error) {
    showMessage(listMessage, error.message);
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    if (editingId) await api("PUT", `/blueprints/${editingId}`, readForm());
    else await api("POST", "/blueprints", readForm());
    resetForm();
    showMessage(formMessage, "Blueprint saved.", "success");
    loadBlueprints();
  } catch (error) {
    showMessage(formMessage, error.message);
  }
});

detailRows.addEventListener("click", (event) => {
  if (event.target.dataset.action === "remove-row") event.target.closest("tr").remove();
});
document.getElementById("add-row").addEventListener("click", () => addDetailRow());
document.getElementById("cancel-edit").addEventListener("click", resetForm);
rows.addEventListener("click", (event) => {
  const id = event.target.dataset.edit;
  if (id) startEdit(blueprints.find((b) => b.id === Number(id)));
});

async function setup() {
  if (!(await initPage("exam_manager"))) return;
  await fillMasterSelect(form.elements.aircraft_type, "aircraft-types", "Select…");
  // Build the option lists once; every new row copies them.
  const temp = document.createElement("select");
  await fillMasterSelect(temp, "ata-chapters", "Select…");
  ataOptions = temp.innerHTML;
  fillLevelSelect(temp, "Select…");
  levelOptions = temp.innerHTML;
  resetForm();
  loadBlueprints();
}

setup();
