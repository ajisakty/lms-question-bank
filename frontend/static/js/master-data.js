// Master Data: aircraft types, ATA chapters (per aircraft) and ATA sub-chapters (per ATA chapter).
// The parent bar chooses the aircraft / ATA chapter: it filters the list AND is the parent of new items.

const typeSelect = document.getElementById("master-type");
const rows = document.getElementById("rows");
const addForm = document.getElementById("add-form");
const addMessage = document.getElementById("add-message");
const listMessage = document.getElementById("list-message");
const parentAircraft = document.getElementById("parent-aircraft");
const parentAta = document.getElementById("parent-ata");

const TYPES = {
  "aircraft-types": { title: "Add Aircraft Type", code: "e.g. A330", name: "e.g. Airbus A330-300", parents: [] },
  "ata-chapters": { title: "Add ATA Chapter", code: "e.g. 21", name: "e.g. Air Conditioning", parents: ["aircraft_type"] },
  "ata-sub-chapters": { title: "Add ATA Sub-chapter", code: "e.g. 21-50", name: "e.g. Cooling", parents: ["aircraft_type", "ata_chapter"] },
};

function currentType() {
  return TYPES[typeSelect.value];
}

function parentValues() {
  return { aircraft_type: parentAircraft.value, ata_chapter: parentAta.value };
}

async function loadItems() {
  const parents = currentType().parents;
  const headers = [...parents.map((p) => (p === "aircraft_type" ? "Aircraft" : "ATA")), "Code", "Name", "Status"];
  document.getElementById("table-head").innerHTML =
    headers.map((h) => `<th>${h}</th>`).join("") + '<th class="text-right">Actions</th>';
  try {
    const query = new URLSearchParams({ active_only: false });
    for (const field of parents) if (parentValues()[field]) query.set(field, parentValues()[field]);
    const items = await api("GET", `/master/${typeSelect.value}?${query}`);
    rows.innerHTML = items.map((item) => `
      <tr>
        ${parents.map((field) => `<td class="code text-on-surface-variant">${escapeHtml(item[field])}</td>`).join("")}
        <td class="code">${escapeHtml(item.code)}</td>
        <td>${escapeHtml(item.name)}</td>
        <td>${item.is_active
          ? '<span class="badge badge-success">Active</span>'
          : '<span class="badge badge-neutral">Inactive</span>'}</td>
        <td class="text-right">
          <div class="inline-flex items-center gap-gutter-xs">
            <button class="btn-secondary btn-sm text-primary" data-action="rename" data-id="${item.id}" data-name="${escapeHtml(item.name)}">Edit name</button>
            <button class="btn-secondary btn-sm ${item.is_active ? "text-retired hover:bg-retired-container" : "border-success text-success hover:bg-success-container"}" data-action="toggle" data-id="${item.id}" data-active="${item.is_active}">
              ${item.is_active ? "Deactivate" : "Activate"}
            </button>
          </div>
        </td>
      </tr>`).join("") || emptyRow(headers.length + 1, "No data yet");
  } catch (error) {
    showMessage(listMessage, error.message);
  }
}

addForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const parents = currentType().parents;
  if (parents.includes("aircraft_type") && !parentAircraft.value) return showMessage(addMessage, "Choose the Aircraft Type first.");
  if (parents.includes("ata_chapter") && !parentAta.value) return showMessage(addMessage, "Choose the ATA Chapter first.");
  try {
    const body = { code: document.getElementById("new-code").value, name: document.getElementById("new-name").value };
    for (const field of parents) body[field] = parentValues()[field];
    const item = await api("POST", `/master/${typeSelect.value}`, body);
    showMessage(addMessage, `${item.code} added.`, "success");
    addForm.reset();
    loadItems();
  } catch (error) {
    showMessage(addMessage, error.message);
  }
});

rows.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  const url = `/master/${typeSelect.value}/${button.dataset.id}`;
  showMessage(listMessage, "");
  try {
    if (button.dataset.action === "rename") {
      const name = await confirmDialog({ title: "Edit name", input: "text", inputLabel: "Name", value: button.dataset.name, confirmLabel: "Save" });
      if (name === null) return;
      await api("PUT", url, { name });
    } else {
      await api("PUT", url, { is_active: button.dataset.active !== "true" });
    }
    loadItems();
  } catch (error) {
    showMessage(listMessage, error.message);
  }
});

/** Show the parent selects that the chosen type needs. */
function showParents() {
  const parents = currentType().parents;
  document.getElementById("parent-bar").hidden = parents.length === 0;
  document.getElementById("parent-ata-label").hidden = !parents.includes("ata_chapter");
  document.getElementById("parent-hint").textContent = parents.includes("ata_chapter")
    ? "New sub-chapters are added to this ATA chapter. The list shows the chosen aircraft / chapter (empty = all)."
    : "New ATA chapters are added to this aircraft. The list shows the chosen aircraft (empty = all).";
}

typeSelect.addEventListener("change", () => {
  showMessage(addMessage, "");
  const type = currentType();
  document.getElementById("add-master-heading").textContent = type.title;
  document.getElementById("new-code").placeholder = type.code;
  document.getElementById("new-name").placeholder = type.name;
  showParents();
  loadItems();
});

async function setup() {
  const user = await initPage("exam_manager");
  if (!user) return;
  await fillMasterSelect(parentAircraft, "aircraft-types", "All aircraft", false);
  const linked = linkMasterSelects({
    aircraft: parentAircraft, ata: parentAta, ataLabel: "All ATA chapters", activeOnly: false, onChange: loadItems,
  });
  await linked.setValues("", "", "");
  // Reload the aircraft list when switching type (a new aircraft may have been added).
  typeSelect.addEventListener("change", async () => {
    if (typeSelect.value === "aircraft-types") return;
    const keep = parentAircraft.value;
    await fillMasterSelect(parentAircraft, "aircraft-types", "All aircraft", false);
    await linked.setValues(keep, parentAta.value, "");
  });
  showParents();
  loadItems();
}

setup();
