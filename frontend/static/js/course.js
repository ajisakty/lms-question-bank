// Course detail (Exam Manager): data, materials per ATA, enrolled students, linked exam sessions, progress.

const courseId = getParam("id");
const MAX_MATERIAL_BYTES = 200 * 1024 * 1024;
const message = document.getElementById("message");
const form = document.getElementById("course-form");
let course = null;
let materials = [];
let enrolledIds = new Set();
let allStudents = [];
let ataNames = {};

const TYPE_LABELS = { "application/pdf": "PDF", "video/mp4": "Video" };

function typeBadge(contentType) {
  const label = TYPE_LABELS[contentType] || "Image";
  const style = label === "PDF" ? "badge-error" : label === "Video" ? "badge-info" : "badge-success";
  return `<span class="badge ${style}">${label}</span>`;
}

function formatSize(bytes) {
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function ataLabel(ata) {
  return ata ? `ATA ${ata} — ${ataNames[ata] || ""}` : "General";
}

// ======================= Course data =======================

async function loadCourse() {
  course = await api("GET", `/courses/${courseId}`);
  document.title = `${course.title} — LMS Question Bank`;
  document.getElementById("course-title").textContent = course.title;
  document.getElementById("course-status").innerHTML = course.status === "active"
    ? '<span class="badge badge-success">Active</span>' : '<span class="badge badge-neutral">Archived</span>';
  document.getElementById("course-meta").textContent =
    `${course.course_code || "No course code"} · ${course.aircraft_type} · ${course.student_count} students · ${course.material_count} materials · ${course.session_count} exams`;
  const statusBtn = document.getElementById("status-btn");
  statusBtn.textContent = course.status === "active" ? "Archive course" : "Activate course";
  statusBtn.className = course.status === "active" ? "btn-secondary text-retired hover:bg-retired-container" : "btn-success";

  selectValue(form.elements.aircraft_type, course.aircraft_type);
  form.elements.title.value = course.title;
  form.elements.course_code.value = course.course_code;
  form.elements.description.value = course.description || "";
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await api("PUT", `/courses/${courseId}`, {
      aircraft_type: form.elements.aircraft_type.value,
      title: form.elements.title.value,
      course_code: form.elements.course_code.value,
      description: form.elements.description.value,
    });
    showMessage(message, "Course saved.", "success");
    await loadCourse();
    await loadSessionOptions();
  } catch (error) {
    showMessage(message, error.message);
  }
});

document.getElementById("status-btn").addEventListener("click", async () => {
  const archiving = course.status === "active";
  if (archiving && !(await confirmDialog({
    title: "Archive course?",
    message: "Students will no longer see this course and its materials. All data and progress are kept; you can activate it again.",
    confirmLabel: "Archive", danger: true,
  }))) return;
  try {
    await api("POST", `/courses/${courseId}/${archiving ? "archive" : "activate"}`);
    loadCourse();
  } catch (error) {
    showMessage(message, error.message);
  }
});

// ======================= Materials =======================

async function loadMaterials() {
  materials = await api("GET", `/courses/${courseId}/materials`);
  const active = materials.filter((m) => m.is_active).length;
  document.getElementById("material-count").textContent = `${active} active material${active === 1 ? "" : "s"}`;
  const hasMaterials = materials.length > 0;
  form.elements.aircraft_type.disabled = hasMaterials;  // its ATA chapters belong to the aircraft
  document.getElementById("aircraft-hint").hidden = !hasMaterials;

  const groups = [];
  for (const m of materials) {
    if (!groups.length || groups[groups.length - 1].ata !== m.ata_chapter) groups.push({ ata: m.ata_chapter, items: [] });
    groups[groups.length - 1].items.push(m);
  }
  document.getElementById("material-groups").innerHTML = groups.map((group) => `
    <div class="flex flex-col gap-gutter-xs">
      <h3 class="font-label text-label-lg text-on-surface">${escapeHtml(ataLabel(group.ata))}</h3>
      <div class="table-wrap"><table class="table"><tbody>
        ${group.items.map((m, i) => `
          <tr class="${m.is_active ? "" : "opacity-60"}">
            <td class="w-20">${typeBadge(m.content_type)}</td>
            <td><a class="link font-label text-label-lg" href="${m.file_url}" target="_blank" rel="noopener">${escapeHtml(m.title)}</a>
              <div class="font-label text-label-sm text-on-surface-variant">${escapeHtml(m.original_name)} · ${formatSize(m.size_bytes)}</div></td>
            <td>${m.is_active ? "" : '<span class="badge badge-neutral">Inactive</span>'}</td>
            <td class="text-right"><div class="inline-flex items-center gap-gutter-xs">
              <button class="btn-secondary btn-sm" data-move="up" data-id="${m.id}" ${i === 0 ? "disabled" : ""} aria-label="Move up">↑</button>
              <button class="btn-secondary btn-sm" data-move="down" data-id="${m.id}" ${i === group.items.length - 1 ? "disabled" : ""} aria-label="Move down">↓</button>
              <button class="btn-secondary btn-sm text-primary" data-rename="${m.id}">Rename</button>
              <button class="btn-secondary btn-sm ${m.is_active ? "text-retired hover:bg-retired-container" : "border-success text-success hover:bg-success-container"}" data-toggle="${m.id}">${m.is_active ? "Deactivate" : "Activate"}</button>
            </div></td>
          </tr>`).join("")}
      </tbody></table></div>
    </div>`).join("") ||
    '<p class="rounded border border-dashed border-outline-variant p-gutter-lg text-center text-on-surface-variant">No materials yet. Upload the first file above.</p>';
}

document.getElementById("upload-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const materialMessage = document.getElementById("material-message");
  const file = document.getElementById("material-file").files[0];
  if (!file) return showMessage(materialMessage, "Choose a file first");
  if (file.size > MAX_MATERIAL_BYTES) return showMessage(materialMessage, "File must be 200 MB or smaller");
  const data = new FormData();
  data.append("file", file);
  data.append("title", document.getElementById("material-title").value);
  data.append("ata_chapter", document.getElementById("material-ata").value);
  const button = document.getElementById("upload-btn");
  button.disabled = true;
  document.getElementById("upload-progress").hidden = false;
  try {
    const material = await api("POST", `/courses/${courseId}/materials`, data);
    showMessage(materialMessage, `"${material.title}" uploaded.`, "success");
    event.target.reset();
    await loadMaterials();
    loadCourse();
    loadProgress();
  } catch (error) {
    showMessage(materialMessage, error.message);
  } finally {
    button.disabled = false;
    document.getElementById("upload-progress").hidden = true;
  }
});

document.getElementById("material-groups").addEventListener("click", async (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const materialMessage = document.getElementById("material-message");
  showMessage(materialMessage, "");
  try {
    if (button.dataset.move) {
      // Swap the sort order with the neighbour inside the same ATA group.
      const m = materials.find((x) => x.id === Number(button.dataset.id));
      const group = materials.filter((x) => x.ata_chapter === m.ata_chapter);
      const other = group[group.indexOf(m) + (button.dataset.move === "up" ? -1 : 1)];
      if (!other) return;
      await api("PUT", `/materials/${m.id}`, { sort_order: other.sort_order });
      await api("PUT", `/materials/${other.id}`, { sort_order: m.sort_order === other.sort_order ? m.sort_order + 1 : m.sort_order });
    } else if (button.dataset.rename) {
      const m = materials.find((x) => x.id === Number(button.dataset.rename));
      const title = await confirmDialog({ title: "Rename material", input: "text", inputLabel: "Title", value: m.title, confirmLabel: "Save" });
      if (title === null) return;
      await api("PUT", `/materials/${m.id}`, { title });
    } else if (button.dataset.toggle) {
      const m = materials.find((x) => x.id === Number(button.dataset.toggle));
      await api("PUT", `/materials/${m.id}`, { is_active: !m.is_active });
    }
    await loadMaterials();
    loadCourse();
    loadProgress();
  } catch (error) {
    showMessage(materialMessage, error.message);
  }
});

// ======================= Students =======================

function renderStudentList() {
  const search = document.getElementById("student-search").value.trim().toLowerCase();
  const shown = allStudents.filter((s) => !enrolledIds.has(s.id) &&
    (!search || s.id_number.toLowerCase().includes(search) || s.name.toLowerCase().includes(search)));
  document.getElementById("student-list").innerHTML = shown.map((s) => `
    <label class="flex cursor-pointer items-center gap-gutter-sm rounded px-gutter-sm py-gutter-xs hover:bg-surface-container-low">
      <input type="checkbox" value="${s.id}" class="rounded-sm border-outline text-primary focus:ring-primary">
      <span class="code">${escapeHtml(s.id_number)}</span> <span class="truncate">${escapeHtml(s.name)}</span></label>`).join("") ||
    `<p class="col-span-full px-gutter-sm py-gutter-xs text-on-surface-variant">No students to add. Create student accounts in Accounts.</p>`;
}

async function loadStudents() {
  const students = await api("GET", `/courses/${courseId}/students`);
  enrolledIds = new Set(students.map((s) => s.id));
  document.getElementById("student-count").textContent = `${students.length} enrolled`;
  document.getElementById("student-rows").innerHTML = students.map((s) => `
    <tr>
      <td class="code">${escapeHtml(s.id_number)}</td>
      <td>${escapeHtml(s.name)}</td>
      <td class="text-right"><button class="btn-secondary btn-sm border-error text-error hover:bg-error-container" data-remove="${s.id}" data-name="${escapeHtml(s.name)}">Remove</button></td>
    </tr>`).join("") || emptyRow(3, "No students enrolled yet");
  renderStudentList();
}

document.getElementById("student-search").addEventListener("input", renderStudentList);
document.getElementById("select-all-btn").addEventListener("click", () => {
  document.querySelectorAll("#student-list input[type=checkbox]").forEach((box) => { box.checked = true; });
});
document.getElementById("add-students-btn").addEventListener("click", async () => {
  const ids = [...document.querySelectorAll("#student-list input:checked")].map((box) => Number(box.value));
  const studentMessage = document.getElementById("student-message");
  if (!ids.length) return showMessage(studentMessage, "Select at least one student");
  try {
    await api("POST", `/courses/${courseId}/students`, { account_ids: ids });
    showMessage(studentMessage, `${ids.length} student(s) enrolled.`, "success");
    await loadStudents();
    loadCourse();
    loadProgress();
  } catch (error) {
    showMessage(studentMessage, error.message);
  }
});
document.getElementById("student-rows").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-remove]");
  if (!button) return;
  if (!(await confirmDialog({ title: "Remove student?", message: `${button.dataset.name} will no longer see this course. Their progress is kept.`, confirmLabel: "Remove", danger: true }))) return;
  try {
    await api("DELETE", `/courses/${courseId}/students/${button.dataset.remove}`);
    await loadStudents();
    loadCourse();
    loadProgress();
  } catch (error) {
    showMessage(document.getElementById("student-message"), error.message);
  }
});

// ======================= Linked exam sessions =======================

async function loadSessionOptions() {
  const [all, linked] = await Promise.all([api("GET", "/exam-sessions"), api("GET", `/courses/${courseId}/sessions`)]);
  const linkedIds = new Set(linked.map((s) => s.id));
  const options = all.filter((s) => s.aircraft_type === course.aircraft_type && !linkedIds.has(s.id));
  document.getElementById("session-select").innerHTML = `<option value="">${options.length ? "Select an exam session…" : "No exam sessions for this aircraft"}</option>` +
    options.map((s) => `<option value="${s.id}">${escapeHtml(s.title)} — Examination ${escapeHtml(s.exam_number)} (${s.status})</option>`).join("");
  document.getElementById("session-rows").innerHTML = linked.map((s) => `
    <tr>
      <td><a class="link font-label text-label-lg" href="/manager/exam-session.html?id=${s.id}">${escapeHtml(s.title)}</a></td>
      <td class="font-mono text-mono-md tabular-nums">${escapeHtml(s.exam_number)}</td>
      <td>${sessionBadge(s.status)}</td>
      <td class="text-right"><button class="btn-secondary btn-sm text-retired hover:bg-retired-container" data-unlink="${s.id}">Unlink</button></td>
    </tr>`).join("") || emptyRow(4, "No exam sessions linked");
}

document.getElementById("link-session-btn").addEventListener("click", async () => {
  const sessionId = Number(document.getElementById("session-select").value);
  const sessionMessage = document.getElementById("session-message");
  if (!sessionId) return showMessage(sessionMessage, "Select an exam session");
  try {
    await api("POST", `/courses/${courseId}/sessions`, { session_id: sessionId });
    showMessage(sessionMessage, "");
    await loadSessionOptions();
    loadCourse();
    loadProgress();
  } catch (error) {
    showMessage(sessionMessage, error.message);
  }
});
document.getElementById("session-rows").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-unlink]");
  if (!button) return;
  try {
    await api("DELETE", `/courses/${courseId}/sessions/${button.dataset.unlink}`);
    await loadSessionOptions();
    loadCourse();
    loadProgress();
  } catch (error) {
    showMessage(document.getElementById("session-message"), error.message);
  }
});

// ======================= Progress =======================

let progress = null;

function examCell(cell) {
  if (!cell) return '<span class="text-on-surface-variant">—</span>';
  return `<span class="tabular-nums">${cell.score}</span> ${cell.passed
    ? '<span class="badge badge-success">PASS</span>' : '<span class="badge badge-error">REMEDIAL</span>'}`;
}

async function loadProgress() {
  progress = await api("GET", `/courses/${courseId}/progress`);
  const total = progress.materials.length;
  document.getElementById("progress-head").innerHTML = `<tr><th>ID Number</th><th>Name</th><th>Materials opened</th><th>Last activity</th>${
    progress.sessions.map((s) => `<th>Exam ${escapeHtml(s.exam_number)}</th>`).join("")}</tr>`;
  const columns = 4 + progress.sessions.length;
  document.getElementById("progress-rows").innerHTML = progress.students.map((s) => {
    const percent = total ? Math.round((s.opened_count / total) * 100) : 0;
    return `
      <tr class="cursor-pointer hover:bg-surface-container-low" data-student="${s.id}" aria-expanded="false">
        <td class="code">${escapeHtml(s.id_number)}</td>
        <td>${escapeHtml(s.name)}</td>
        <td><div class="flex items-center gap-gutter-sm">
          <div class="h-2 w-28 overflow-hidden rounded-full bg-surface-container" aria-hidden="true"><div class="h-full rounded-full bg-success" style="width:${percent}%"></div></div>
          <span class="tabular-nums">${s.opened_count} / ${total}</span></div></td>
        <td class="tabular-nums text-on-surface-variant">${s.last_opened_at ? formatShortDate(s.last_opened_at) : "—"}</td>
        ${progress.sessions.map((exam) => `<td>${examCell(s.exams[exam.id])}</td>`).join("")}
      </tr>
      <tr data-detail="${s.id}" hidden><td colspan="${columns}" class="bg-surface-container-low">
        <ul class="grid grid-cols-1 gap-gutter-xs md:grid-cols-2">${progress.materials.map((m) => `
          <li class="flex items-center gap-gutter-sm font-body text-body-md">${s.opened_ids.includes(m.id)
            ? '<span class="text-success" aria-label="Opened">✓</span>' : '<span class="text-on-surface-variant" aria-label="Not opened">○</span>'}
            <span>${escapeHtml(m.title)}</span><span class="text-on-surface-variant">· ${escapeHtml(ataLabel(m.ata_chapter))}</span></li>`).join("") ||
          '<li class="text-on-surface-variant">No active materials</li>'}</ul>
      </td></tr>`;
  }).join("") || emptyRow(columns, "No students enrolled yet");
}

document.getElementById("progress-rows").addEventListener("click", (event) => {
  const row = event.target.closest("[data-student]");
  if (!row) return;
  const detail = document.querySelector(`[data-detail="${row.dataset.student}"]`);
  detail.hidden = !detail.hidden;
  row.setAttribute("aria-expanded", String(!detail.hidden));
});

// ======================= Start =======================

async function setup() {
  if (!(await initPage("exam_manager"))) return;
  try {
    await fillMasterSelect(form.elements.aircraft_type, "aircraft-types", "Select…");
    await loadCourse();
    const chapters = await api("GET", `/master/ata-chapters?active_only=false&aircraft_type=${encodeURIComponent(course.aircraft_type)}`);
    ataNames = Object.fromEntries(chapters.map((c) => [c.code, c.name]));
    await fillMasterSelect(document.getElementById("material-ata"), "ata-chapters", "General (no ATA)", true,
      { aircraft_type: course.aircraft_type });
    allStudents = await api("GET", "/accounts?role=student&active_only=true");
    await Promise.all([loadMaterials(), loadStudents(), loadSessionOptions()]);
    await loadProgress();
  } catch (error) {
    showMessage(message, error.message);
  }
}

setup();
