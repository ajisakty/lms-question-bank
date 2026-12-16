// Course page (student): materials per ATA chapter with an "Opened" tick, and the exams of the course.
// A material opens in a new tab through /api/materials/{id}/file, which records the view.

const courseId = getParam("id");

const TYPE_ICONS = {
  "application/pdf": ["PDF", '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><path d="M14 2v6h6"></path>'],
  "video/mp4": ["Video", '<rect width="15" height="14" x="2" y="5" rx="2"></rect><path d="m17 10 5-3v10l-5-3z"></path>'],
};
const IMAGE_ICON = ["Image", '<rect width="18" height="18" x="3" y="3" rx="2"></rect><circle cx="9" cy="9" r="2"></circle><path d="m21 15-5-5L5 21"></path>'];

function formatSize(bytes) {
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function openedTick(opened) {
  return opened
    ? '<span class="inline-flex items-center gap-gutter-xs font-label text-label-md text-success" data-tick><span aria-hidden="true">✓</span> Opened</span>'
    : '<span class="font-label text-label-md text-on-surface-variant" data-tick>Not opened</span>';
}

function materialRow(m) {
  const [label, icon] = TYPE_ICONS[m.content_type] || IMAGE_ICON;
  return `
    <a href="${m.file_url}" target="_blank" rel="noopener" data-material="${m.id}"
      class="flex items-center justify-between gap-gutter-md rounded border border-outline-variant bg-surface-container-lowest px-gutter-md py-gutter-sm transition-colors duration-state-change ease-state-change hover:bg-surface-container-low">
      <span class="flex min-w-0 items-center gap-gutter-sm">
        <svg class="h-5 w-5 shrink-0 text-primary" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icon}</svg>
        <span class="flex min-w-0 flex-col">
          <span class="truncate font-label text-label-lg text-on-surface">${escapeHtml(m.title)}</span>
          <span class="font-label text-label-sm text-on-surface-variant">${label} · ${formatSize(m.size_bytes)}</span>
        </span>
      </span>
      ${openedTick(m.opened)}
    </a>`;
}

async function loadCourse() {
  try {
    const course = await api("GET", `/my-courses/${courseId}`);
    document.title = `${course.title} — LMS Question Bank`;
    document.getElementById("course-title").textContent = course.title;
    document.getElementById("course-meta").textContent = `${course.course_code || "No course code"} · ${course.aircraft_type}`;
    const description = document.getElementById("course-description");
    description.hidden = !course.description;
    description.textContent = course.description || "";

    document.getElementById("material-groups").innerHTML = course.groups.map((group) => `
      <div class="flex flex-col gap-gutter-sm">
        <h2 class="font-headline text-title-md text-on-surface">${group.ata_chapter ? `ATA ${escapeHtml(group.ata_chapter)} — ` : ""}${escapeHtml(group.ata_name)}</h2>
        <div class="flex flex-col gap-gutter-xs">${group.materials.map(materialRow).join("")}</div>
      </div>`).join("") ||
      '<div class="card text-center text-on-surface-variant">There are no materials in this course yet.</div>';

    document.getElementById("exam-list").innerHTML = course.exams.map((exam) => `
      <a href="/student/exams.html" class="flex items-center justify-between gap-gutter-md rounded border border-outline-variant bg-surface-container-lowest px-gutter-md py-gutter-sm hover:bg-surface-container-low">
        <span class="font-label text-label-lg text-on-surface">${escapeHtml(exam.title)} — Examination ${escapeHtml(exam.exam_number)}</span>
        ${sessionBadge(exam.status)}
      </a>`).join("") || '<p class="font-body text-body-md text-on-surface-variant">No exams linked to this course.</p>';
  } catch (error) {
    showMessage(document.getElementById("message"), error.message);
  }
}

// Mark a material as opened right away (the server records it when the file is fetched).
document.getElementById("material-groups").addEventListener("click", (event) => {
  const link = event.target.closest("[data-material]");
  if (link) link.querySelector("[data-tick]").outerHTML = openedTick(true);
});

initPage("student").then((user) => user && loadCourse());
