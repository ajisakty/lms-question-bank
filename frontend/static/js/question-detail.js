const questionId = getParam("id");
const message = document.getElementById("message");
let user = null;

// Fields that are not interesting to show in the history
const HIDDEN_LOG_FIELDS = ["updated_at", "created_at", "id", "created_by"];

function renderQuestion(q) {
  document.title = `${q.code} — LMS Question Bank`;
  document.getElementById("q-code").textContent = q.code;
  document.getElementById("q-status").innerHTML = statusBadge(q.status);
  document.getElementById("q-meta").textContent =
    `${q.aircraft_type} · ATA ${q.ata_chapter} · ${levelLabel(q.level)} · by ${q.created_by_name} · updated ${formatDate(q.updated_at)}` +
    (q.previous_version_id ? ` · new version of question #${q.previous_version_id}` : "");
  document.getElementById("q-text").textContent = q.question_text;
  document.getElementById("q-reference").textContent = q.reference ? `Reference: ${q.reference}` : "";

  const note = document.getElementById("q-revision-note");
  showMessage(note, q.status === "needs_revision" ? `Revision note: ${q.revision_note}` : "");

  const image = document.getElementById("q-image");
  image.hidden = !q.image_url;
  if (q.image_url) image.src = q.image_url;

  document.getElementById("q-options").innerHTML = Object.entries(q.options).map(([key, text]) => {
    const correct = key === q.correct_answer;
    return `<li class="rounded border px-3 py-2 ${correct ? "border-green-500 bg-green-50" : "border-gray-200"}">
      <span class="font-semibold">${key}.</span> ${escapeHtml(text)} ${correct ? "✔" : ""}</li>`;
  }).join("");

  renderActions(q);
}

/** Buttons depend on role + status (rules in AGENT.md). */
function renderActions(q) {
  const buttons = [];
  if (user.role === "examiner") {
    if (["draft", "needs_revision"].includes(q.status)) {
      buttons.push(`<a class="btn-primary btn-sm" href="/question-bank.html?edit=${q.id}">Edit</a>`);
    }
    if (q.status === "draft") buttons.push(`<button class="btn-danger btn-sm" data-action="delete">Delete</button>`);
    if (q.status === "approved") {
      buttons.push(`<a class="btn-secondary btn-sm" href="/question-bank.html?version=${q.id}">Create New Version</a>`);
    }
  } else if (user.role === "exam_manager") {
    if (q.status === "draft") {
      buttons.push(`<button class="btn-primary btn-sm" data-action="approve">Approve</button>`);
      buttons.push(`<button class="btn-secondary btn-sm" data-action="request-revision">Request Revision</button>`);
    }
    if (q.status === "approved") buttons.push(`<button class="btn-danger btn-sm" data-action="retire">Retire</button>`);
  }
  document.getElementById("actions").innerHTML = buttons.join("");
}

function formatValue(field, value) {
  if (value === null || value === undefined) return "<em>empty</em>";
  if (field === "image") return `<a class="text-blue-700 underline" href="/media/${escapeHtml(value)}" target="_blank">view image</a>`;
  if (typeof value === "object") return escapeHtml(JSON.stringify(value));
  return escapeHtml(value);
}

function renderLog(entries) {
  document.getElementById("log").innerHTML = entries.map((entry) => {
    const before = entry.data_before || {};
    const changes = Object.keys(entry.data_after)
      .filter((field) => !HIDDEN_LOG_FIELDS.includes(field))
      .filter((field) => JSON.stringify(before[field]) !== JSON.stringify(entry.data_after[field]))
      .filter(() => entry.data_before !== null) // "create" has no before
      .map((field) => `<li><span class="font-mono">${field}</span>: ${formatValue(field, before[field])} → ${formatValue(field, entry.data_after[field])}</li>`)
      .join("");
    return `<li class="border-l-4 border-blue-200 pl-3">
      <div><span class="font-semibold">${escapeHtml(entry.action.replace("_", " "))}</span>
        by ${escapeHtml(entry.performed_by.name)} · ${formatDate(entry.performed_at)}</div>
      ${changes ? `<ul class="mt-1 list-disc pl-5 text-gray-600">${changes}</ul>` : ""}
    </li>`;
  }).join("");
}

async function load() {
  try {
    const [question, log] = await Promise.all([
      api("GET", `/questions/${questionId}`),
      api("GET", `/questions/${questionId}/log`),
    ]);
    renderQuestion(question);
    renderLog(log);
  } catch (error) {
    showMessage(message, error.message);
  }
}

document.getElementById("actions").addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  const action = button.dataset.action;
  showMessage(message, "");

  try {
    if (action === "delete") {
      if (!confirm("Delete this question permanently?")) return;
      await api("DELETE", `/questions/${questionId}`);
      location.href = homePageFor(user.role);
      return;
    }
    if (action === "approve") {
      await api("PUT", `/questions/${questionId}/approve`);
    } else if (action === "request-revision") {
      const note = prompt("Revision note for the examiner:");
      if (note === null) return;
      await api("PUT", `/questions/${questionId}/request-revision`, { revision_note: note });
    } else if (action === "retire") {
      if (!confirm("Retire this question? It will no longer be used in exams.")) return;
      await api("PUT", `/questions/${questionId}/retire`);
    }
    load();
  } catch (error) {
    showMessage(message, error.message);
  }
});

initPage(null).then((currentUser) => {
  user = currentUser;
  if (user) load();
});
