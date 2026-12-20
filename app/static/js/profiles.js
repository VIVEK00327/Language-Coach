/* Profile selector & localStorage persistence (F8) */
(function () {
  const STORAGE_KEY = "lc-profile-id";
  const selectEl = document.getElementById("profile-select");
  const newBtn = document.getElementById("new-profile-btn");
  const modal = document.getElementById("profile-modal");
  const form = document.getElementById("profile-form");
  const input = document.getElementById("profile-name-input");
  const errEl = document.getElementById("profile-modal-error");
  const cancelBtn = document.getElementById("profile-cancel-btn");

  let profiles = [];

  function getActiveProfileId() {
    const saved = localStorage.getItem(STORAGE_KEY);
    return saved ? parseInt(saved, 10) : 1;
  }

  function getActiveProfileName() {
    const id = getActiveProfileId();
    const found = profiles.find((p) => p.id === id);
    return found ? found.name : "Guest";
  }

  function setActiveProfileId(id) {
    localStorage.setItem(STORAGE_KEY, String(id));
    if (selectEl) selectEl.value = String(id);
    window.dispatchEvent(new CustomEvent("lc:profile-changed", {
      detail: { id: Number(id), name: getActiveProfileName() }
    }));
  }

  async function loadProfiles() {
    if (!selectEl) return;
    try {
      const res = await fetch("/api/profiles");
      profiles = await res.json();
      selectEl.innerHTML = "";
      profiles.forEach((p) => {
        const opt = document.createElement("option");
        opt.value = String(p.id);
        opt.textContent = p.name;
        selectEl.appendChild(opt);
      });
      const current = getActiveProfileId();
      const valid = profiles.some((p) => p.id === current);
      const chosen = valid ? current : (profiles[0] ? profiles[0].id : 1);
      setActiveProfileId(chosen);
    } catch (_) {}
  }

  if (selectEl) {
    selectEl.addEventListener("change", () => setActiveProfileId(selectEl.value));
  }

  if (newBtn && modal) {
    newBtn.addEventListener("click", () => {
      if (errEl) errEl.textContent = "";
      if (input) input.value = "";
      modal.classList.remove("hidden");
      if (input) input.focus();
    });
  }

  if (cancelBtn && modal) {
    cancelBtn.addEventListener("click", () => modal.classList.add("hidden"));
  }

  if (form) {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!input) return;
      const name = input.value.trim();
      if (!name) return;
      try {
        const res = await fetch("/api/profiles", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name }),
        });
        const data = await res.json();
        if (!res.ok) {
          if (errEl) errEl.textContent = data.error || "Could not create profile.";
          return;
        }
        modal.classList.add("hidden");
        await loadProfiles();
        setActiveProfileId(data.id);
      } catch (_) {
        if (errEl) errEl.textContent = "Network error.";
      }
    });
  }

  window.LanguageCoachProfile = {
    getId: getActiveProfileId,
    getName: getActiveProfileName,
  };

  loadProfiles();
})();
