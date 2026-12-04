/**
 * SLMS Phase 9.3 — Personalized Reading Intelligence Charts Controller
 * Renders student-specific Chart.js visualizations strictly from embedded
 * server-verified JSON data (`#readingInsightsChartData`).
 */

document.addEventListener("DOMContentLoaded", () => {
  const payloadEl = document.getElementById("readingInsightsChartData");
  if (!payloadEl || typeof Chart === "undefined") return;

  let chartsData = null;
  try {
    chartsData = JSON.parse(payloadEl.textContent || "{}");
  } catch (_) {
    return;
  }

  const navy = "#0f2a4a";
  const blue = "#2563eb";
  const emerald = "#10b981";
  const slate = "#64748b";
  const amber = "#d97706";
  const indigo = "#4f46e5";
  const teal = "#0d9488";

  // 1. Monthly Borrowing Activity (Bar: Borrowed vs Returned)
  const monthlyCanvas = document.getElementById("monthlyBorrowChart");
  if (monthlyCanvas && chartsData.monthly_activity) {
    new Chart(monthlyCanvas, {
      type: "bar",
      data: {
        labels: chartsData.monthly_activity.labels || [],
        datasets: [
          {
            label: "Borrowed",
            data: chartsData.monthly_activity.borrowed || [],
            backgroundColor: "rgba(15, 42, 74, 0.85)",
            borderColor: navy,
            borderWidth: 1,
            borderRadius: 6,
          },
          {
            label: "Returned (Completed)",
            data: chartsData.monthly_activity.returned || [],
            backgroundColor: "rgba(16, 185, 129, 0.85)",
            borderColor: emerald,
            borderWidth: 1,
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { position: "bottom", labels: { boxWidth: 12, font: { size: 11 } } },
        },
        scales: {
          y: { beginAtZero: true, ticks: { precision: 0, stepSize: 1 } },
        },
      },
    });
  }

  // 2. Category-Wise Reading Distribution (Doughnut)
  const catCanvas = document.getElementById("categoryDistChart");
  if (
    catCanvas &&
    chartsData.category_distribution &&
    (chartsData.category_distribution.labels || []).length > 0
  ) {
    new Chart(catCanvas, {
      type: "doughnut",
      data: {
        labels: chartsData.category_distribution.labels,
        datasets: [
          {
            data: chartsData.category_distribution.counts,
            backgroundColor: [navy, blue, emerald, amber, indigo, teal],
            borderWidth: 2,
            borderColor: "#ffffff",
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { position: "bottom", labels: { boxWidth: 12, font: { size: 11 } } },
        },
      },
    });
  }

  // 3. Author Preferences (Horizontal Bar)
  const authorCanvas = document.getElementById("authorPrefChart");
  if (
    authorCanvas &&
    chartsData.author_preferences &&
    (chartsData.author_preferences.labels || []).length > 0
  ) {
    new Chart(authorCanvas, {
      type: "bar",
      data: {
        labels: chartsData.author_preferences.labels,
        datasets: [
          {
            label: "Books Borrowed",
            data: chartsData.author_preferences.counts,
            backgroundColor: "rgba(37, 99, 235, 0.82)",
            borderColor: blue,
            borderWidth: 1,
            borderRadius: 6,
          },
        ],
      },
      options: {
        indexAxis: "y",
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
        },
        scales: {
          x: { beginAtZero: true, ticks: { precision: 0, stepSize: 1 } },
        },
      },
    });
  }

  // 4. Reading Activity Over Time (Cumulative Line Trend)
  const trendCanvas = document.getElementById("readingOverTimeChart");
  if (trendCanvas && chartsData.activity_over_time) {
    new Chart(trendCanvas, {
      type: "line",
      data: {
        labels: chartsData.activity_over_time.labels || [],
        datasets: [
          {
            label: "Cumulative Borrowed",
            data: chartsData.activity_over_time.cumulative_borrowed || [],
            borderColor: navy,
            backgroundColor: "rgba(15, 42, 74, 0.10)",
            tension: 0.3,
            fill: true,
            pointRadius: 3,
          },
          {
            label: "Cumulative Completed (Returned)",
            data: chartsData.activity_over_time.cumulative_returned || [],
            borderColor: emerald,
            backgroundColor: "rgba(16, 185, 129, 0.10)",
            tension: 0.3,
            fill: true,
            pointRadius: 3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { position: "bottom", labels: { boxWidth: 12, font: { size: 11 } } },
          tooltip: { mode: "index", intersect: false },
        },
        scales: {
          y: { beginAtZero: true, ticks: { precision: 0, stepSize: 1 } },
        },
      },
    });
  }
});
