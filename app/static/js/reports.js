/**
 * SLMS Phase 6 — Reports & Analytics Interactive Chart.js & Print Controller
 */

document.addEventListener("DOMContentLoaded", () => {
  const printBtn = document.getElementById("printReportBtn");
  if (printBtn) {
    printBtn.addEventListener("click", () => window.print());
  }

  const dataEl = document.getElementById("reportsChartsDataJson");
  if (!dataEl || typeof Chart === "undefined") return;

  let charts = {};
  try {
    charts = JSON.parse(dataEl.textContent || "{}");
  } catch (_) {
    return;
  }

  const NAVY = "#0f2a4a";
  const BLUE = "#3b82f6";
  const GREEN = "#16a34a";
  const ORANGE = "#f59e0b";
  const RED = "#dc2626";
  const SLATE = "#64748b";
  const PALETTE = [NAVY, BLUE, "#0ea5e9", GREEN, ORANGE, RED, "#6366f1", "#14b8a6", "#f43f5e", SLATE];

  // 1. Monthly Book Issuing Trends
  const issuingCanvas = document.getElementById("chartIssuingTrends");
  if (issuingCanvas && charts.issuing_trends) {
    new Chart(issuingCanvas.getContext("2d"), {
      type: "line",
      data: {
        labels: charts.issuing_trends.labels || [],
        datasets: [
          {
            label: "Books Issued",
            data: charts.issuing_trends.counts || [],
            borderColor: NAVY,
            backgroundColor: "rgba(59, 130, 246, 0.14)",
            borderWidth: 2.5,
            fill: true,
            tension: 0.3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
      },
    });
  }

  // 2. Monthly Book Return Trends
  const returnCanvas = document.getElementById("chartReturnTrends");
  if (returnCanvas && charts.return_trends) {
    new Chart(returnCanvas.getContext("2d"), {
      type: "line",
      data: {
        labels: charts.return_trends.labels || [],
        datasets: [
          {
            label: "Books Returned",
            data: charts.return_trends.counts || [],
            borderColor: GREEN,
            backgroundColor: "rgba(22, 163, 74, 0.14)",
            borderWidth: 2.5,
            fill: true,
            tension: 0.3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
      },
    });
  }

  // 3. Most Borrowed Books (Top 10)
  const topBooksCanvas = document.getElementById("chartTopBooks");
  if (topBooksCanvas && charts.top_books && (charts.top_books.labels || []).length) {
    new Chart(topBooksCanvas.getContext("2d"), {
      type: "bar",
      data: {
        labels: charts.top_books.labels,
        datasets: [
          {
            label: "Times Borrowed",
            data: charts.top_books.counts,
            backgroundColor: BLUE,
            borderRadius: 4,
          },
        ],
      },
      options: {
        indexAxis: "y",
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { x: { beginAtZero: true, ticks: { precision: 0 } } },
      },
    });
  }

  // 4. Most Active Students
  const topStuCanvas = document.getElementById("chartTopStudents");
  if (topStuCanvas && charts.top_students && (charts.top_students.labels || []).length) {
    new Chart(topStuCanvas.getContext("2d"), {
      type: "bar",
      data: {
        labels: charts.top_students.labels,
        datasets: [
          {
            label: "Books Borrowed",
            data: charts.top_students.counts,
            backgroundColor: NAVY,
            borderRadius: 4,
          },
        ],
      },
      options: {
        indexAxis: "y",
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { x: { beginAtZero: true, ticks: { precision: 0 } } },
      },
    });
  }

  // 5. Book Category Distribution
  const catCanvas = document.getElementById("chartCategoryDist");
  if (catCanvas && charts.category_distribution && (charts.category_distribution.labels || []).length) {
    new Chart(catCanvas.getContext("2d"), {
      type: "doughnut",
      data: {
        labels: charts.category_distribution.labels,
        datasets: [
          {
            data: charts.category_distribution.counts,
            backgroundColor: charts.category_distribution.labels.map((_, i) => PALETTE[i % PALETTE.length]),
            borderWidth: 1,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "right" } },
      },
    });
  }

  // 6. Overdue Books Statistics
  const overdueCanvas = document.getElementById("chartOverdueStats");
  if (overdueCanvas && charts.overdue_stats) {
    new Chart(overdueCanvas.getContext("2d"), {
      type: "doughnut",
      data: {
        labels: charts.overdue_stats.labels || [],
        datasets: [
          {
            data: charts.overdue_stats.counts || [],
            backgroundColor: [BLUE, RED, GREEN, ORANGE],
            borderWidth: 1,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "right" } },
      },
    });
  }
});
