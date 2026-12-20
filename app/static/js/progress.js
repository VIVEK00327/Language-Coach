/* Progress Dashboard (F8): stats, SVG trend chart, weak sounds, 30-day calendar, daily set, CSV export */
(function () {
  const langFilter = document.getElementById("progress-lang-filter");
  const daysFilter = document.getElementById("progress-days-filter");
  const profileBadge = document.getElementById("progress-profile-name");
  const exportBtn = document.getElementById("export-csv-btn");
  const refreshBtn = document.getElementById("refresh-history");

  const statTotal = document.getElementById("stat-total");
  const statAvg = document.getElementById("stat-average");
  const statBest = document.getElementById("stat-best");
  const statStreak = document.getElementById("stat-streak");

  const chartSvg = document.getElementById("score-chart");
  const chartEmpty = document.getElementById("chart-empty");
  const chartTooltip = document.getElementById("chart-tooltip");
  const chartSummary = document.getElementById("chart-summary");

  const weakList = document.getElementById("weak-sounds-list");
  const weakEmpty = document.getElementById("weak-empty");
  const calendarEl = document.getElementById("activity-calendar");
  const dailyCard = document.getElementById("daily-status-card");

  const tbody = document.getElementById("progress-tbody");
  const tableEl = document.getElementById("progress-table");
  const emptyEl = document.getElementById("progress-empty");

  function getPid() {
    return window.LanguageCoachProfile ? window.LanguageCoachProfile.getId() : 1;
  }

  function animateNumber(el, target, suffix = "") {
    if (!el) return;
    const end = Number(target) || 0;
    const start = 0;
    const t0 = performance.now();
    function step(now) {
      const p = Math.min(1, (now - t0) / 450);
      const val = Math.round(start + (end - start) * p);
      el.textContent = val + suffix;
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  function buildQuery() {
    const pid = getPid();
    const lang = langFilter ? langFilter.value : "";
    const days = daysFilter ? daysFilter.value : "";
    const q = new URLSearchParams({ profile: String(pid) });
    if (lang) q.set("language", lang);
    if (days) q.set("days", days);
    return q.toString();
  }

  function renderChart(attempts) {
    if (!chartSvg) return;
    chartSvg.innerHTML = "";
    const pts = (attempts || []).slice().reverse().slice(-30);
    if (pts.length < 2) {
      if (chartEmpty) chartEmpty.classList.remove("hidden");
      if (chartSummary) chartSummary.textContent = "";
      return;
    }
    if (chartEmpty) chartEmpty.classList.add("hidden");
    const w = 600, h = 220, pad = 28;
    const coords = pts.map((a, i) => {
      const x = pad + (i / (pts.length - 1)) * (w - pad * 2);
      const y = h - pad - ((Math.max(0, Math.min(100, a.overall_score || 0))) / 100) * (h - pad * 2);
      return { x, y, a };
    });
    const d = coords.map((c, i) => `${i === 0 ? "M" : "L"}${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", d);
    path.setAttribute("fill", "none");
    path.setAttribute("stroke", "url(#chartGrad)");
    path.setAttribute("stroke-width", "3");
    path.setAttribute("stroke-linecap", "round");

    const defs = document.createElementNS("http://www.w3.org/2000/svg", "defs");
    defs.innerHTML = `<linearGradient id="chartGrad" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="#7c3aed"/><stop offset="100%" stop-color="#06b6d4"/></linearGradient>`;
    chartSvg.appendChild(defs);
    chartSvg.appendChild(path);

    coords.forEach((c) => {
      const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
      circle.setAttribute("cx", c.x.toFixed(1));
      circle.setAttribute("cy", c.y.toFixed(1));
      circle.setAttribute("r", "4.5");
      circle.setAttribute("fill", "#ec4899");
      circle.addEventListener("mouseenter", () => {
        if (!chartTooltip) return;
        chartTooltip.textContent = `${c.a.target_text}: ${Math.round(c.a.overall_score)}%`;
        chartTooltip.classList.remove("hidden");
      });
      circle.addEventListener("mouseleave", () => {
        if (chartTooltip) chartTooltip.classList.add("hidden");
      });
      chartSvg.appendChild(circle);
    });
    if (chartSummary) chartSummary.textContent = `Last ${pts.length} attempts`;
  }

  function renderCalendar(dailyCounts) {
    if (!calendarEl) return;
    calendarEl.innerHTML = "";
    const today = new Date();
    for (let i = 29; i >= 0; i--) {
      const d = new Date(today);
      d.setDate(today.getDate() - i);
      const iso = d.toISOString().slice(0, 10);
      const cnt = (dailyCounts && dailyCounts[iso]) || 0;
      const cell = document.createElement("div");
      const level = cnt === 0 ? 0 : cnt < 3 ? 1 : cnt < 6 ? 2 : 3;
      cell.className = `cal-cell cal-lvl-${level}`;
      cell.title = `${iso}: ${cnt} attempt${cnt === 1 ? "" : "s"}`;
      calendarEl.appendChild(cell);
    }
  }

  function renderWeakSounds(weak) {
    if (!weakList) return;
    weakList.innerHTML = "";
    if (!weak || !weak.length) {
      if (weakEmpty) weakEmpty.classList.remove("hidden");
      return;
    }
    if (weakEmpty) weakEmpty.classList.add("hidden");
    const lang = (langFilter && langFilter.value) || "english";
    weak.slice(0, 6).forEach((w) => {
      const pct = Math.round((w.error_rate || 0) * 100);
      const ex = (w.examples && w.examples[0]) || "";
      const row = document.createElement("div");
      row.className = "weak-row";
      row.innerHTML = `
        <div class="weak-meta">
          <span class="weak-ipa">/${w.phoneme}/</span>
          <span class="muted-text">${w.attempts} tries${ex ? " · e.g. " + ex : ""}</span>
        </div>
        <div class="weak-bar-track"><div class="weak-bar-fill" style="width:${pct}%"></div></div>
        <a class="btn btn-ghost btn-sm" href="/practice?lang=${encodeURIComponent(lang)}&mode=weak&phoneme=${encodeURIComponent(w.phoneme)}">Practise this sound</a>
      `;
      weakList.appendChild(row);
    });
  }

  function renderTable(attempts) {
    if (!tbody || !tableEl) return;
    tbody.innerHTML = "";
    if (!attempts || !attempts.length) {
      if (emptyEl) emptyEl.classList.remove("hidden");
      tableEl.classList.add("hidden");
      return;
    }
    if (emptyEl) emptyEl.classList.add("hidden");
    tableEl.classList.remove("hidden");
    attempts.forEach((r) => {
      const s = Math.round(r.overall_score || 0);
      const bc = s >= 70 ? "badge-high" : s >= 40 ? "badge-medium" : "badge-low";
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${(r.created_at || "").slice(0, 16)}</td>
        <td>${r.language || ""}</td>
        <td><span class="mode-tag">${r.mode || "free"}</span></td>
        <td>${r.target_text || ""}</td>
        <td><span class="score-badge ${bc}">${s}%</span></td>
        <td><button type="button" class="btn btn-ghost btn-sm expand-btn">Chips</button></td>
      `;
      const detailTr = document.createElement("tr");
      detailTr.className = "detail-row hidden";
      const chips = ((r.result && r.result.words) || []).flatMap((w) => w.phonemes || []).map((p) => {
        const cls = p.status === "correct" ? "chip-correct" : "chip-wrong";
        return `<span class="phone-chip ${cls}">/${p.expected}/</span>`;
      }).join(" ");
      detailTr.innerHTML = `<td colspan="6">${chips || '<span class="muted-text">No phoneme details</span>'}</td>`;
      tr.querySelector(".expand-btn").addEventListener("click", () => detailTr.classList.toggle("hidden"));
      tbody.appendChild(tr);
      tbody.appendChild(detailTr);
    });
  }

  async function loadAll() {
    const qs = buildQuery();
    if (profileBadge && window.LanguageCoachProfile) {
      profileBadge.textContent = window.LanguageCoachProfile.getName();
    }
    if (exportBtn) exportBtn.href = `/api/attempts.csv?${qs}`;

    const lang = (langFilter && langFilter.value) || "english";
    const pid = getPid();

    const [statsRes, weakRes, progRes, dailyRes] = await Promise.all([
      fetch(`/api/stats?${qs}`),
      fetch(`/api/weak-sounds?${qs}`),
      fetch(`/api/progress?${qs}&include_result=1`),
      fetch(`/api/daily-set?profile=${pid}&language=${encodeURIComponent(lang)}`),
    ]);

    const stats = await statsRes.json();
    const weak = await weakRes.json();
    const attempts = await progRes.json();
    const daily = await dailyRes.json();

    animateNumber(statTotal, stats.attempt_count || 0);
    if (statAvg) statAvg.textContent = stats.attempt_count ? `${stats.average_score}%` : "—";
    if (statBest) statBest.textContent = stats.attempt_count ? `${stats.best_score}%` : "—";
    animateNumber(statStreak, stats.streak_days || 0, "d");

    renderChart(attempts);
    renderWeakSounds(weak);
    renderCalendar(stats.daily_counts || {});
    renderTable(attempts);

    if (dailyCard) {
      dailyCard.innerHTML = `
        <p><strong>${daily.completed || 0} / ${daily.total || 0}</strong> completed today (${lang})</p>
        <a class="btn btn-primary btn-sm" href="/practice?lang=${encodeURIComponent(lang)}&mode=daily">Open Daily Set</a>
      `;
    }
  }

  if (langFilter) langFilter.addEventListener("change", loadAll);
  if (daysFilter) daysFilter.addEventListener("change", loadAll);
  if (refreshBtn) refreshBtn.addEventListener("click", loadAll);
  window.addEventListener("lc:profile-changed", loadAll);
  loadAll();
})();
