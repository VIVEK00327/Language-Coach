/* Practice Modes controller: Free, Daily Set, Weak-Sound Drill, Minimal Pairs, Sentences (F9) */
(function () {
  const modeTabs = document.querySelectorAll(".mode-tab");
  const subpanel = document.getElementById("mode-subpanel");
  const wordListPanel = document.getElementById("word-list-panel");
  const wordSel = document.getElementById("word");
  const langSel = document.getElementById("language");
  const targetDisplay = document.getElementById("target-display");
  const targetHint = document.getElementById("target-hint");

  if (!modeTabs.length || !langSel || !wordSel) return;

  window.LanguageCoachMode = "free";

  function getProfileId() {
    return window.LanguageCoachProfile ? window.LanguageCoachProfile.getId() : 1;
  }

  function selectTargetText(text, hint) {
    // Sync hidden select & visible target display
    let opt = Array.from(wordSel.options).find((o) => o.value === text);
    if (!opt) {
      opt = document.createElement("option");
      opt.value = text;
      opt.textContent = text;
      wordSel.appendChild(opt);
    }
    wordSel.value = text;
    wordSel.dispatchEvent(new Event("change"));
    if (targetDisplay) targetDisplay.textContent = text;
    if (targetHint && hint !== undefined) {
      targetHint.textContent = hint;
      targetHint.classList.toggle("hidden", !hint);
    }
  }

  function renderModeItems(items, onPick) {
    if (!wordListPanel) return;
    wordListPanel.innerHTML = "";
    if (!items.length) {
      const li = document.createElement("li");
      li.className = "word-list-empty";
      li.textContent = "No items available for this mode yet.";
      wordListPanel.appendChild(li);
      return;
    }
    items.forEach((it, idx) => {
      const li = document.createElement("li");
      li.className = "word-item" + (idx === 0 ? " active" : "");
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", idx === 0 ? "true" : "false");
      li.tabIndex = 0;
      const label = it.label || it.text;
      const badge = it.done ? "✓ " : "";
      li.textContent = badge + label;
      li.addEventListener("click", () => {
        wordListPanel.querySelectorAll(".word-item").forEach((el) => {
          el.classList.remove("active");
          el.setAttribute("aria-selected", "false");
        });
        li.classList.add("active");
        li.setAttribute("aria-selected", "true");
        onPick(it);
      });
      wordListPanel.appendChild(li);
    });
    onPick(items[0]);
  }

  async function activateMode(mode) {
    window.LanguageCoachMode = mode;
    modeTabs.forEach((t) => {
      const active = t.dataset.mode === mode;
      t.classList.toggle("active", active);
      t.setAttribute("aria-selected", active ? "true" : "false");
    });

    const lang = langSel.value;
    const pid = getProfileId();

    if (mode === "free") {
      if (subpanel) subpanel.classList.add("hidden");
      langSel.dispatchEvent(new Event("change"));
      return;
    }

    if (mode === "daily") {
      const res = await fetch(`/api/daily-set?profile=${pid}&language=${encodeURIComponent(lang)}`);
      const data = await res.json();
      if (subpanel) {
        subpanel.classList.remove("hidden");
        const doneMsg = data.completed >= data.total && data.total > 0
          ? "Daily set complete!"
          : `Daily progress: ${data.completed}/${data.total}`;
        subpanel.innerHTML = `<span class="mode-badge">${doneMsg}</span>`;
      }
      renderModeItems(data.items || [], (it) => selectTargetText(it.text, it.transliteration || it.ipa || ""));
      return;
    }

    if (mode === "weak") {
      const res = await fetch(`/api/weak-sounds?profile=${pid}&language=${encodeURIComponent(lang)}`);
      const weak = await res.json();
      const urlPhoneme = new URLSearchParams(window.location.search).get("phoneme");
      if (subpanel) {
        subpanel.classList.remove("hidden");
        if (!weak.length && !urlPhoneme) {
          subpanel.innerHTML = `<span class="muted-text">Record at least 5 attempts per sound to unlock weak-sound drill.</span>`;
          renderModeItems([], () => {});
          return;
        }
        const chips = weak.slice(0, 6).map((w) =>
          `<button type="button" class="weak-pill" data-ph="${w.phoneme}">/${w.phoneme}/ (${Math.round(w.error_rate * 100)}%)</button>`
        ).join("");
        subpanel.innerHTML = `<div class="weak-pill-row">${chips}</div>`;
        subpanel.querySelectorAll(".weak-pill").forEach((btn) => {
          btn.addEventListener("click", () => loadWeakWords(btn.dataset.ph));
        });
      }
      const initialPh = urlPhoneme || (weak[0] && weak[0].phoneme);
      if (initialPh) await loadWeakWords(initialPh);
      return;
    }

    if (mode === "pairs") {
      const res = await fetch(`/api/minimal-pairs/${encodeURIComponent(lang)}`);
      const data = await res.json();
      const pairs = (data.pairs || []).map((p) => ({
        text: p.word_a,
        word_b: p.word_b,
        contrast: p.contrast,
        label: `${p.word_a} ↔ ${p.word_b} (${p.contrast})`,
      }));
      if (subpanel) {
        subpanel.classList.remove("hidden");
        subpanel.innerHTML = `<span class="muted-text">Listen to both words, then record the target word shown.</span>`;
      }
      renderModeItems(pairs, (it) => {
        selectTargetText(it.text, `Contrast ${it.contrast} (vs "${it.word_b}")`);
      });
      return;
    }

    if (mode === "sentence") {
      if (subpanel) {
        subpanel.classList.remove("hidden");
        subpanel.innerHTML = `<span class="muted-text">Multi-word sentences scored per word.</span>`;
      }
      const res = await fetch(`/api/content/${encodeURIComponent(lang)}`);
      const data = await res.json();
      const all = [];
      const lvls = data.levels || {};
      ["beginner", "intermediate", "advanced"].forEach((l) => {
        (lvls[l] || []).forEach((it) => {
          if ((it.text || "").trim().split(/\s+/).length > 1) all.push(it);
        });
      });
      renderModeItems(all, (it) => selectTargetText(it.text, it.transliteration || it.ipa || ""));
    }
  }

  async function loadWeakWords(phoneme) {
    const lang = langSel.value;
    const res = await fetch(`/api/weak-drill?language=${encodeURIComponent(lang)}&phoneme=${encodeURIComponent(phoneme)}`);
    const data = await res.json();
    renderModeItems(data.items || [], (it) => selectTargetText(it.text, `Target sound: /${phoneme}/`));
  }

  modeTabs.forEach((t) => {
    t.addEventListener("click", () => activateMode(t.dataset.mode));
  });

  window.addEventListener("lc:profile-changed", () => {
    if (window.LanguageCoachMode !== "free") activateMode(window.LanguageCoachMode);
  });

  const params = new URLSearchParams(window.location.search);
  const urlMode = params.get("mode");
  if (urlMode && ["daily", "weak", "pairs", "sentence"].includes(urlMode)) {
    setTimeout(() => activateMode(urlMode), 150);
  }
})();
