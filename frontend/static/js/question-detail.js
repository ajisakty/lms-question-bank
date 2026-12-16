const questionId = getParam("id");
const message = document.getElementById("message");
let user = null;
let question = null;

// Fields that are not interesting to show in the history
const HIDDEN_LOG_FIELDS = ["updated_at", "created_at", "id", "created_by", "grammar_checklist"];
let checklistLabels = null;  // key -> label, loaded once

function renderQuestion(q) {
  question = q;
  document.title = `${questionLabel(q)} — LMS Question Bank`;
  document.getElementById("q-code").textContent = questionLabel(q);
  document.getElementById("q-status").innerHTML = statusBadge(q.status);
  document.getElementById("q-meta").innerHTML =
    `${escapeHtml(q.aircraft_type)} · ATA ${escapeHtml(q.ata_chapter)} › ${escapeHtml(q.ata_sub_chapter)} · ${levelLabel(q.level)} · by ${escapeHtml(q.created_by_name)} · updated ${formatDate(q.updated_at)}` +
    (q.previous_version_id
      ? ` · <a class="link" href="/question-detail.html?id=${q.previous_version_id}">new version of question #${q.previous_version_id}</a>` : "");
  document.getElementById("q-text").textContent = q.question_text;
  const reference = document.getElementById("q-reference");
  reference.hidden = !q.reference;
  reference.textContent = q.reference ? `Reference: ${q.reference}` : "";

  document.getElementById("q-revision-note").hidden = q.status !== "needs_revision";
  document.getElementById("q-revision-text").textContent = q.revision_note || "";

  const imageLink = document.getElementById("q-image-link");
  imageLink.hidden = !q.image_url;
  if (q.image_url) {
    imageLink.href = q.image_url;
    document.getElementById("q-image").src = q.image_url;
  }

  document.getElementById("q-options").innerHTML = Object.entries(q.options).map(([key, text]) => {
    if (key === q.correct_answer) {
      return `<li class="flex items-start justify-between gap-gutter-sm rounded border border-success bg-success-container px-gutter-md py-gutter-sm">
        <div class="flex items-start gap-gutter-sm">
          <span class="shrink-0 font-mono text-mono-md text-on-success-container">${key}.</span>
          <span class="font-label text-label-lg text-on-success-container">${escapeHtml(text)}</span>
        </div>
        <span class="shrink-0 font-label text-label-md text-on-success-container">(Key)</span>
      </li>`;
    }
    return `<li class="flex items-start gap-gutter-sm rounded border border-outline-variant bg-surface-container-lowest px-gutter-md py-gutter-sm">
      <span class="shrink-0 font-mono text-mono-md text-on-surface-variant">${key}.</span>
      <span class="font-body text-body-md text-on-surface">${escapeHtml(text)}</span>
    </li>`;
  }).join("");

  renderActions(q);
}

/** Buttons depend on role + status (rules in AGENT.md). */
function renderActions(q) {
  const buttons = [];
  if (user.role === "examiner") {
    if (["draft", "needs_revision"].includes(q.status)) {
      buttons.push(`<a class="btn-primary" href="/question-bank.html?edit=${q.id}">Edit</a>`);
    }
    if (q.status === "draft") buttons.push('<button class="btn-secondary border-error text-error hover:bg-error-container" data-action="delete">Delete</button>');
    if (q.status === "approved") {
      buttons.push(`<a class="btn-secondary text-primary" href="/question-bank.html?version=${q.id}">Create New Version</a>`);
    }
  } else if (user.role === "exam_manager") {
    if (q.status === "draft") buttons.push('<button class="btn-success" data-action="approve">Approve</button>');
    if (["draft", "needs_revision"].includes(q.status)) {
      buttons.push(`<a class="btn-secondary text-primary" href="/question-bank.html?edit=${q.id}">Edit</a>`);
    }
    if (q.status === "draft") {
      buttons.push('<button class="btn-secondary border-revision text-revision hover:bg-revision-container" data-action="request-revision">Request Revision</button>');
    }
    if (q.status === "approved") {
      buttons.push(`<a class="btn-secondary text-primary" href="/question-bank.html?version=${q.id}">Create New Version</a>`);
      buttons.push('<button class="btn-secondary text-retired hover:bg-retired-container" data-action="retire">Retire</button>');
    }
  }
  document.getElementById("actions").innerHTML = buttons.join("");
}

function formatValue(field, value) {
  if (value === null || value === undefined || value === "") return "<em>(none)</em>";
  if (field === "image") return `<a class="link font-label text-label-md" href="/media/${escapeHtml(value)}" target="_blank">view image</a>`;
  if (typeof value === "object") return escapeHtml(JSON.stringify(value));
  if (typeof value === "string") return `&quot;${escapeHtml(value)}&quot;`;
  return escapeHtml(value);
}

const LOG_ACTION_STYLES = {
  create: "badge-success",
  import: "badge-success",
  update: "badge-draft",
  image_upload: "badge-info",
  image_remove: "badge-info",
  approve: "badge-success",
  request_revision: "badge-revision",
  retire: "badge-neutral",
};

function renderLog(entries) {
  document.getElementById("log").innerHTML = entries.map((entry) => {
    const before = entry.data_before || {};
    const changes = Object.keys(entry.data_after)
      .filter((field) => !HIDDEN_LOG_FIELDS.includes(field))
      .filter((field) => JSON.stringify(before[field]) !== JSON.stringify(entry.data_after[field]))
      .filter(() => entry.data_before !== null) // "create" has no before
      .map((field) => `<li><span class="font-mono text-mono-md">${field}</span>: ${formatValue(field, before[field])} → ${formatValue(field, entry.data_after[field])}</li>`)
      .join("");
    const checklist = entry.action === "approve" && entry.data_after.grammar_checklist
      ? `<p class="font-body text-body-md text-on-surface-variant">Grammar checklist: ${entry.data_after.grammar_checklist
        .map((key) => escapeHtml(checklistLabels[key] || key)).join(" · ")} ✓</p>` : "";
    return `<li class="flex flex-col gap-gutter-xs">
      <div class="flex flex-wrap items-center gap-gutter-sm">
        <span class="badge ${LOG_ACTION_STYLES[entry.action] || "badge-neutral"}">${escapeHtml(entry.action.replace("_", " "))}</span>
        <span class="font-label text-label-md text-on-surface">${escapeHtml(entry.performed_by.name)}</span>
        <span class="font-body text-body-md tabular-nums text-on-surface-variant">${formatDate(entry.performed_at)}</span>
      </div>
      ${checklist}
      ${changes ? `<ul class="flex flex-col gap-gutter-xs break-words font-body text-body-md text-on-surface-variant">${changes}</ul>` : ""}
    </li>`;
  }).join("");
}

async function load() {
  try {
    const [loaded, log, checklist] = await Promise.all([
      api("GET", `/questions/${questionId}`),
      api("GET", `/questions/${questionId}/log`),
      checklistLabels ? null : api("GET", "/questions/grammar-checklist"),
    ]);
    if (checklist) checklistLabels = Object.fromEntries(checklist.map((item) => [item.key, item.label]));
    renderQuestion(loaded);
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
      if (!(await confirmDialog({ title: "Delete question?", message: "This question will be deleted permanently.", confirmLabel: "Delete", danger: true }))) return;
      await api("DELETE", `/questions/${questionId}`);
      location.href = homePageFor(user.role);
      return;
    }
    if (action === "approve") {
      const body = await approveDialog(question);
      if (!body) return;
      await api("PUT", `/questions/${questionId}/approve`, body);
    } else if (action === "request-revision") {
      const note = await confirmDialog({ title: "Request revision", message: "Tell the examiner what to change.", input: "textarea", inputLabel: "Revision note", confirmLabel: "Request Revision" });
      if (note === null) return;
      await api("PUT", `/questions/${questionId}/request-revision`, { revision_note: note });
    } else if (action === "retire") {
      if (!(await confirmDialog({ title: "Retire question?", message: "It will no longer be used in new exams. Its history is kept.", confirmLabel: "Retire Question", danger: true }))) return;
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
