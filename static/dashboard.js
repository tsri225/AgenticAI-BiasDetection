"use strict";

const picker = document.querySelector("[data-chart-picker]");

if (picker) {
  const control = picker.querySelector("[data-metric-control]");
  const select = control.querySelector("select");
  const charts = [...picker.querySelectorAll("[data-chart]")];

  function showSelectedChart() {
    for (const chart of charts) {
      chart.hidden = chart.dataset.chart !== select.value;
    }
  }

  control.hidden = false;
  select.addEventListener("change", showSelectedChart);
  showSelectedChart();
}

const auditForm = document.querySelector("[data-audit-form]");

if (auditForm) {
  const fileInput = auditForm.querySelector('input[type="file"]');
  const fileName = auditForm.querySelector("[data-file-name]");
  const submit = auditForm.querySelector('button[type="submit"]');
  const status = auditForm.querySelector("[data-audit-status]");

  fileInput.addEventListener("change", () => {
    fileName.textContent = fileInput.files.length
      ? `Selected: ${fileInput.files[0].name}`
      : "CSV only · up to 5 MB per request";
  });

  auditForm.addEventListener("submit", () => {
    submit.disabled = true;
    status.textContent = "Running the six-agent audit. Please wait…";
  });

  window.addEventListener("pageshow", () => {
    submit.disabled = false;
    status.textContent = "";
  });
}

const notes = document.querySelector("#notes");
const count = document.querySelector("#notes-count");

if (notes && count) {
  function updateCount() {
    count.textContent = `${notes.value.length} / ${notes.maxLength} characters`;
  }

  notes.addEventListener("input", updateCount);
  updateCount();
}