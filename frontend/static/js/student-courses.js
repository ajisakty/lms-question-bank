// My Courses (student): active courses the student is enrolled in, with progress.

async function loadCourses() {
  try {
    const courses = await api("GET", "/my-courses");
    document.getElementById("course-list").innerHTML = courses.map((c) => {
      const percent = c.material_count ? Math.round((c.opened_count / c.material_count) * 100) : 0;
      return `
        <article class="flex flex-wrap items-center justify-between gap-gutter-md rounded-md border border-outline-variant bg-surface-container-lowest p-gutter-lg">
          <div class="flex w-full min-w-0 flex-col gap-gutter-sm sm:w-auto sm:flex-1">
            <div class="flex flex-col gap-gutter-xs">
              <h2 class="font-headline text-headline-md text-on-surface">${escapeHtml(c.title)}</h2>
              <p class="font-body text-body-md text-on-surface-variant">${escapeHtml(c.course_code || "No course code")} · ${escapeHtml(c.aircraft_type)}</p>
            </div>
            <div class="flex items-center gap-gutter-sm">
              <div class="h-2 w-48 overflow-hidden rounded-full bg-surface-container" role="progressbar" aria-valuemin="0" aria-valuemax="${c.material_count}" aria-valuenow="${c.opened_count}" aria-label="Materials opened">
                <div class="h-full rounded-full bg-success" style="width:${percent}%"></div>
              </div>
              <span class="font-body text-body-md tabular-nums text-on-surface-variant">${c.opened_count} of ${c.material_count} materials opened</span>
            </div>
          </div>
          <a class="btn-primary w-full px-gutter-lg sm:w-auto" href="/student/course.html?id=${c.id}">Open</a>
        </article>`;
    }).join("") || '<div class="card text-center text-on-surface-variant">You are not enrolled in any course yet.</div>';
  } catch (error) {
    showMessage(document.getElementById("message"), error.message);
  }
}

initPage("student").then((user) => user && loadCourses());
