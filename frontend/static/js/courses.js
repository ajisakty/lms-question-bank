// Courses list (Exam Manager): training batches + "New course" form.

const rows = document.getElementById("rows");
const card = document.getElementById("new-course-card");
const form = document.getElementById("course-form");
const formMessage = document.getElementById("form-message");
let statusFilter = "active";

function courseBadge(status) {
  return status === "active" ? '<span class="badge badge-success">Active</span>' : '<span class="badge badge-neutral">Archived</span>';
}

async function loadCourses() {
  try {
    const courses = await api("GET", "/courses" + (statusFilter ? `?status=${statusFilter}` : ""));
    document.getElementById("row-count").textContent = `Showing ${courses.length} course${courses.length === 1 ? "" : "s"}`;
    rows.innerHTML = courses.map((c) => `
      <tr>
        <td class="font-label text-label-lg">${escapeHtml(c.title)}</td>
        <td class="code">${escapeHtml(c.course_code)}</td>
        <td>${escapeHtml(c.aircraft_type)}</td>
        <td class="tabular-nums">${c.student_count}</td>
        <td class="tabular-nums">${c.material_count}</td>
        <td class="tabular-nums">${c.session_count}</td>
        <td>${courseBadge(c.status)}</td>
        <td class="text-right"><a class="btn-secondary btn-sm text-primary" href="/manager/course.html?id=${c.id}">Open</a></td>
      </tr>`).join("") || emptyRow(8, "No courses yet. Click \"New course\" to create one.");
  } catch (error) {
    showMessage(document.getElementById("list-message"), error.message);
  }
}

document.getElementById("new-course-btn").addEventListener("click", () => {
  card.hidden = false;
  form.elements.title.focus();
});
document.getElementById("cancel-course").addEventListener("click", () => {
  card.hidden = true;
  form.reset();
  showMessage(formMessage, "");
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const course = await api("POST", "/courses", {
      aircraft_type: form.elements.aircraft_type.value,
      title: form.elements.title.value,
      course_code: form.elements.course_code.value,
      description: form.elements.description.value,
    });
    location.href = `/manager/course.html?id=${course.id}`;
  } catch (error) {
    showMessage(formMessage, error.message);
  }
});

setupSegmented(document.getElementById("filter-status"), (value) => {
  statusFilter = value;
  loadCourses();
});

async function setup() {
  if (!(await initPage("exam_manager"))) return;
  await fillMasterSelect(form.elements.aircraft_type, "aircraft-types", "Select…");
  loadCourses();
}

setup();
