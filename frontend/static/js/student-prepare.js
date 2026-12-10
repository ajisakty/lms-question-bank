const sessionId = getParam("session");
const startButton = document.getElementById("start-btn");
const waitText = document.getElementById("wait-text");
const message = document.getElementById("message");
let refreshTimer = null;

/** Instructions text: paragraphs are separated by an empty line. Paragraph 1 = title block. */
function renderInstructions(text) {
  const [titleBlock, ...paragraphs] = text.split("\n\n");
  const lines = titleBlock.split("\n");
  document.getElementById("title-block").innerHTML = lines.map((line, i) =>
    `<p class="${i === 0 ? "text-xl" : "text-lg"}">${escapeHtml(line)}</p>`).join("");
  document.getElementById("body-block").innerHTML = paragraphs.map((p, i) =>
    `<p class="${i === 0 ? "text-center" : ""}">${escapeHtml(p)}</p>`).join(""); // first one = Course Code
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
