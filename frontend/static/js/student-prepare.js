const sessionId = getParam("session");
const startButton = document.getElementById("start-btn");
const waitText = document.getElementById("wait-text");
const message = document.getElementById("message");
const agreeCheck = document.getElementById("agree-check");
let refreshTimer = null;
let exam = null;          // last preparation data
let needsAgreement = false;

/** Make numbers and units bold: "48 minutes", "100 marks", "75%", "32 questions", "3,125 marks". */
function emphasize(text) {
  return escapeHtml(text).replace(/(\d[\d.,]*\s*(?:minutes?(?: \d+ seconds?)?|marks|questions|%))/g, '<strong class="font-semibold">$1</strong>');
}

/**
 * Instructions text: paragraphs are separated by an empty line.
 * Paragraph 1 = title block (3 lines), "Course Code: ..." goes under the title,
 * the cheating rule ("Any trainee ...") is shown in the warning box, the rest is normal text.
 */
function renderInstructions(text) {
  const [titleBlock, ...paragraphs] = text.split("\n\n");
  const [label, title, ...rest] = titleBlock.split("\n");
  let header = `<p class="font-label text-label-md uppercase tracking-wider text-on-surface-variant">${escapeHtml(label)}</p>
    <h1 class="font-headline text-headline-lg text-primary">${escapeHtml(title || "")}</h1>` +
    rest.map((line) => `<p class="font-headline text-headline-md text-on-surface">${escapeHtml(line)}</p>`).join("");
  const body = [];
  let warning = "";
  for (const p of paragraphs) {
    if (p.startsWith("Course Code")) header += `<p class="font-mono text-mono-md text-on-surface-variant">${escapeHtml(p)}</p>`;
    else if (p.startsWith("Any trainee")) warning = p;
    else body.push(`<p>${emphasize(p)}</p>`);
  }
  document.getElementById("title-block").innerHTML = header;
  document.getElementById("body-block").innerHTML = body.join("");
  const warningBlock = document.getElementById("warning-block");
  warningBlock.textContent = warning;
  warningBlock.hidden = !warning;
}

/** Start is allowed when the exam is open AND (agreement ticked, or not needed any more). */
function updateStartButton() {
  startButton.disabled = !exam || !exam.can_start || (needsAgreement && !agreeCheck.checked);
}

async function load() {
  try {
    exam = await api("GET", `/student/exams/${sessionId}`);
    renderInstructions(exam.instructions);

    if (exam.my_status === "submitted") {
      location.href = "/student/finished.html";
      return;
    }
    // Only the first Start needs the agreement; "Continue" does not.
    needsAgreement = exam.my_status === "registered" && !exam.agreed;
    document.getElementById("agreement-row").hidden = !needsAgreement;
    updateStartButton();
    startButton.textContent = exam.my_status === "in_progress" ? "Continue" : "Start";
    waitText.textContent = exam.can_start ? "" : "Waiting for the Exam Manager to open the exam…";

    // Check again every 10 s until the exam is open
    clearTimeout(refreshTimer);
    if (!exam.can_start) refreshTimer = setTimeout(load, 10000);
  } catch (error) {
    showMessage(message, error.message);
  }
}

startButton.addEventListener("click", async () => {
  startButton.disabled = true;
  try {
    await api("POST", `/student/exams/${sessionId}/start`, { agreed: agreeCheck.checked });
    location.href = `/student/exam.html?session=${sessionId}`;
  } catch (error) {
    showMessage(message, error.message); // e.g. DEVICE_LOCKED: ask the Exam Manager
    updateStartButton();
  }
});

// ======================= Examination Agreement (popup on this page) =======================

function showAgreement() {
  const box = document.createElement("div");
  box.className = "fixed inset-0 z-50 flex items-center justify-center bg-inverse-surface/50 p-gutter-lg";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-modal", "true");
  box.setAttribute("aria-labelledby", "agreement-title");
  const [title, ...paragraphs] = exam.agreement.split("\n\n");
  box.innerHTML = `
    <div class="flex max-h-full w-full max-w-2xl flex-col rounded-md border border-outline-variant bg-surface-container-lowest shadow-xl">
      <header class="flex items-center justify-between gap-gutter-md border-b border-outline-variant px-gutter-lg py-gutter-md">
        <h2 id="agreement-title" class="font-headline text-headline-md text-on-surface">${escapeHtml(title)}</h2>
        <button type="button" data-close aria-label="Close" class="rounded p-gutter-xs text-on-surface-variant hover:bg-surface-container-low">
          <svg class="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"></path></svg>
        </button>
      </header>
      <div class="flex flex-col gap-gutter-sm overflow-y-auto px-gutter-lg py-gutter-md font-body text-body-lg text-on-surface">
        ${paragraphs.map((p) => `<p class="text-pretty">${escapeHtml(p)}</p>`).join("")}
      </div>
      <footer class="flex items-center justify-end gap-gutter-sm border-t border-outline-variant px-gutter-lg py-gutter-md">
        <button type="button" data-close class="btn-secondary">Close</button>
        <button type="button" data-agree class="btn-primary">I agree</button>
      </footer>
    </div>`;
  const close = () => {
    document.removeEventListener("keydown", onKey);
    box.remove();
    document.getElementById("view-agreement").focus();
  };
  const onKey = (event) => { if (event.key === "Escape") close(); };
  box.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", close));
  box.addEventListener("click", (event) => { if (event.target === box) close(); });
  box.querySelector("[data-agree]").addEventListener("click", () => {
    agreeCheck.checked = true;
    updateStartButton();
    close();
  });
  document.addEventListener("keydown", onKey);
  document.body.appendChild(box);
  box.querySelector("[data-agree]").focus();
}

document.getElementById("view-agreement").addEventListener("click", showAgreement);
agreeCheck.addEventListener("change", updateStartButton);

initPage("student").then((user) => user && load());
