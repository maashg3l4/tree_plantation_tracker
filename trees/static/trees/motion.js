(() => {
    const root = document.documentElement;
    const staggerStep = Number.parseFloat(
        window.getComputedStyle(root).getPropertyValue("--motion-stagger"),
    ) || 60;
    const reducedMotion = () => (
        root.dataset.reduceMotion === "true" ||
        window.matchMedia("(prefers-reduced-motion: reduce)").matches
    );

    function revealVisibleItems(scope = document) {
        const items = scope.querySelectorAll(
            ".tree-card, .challenge-card, .discover-person, .profile-post-tile, " +
            ".challenge-history article, .species-carousel-item, .landing-impact > div, " +
            ".audience-card, .landing-feature, .landing-join",
        );
        if (reducedMotion() || !("IntersectionObserver" in window)) return;

        const observer = new IntersectionObserver((entries, currentObserver) => {
            entries.forEach((entry) => {
                if (!entry.isIntersecting) return;
                entry.target.classList.add("is-motion-visible");
                currentObserver.unobserve(entry.target);
            });
        }, { threshold: 0.08, rootMargin: "0px 0px 40px" });

        items.forEach((item, index) => {
            if (item.dataset.motionReady) return;
            item.dataset.motionReady = "true";
            item.dataset.motionReveal = "";
            item.style.setProperty(
                "--motion-delay",
                `${Math.min(index, 7) * staggerStep}ms`,
            );
            observer.observe(item);
        });
    }

    function initTabPill(scope = document) {
        scope.querySelectorAll(".discover-tabs").forEach((tabs) => {
            const links = [...tabs.querySelectorAll("a")];
            const activeIndex = links.findIndex((link) => (
                link.classList.contains("is-active") || link.getAttribute("aria-current") === "page"
            ));
            tabs.style.setProperty("--tab-index", String(Math.max(activeIndex, 0)));
            links.forEach((link, index) => {
                link.addEventListener("click", () => {
                    tabs.style.setProperty("--tab-index", String(index));
                    links.forEach((item) => {
                        item.classList.toggle("is-active", item === link);
                        if (item === link) item.setAttribute("aria-current", "page");
                        else item.removeAttribute("aria-current");
                    });
                });
            });
        });
    }

    function applyTreeColor() {
        const image = document.querySelector("[data-dynamic-tree-color]");
        if (!image) return;
        const sample = () => {
            if (!image.naturalWidth) return;
            try {
                const canvas = document.createElement("canvas");
                canvas.width = 1;
                canvas.height = 1;
                const context = canvas.getContext("2d", { willReadFrequently: true });
                if (!context) return;
                context.drawImage(image, 0, 0, 1, 1);
                const [red, green, blue] = context.getImageData(0, 0, 1, 1).data;
                document.querySelector(".tree-detail-page")?.style.setProperty(
                    "--tree-accent",
                    `rgb(${red} ${green} ${blue})`,
                );
            } catch (error) {
                // Cross-origin storage images may not allow canvas sampling.
                console.info("Tree image color sampling is unavailable.", error);
            }
        };
        if (image.complete) sample();
        else image.addEventListener("load", sample, { once: true });
    }

    let activeSheet = null;
    let sheetReturnFocus = null;

    function openSheet(backdrop) {
        if (!backdrop) return;
        if (activeSheet && activeSheet !== backdrop) closeSheet(activeSheet);
        activeSheet = backdrop;
        sheetReturnFocus = document.activeElement;
        sheetReturnFocus?.setAttribute?.("aria-expanded", "true");
        backdrop.hidden = false;
        document.body.classList.add("canopy-overlay-open");
        backdrop.querySelector("[data-motion-sheet-close], [data-post-close], a, button")?.focus();
    }

    function closeSheet(backdrop = activeSheet) {
        if (!backdrop) return;
        backdrop.hidden = true;
        activeSheet = null;
        document.body.classList.remove("canopy-overlay-open");
        sheetReturnFocus?.setAttribute?.("aria-expanded", "false");
        sheetReturnFocus?.focus();
        sheetReturnFocus = null;
    }

    document.addEventListener("click", (event) => {
        const openButton = event.target.closest("[data-motion-sheet-open]");
        if (openButton) {
            openSheet(document.getElementById(openButton.dataset.motionSheetOpen));
            return;
        }
        const closeButton = event.target.closest("[data-motion-sheet-close]");
        if (closeButton) {
            closeSheet(closeButton.closest(".canopy-motion-backdrop"));
            return;
        }
        if (activeSheet && event.target === activeSheet) closeSheet(activeSheet);

        const shareButton = event.target.closest("[data-share-open]");
        if (shareButton) {
            const shareSheet = document.getElementById("canopy-share-sheet");
            if (shareSheet) {
                shareSheet.querySelector("[data-share-copy]").dataset.shareUrl = shareButton.dataset.shareUrl;
                shareSheet.querySelector("[data-share-native]").dataset.shareUrl = shareButton.dataset.shareUrl;
                openSheet(shareSheet);
            }
        }
    });

    document.addEventListener("click", async (event) => {
        const copyButton = event.target.closest("[data-share-copy]");
        const nativeButton = event.target.closest("[data-share-native]");
        const button = copyButton || nativeButton;
        if (!button) return;
        const url = button.dataset.shareUrl || window.location.href;
        try {
            if (nativeButton && navigator.share) {
                await navigator.share({ title: document.title, url });
            } else {
                if (navigator.clipboard?.writeText) {
                    await navigator.clipboard.writeText(url);
                } else {
                    const input = document.createElement("textarea");
                    input.value = url;
                    input.setAttribute("readonly", "");
                    input.style.position = "fixed";
                    input.style.opacity = "0";
                    document.body.append(input);
                    input.select();
                    const copied = document.execCommand("copy");
                    input.remove();
                    if (!copied) throw new Error("Copy failed");
                }
                button.textContent = button.dataset.copiedLabel;
            }
        } catch (error) {
            if (error.name !== "AbortError") console.warn("Canopy could not share this page.", error);
        }
    });

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && activeSheet) closeSheet(activeSheet);
        if (event.key !== "Tab" || !activeSheet) return;
        const focusable = [...activeSheet.querySelectorAll(
            'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])',
        )].filter((element) => element.offsetParent !== null);
        if (!focusable.length) return;
        if (event.shiftKey && document.activeElement === focusable[0]) {
            event.preventDefault();
            focusable[focusable.length - 1].focus();
        } else if (!event.shiftKey && document.activeElement === focusable[focusable.length - 1]) {
            event.preventDefault();
            focusable[0].focus();
        }
    });

    let dragStartY = null;
    document.addEventListener("pointerdown", (event) => {
        if (!event.target.closest("[data-sheet-handle]")) return;
        dragStartY = event.clientY;
    });
    document.addEventListener("pointerup", (event) => {
        if (dragStartY === null) return;
        const draggedDown = event.clientY - dragStartY;
        dragStartY = null;
        if (draggedDown > 70) {
            const postBackdrop = document.querySelector("[data-post-backdrop]:not([hidden])");
            const backdrop = event.target.closest(".canopy-post-backdrop, .canopy-motion-backdrop")
                || activeSheet || postBackdrop;
            if (backdrop === postBackdrop) {
                document.dispatchEvent(new CustomEvent("canopy:close-post-sheet"));
            } else {
                closeSheet(backdrop);
            }
        }
    });
    document.addEventListener("pointercancel", () => { dragStartY = null; });

    document.addEventListener("submit", (event) => {
        const form = event.target.closest("[data-growing-form]");
        if (!form || !form.reportValidity()) return;
        form.classList.add("is-growing");
    });

    const initialize = (scope = document) => {
        revealVisibleItems(scope);
        initTabPill(scope);
        applyTreeColor();
    };
    initialize();
    document.addEventListener("canopy:page-swapped", () => initialize(document.getElementById("page-content") || document));
})();
