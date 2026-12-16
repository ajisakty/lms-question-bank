const sessionId = getParam("session");
const startButton = document.getElementById("start-btn");
const waitText = document.getElementById("wait-text");
const message = document.getElementById("message");
let refreshTimer = null;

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

async function load() {
  try {
    const exam = await api("GET", `/student/exams/${sessionId}`);
    renderInstructions(exam.instructions);

    if (exam.my_status === "submitted") {
      location.href = "/student/finished.html";
      return;
    }
    startButton.disabled = !exam.can_start;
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
    await api("POST", `/student/exams/${sessionId}/start`);
    location.href = `/student/exam.html?session=${sessionId}`;
  } catch (error) {
    showMessage(message, error.message); // e.g. DEVICE_LOCKED: ask the Exam Manager
    startButton.disabled = false;
  }
});

initPage("student").then((user) => user && load());
