// Excel template download, question import (all-or-nothing) and export with filters.

const importMessage = document.getElementById("import-message");

document.getElementById("import-btn").addEventListener("click", async () => {
  const file = document.getElementById("import-file").files[0];
  if (!file) return showMessage(importMessage, "Choose an .xlsx file first");
  const data = new FormData();
  data.append("file", file);
  try {
    const result = await api("POST", "/questions/import", data);
    showMessage(importMessage, `${result.imported} question(s) imported as ${result.status}.`, "success");
    document.getElementById("import-file").value = "";
  } catch (error) {
    showErrorWithDetails(importMessage, error); // one line per wrong row
  }
});

document.getElementById("export-btn").addEventListener("click", () => {
  const params = new URLSearchParams();
  const values = {
    status: document.getElementById("export-status").value,
    aircraft_type: document.getElementById("export-aircraft").value,
    ata_chapter: document.getElementById("export-ata").value,
    ata_sub_chapter: document.getElementById("export-sub").value,
    level: document.getElementById("export-level").value,
  };
  for (const [name, value] of Object.entries(values)) if (value) params.set(name, value);
  location.href = "/api/questions/export?" + params;
});

initPage(null).then(async (user) => {
  if (!user) return;
  if (user.role === "student") return (location.href = homePageFor(user.role));
  document.getElementById("import-note").innerHTML = (user.role === "exam_manager"
    ? 'Your imported questions are <strong class="font-semibold text-on-success-container">Approved</strong> immediately, so the <span class="font-mono">code</span> column is required and you confirm the grammar of every row is checked (use this to migrate the old question bank).'
    : 'Your imported questions are saved as <strong class="font-semibold text-on-warning-container">Draft</strong>. Leave the <span class="font-mono">code</span> column empty: the Exam Manager checks the grammar and adds the code when approving.') +
    " If any row is wrong, nothing is imported.";
  await fillMasterSelect(document.getElementById("export-aircraft"), "aircraft-types", "All aircraft", false);
  await linkMasterSelects({
    aircraft: document.getElementById("export-aircraft"), ata: document.getElementById("export-ata"),
    sub: document.getElementById("export-sub"), ataLabel: "All ATA chapters", subLabel: "All sub-chapters",
    activeOnly: false, requireParent: false,
  }).setValues("", "", "");
  fillLevelSelect(document.getElementById("export-level"), "All levels");
});
