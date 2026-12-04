/**
 * SLMS — Admin Dashboard Live Analytics Controller (Phase 3.2)
 * Fetches live database statistics and renders Chart.js charts safely.
 */

document.addEventListener("DOMContentLoaded", () => {
  if (!document.getElementById("adminDashboardRoot")) return;
  initAdminDashboardAnalytics();
});

const dashboardCharts = {
  issuing: null,
  category: null,
  usage: null,
};

function initAdminDashboardAnalytics() {
  let selectedMonths = 6;

  const refreshBtn = document.getElementById("refreshDashboardBtn");
  const rangeButtons = document.querySelectorAll("[data-trend-months]");

  rangeButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const months = parseInt(btn.getAttribute("data-trend-months"), 10);
      if (![6, 12].includes(months) || months === selectedMonths) return;

      selectedMonths = months;
      rangeButtons.forEach((b) => {
        const isActive = parseInt(b.getAttribute("data-trend-months"), 10) === months;
        b.classList.toggle("btn-primary", isActive);
        b.classList.toggle("btn-outline-secondary", !isActive);
      });

      fetchAndRenderDashboard(selectedMonths);
    });
  });

  if (refreshBtn) {
    refreshBtn.addEventListener("click", () => {
      fetchAndRenderDashboard(selectedMonths);
    });
  }

  fetchAndRenderDashboard(selectedMonths);
}

async function fetchAndRenderDashboard(months = 6) {
  setDashboardLoading(true);
  hideDashboardError();

  try {
    const response = await fetch(`/admin/api/dashboard?months=${encodeURIComponent(months)}`, {
      method: "GET",
      headers: { Accept: "application/json" },
      credentials: "same-origin",
    });

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }

    const data = await response.json();
    if (data.status !== "success") {
      throw new Error(data.message || "Unexpected response");
    }

    updateOverviewCards(data.overview);
    renderIssuingTrendsChart(data.issuing_trends);
    renderCategoryDistributionChart(data.category_distribution);
    renderUsageOverview(data.usage_overview, data.overview.accounts);
    renderRecentActivityTable(data.recent_activity);
    updateLastSyncedTime();
  } catch (err) {
    showDashboardError("Unable to refresh live dashboard data. Showing last available snapshot.");
  } finally {
    setDashboardLoading(false);
  }
}

function setDashboardLoading(isLoading) {
  const indicator = document.getElementById("dashboardLoadingIndicator");
  const refreshBtn = document.getElementById("refreshDashboardBtn");
  if (indicator) {
    indicator.classList.toggle("d-none", !isLoading);
  }
  if (refreshBtn) {
    refreshBtn.disabled = isLoading;
  }
}

function showDashboardError(message) {
  const banner = document.getElementById("dashboardErrorBanner");
  const textEl = document.getElementById("dashboardErrorText");
  if (banner && textEl) {
    textEl.textContent = message;
    banner.classList.remove("d-none");
  }
}

function hideDashboardError() {
  const banner = document.getElementById("dashboardErrorBanner");
  if (banner) {
    banner.classList.add("d-none");
  }
}

function updateLastSyncedTime() {
  const el = document.getElementById("dashboardSyncTimestamp");
  if (!el) return;
  const now = new Date();
  el.textContent = `Synced at ${now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}`;
}

function updateOverviewCards(overview) {
  if (!overview || !overview.cards) return;
  const cards = overview.cards;

  // 1. Total Books
  const booksContainer = document.getElementById("cardTotalBooksBody");
  if (booksContainer && cards.total_books) {
    booksContainer.replaceChildren();
    if (cards.total_books.available) {
      const val = document.createElement("div");
      val.className = "stat-metric-value";
      val.textContent = String(cards.total_books.titles_count ?? 0);

      const footer = document.createElement("div");
      footer.className = "stat-metric-footer";
      if (cards.total_books.copies_count !== null && cards.total_books.copies_count !== undefined) {
        footer.textContent = `${cards.total_books.titles_count} unique title(s) · ${cards.total_books.copies_count} physical copies`;
      } else {
        footer.textContent = `${cards.total_books.titles_count} unique title(s) in database`;
      }
      booksContainer.append(val, footer);
    } else {
      booksContainer.append(...buildUnavailableNodes("Book inventory table not added yet"));
    }
  }

  // 2. Total Students
  const studentsVal = document.getElementById("cardTotalStudentsValue");
  const studentsFooter = document.getElementById("cardTotalStudentsFooter");
  if (studentsVal && studentsFooter && cards.total_students) {
    studentsVal.textContent = String(cards.total_students.total ?? 0);
    studentsFooter.textContent = `${cards.total_students.active ?? 0} active student account(s) in database · ${cards.total_students.inactive ?? 0} inactive`;
  }

  // 3. Books Currently Issued
  const issuedContainer = document.getElementById("cardBooksIssuedBody");
  if (issuedContainer && cards.books_issued) {
    issuedContainer.replaceChildren();
    if (cards.books_issued.available) {
      const val = document.createElement("div");
      val.className = "stat-metric-value";
      val.textContent = String(cards.books_issued.active_transactions ?? 0);

      const footer = document.createElement("div");
      footer.className = "stat-metric-footer";
      const totalIssued = cards.books_issued.total_issued ?? cards.books_issued.active_transactions ?? 0;
      const todaysReturns = cards.books_issued.todays_returns ?? 0;
      footer.textContent = `Total Issued: ${totalIssued} · Today's Returns: ${todaysReturns}`;
      issuedContainer.append(val, footer);
    } else {
      issuedContainer.append(...buildUnavailableNodes("Issue & return module not added yet"));
    }
  }

  // 4. Overdue Books
  const overdueContainer = document.getElementById("cardOverdueBooksBody");
  if (overdueContainer && cards.overdue_books) {
    overdueContainer.replaceChildren();
    if (cards.overdue_books.available) {
      const val = document.createElement("div");
      val.className = "stat-metric-value";
      val.textContent = String(cards.overdue_books.count ?? 0);

      const footer = document.createElement("div");
      footer.className = "stat-metric-footer";
      footer.textContent = `Active loans past due date (as of ${cards.overdue_books.server_date})`;
      overdueContainer.append(val, footer);
    } else {
      overdueContainer.append(...buildUnavailableNodes("Circulation tracking not added yet"));
    }
  }
}

function buildUnavailableNodes(footerText) {
  const badge = document.createElement("div");
  badge.className = "stat-metric-unavailable";

  const icon = document.createElement("i");
  icon.setAttribute("data-lucide", "clock");
  icon.style.width = "14px";
  icon.style.height = "14px";

  const span = document.createElement("span");
  span.textContent = "Not available yet";

  badge.append(icon, span);

  const footer = document.createElement("div");
  footer.className = "stat-metric-footer";
  footer.textContent = footerText;

  if (typeof lucide !== "undefined") {
    queueMicrotask(() => lucide.createIcons());
  }
  return [badge, footer];
}

function renderIssuingTrendsChart(trends) {
  const emptyEl = document.getElementById("issuingTrendsEmpty");
  const canvasWrap = document.getElementById("issuingTrendsCanvasWrap");
  const canvas = document.getElementById("issuingTrendsChart");
  const badgeEl = document.getElementById("issuingTrendsBadge");

  if (!emptyEl || !canvasWrap || !canvas) return;

  if (!trends || !trends.available || typeof Chart === "undefined") {
    canvasWrap.classList.add("d-none");
    emptyEl.classList.remove("d-none");
    if (badgeEl) {
      badgeEl.className = "status-pill-upcoming";
      badgeEl.textContent = "Awaiting Data";
    }
    if (dashboardCharts.issuing) {
      dashboardCharts.issuing.destroy();
      dashboardCharts.issuing = null;
    }
    return;
  }

  emptyEl.classList.add("d-none");
  canvasWrap.classList.remove("d-none");
  if (badgeEl) {
    badgeEl.className = "status-pill-ready";
    badgeEl.textContent = `${trends.total_in_range} Issues`;
  }

  if (dashboardCharts.issuing) {
    dashboardCharts.issuing.destroy();
  }

  dashboardCharts.issuing = new Chart(canvas.getContext("2d"), {
    type: "line",
    data: {
      labels: trends.labels,
      datasets: [
        {
          label: "Books Issued",
          data: trends.counts,
          borderColor: "#0f2b5b",
          backgroundColor: "rgba(74, 144, 217, 0.16)",
          borderWidth: 2.5,
          pointBackgroundColor: "#4a90d9",
          pointRadius: 4,
          pointHoverRadius: 6,
          fill: true,
          tension: 0.3,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: (ctx) => ` ${ctx.parsed.y} book(s) issued`,
          },
        },
      },
      scales: {
        y: {
          beginAtZero: true,
          ticks: { precision: 0 },
          grid: { color: "rgba(226, 232, 240, 0.6)" },
        },
        x: {
          grid: { display: false },
        },
      },
    },
  });
}

function renderCategoryDistributionChart(dist) {
  const emptyEl = document.getElementById("categoryDistEmpty");
  const canvasWrap = document.getElementById("categoryDistCanvasWrap");
  const canvas = document.getElementById("categoryDistChart");
  const badgeEl = document.getElementById("categoryDistBadge");

  if (!emptyEl || !canvasWrap || !canvas) return;

  if (!dist || !dist.available || !dist.has_data || typeof Chart === "undefined") {
    canvasWrap.classList.add("d-none");
    emptyEl.classList.remove("d-none");
    if (badgeEl) {
      badgeEl.className = "status-pill-upcoming";
      badgeEl.textContent = "Awaiting Data";
    }
    if (dashboardCharts.category) {
      dashboardCharts.category.destroy();
      dashboardCharts.category = null;
    }
    return;
  }

  emptyEl.classList.add("d-none");
  canvasWrap.classList.remove("d-none");
  if (badgeEl) {
    badgeEl.className = "status-pill-ready";
    badgeEl.textContent = `${dist.total_books} Books`;
  }

  if (dashboardCharts.category) {
    dashboardCharts.category.destroy();
  }

  const palette = [
    "#0f2b5b",
    "#4a90d9",
    "#2ec4b6",
    "#f59e0b",
    "#6366f1",
    "#22c55e",
    "#ec4899",
    "#64748b",
  ];

  dashboardCharts.category = new Chart(canvas.getContext("2d"), {
    type: "doughnut",
    data: {
      labels: dist.labels,
      datasets: [
        {
          data: dist.counts,
          backgroundColor: dist.labels.map((_, i) => palette[i % palette.length]),
          borderWidth: 2,
          borderColor: "#ffffff",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: "62%",
      plugins: {
        legend: {
          position: "bottom",
          labels: { boxWidth: 12, font: { size: 11 } },
        },
        tooltip: {
          callbacks: {
            label: (ctx) => {
              const idx = ctx.dataIndex;
              const pct = dist.percentages[idx] ?? 0;
              return ` ${ctx.label}: ${ctx.parsed} (${pct}%)`;
            },
          },
        },
      },
    },
  });
}

function renderUsageOverview(usage, accounts) {
  const circEmpty = document.getElementById("usageCirculationEmpty");
  const circCanvasWrap = document.getElementById("usageCirculationCanvasWrap");
  const circCanvas = document.getElementById("usageCirculationChart");
  const totalUsersBadge = document.getElementById("usageTotalUsersCount");

  if (accounts) {
    const total = accounts.total_users || 0;
    const denom = total > 0 ? total : 1;
    if (totalUsersBadge) totalUsersBadge.textContent = `${total} total`;

    updateBar("usageStudentsCount", "usageStudentsBar", accounts.total_students || 0, denom);
    updateBar("usageLibrariansCount", "usageLibrariansBar", accounts.total_librarians || 0, denom);
    updateBar("usageAdminsCount", "usageAdminsBar", accounts.total_admins || 0, denom);
  }

  if (!circEmpty || !circCanvasWrap || !circCanvas) return;

  const circ = usage && usage.circulation ? usage.circulation : null;
  if (!circ || !circ.available || typeof Chart === "undefined") {
    circCanvasWrap.classList.add("d-none");
    circEmpty.classList.remove("d-none");
    if (dashboardCharts.usage) {
      dashboardCharts.usage.destroy();
      dashboardCharts.usage = null;
    }
    return;
  }

  circEmpty.classList.add("d-none");
  circCanvasWrap.classList.remove("d-none");

  if (dashboardCharts.usage) {
    dashboardCharts.usage.destroy();
  }

  dashboardCharts.usage = new Chart(circCanvas.getContext("2d"), {
    type: "bar",
    data: {
      labels: ["Total", "Active", "Returned", "Overdue"],
      datasets: [
        {
          label: "Transactions",
          data: [
            circ.total_transactions ?? 0,
            circ.active_transactions ?? 0,
            circ.returned_transactions ?? 0,
            circ.overdue_transactions ?? 0,
          ],
          backgroundColor: ["#0f2b5b", "#4a90d9", "#22c55e", "#ef4444"],
          borderRadius: 6,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        y: { beginAtZero: true, ticks: { precision: 0 } },
        x: { grid: { display: false } },
      },
    },
  });
}

function updateBar(countId, barId, count, denom) {
  const countEl = document.getElementById(countId);
  const barEl = document.getElementById(barId);
  if (countEl) countEl.textContent = String(count);
  if (barEl) {
    const pct = Math.round((count / denom) * 1000) / 10;
    barEl.style.width = `${pct}%`;
  }
}

function renderRecentActivityTable(activities) {
  const tbody = document.getElementById("recentActivityBody");
  if (!tbody) return;

  tbody.replaceChildren();

  if (!Array.isArray(activities) || activities.length === 0) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 4;
    td.className = "text-center py-4 text-muted small";
    td.textContent = "No user or registration records found in the database yet.";
    tr.appendChild(td);
    tbody.appendChild(tr);
    return;
  }

  activities.forEach((item) => {
    const tr = document.createElement("tr");

    // 1. Activity badge
    const tdAction = document.createElement("td");
    const badge = document.createElement("span");
    if (item.role === "STUDENT") {
      badge.className = "badge bg-info-subtle text-info-emphasis border border-info-subtle";
    } else if (item.role === "LIBRARIAN") {
      badge.className = "badge bg-primary-subtle text-primary border border-primary-subtle";
    } else if (item.role === "BOOK" || item.role === "CIRCULATION") {
      badge.className = "badge bg-success-subtle text-success border border-success-subtle";
    } else {
      badge.className = "badge bg-dark-subtle text-dark border border-dark-subtle";
    }
    badge.textContent = item.action || "Activity";
    tdAction.appendChild(badge);

    // 2. Account / Name & Email
    const tdAccount = document.createElement("td");
    const nameDiv = document.createElement("div");
    nameDiv.className = "fw-semibold text-dark";
    nameDiv.textContent = item.name || "";
    const emailDiv = document.createElement("div");
    emailDiv.className = "text-muted small";
    emailDiv.textContent = item.email || "";
    tdAccount.append(nameDiv, emailDiv);

    // 3. Details
    const tdDetail = document.createElement("td");
    tdDetail.className = "text-muted small";
    tdDetail.textContent = item.detail || "";

    // 4. Timestamp
    const tdTime = document.createElement("td");
    tdTime.className = "text-muted small text-nowrap";
    tdTime.textContent = item.timestamp_display || "N/A";

    tr.append(tdAction, tdAccount, tdDetail, tdTime);
    tbody.appendChild(tr);
  });
}
