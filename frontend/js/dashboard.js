/* NYC Urban Mobility Intelligence Dashboard Controller */

const state = {
  page: 1,
  pageSize: 15,
  sortBy: "pickup_datetime",
  sortDir: "desc",
  totalPages: 1,
  cachedHourly: [],
  cachedZones: [],
  cachedRoutes: [],
  cachedHeatmap: [],
  cachedDistributions: null,
  cachedComparisons: null,
};

function getChartTheme() {
  const isLight = document.body.getAttribute("data-theme") === "light";
  return {
    text: isLight ? "#1e293b" : "#e2e8f0",
    muted: isLight ? "#475569" : "#94a3b8",
    grid: isLight ? "rgba(15, 23, 42, 0.09)" : "rgba(148, 163, 184, 0.08)",
    speedAxis: isLight ? "#0284c7" : "#38bdf8",
    doughnutBorder: isLight ? "#ffffff" : "#0f172a",
  };
}

let hourlyChart = null;
let zoneChart = null;
let speedChart = null;
let comparisonChart = null;
let nycMap = null;
let mapLayerGroup = null;

function setLoading(isLoading) {
  const bar = document.getElementById("loadingBar");
  if (bar) bar.classList.toggle("hidden", !isLoading);
}

function formatNumber(val) {
  if (val === null || val === undefined) return "—";
  return Number(val).toLocaleString();
}

function getFilterParams() {
  const params = new URLSearchParams();
  const mapping = [
    ["borough", "filterBorough"],
    ["pickup_zone_id", "filterZone"],
    ["period_label", "filterPeriod"],
    ["day_type", "filterDayType"],
    ["vendor_id", "filterVendor"],
    ["passenger_count", "filterPassengers"],
    ["min_distance", "filterMinDist"],
    ["max_distance", "filterMaxDist"],
  ];
  for (const [key, elemId] of mapping) {
    const el = document.getElementById(elemId);
    if (el && el.value.trim() !== "") {
      params.set(key, el.value.trim());
    }
  }
  return params;
}

function clearFilterInputs() {
  [
    "filterBorough",
    "filterZone",
    "filterPeriod",
    "filterDayType",
    "filterVendor",
    "filterPassengers",
    "filterMinDist",
    "filterMaxDist",
  ].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.value = "";
  });
}

async function fetchJson(url) {
  const res = await fetch(url);
  if (!res.ok) {
    throw new Error(`HTTP ${res.status} for ${url}`);
  }
  return res.json();
}

async function loadMetadata() {
  const [health, meta] = await Promise.all([
    fetchJson("/api/health"),
    fetchJson("/api/metadata"),
  ]);

  const badge = document.getElementById("dbStatusBadge");
  badge.textContent = `${formatNumber(health.trip_count)} trips · ${health.db_path}`;

  const boroughSel = document.getElementById("filterBorough");
  meta.boroughs.forEach((b) => {
    const opt = document.createElement("option");
    opt.value = b;
    opt.textContent = b;
    boroughSel.appendChild(opt);
  });

  const zoneSel = document.getElementById("filterZone");
  const estPickup = document.getElementById("estPickup");
  const estDropoff = document.getElementById("estDropoff");

  meta.zones.forEach((z) => {
    const label = `${z.zone_name} (${z.borough})`;
    [zoneSel, estPickup, estDropoff].forEach((sel) => {
      if (!sel) return;
      const opt = document.createElement("option");
      opt.value = z.zone_id;
      opt.textContent = label;
      sel.appendChild(opt);
    });
  });

  // Default Route Estimator to Midtown Manhattan (1) -> JFK Airport (12)
  if (estPickup) estPickup.value = "1";
  if (estDropoff) estDropoff.value = "12";

  const estHour = document.getElementById("estHour");
  if (estHour) {
    for (let h = 0; h < 24; h++) {
      const opt = document.createElement("option");
      opt.value = String(h);
      opt.textContent = `${String(h).padStart(2, "0")}:00`;
      estHour.appendChild(opt);
    }
    estHour.value = "18";
  }

  const periodSel = document.getElementById("filterPeriod");
  meta.periods.forEach((p) => {
    const opt = document.createElement("option");
    opt.value = p;
    opt.textContent = p;
    periodSel.appendChild(opt);
  });

  const vendorSel = document.getElementById("filterVendor");
  meta.vendors.forEach((v) => {
    const opt = document.createElement("option");
    opt.value = v.vendor_id;
    opt.textContent = v.vendor_name;
    vendorSel.appendChild(opt);
  });
}

/* ---------- Map (Zero-API-Key Dark OpenStreetMap) ---------- */
function initMap() {
  if (typeof L === "undefined") {
    document.getElementById("nycMap").innerHTML =
      '<p class="muted" style="padding:1rem">Map unavailable offline (Leaflet CDN not loaded).</p>';
    return;
  }
  nycMap = L.map("nycMap", { zoomControl: true }).setView([40.735, -73.945], 11);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap contributors",
    maxZoom: 18,
  }).addTo(nycMap);
  mapLayerGroup = L.layerGroup().addTo(nycMap);
}

function congestionColor(secPerKm) {
  if (secPerKm >= 360) return "#f87171"; // Severe congestion
  if (secPerKm >= 260) return "#f59e0b"; // Moderate
  return "#34d399"; // Fast / free-flowing
}

function renderMap(zones, routes) {
  if (!nycMap || !mapLayerGroup) return;
  mapLayerGroup.clearLayers();

  const colorMode = document.getElementById("mapColorMode")?.value || "demand";
  const maxCount = zones.length ? Math.max(...zones.map((z) => z.pickup_count)) : 1;

  // Draw top corridors underneath hubs
  routes.slice(0, 6).forEach((r) => {
    if (r.pickup_zone_id === r.dropoff_zone_id) return;
    L.polyline(
      [
        [r.pickup_lat, r.pickup_lon],
        [r.dropoff_lat, r.dropoff_lon],
      ],
      {
        color: "#38bdf8",
        weight: 2.6,
        opacity: 0.72,
        dashArray: "6, 6",
      }
    )
      .bindPopup(
        `<strong>${r.pickup_zone} → ${r.dropoff_zone}</strong><br/>` +
          `Trips: ${formatNumber(r.trip_count)}<br/>` +
          `Avg Speed: ${r.avg_speed_kmh} km/h · Est. Fare: $${Number(r.avg_fare_usd).toFixed(2)}`
      )
      .addTo(mapLayerGroup);
  });

  // Draw zone pickup hubs (clickable to filter!)
  zones.forEach((z) => {
    const radius = 6 + (z.pickup_count / maxCount) * 18;
    const fill = colorMode === "congestion" ? congestionColor(z.avg_sec_per_km) : "#f59e0b";
    const marker = L.circleMarker([z.center_lat, z.center_lon], {
      radius,
      color: fill,
      fillColor: fill,
      fillOpacity: 0.62,
      weight: 1.8,
    });
    marker.bindPopup(
      `<strong>${z.zone_name}</strong> (${z.borough})<br/>` +
        `Pickups: ${formatNumber(z.pickup_count)}<br/>` +
        `Avg Speed: ${z.avg_speed_kmh} km/h<br/>` +
        `Congestion: ${z.avg_sec_per_km} s/km<br/>` +
        `<small style="color:#f59e0b">Click hub again or use Filter Bar to isolate</small>`
    );
    marker.on("click", () => {
      const zoneSel = document.getElementById("filterZone");
      if (zoneSel && zoneSel.value !== String(z.zone_id)) {
        zoneSel.value = String(z.zone_id);
        state.page = 1;
        setActivePreset(null);
        refreshAll();
      }
    });
    marker.addTo(mapLayerGroup);
  });
}

/* ---------- Live Dynamic Narrative Insights ---------- */
function renderDynamicInsights(summary, hourly, routes) {
  const container = document.getElementById("insightsStrip");
  if (!container) return;

  if (!summary || !summary.total_trips) {
    container.innerHTML =
      '<div class="insight-pill">No trips match the active filter combination. Try resetting filters.</div>';
    return;
  }

  const insights = [];

  if (hourly && hourly.length > 1) {
    let fastest = hourly[0];
    let slowest = hourly[0];
    hourly.forEach((h) => {
      if (h.avg_speed_kmh > fastest.avg_speed_kmh) fastest = h;
      if (h.avg_speed_kmh < slowest.avg_speed_kmh) slowest = h;
    });
    const dropPct = fastest.avg_speed_kmh
      ? Math.round(((fastest.avg_speed_kmh - slowest.avg_speed_kmh) / fastest.avg_speed_kmh) * 100)
      : 0;
    insights.push(
      `<strong>Congestion Swing:</strong> Traffic peaks slowest at <strong>${String(slowest.hour).padStart(2, "0")}:00</strong> (${slowest.avg_speed_kmh} km/h) — <strong>${dropPct}% slower</strong> than the fastest hour at ${String(fastest.hour).padStart(2, "0")}:00 (${fastest.avg_speed_kmh} km/h).`
    );
  }

  if (routes && routes.length > 0) {
    const top = routes[0];
    insights.push(
      `<strong>Dominant Corridor:</strong> <strong>${top.pickup_zone} → ${top.dropoff_zone}</strong> leads with ${formatNumber(top.trip_count)} trips at ${top.avg_speed_kmh} km/h (est. $${Number(top.avg_fare_usd).toFixed(2)}).`
    );
  }

  if (summary.peak_hour !== null && summary.peak_hour !== undefined) {
    insights.push(
      `<strong>Peak Demand Window:</strong> Hour <strong>${String(summary.peak_hour).padStart(2, "0")}:00</strong> drives ${formatNumber(summary.peak_hour_trips)} trips, with an average trip friction of <strong>${summary.avg_sec_per_km} s/km</strong>.`
    );
  }

  container.innerHTML = insights.map((html) => `<div class="insight-pill">${html}</div>`).join("");
}

/* ---------- KPI Summary with Smooth Value Transition ---------- */
function animateKpiText(elemId, targetText) {
  const el = document.getElementById(elemId);
  if (!el) return;
  el.style.opacity = "0.4";
  el.style.transform = "translateY(3px)";
  el.style.transition = "opacity 0.22s ease, transform 0.22s ease";
  requestAnimationFrame(() => {
    el.textContent = targetText;
    el.style.opacity = "1";
    el.style.transform = "translateY(0)";
  });
}

function renderSummary(data) {
  animateKpiText("kpiTrips", formatNumber(data.total_trips));
  const peakText =
    data.peak_hour !== null && data.peak_hour !== undefined
      ? `Peak: ${String(data.peak_hour).padStart(2, "0")}:00 (${formatNumber(data.peak_hour_trips)} trips)`
      : "Peak Hour: —";
  document.getElementById("kpiPeakHour").textContent = peakText;

  animateKpiText("kpiSpeed", data.avg_speed_kmh ? `${data.avg_speed_kmh} km/h` : "—");
  animateKpiText(
    "kpiDuration",
    data.avg_duration_sec ? `${(data.avg_duration_sec / 60).toFixed(1)} min` : "—"
  );
  animateKpiText("kpiDistance", data.avg_distance_km ? `${data.avg_distance_km} km` : "—");
  document.getElementById("kpiTotalDist").textContent = data.total_distance_km
    ? `Total: ${formatNumber(data.total_distance_km)} km`
    : "Haversine great-circle";
  animateKpiText("kpiCongestion", data.avg_sec_per_km ? `${data.avg_sec_per_km} s/km` : "—");
  animateKpiText("kpiFare", data.avg_fare_usd ? `$${Number(data.avg_fare_usd).toFixed(2)}` : "—");
}

/* ---------- Charts ---------- */
function renderHourlyChart(hourly) {
  if (typeof Chart === "undefined") return;
  const ctx = document.getElementById("hourlyChart");
  if (hourlyChart) hourlyChart.destroy();
  const th = getChartTheme();

  hourlyChart = new Chart(ctx, {
    type: "bar",
    data: {
      labels: hourly.map((h) => `${String(h.hour).padStart(2, "0")}:00`),
      datasets: [
        {
          label: "Trip Volume",
          data: hourly.map((h) => h.trip_count),
          backgroundColor: "rgba(245, 158, 11, 0.62)",
          borderColor: "#d97706",
          borderWidth: 1,
          borderRadius: 4,
          yAxisID: "y",
        },
        {
          label: "Avg Speed (km/h)",
          data: hourly.map((h) => h.avg_speed_kmh),
          type: "line",
          borderColor: th.speedAxis,
          backgroundColor: th.speedAxis,
          borderWidth: 2.5,
          tension: 0.35,
          pointRadius: 2.5,
          yAxisID: "y1",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { labels: { color: th.text } } },
      scales: {
        x: { ticks: { color: th.muted }, grid: { color: th.grid } },
        y: {
          position: "left",
          ticks: { color: th.muted },
          grid: { color: th.grid },
        },
        y1: {
          position: "right",
          ticks: { color: th.speedAxis },
          grid: { drawOnChartArea: false },
        },
      },
    },
  });
}

function renderComparisonChart(compData) {
  if (typeof Chart === "undefined" || !compData) return;
  const ctx = document.getElementById("comparisonChart");
  if (comparisonChart) comparisonChart.destroy();
  const th = getChartTheme();

  const hours = Array.from({ length: 24 }, (_, i) => i);
  const weekdayMap = {};
  const weekendMap = {};
  (compData.weekday_vs_weekend || []).forEach((r) => {
    if (r.is_weekend === 0) weekdayMap[r.hour] = r.avg_speed_kmh;
    else weekendMap[r.hour] = r.avg_speed_kmh;
  });

  comparisonChart = new Chart(ctx, {
    type: "line",
    data: {
      labels: hours.map((h) => `${String(h).padStart(2, "0")}:00`),
      datasets: [
        {
          label: "Weekday Speed (km/h)",
          data: hours.map((h) => weekdayMap[h] ?? null),
          borderColor: "#d97706",
          backgroundColor: "rgba(245, 158, 11, 0.15)",
          fill: true,
          tension: 0.35,
          borderWidth: 2.5,
          pointRadius: 2,
        },
        {
          label: "Weekend Speed (km/h)",
          data: hours.map((h) => weekendMap[h] ?? null),
          borderColor: "#10b981",
          backgroundColor: "rgba(16, 185, 129, 0.14)",
          fill: true,
          tension: 0.35,
          borderWidth: 2.5,
          pointRadius: 2,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { labels: { color: th.text } } },
      scales: {
        x: { ticks: { color: th.muted }, grid: { color: th.grid } },
        y: { ticks: { color: th.muted }, grid: { color: th.grid } },
      },
    },
  });
}

function renderZoneChart(zones) {
  if (typeof Chart === "undefined") return;
  const ctx = document.getElementById("zoneChart");
  if (zoneChart) zoneChart.destroy();
  const th = getChartTheme();
  const topZones = zones.slice(0, 10);

  zoneChart = new Chart(ctx, {
    type: "bar",
    data: {
      labels: topZones.map((z) => z.zone_name),
      datasets: [
        {
          label: "Pickups",
          data: topZones.map((z) => z.pickup_count),
          backgroundColor: "rgba(56, 189, 248, 0.72)",
          borderColor: "#0284c7",
          borderWidth: 1,
          borderRadius: 4,
        },
      ],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { ticks: { color: th.muted }, grid: { color: th.grid } },
        y: { ticks: { color: th.text }, grid: { display: false } },
      },
    },
  });
}

function renderDistributionChart() {
  if (typeof Chart === "undefined") return;
  const mode = document.getElementById("distChartMode")?.value || "speed";
  const ctx = document.getElementById("speedChart");
  if (speedChart) speedChart.destroy();
  const th = getChartTheme();

  if (mode === "passengers" && state.cachedComparisons) {
    const pax = state.cachedComparisons.passengers || [];
    speedChart = new Chart(ctx, {
      type: "doughnut",
      data: {
        labels: pax.map((p) => `${p.passenger_count} Pax`),
        datasets: [
          {
            data: pax.map((p) => p.trip_count),
            backgroundColor: ["#f59e0b", "#38bdf8", "#34d399", "#a78bfa", "#fb7185", "#94a3b8"],
            borderColor: th.doughnutBorder,
            borderWidth: 2,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { position: "right", labels: { color: th.text } },
        },
      },
    });
    return;
  }

  const buckets = state.cachedDistributions?.speed_buckets || [];
  const order = [
    "0-8 km/h (Gridlock)",
    "8-15 km/h (Slow)",
    "15-25 km/h (Moderate)",
    "25-40 km/h (Fast)",
    "40+ km/h (Express)",
  ];
  const map = Object.fromEntries(buckets.map((b) => [b.speed_bucket, b.trip_count]));
  const counts = order.map((label) => map[label] || 0);

  speedChart = new Chart(ctx, {
    type: "bar",
    data: {
      labels: order,
      datasets: [
        {
          label: "Trips",
          data: counts,
          backgroundColor: ["#f87171", "#fb923c", "#f59e0b", "#34d399", "#38bdf8"],
          borderRadius: 5,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { ticks: { color: th.text, font: { size: 11 } }, grid: { display: false } },
        y: { ticks: { color: th.muted }, grid: { color: th.grid } },
      },
    },
  });
}

/* ---------- 7x24 Weekly Mobility Heatmap ---------- */
function heatmapCellColor(val, minV, maxV, metric) {
  if (val === null || val === undefined) return "rgba(30, 41, 59, 0.35)";
  const ratio = maxV > minV ? (val - minV) / (maxV - minV) : 0.5;
  if (metric === "avg_speed_kmh") {
    // Low speed (congested) = red/amber, high speed = emerald/sky
    if (ratio < 0.25) return "rgba(239, 68, 68, 0.78)";
    if (ratio < 0.5)  return "rgba(245, 158, 11, 0.75)";
    if (ratio < 0.75) return "rgba(16, 185, 129, 0.72)";
    return "rgba(56, 189, 248, 0.80)";
  }
  // Trip volume: cool slate -> glowing amber
  const alpha = 0.18 + ratio * 0.78;
  return `rgba(245, 158, 11, ${alpha.toFixed(2)})`;
}

function renderHeatmap(cells) {
  const container = document.getElementById("heatmapContainer");
  if (!container) return;
  const metric = document.getElementById("heatmapMetric")?.value || "avg_speed_kmh";
  const days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

  const lookup = {};
  const vals = [];
  cells.forEach((c) => {
    lookup[`${c.day_of_week}_${c.hour_of_day}`] = c;
    vals.push(Number(c[metric]));
  });

  const minV = vals.length ? Math.min(...vals) : 0;
  const maxV = vals.length ? Math.max(...vals) : 1;

  let html = '<div class="heatmap-grid">';
  html += "<div></div>";
  for (let h = 0; h < 24; h++) {
    html += `<div class="hm-header">${String(h).padStart(2, "0")}</div>`;
  }

  for (let d = 0; d < 7; d++) {
    html += `<div class="hm-day">${days[d]}</div>`;
    for (let h = 0; h < 24; h++) {
      const cell = lookup[`${d}_${h}`];
      const val = cell ? Number(cell[metric]) : null;
      const bg = heatmapCellColor(val, minV, maxV, metric);
      const title = cell
        ? `${days[d]} ${String(h).padStart(2, "0")}:00 — ${formatNumber(cell.trip_count)} trips | ${cell.avg_speed_kmh} km/h | $${cell.avg_fare_usd}`
        : `${days[d]} ${String(h).padStart(2, "0")}:00 — No trips`;
      html += `<div class="hm-cell" style="background:${bg}" title="${title}"></div>`;
    }
  }
  html += "</div>";

  const legendLeft = metric === "avg_speed_kmh" ? `Slowest (${minV.toFixed(1)} km/h)` : `Low (${formatNumber(minV)})`;
  const legendRight = metric === "avg_speed_kmh" ? `Fastest (${maxV.toFixed(1)} km/h)` : `Peak (${formatNumber(maxV)})`;
  html += `
    <div class="hm-legend">
      <span>${legendLeft}</span>
      <div class="hm-legend-bar"></div>
      <span>${legendRight}</span>
    </div>
  `;
  container.innerHTML = html;
}

/* ---------- Live Route & Fare Estimator ---------- */
async function runRouteEstimate() {
  const p = document.getElementById("estPickup")?.value;
  const d = document.getElementById("estDropoff")?.value;
  const h = document.getElementById("estHour")?.value || "18";
  const dt = document.getElementById("estDayType")?.value || "weekday";
  const box = document.getElementById("estimateResult");
  if (!p || !d || !box) return;

  box.innerHTML = '<p class="muted">Calculating historical corridor estimate...</p>';
  try {
    const res = await fetchJson(
      `/api/analytics/estimate-route?pickup_zone_id=${p}&dropoff_zone_id=${d}&hour=${h}&day_type=${dt}`
    );
    if (!res.sample_trips) {
      box.innerHTML = '<p class="muted">Not enough historical trips on this exact corridor.</p>';
      return;
    }
    const riskClass =
      res.congestion_risk === "Severe Congestion"
        ? "badge-high"
        : res.congestion_risk === "Moderate Traffic"
        ? "badge-mod"
        : "badge-low";

    const bestText =
      res.best_hour !== null && res.best_hour !== undefined
        ? `Fastest time on this route: <strong>${String(res.best_hour).padStart(2, "0")}:00</strong> (${res.best_speed_kmh} km/h).`
        : "";

    box.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center">
        <span class="muted">Based on ${formatNumber(res.sample_trips)} historical trips</span>
        <span class="badge ${riskClass}">${res.congestion_risk}</span>
      </div>
      <div class="est-metrics">
        <div class="est-box"><small>Duration</small><strong>${res.est_duration_min} min</strong></div>
        <div class="est-box"><small>Est. Fare</small><strong>$${Number(res.est_fare_usd).toFixed(2)}</strong></div>
        <div class="est-box"><small>Avg Speed</small><strong>${res.est_speed_kmh} km/h</strong></div>
      </div>
      <p class="est-tip">Avg distance: ${res.avg_distance_km} km. ${bestText}</p>
    `;
  } catch (err) {
    box.innerHTML = '<p class="muted">Could not compute route estimate.</p>';
  }
}

/* ---------- Custom Algorithm Tables ---------- */
function renderTopRoutes(data) {
  document.getElementById("topRoutesAlgo").textContent =
    `${data.algorithm} — evaluated ${data.total_corridors_evaluated} corridors`;
  const tbody = document.getElementById("topRoutesBody");
  tbody.innerHTML = "";

  if (!data.routes.length) {
    tbody.innerHTML = '<tr><td colspan="6" class="muted">No corridors match current filters.</td></tr>';
    return;
  }

  data.routes.forEach((r, idx) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${idx + 1}</td>
      <td>${r.pickup_zone} → ${r.dropoff_zone}</td>
      <td>${formatNumber(r.trip_count)}</td>
      <td>${r.avg_speed_kmh} km/h</td>
      <td>${r.avg_sec_per_km} s/km</td>
      <td>$${Number(r.avg_fare_usd).toFixed(2)}</td>
    `;
    tbody.appendChild(tr);
  });
}

function renderAnomalies(data) {
  document.getElementById("anomalyAlgo").textContent = data.algorithm;
  const strip = document.getElementById("anomalyStatsBar");
  strip.innerHTML = `
    <div class="stat-chip"><span>Sample:</span>${formatNumber(data.sample_size)}</div>
    <div class="stat-chip"><span>Median:</span>${data.median}</div>
    <div class="stat-chip"><span>IQR:</span>${data.iqr}</div>
    <div class="stat-chip"><span>Upper Fence:</span>${data.upper_fence}</div>
    <div class="stat-chip"><span>Anomalies:</span>${formatNumber(data.anomaly_count)} (${data.anomaly_rate_pct}%)</div>
  `;

  const tbody = document.getElementById("anomaliesBody");
  tbody.innerHTML = "";
  if (!data.top_anomalies.length) {
    tbody.innerHTML = '<tr><td colspan="8" class="muted">No statistical anomalies detected.</td></tr>';
    return;
  }

  data.top_anomalies.slice(0, 10).forEach((t) => {
    const tr = document.createElement("tr");
    tr.onclick = () => openTripDetail(t.trip_id);
    const badgeClass = t.anomaly_type === "high" ? "badge-high" : "badge-low";
    tr.innerHTML = `
      <td>${t.trip_id}</td>
      <td>${t.pickup_zone} → ${t.dropoff_zone}</td>
      <td>${t.period_label}</td>
      <td>${t.distance_km} km</td>
      <td>${t.avg_speed_kmh} km/h</td>
      <td>${t.sec_per_km} s/km</td>
      <td>$${Number(t.estimated_fare_usd).toFixed(2)}</td>
      <td><span class="badge ${badgeClass}">${t.anomaly_type.toUpperCase()}</span></td>
    `;
    tbody.appendChild(tr);
  });
}

/* ---------- Paginated Trip Explorer & Modals ---------- */
async function loadTripsTable() {
  const params = getFilterParams();
  params.set("page", String(state.page));
  params.set("page_size", String(state.pageSize));
  params.set("sort_by", state.sortBy);
  params.set("sort_dir", state.sortDir);

  const data = await fetchJson(`/api/trips?${params.toString()}`);
  state.totalPages = Math.max(1, data.total_pages);
  document.getElementById("pageInfo").textContent =
    `Page ${data.page} of ${state.totalPages} (${formatNumber(data.total)} trips)`;
  document.getElementById("prevPageBtn").disabled = data.page <= 1;
  document.getElementById("nextPageBtn").disabled = data.page >= state.totalPages;

  const tbody = document.getElementById("tripsTableBody");
  tbody.innerHTML = "";

  if (!data.trips.length) {
    tbody.innerHTML = '<tr><td colspan="8" class="muted">No trips match your filters.</td></tr>';
    return;
  }

  data.trips.forEach((t) => {
    const tr = document.createElement("tr");
    tr.onclick = () => openTripDetail(t.trip_id);
    tr.innerHTML = `
      <td>${t.trip_id}</td>
      <td>${t.pickup_datetime}</td>
      <td>${t.pickup_zone} → ${t.dropoff_zone}</td>
      <td>${t.passenger_count}</td>
      <td>${t.distance_km} km</td>
      <td>${(t.trip_duration_sec / 60).toFixed(1)} min</td>
      <td>${t.avg_speed_kmh} km/h</td>
      <td>$${Number(t.estimated_fare_usd).toFixed(2)}</td>
    `;
    tbody.appendChild(tr);
  });
}

async function openTripDetail(tripId) {
  const t = await fetchJson(`/api/trips/${encodeURIComponent(tripId)}`);
  document.getElementById("tripModalTitle").textContent = `Trip ${t.trip_id}`;
  document.getElementById("tripModalBody").innerHTML = `
    <div class="detail-grid">
      <div class="detail-item"><small>Vendor</small><strong>${t.vendor_name}</strong></div>
      <div class="detail-item"><small>Time Period</small><strong>${t.period_label} (${t.is_weekend ? "Weekend" : "Weekday"})</strong></div>
      <div class="detail-item"><small>Pickup</small><strong>${t.pickup_zone} (${t.pickup_borough})</strong></div>
      <div class="detail-item"><small>Dropoff</small><strong>${t.dropoff_zone} (${t.dropoff_borough})</strong></div>
      <div class="detail-item"><small>Pickup Time</small><strong>${t.pickup_datetime}</strong></div>
      <div class="detail-item"><small>Dropoff Time</small><strong>${t.dropoff_datetime}</strong></div>
      <div class="detail-item"><small>Distance / Speed</small><strong>${t.distance_km} km @ ${t.avg_speed_kmh} km/h</strong></div>
      <div class="detail-item"><small>Duration / Congestion</small><strong>${t.trip_duration_sec}s (${t.sec_per_km} s/km)</strong></div>
      <div class="detail-item"><small>Passengers / Flag</small><strong>${t.passenger_count} pax (Store &amp; Fwd: ${t.store_and_fwd_flag})</strong></div>
      <div class="detail-item"><small>Est. Fare (TLC Model)</small><strong>$${Number(t.estimated_fare_usd).toFixed(2)}</strong></div>
    </div>
  `;
  document.getElementById("tripModal").classList.remove("hidden");
}

async function openEtlReport() {
  const report = await fetchJson("/api/etl-report");
  const body = document.getElementById("etlModalBody");
  if (report.status === "no_runs") {
    body.innerHTML = '<p class="muted">No ETL runs recorded yet.</p>';
  } else {
    const reasons = report.details.exclusions_by_reason || {};
    const reasonHtml = Object.entries(reasons)
      .sort((a, b) => b[1] - a[1])
      .map(
        ([reason, count]) =>
          `<div class="reason-row"><span>${reason}</span><strong>${formatNumber(count)}</strong></div>`
      )
      .join("");

    body.innerHTML = `
      <div class="detail-grid" style="margin-bottom:1rem">
        <div class="detail-item"><small>Source File</small><strong>${report.source_file}</strong></div>
        <div class="detail-item"><small>Retention Rate</small><strong>${report.details.retention_rate_pct}%</strong></div>
        <div class="detail-item"><small>Total Raw Rows</small><strong>${formatNumber(report.total_rows)}</strong></div>
        <div class="detail-item"><small>Valid / Excluded</small><strong>${formatNumber(report.valid_rows)} / ${formatNumber(report.excluded_rows)}</strong></div>
      </div>
      <h4 style="font-size:0.88rem;margin-bottom:0.4rem">Excluded Records by Reason</h4>
      <div>${reasonHtml || '<p class="muted">Zero excluded records.</p>'}</div>
    `;
  }
  document.getElementById("etlModal").classList.remove("hidden");
}

/* ---------- Scenario Presets ---------- */
function setActivePreset(presetName) {
  document.querySelectorAll(".chip-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-preset") === presetName);
  });
}

function applyPreset(presetName) {
  clearFilterInputs();
  setActivePreset(presetName);

  if (presetName === "rush_hour") {
    document.getElementById("filterDayType").value = "weekday";
    document.getElementById("filterPeriod").value = "Evening Rush";
  } else if (presetName === "weekend_night") {
    document.getElementById("filterDayType").value = "weekend";
    document.getElementById("filterPeriod").value = "Late Night";
  } else if (presetName === "jfk") {
    document.getElementById("filterZone").value = "12";
  } else if (presetName === "midtown") {
    document.getElementById("filterZone").value = "1";
  } else if (presetName === "long_haul") {
    document.getElementById("filterMinDist").value = "10";
  }
  state.page = 1;
  refreshAll();
}

/* ---------- Refresh Orchestration ---------- */
async function refreshTopRoutes() {
  const params = getFilterParams();
  params.set("rank_by", document.getElementById("routeRankBy").value);
  params.set("k", document.getElementById("routeTopK").value);
  const data = await fetchJson(`/api/analytics/top-routes?${params.toString()}`);
  state.cachedRoutes = data.routes || [];
  renderTopRoutes(data);
  return data;
}

async function refreshAnomalies() {
  const params = getFilterParams();
  params.set("metric", document.getElementById("anomalyMetric").value);
  const data = await fetchJson(`/api/analytics/anomalies?${params.toString()}`);
  renderAnomalies(data);
}

async function refreshAll() {
  setLoading(true);
  try {
    const params = getFilterParams();
    const qs = params.toString();

    const [summaryData, hourlyData, zoneData, distData, heatmapData, compData, routesData] =
      await Promise.all([
        fetchJson(`/api/summary?${qs}`),
        fetchJson(`/api/analytics/hourly?${qs}`),
        fetchJson(`/api/analytics/zones?${qs}`),
        fetchJson(`/api/analytics/distributions?${qs}`),
        fetchJson(`/api/analytics/heatmap?${qs}`),
        fetchJson(`/api/analytics/comparisons?${qs}`),
        refreshTopRoutes(),
      ]);

    state.cachedHourly = hourlyData.hourly || [];
    state.cachedZones = zoneData.zones || [];
    state.cachedHeatmap = heatmapData.cells || [];
    state.cachedDistributions = distData;
    state.cachedComparisons = compData;

    renderSummary(summaryData);
    renderDynamicInsights(summaryData, state.cachedHourly, routesData.routes);
    renderHourlyChart(state.cachedHourly);
    renderZoneChart(state.cachedZones);
    renderDistributionChart();
    renderComparisonChart(compData);
    renderHeatmap(state.cachedHeatmap);
    renderMap(state.cachedZones, state.cachedRoutes);

    await Promise.all([refreshAnomalies(), loadTripsTable()]);
  } finally {
    setLoading(false);
  }
}

/* ---------- Events ---------- */
function bindEvents() {
  document.querySelectorAll(".chip-btn").forEach((btn) => {
    btn.addEventListener("click", () => applyPreset(btn.getAttribute("data-preset")));
  });

  document.getElementById("applyFiltersBtn").addEventListener("click", () => {
    state.page = 1;
    setActivePreset(null);
    refreshAll();
  });

  document.getElementById("resetFiltersBtn").addEventListener("click", () => {
    applyPreset("all");
  });

  document.getElementById("mapColorMode").addEventListener("change", () => {
    renderMap(state.cachedZones, state.cachedRoutes);
  });

  document.getElementById("heatmapMetric").addEventListener("change", () => {
    renderHeatmap(state.cachedHeatmap);
  });

  document.getElementById("distChartMode").addEventListener("change", renderDistributionChart);
  document.getElementById("runEstimateBtn").addEventListener("click", runRouteEstimate);

  document.getElementById("routeRankBy").addEventListener("change", refreshTopRoutes);
  document.getElementById("routeTopK").addEventListener("change", refreshTopRoutes);
  document.getElementById("anomalyMetric").addEventListener("change", refreshAnomalies);

  document.getElementById("exportCsvBtn").addEventListener("click", () => {
    const qs = getFilterParams().toString();
    window.location.href = `/api/trips/export?${qs}`;
  });

  document.getElementById("prevPageBtn").addEventListener("click", () => {
    if (state.page > 1) {
      state.page -= 1;
      loadTripsTable();
    }
  });

  document.getElementById("nextPageBtn").addEventListener("click", () => {
    if (state.page < state.totalPages) {
      state.page += 1;
      loadTripsTable();
    }
  });

  document.querySelectorAll("th.sortable").forEach((th) => {
    th.addEventListener("click", () => {
      const col = th.getAttribute("data-sort");
      if (state.sortBy === col) {
        state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
      } else {
        state.sortBy = col;
        state.sortDir = "desc";
      }
      state.page = 1;
      loadTripsTable();
    });
  });

  document.getElementById("openEtlModalBtn").addEventListener("click", openEtlReport);
  document.querySelectorAll(".modal-close").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.getElementById(btn.getAttribute("data-close")).classList.add("hidden");
    });
  });
  document.querySelectorAll(".modal").forEach((modal) => {
    modal.addEventListener("click", (e) => {
      if (e.target === modal) modal.classList.add("hidden");
    });
  });
}

/* ---------- Automatic Animated NYC Ken Burns Background Slideshow ---------- */
const bgState = {
  images: [],
  index: -1,
  activeSlot: "A",
  intervalMs: 8500,
  motions: ["kb-zoom-in", "kb-pan-right", "kb-pan-left", "kb-zoom-out", "kb-diag-ne", "kb-diag-sw"],
};

function shuffleArray(arr) {
  const copy = [...arr];
  for (let i = copy.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
}

function showBgSlide(url, motionIdx) {
  const layerA = document.getElementById("bgLayerA");
  const layerB = document.getElementById("bgLayerB");
  if (!layerA || !layerB) return;

  const incoming = bgState.activeSlot === "A" ? layerB : layerA;
  const outgoing = bgState.activeSlot === "A" ? layerA : layerB;

  const motionClass = bgState.motions[motionIdx % bgState.motions.length];
  incoming.classList.remove("active", ...bgState.motions);
  incoming.style.backgroundImage = `url("${url}")`;
  void incoming.offsetWidth;
  incoming.classList.add(motionClass, "active");
  outgoing.classList.remove("active");

  bgState.activeSlot = bgState.activeSlot === "A" ? "B" : "A";
}

function advanceBgSlide() {
  if (!bgState.images.length) return;
  const n = bgState.images.length;
  bgState.index = (bgState.index + 1) % n;
  const url = bgState.images[bgState.index];
  const nextUrl = bgState.images[(bgState.index + 1) % n];

  const preload = new Image();
  preload.onload = () => showBgSlide(url, bgState.index);
  preload.onerror = () => showBgSlide(url, bgState.index);
  preload.src = url;

  const warmNext = new Image();
  warmNext.src = nextUrl;
}

async function initBackgroundSlideshow() {
  try {
    const claritySel = document.getElementById("clarityMode");
    if (claritySel) {
      document.body.setAttribute("data-clarity", claritySel.value);
      claritySel.addEventListener("change", () => {
        document.body.setAttribute("data-clarity", claritySel.value);
      });
    }

    const data = await fetchJson("/api/bg-images");
    if (!data.images || !data.images.length) return;
    bgState.images = shuffleArray(data.images);
    advanceBgSlide();
    setInterval(advanceBgSlide, bgState.intervalMs);
  } catch (err) {
    console.warn("Background slideshow unavailable:", err);
  }
}

function applyTheme(theme) {
  document.body.setAttribute("data-theme", theme);
  localStorage.setItem("nyc_theme", theme);
  const btn = document.getElementById("themeToggleBtn");
  if (btn) {
    btn.textContent = theme === "light" ? "🌙 Dark" : "☀ Light";
  }
  // Re-render charts with updated light/dark axis & legend contrast
  if (state.cachedHourly.length) renderHourlyChart(state.cachedHourly);
  if (state.cachedZones.length) renderZoneChart(state.cachedZones);
  if (state.cachedComparisons) renderComparisonChart(state.cachedComparisons);
  if (state.cachedDistributions) renderDistributionChart();
}

function initThemeToggle() {
  const saved = localStorage.getItem("nyc_theme") || "dark";
  applyTheme(saved);
  const btn = document.getElementById("themeToggleBtn");
  if (btn) {
    btn.addEventListener("click", () => {
      const current = document.body.getAttribute("data-theme") || "dark";
      applyTheme(current === "dark" ? "light" : "dark");
    });
  }
}

window.addEventListener("DOMContentLoaded", async () => {
  initThemeToggle();
  initBackgroundSlideshow();
  initMap();
  bindEvents();
  await loadMetadata();
  await Promise.all([refreshAll(), runRouteEstimate()]);
});
