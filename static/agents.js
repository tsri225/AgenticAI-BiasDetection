"use strict";

const selector = document.querySelector("#metric");
const chart = document.querySelector("#metric-chart");
const groupData = document.querySelector("#group-data");

if (selector && chart && groupData) {
  const groups = JSON.parse(groupData.textContent);
  const percent = new Intl.NumberFormat(undefined, {
    style: "percent",
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });

  function renderChart() {
    const fragment = document.createDocumentFragment();

    for (const group of groups) {
      const row = document.createElement("div");
      row.className = "metric-row";

      const label = document.createElement("span");
      label.textContent = group.name + (group.reference ? " (ref)" : "");

      const track = document.createElement("div");
      track.className = "metric-track";
      track.setAttribute("aria-hidden", "true");

      const fill = document.createElement("div");
      fill.className = "metric-fill";

      const value = group[selector.value];
      const available = Number.isFinite(value);

      fill.style.setProperty("--width", available ? `${value * 100}%` : "0%");
      track.append(fill);

      const display = document.createElement("span");
      display.textContent = available ? percent.format(value) : "N/A";

      row.append(label, track, display);
      fragment.append(row);
    }

    chart.replaceChildren(fragment);
  }

  selector.addEventListener("change", renderChart);
}