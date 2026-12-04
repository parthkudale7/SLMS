/**
 * SLMS Phase 10 — Advanced Admin Dashboard Intelligence, Analytics & Customization
 * Manages:
 * - Date-range filtered Chart.js analytics (7d, 30d, 6m, year, custom)
 * - Library performance insights & safe system health telemetry updates
 * - Paginated audit overview navigation
 * - Widget visibility, reordering & default date preference persistence
 */

document.addEventListener("DOMContentLoaded", () => {
  const bootstrapEl = document.getElementById("adminIntelBootstrap");
  if (!bootstrapEl) return;

  let intelState = {};
  try {
    intelState = JSON.parse(bootstrapEl.textContent || "{}");
  } catch (_) {
    return;
  }

  const csrfInput = document.getElementById("adminIntelCsrfToken");
  const csrfToken = csrfInput ? csrfInput.value : "";

  const advCharts = {
    issueReturn: null,
    topBooks: null,
    topStudents: null,
    topCategories: null,
    overdue: null,
    fines: null,
    registrations: null,
    inventory: null,
  };

  let currentPreset = intelState.date_filter?.preset || "6m";
  let currentDateFrom = intelState.date_filter?.date_from || "";
  let currentDateTo = intelState.date_filter?.date_to || "";
  let currentAuditPage = intelState.audit_feed?.page || 1;
  let prefOrder = Array.isArray(intelState.preferences?.widget_order)
    ? [...intelState.preferences.widget_order]
    : ["overview", "analytics", "insights", "health", "activity", "borrowing", "quick_actions"];
  let prefHidden = new Set(intelState.preferences?.hidden_widgets || []);
  let prefDefaultPreset = intelState.preferences?.default_date_preset || "6m";

  const stackEl = document.getElementById("dashboardWidgetsStack");

  const applyWidgetLayout = () => {
    if (!stackEl) return;
    for (const widgetId of prefOrder) {
      const node = stackEl.querySelector(`[data-widget-id="${widgetId}"]`);
      if (node) {
        node.classList.toggle("d-none", prefHidden.has(widgetId));
        stackEl.appendChild(node);
      }
    }
  };

  const renderCustomizerList = () => {
    const listEl = document.getElementById("customizerWidgetList");
    const defaultSelect = document.getElementById("customDefaultPresetSelect");
    if (defaultSelect) defaultSelect.value = prefDefaultPreset;
    if (!listEl) return;

    const labels = intelState.preferences?.widget_labels || {};
    listEl.replaceChildren();

    prefOrder.forEach((widgetId, idx) => {
      const row = document.createElement("div");
      row.className = "d-flex justify-content-between align-items-center border rounded-2 px-3 py-2 bg-light";

      const checkWrap = document.createElement("div");
      checkWrap.className = "form-check mb-0";

      const chk = document.createElement("input");
      chk.type = "checkbox";
      chk.className = "form-check-input";
      chk.id = `vis_${widgetId}`;
      chk.checked = !prefHidden.has(widgetId);
      chk.addEventListener("change", () => {
        if (chk.checked) prefHidden.delete(widgetId);
        else prefHidden.add(widgetId);
      });

      const lbl = document.createElement("label");
      lbl.className = "form-check-label small fw-semibold text-dark";
      lbl.htmlFor = chk.id;
      lbl.textContent = labels[widgetId] || widgetId;

      checkWrap.append(chk, lbl);

      const moveWrap = document.createElement("div");
      moveWrap.className = "btn-group btn-group-sm";

      const upBtn = document.createElement("button");
      upBtn.type = "button";
      upBtn.className = "btn btn-outline-secondary";
      upBtn.textContent = "Up";
      upBtn.disabled = idx === 0;
      upBtn.addEventListener("click", () => {
        if (idx === 0) return;
        [prefOrder[idx - 1], prefOrder[idx]] = [prefOrder[idx], prefOrder[idx - 1]];
        renderCustomizerList();
      });

      const downBtn = document.createElement("button");
      downBtn.type = "button";
      downBtn.className = "btn btn-outline-secondary";
      downBtn.textContent = "Down";
      downBtn.disabled = idx === prefOrder.length - 1;
      downBtn.addEventListener("click", () => {
        if (idx >= prefOrder.length - 1) return;
        [prefOrder[idx + 1], prefOrder[idx]] = [prefOrder[idx], prefOrder[idx + 1]];
        renderCustomizerList();
      });

      moveWrap.append(upBtn, downBtn);
      row.append(checkWrap, moveWrap);
      listEl.appendChild(row);
    });
  };

  const replaceChart = (key, canvasId, config) => {
    if (advCharts[key]) {
      advCharts[key].destroy();
      advCharts[key] = null;
    }
    const canvas = document.getElementById(canvasId);
    if (!canvas || typeof Chart === "undefined") return;
    advCharts[key] = new Chart(canvas, config);
  };

  const renderAllAdvancedCharts = (charts) => {
    if (!charts || typeof Chart === "undefined") return;

    const navy = "#0f2a4a";
    const blue = "#2563eb";
    const emerald = "#10b981";
    const danger = "#dc2626";
    const amber = "#d97706";
    const indigo = "#4f46e5";
    const teal = "#0d9488";

    // 1. Issue & Return Trends
    if (charts.issue_return_trends) {
      replaceChart("issueReturn", "advIssueReturnChart", {
        type: "bar",
        data: {
          labels: charts.issue_return_trends.labels || [],
          datasets: [
            {
              label: "Issued",
              data: charts.issue_return_trends.issued || [],
              backgroundColor: "rgba(15, 42, 74, 0.85)",
              borderRadius: 5,
            },
            {
              label: "Returned",
              data: charts.issue_return_trends.returned || [],
              backgroundColor: "rgba(16, 185, 129, 0.85)",
              borderRadius: 5,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { position: "bottom", labels: { boxWidth: 11, font: { size: 11 } } } },
          scales: { y: { beginAtZero: true, ticks: { precision: 0, stepSize: 1 } } },
        },
      });
    }

    // 2. Most Borrowed Books
    replaceChart("topBooks", "advTopBooksChart", {
      type: "bar",
      data: {
        labels: charts.most_borrowed_books?.labels || [],
        datasets: [
          {
            label: "Borrows",
            data: charts.most_borrowed_books?.counts || [],
            backgroundColor: "rgba(37, 99, 235, 0.84)",
            borderRadius: 5,
          },
        ],
      },
      options: {
        indexAxis: "y",
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { x: { beginAtZero: true, ticks: { precision: 0, stepSize: 1 } } },
      },
    });

    // 3. Most Active Students
    replaceChart("topStudents", "advTopStudentsChart", {
      type: "bar",
      data: {
        labels: charts.most_active_students?.labels || [],
        datasets: [
          {
            label: "Loans",
            data: charts.most_active_students?.counts || [],
            backgroundColor: "rgba(79, 70, 229, 0.84)",
            borderRadius: 5,
          },
        ],
      },
      options: {
        indexAxis: "y",
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { x: { beginAtZero: true, ticks: { precision: 0, stepSize: 1 } } },
      },
    });

    // 4. Most Active Categories
    replaceChart("topCategories", "advTopCategoriesChart", {
      type: "doughnut",
      data: {
        labels: charts.most_active_categories?.labels || [],
        datasets: [
          {
            data: charts.most_active_categories?.counts || [],
            backgroundColor: [navy, blue, emerald, amber, indigo, teal],
            borderWidth: 2,
            borderColor: "#ffffff",
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom", labels: { boxWidth: 11, font: { size: 11 } } } },
      },
    });

    // 5. Overdue Trends
    replaceChart("overdue", "advOverdueTrendChart", {
      type: "line",
      data: {
        labels: charts.overdue_trends?.labels || [],
        datasets: [
          {
            label: "Overdue Loans",
            data: charts.overdue_trends?.counts || [],
            borderColor: danger,
            backgroundColor: "rgba(220, 38, 38, 0.12)",
            fill: true,
            tension: 0.3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { y: { beginAtZero: true, ticks: { precision: 0, stepSize: 1 } } },
      },
    });

    // 6. Fine Collection Trends
    replaceChart("fines", "advFineTrendChart", {
      type: "line",
      data: {
        labels: charts.fine_collection_trends?.labels || [],
        datasets: [
          {
            label: "Fines Collected",
            data: charts.fine_collection_trends?.amounts || [],
            borderColor: emerald,
            backgroundColor: "rgba(16, 185, 129, 0.14)",
            fill: true,
            tension: 0.3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { y: { beginAtZero: true } },
      },
    });

    // 7. Student Registration Trends
    replaceChart("registrations", "advRegistrationTrendChart", {
      type: "bar",
      data: {
        labels: charts.registration_trends?.labels || [],
        datasets: [
          {
            label: "New Students",
            data: charts.registration_trends?.counts || [],
            backgroundColor: "rgba(13, 148, 136, 0.85)",
            borderRadius: 5,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { y: { beginAtZero: true, ticks: { precision: 0, stepSize: 1 } } },
      },
    });

    // 8. Book Inventory Distribution
    const inv = charts.inventory_distribution;
    if (inv) {
      replaceChart("inventory", "advInventoryDistChart", {
        type: "bar",
        data: {
          labels: inv.category_labels || [],
          datasets: [
            {
              label: "Available Copies",
              data: inv.category_available_copies || [],
              backgroundColor: "rgba(16, 185, 129, 0.85)",
              borderRadius: 4,
            },
            {
              label: "Total Copies",
              data: inv.category_total_copies || [],
              backgroundColor: "rgba(15, 42, 74, 0.35)",
              borderRadius: 4,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { position: "bottom", labels: { boxWidth: 11, font: { size: 11 } } } },
          scales: { y: { beginAtZero: true, ticks: { precision: 0, stepSize: 1 } } },
        },
      });
    }
  };

  const renderAuditFeed = (feed) => {
    const tbody = document.getElementById("advAuditFeedBody");
    const pageInfo = document.getElementById("advAuditPageInfo");
    const prevBtn = document.getElementById("advAuditPrevBtn");
    const nextBtn = document.getElementById("advAuditNextBtn");
    if (!tbody || !feed) return;

    tbody.replaceChildren();
    if (!feed.items || !feed.items.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 4;
      td.className = "text-center py-4 text-muted small";
      td.textContent = "No audit log entries recorded yet.";
      tr.appendChild(td);
      tbody.appendChild(tr);
    } else {
      for (const item of feed.items) {
        const tr = document.createElement("tr");

        const tdAct = document.createElement("td");
        const badge = document.createElement("span");
        badge.className =
          item.status === "FAILED"
            ? "badge bg-danger-subtle text-danger border border-danger-subtle"
            : "badge bg-primary-subtle text-primary border border-primary-subtle";
        badge.textContent = item.action_label;
        tdAct.appendChild(badge);

        const tdActor = document.createElement("td");
        tdActor.className = "small";
        const actorDiv = document.createElement("div");
        actorDiv.className = "fw-semibold text-dark";
        actorDiv.textContent = item.actor_name;
        const roleDiv = document.createElement("div");
        roleDiv.className = "text-muted";
        roleDiv.style.fontSize = "0.74rem";
        roleDiv.textContent = item.role;
        tdActor.append(actorDiv, roleDiv);

        const tdDesc = document.createElement("td");
        tdDesc.className = "small text-muted";
        tdDesc.textContent = item.description;

        const tdTime = document.createElement("td");
        tdTime.className = "small text-muted text-nowrap";
        const link = document.createElement("a");
        link.href = `/admin/logs/${Number(item.id)}`;
        link.className = "text-decoration-none";
        link.textContent = item.timestamp;
        tdTime.appendChild(link);

        tr.append(tdAct, tdActor, tdDesc, tdTime);
        tbody.appendChild(tr);
      }
    }

    if (pageInfo) pageInfo.textContent = `Page ${feed.page} of ${Math.max(1, feed.pages)} (${feed.total} entries)`;
    if (prevBtn) prevBtn.disabled = !feed.has_prev;
    if (nextBtn) nextBtn.disabled = !feed.has_next;
  };

  const syncPresetButtonsUI = () => {
    document.querySelectorAll("[data-intel-preset]").forEach((btn) => {
      const p = btn.getAttribute("data-intel-preset");
      const active = p === currentPreset;
      btn.classList.toggle("btn-primary", active);
      btn.classList.toggle("btn-outline-secondary", !active);
    });
    const customBox = document.getElementById("advCustomDateWrap");
    if (customBox) customBox.classList.toggle("d-none", currentPreset !== "custom");
  };

  const fetchIntelligence = async () => {
    const errBox = document.getElementById("advDateErrorAlert");
    if (errBox) errBox.classList.add("d-none");

    const params = new URLSearchParams({
      preset: currentPreset,
      activity_page: String(currentAuditPage),
    });
    if (currentPreset === "custom") {
      params.set("date_from", currentDateFrom);
      params.set("date_to", currentDateTo);
    }

    try {
      const res = await fetch(`/admin/api/intelligence?${params.toString()}`, {
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      const data = await res.json();
      if (!res.ok || data.status !== "success") {
        if (errBox) {
          errBox.textContent = data.message || "Invalid filter range.";
          errBox.classList.remove("d-none");
        }
        return;
      }

      intelState = data;
      const rangeBadge = document.getElementById("advDateRangeDisplay");
      if (rangeBadge && data.date_filter) {
        rangeBadge.textContent = `${data.date_filter.label}: ${data.date_filter.display_range}`;
      }
      renderAllAdvancedCharts(data.charts);
      renderAuditFeed(data.audit_feed);

      const healthCheckedEl = document.getElementById("healthLastChecked");
      const healthLatencyEl = document.getElementById("healthDbLatency");
      if (healthCheckedEl && data.health) healthCheckedEl.textContent = data.health.last_checked_utc;
      if (healthLatencyEl && data.health) healthLatencyEl.textContent = `${data.health.db_latency_ms} ms`;
    } catch (_) {
      // Keep current snapshot on transient error
    }
  };

  // Wire date filter presets
  document.querySelectorAll("[data-intel-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      currentPreset = btn.getAttribute("data-intel-preset") || "6m";
      syncPresetButtonsUI();
      if (currentPreset !== "custom") {
        fetchIntelligence();
      }
    });
  });

  const applyCustomBtn = document.getElementById("applyAdvCustomDateBtn");
  if (applyCustomBtn) {
    applyCustomBtn.addEventListener("click", () => {
      const f = document.getElementById("advDateFromInput");
      const t = document.getElementById("advDateToInput");
      currentPreset = "custom";
      currentDateFrom = f ? f.value : "";
      currentDateTo = t ? t.value : "";
      fetchIntelligence();
    });
  }

  // Wire paginated audit controls
  const prevBtn = document.getElementById("advAuditPrevBtn");
  const nextBtn = document.getElementById("advAuditNextBtn");
  if (prevBtn) {
    prevBtn.addEventListener("click", () => {
      if (currentAuditPage > 1) {
        currentAuditPage -= 1;
        fetchIntelligence();
      }
    });
  }
  if (nextBtn) {
    nextBtn.addEventListener("click", () => {
      currentAuditPage += 1;
      fetchIntelligence();
    });
  }

  // Wire Save Dashboard Customization
  const savePrefsBtn = document.getElementById("saveDashboardPrefsBtn");
  const resetPrefsBtn = document.getElementById("resetDashboardPrefsBtn");
  const defaultSelect = document.getElementById("customDefaultPresetSelect");

  const persistPreferences = async () => {
    if (defaultSelect) prefDefaultPreset = defaultSelect.value || "6m";
    const headers = { "Content-Type": "application/json", Accept: "application/json" };
    if (csrfToken) headers["X-CSRFToken"] = csrfToken;

    try {
      const res = await fetch("/admin/api/dashboard-preferences", {
        method: "POST",
        headers,
        credentials: "same-origin",
        body: JSON.stringify({
          default_date_preset: prefDefaultPreset,
          widget_order: prefOrder,
          hidden_widgets: Array.from(prefHidden),
        }),
      });
      if (res.ok) {
        applyWidgetLayout();
        currentPreset = prefDefaultPreset;
        syncPresetButtonsUI();
        fetchIntelligence();
        const modalEl = document.getElementById("customizeDashboardModal");
        if (modalEl && typeof bootstrap !== "undefined") {
          const m = bootstrap.Modal.getInstance(modalEl);
          if (m) m.hide();
        }
      }
    } catch (_) {
      // Non-fatal UI fallback
    }
  };

  if (savePrefsBtn) savePrefsBtn.addEventListener("click", persistPreferences);
  if (resetPrefsBtn) {
    resetPrefsBtn.addEventListener("click", () => {
      prefOrder = ["overview", "analytics", "insights", "health", "activity", "borrowing", "quick_actions"];
      prefHidden = new Set();
      prefDefaultPreset = "6m";
      renderCustomizerList();
      persistPreferences();
    });
  }

  // Initial setup on load
  applyWidgetLayout();
  renderCustomizerList();
  syncPresetButtonsUI();
  renderAllAdvancedCharts(intelState.charts);
});
