(() => {
    const root = document.documentElement;
    const toggle = document.getElementById("canopy-theme-toggle");
    const popover = document.getElementById("canopy-theme-popover");
    const controls = document.querySelector("[data-appearance-controls]");
    const status = controls?.querySelector("[data-appearance-status]");
    const saveUrl = controls?.dataset.saveUrl || window.canopyAppearanceBootstrap?.save_url;
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const seasonalPalette = {
        sheet: "monsoon-blue",
        basanta: "lotus-pink",
        grishma: "mango-yellow",
        barsha: "forest",
        sharat: "mango-yellow",
        hemanta: "sunset-orange",
    };
    let preferences = {...window.canopyAppearanceState};
    let pressTimer;
    let longPressTriggered = false;
    let saveTimer;
    let saveRunning = false;
    let saveAgain = false;

    const currentSeason = () => {
        const month = new Date().getMonth();
        if (month <= 1) return "sheet";
        if (month <= 3) return "basanta";
        if (month <= 5) return "grishma";
        if (month <= 7) return "barsha";
        if (month <= 9) return "sharat";
        return "hemanta";
    };

    function applyPreferences() {
        const season = currentSeason();
        const dark = preferences.mode === "dark" || preferences.mode === "amoled" ||
            ((preferences.mode === "system" || preferences.mode === "seasonal") && media.matches);
        root.dataset.themeMode = preferences.mode;
        root.dataset.colorScheme = dark ? "dark" : "light";
        root.dataset.accent = preferences.mode === "seasonal"
            ? seasonalPalette[season]
            : preferences.accent;
        root.dataset.season = preferences.mode === "seasonal" ? season : "";
        root.dataset.dyslexiaFont = String(preferences.dyslexia_font);
        root.dataset.density = preferences.density;
        root.dataset.reduceMotion = String(preferences.reduce_motion);
        root.classList.toggle("dark", dark);
        root.classList.toggle("amoled", preferences.mode === "amoled");
        root.classList.toggle("compact-feed", preferences.density === "compact");
        root.style.setProperty("--user-font-scale", `${preferences.font_size}%`);
        window.canopyAppearanceState = {...preferences};

        document.querySelectorAll("[data-mode-choice]").forEach((button) => {
            button.setAttribute("aria-pressed", String(button.dataset.modeChoice === preferences.mode));
        });
        document.querySelectorAll("[data-accent-choice]").forEach((button) => {
            button.setAttribute("aria-pressed", String(button.dataset.accentChoice === preferences.accent));
        });
        document.querySelectorAll("[data-density-choice]").forEach((button) => {
            button.setAttribute("aria-pressed", String(button.dataset.densityChoice === preferences.density));
        });
        document.querySelectorAll("[data-font-size-control]").forEach((input) => {
            input.value = String(preferences.font_size);
        });
        document.querySelectorAll("[data-font-size-output]").forEach((output) => {
            output.textContent = `${preferences.font_size}%`;
        });
        document.querySelectorAll("[data-dyslexia-control]").forEach((input) => {
            input.checked = preferences.dyslexia_font;
        });
        document.querySelectorAll("[data-reduce-motion-control]").forEach((input) => {
            input.checked = preferences.reduce_motion;
        });
        const seasonalNote = controls?.querySelector("[data-seasonal-note]");
        const seasonLabel = controls?.querySelector("[data-season-label]");
        if (seasonalNote) seasonalNote.hidden = preferences.mode !== "seasonal";
        if (seasonLabel) {
            seasonLabel.hidden = preferences.mode !== "seasonal";
            seasonLabel.textContent = seasonLabel.dataset[season];
        }
        if (toggle) {
            toggle.setAttribute("aria-pressed", String(dark));
            toggle.setAttribute(
                "aria-label",
                dark ? toggle.dataset.labelLight : toggle.dataset.labelDark,
            );
        }
        const themeColor = document.querySelector('meta[name="theme-color"]');
        if (themeColor) {
            const accent = getComputedStyle(root).getPropertyValue("--color-accent").trim();
            if (accent) themeColor.setAttribute("content", accent);
        }
    }

    function showStatus(message, state = "saved") {
        if (!status) return;
        status.textContent = message;
        status.dataset.state = state;
    }

    function persistLocally() {
        try {
            localStorage.setItem("canopy:appearance", JSON.stringify(preferences));
            localStorage.setItem("theme", preferences.mode);
            localStorage.setItem("reduce-motion", String(preferences.reduce_motion));
            showStatus(controls?.dataset.savedDevice || "Saved on this device.");
        } catch (error) {
            console.warn("Appearance preferences could not be saved on this device.", error);
            showStatus(controls?.dataset.storageError || "Your browser could not save these preferences.", "error");
        }
    }

    async function saveToAccount() {
        if (saveRunning) {
            saveAgain = true;
            return;
        }
        saveRunning = true;
        do {
            saveAgain = false;
            const snapshot = {...preferences};
            try {
                const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content;
                const response = await fetch(saveUrl, {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        "X-CSRFToken": csrfToken || "",
                        "X-Requested-With": "XMLHttpRequest",
                    },
                    body: JSON.stringify(snapshot),
                });
                const result = await response.json();
                if (!response.ok || !result.success) {
                    throw new Error(result.error || "Your appearance settings could not be saved.");
                }
                if (!saveAgain) {
                    showStatus(controls?.dataset.syncedAccount || "Synced to your Canopy account.");
                }
            } catch (error) {
                console.error("Appearance preferences could not be synced.", error);
                showStatus(error.message || controls?.dataset.saveError || "Your appearance settings could not be saved.", "error");
                saveAgain = false;
            }
        } while (saveAgain);
        saveRunning = false;
    }

    function scheduleSave() {
        if (window.canopyAppearanceBootstrap?.authenticated !== true) {
            persistLocally();
            return;
        }
        if (!saveUrl) {
            showStatus("Account settings are unavailable right now.", "error");
            return;
        }
        window.clearTimeout(saveTimer);
        saveTimer = window.setTimeout(saveToAccount, 250);
    }

    function updatePreference(key, value) {
        preferences = {...preferences, [key]: value};
        applyPreferences();
        scheduleSave();
    }

    document.addEventListener("click", (event) => {
        const modeButton = event.target.closest("[data-mode-choice]");
        if (modeButton) {
            updatePreference("mode", modeButton.dataset.modeChoice);
            if (popover) {
                popover.hidden = true;
                toggle?.setAttribute("aria-expanded", "false");
            }
            return;
        }
        const accentButton = event.target.closest("[data-accent-choice]");
        if (accentButton) {
            updatePreference("accent", accentButton.dataset.accentChoice);
            return;
        }
        const densityButton = event.target.closest("[data-density-choice]");
        if (densityButton) updatePreference("density", densityButton.dataset.densityChoice);
    });

    document.querySelectorAll("[data-font-size-control]").forEach((input) => {
        input.addEventListener("input", () => {
            preferences = {...preferences, font_size: Number(input.value)};
            applyPreferences();
        });
        input.addEventListener("change", () => scheduleSave());
    });
    document.querySelectorAll("[data-dyslexia-control]").forEach((input) => {
        input.addEventListener("change", () => updatePreference("dyslexia_font", input.checked));
    });
    document.querySelectorAll("[data-reduce-motion-control]").forEach((input) => {
        input.addEventListener("change", () => updatePreference("reduce_motion", input.checked));
    });

    const closePopover = () => {
        if (!popover) return;
        popover.hidden = true;
        toggle?.setAttribute("aria-expanded", "false");
    };
    const openPopover = () => {
        if (!popover) return;
        popover.hidden = false;
        toggle?.setAttribute("aria-expanded", "true");
    };

    toggle?.addEventListener("pointerdown", (event) => {
        if (event.button !== undefined && event.button !== 0) return;
        longPressTriggered = false;
        window.clearTimeout(pressTimer);
        pressTimer = window.setTimeout(() => {
            longPressTriggered = true;
            openPopover();
        }, 700);
    });
    ["pointerup", "pointercancel", "pointerleave"].forEach((eventName) => {
        toggle?.addEventListener(eventName, () => window.clearTimeout(pressTimer));
    });
    toggle?.addEventListener("click", () => {
        if (longPressTriggered) {
            longPressTriggered = false;
            return;
        }
        updatePreference("mode", root.dataset.colorScheme === "dark" ? "light" : "dark");
    });
    document.addEventListener("canopy:theme-toggle", () => {
        updatePreference("mode", root.dataset.colorScheme === "dark" ? "light" : "dark");
    });
    document.addEventListener("click", (event) => {
        if (!event.target.closest(".canopy-theme-fab-wrap")) closePopover();
    });
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape") closePopover();
    });
    media.addEventListener?.("change", () => {
        if (preferences.mode === "system" || preferences.mode === "seasonal") applyPreferences();
    });

    applyPreferences();
    if (
        window.canopyAppearanceBootstrap?.authenticated === true &&
        window.canopyAppearanceBootstrap.saved !== true &&
        window.canopyAppearanceLocalOverride === true
    ) {
        scheduleSave();
    }
})();
