(() => {
    const content = document.getElementById("page-content");
    if (!content || !window.fetch || !window.DOMParser) return;

    const sectionPaths = new Set([
        "/community/",
        "/discover/",
        "/leaderboard/",
        "/challenges/",
        "/grove/",
        "/market/",
    ]);
    const cache = new Map();
    const pending = new Map();
    const cacheLifetime = 15000;
    const navLinks = [
        ".canopy-primary-nav a[href]",
        ".canopy-bottom-nav a[href]",
        ".canopy-drawer-nav a[href]",
        ".canopy-dropdown a[href]",
    ].join(", ");
    window.history.scrollRestoration = "manual";
    window.history.replaceState(
        { ...(window.history.state || {}), canopyNavigation: true, scrollY: window.scrollY },
        "",
        window.location.href,
    );

    function sectionUrl(value) {
        const url = new URL(value, window.location.href);
        return url.origin === window.location.origin && !url.hash && sectionPaths.has(url.pathname)
            ? url
            : null;
    }

    function cached(url) {
        const entry = cache.get(url.href);
        if (!entry || Date.now() - entry.savedAt > cacheLifetime) {
            cache.delete(url.href);
            return null;
        }
        return entry;
    }

    function fetchPage(url) {
        const existing = cached(url);
        if (existing) return Promise.resolve(existing);
        if (pending.has(url.href)) return pending.get(url.href);

        const request = fetch(url.href, {
            credentials: "same-origin",
            headers: { "X-Requested-With": "XMLHttpRequest" },
        }).then(async (response) => {
            const page = {
                html: await response.text(),
                finalUrl: response.url,
                ok: response.ok && response.headers.get("content-type")?.includes("text/html"),
                savedAt: Date.now(),
            };
            const finalUrl = sectionUrl(page.finalUrl);
            if (page.ok && finalUrl) cache.set(url.href, page);
            return page;
        }).finally(() => pending.delete(url.href));

        pending.set(url.href, request);
        return request;
    }

    function prefetch(link) {
        const url = sectionUrl(link.href);
        if (!url || url.href === window.location.href || cached(url)) return;
        if (navigator.connection?.saveData || navigator.connection?.effectiveType === "2g") return;
        fetchPage(url).catch(() => {});
    }

    function setActiveNavigation(path) {
        document.querySelectorAll(navLinks).forEach((link) => {
            const url = sectionUrl(link.href);
            if (!url || url.href === window.location.href) return;
            const active = url.pathname === path;
            link.classList.toggle("is-active", active);
            if (active) link.setAttribute("aria-current", "page");
            else link.removeAttribute("aria-current");
        });
        const moreMenu = document.querySelector('[data-menu-trigger="more-menu"]');
        moreMenu?.classList.toggle(
            "is-active",
            ["/discover/", "/challenges/", "/market/"].includes(path),
        );
    }

    function setLoading() {
        const label = document.body.dataset.navigationLoadingLabel || "Loading section";
        content.setAttribute("aria-busy", "true");
        content.innerHTML = `
            <section class="canopy-page-skeleton" role="status" aria-label="${label}">
                <span class="canopy-skeleton-line canopy-skeleton-title"></span>
                <span class="canopy-skeleton-line canopy-skeleton-copy"></span>
                <span class="canopy-skeleton-card"></span>
                <span class="canopy-skeleton-card"></span>
            </section>`;
    }

    function copyPageScripts(page) {
        const scripts = Array.from(page.scripts).filter((script) => {
            const source = script.getAttribute("src") || "";
            return /(?:\/app\.js|htmx\.org|alpinejs)/i.test(source);
        });

        return scripts.reduce((chain, script) => chain.then(() => {
            const url = new URL(script.src, window.location.href);
            const loaded = Array.from(document.scripts).some((item) => item.src === url.href);
            if (loaded) return undefined;

            return new Promise((resolve, reject) => {
                const copy = document.createElement("script");
                copy.src = url.href;
                copy.async = false;
                copy.onload = resolve;
                copy.onerror = () => reject(new Error(`Unable to load ${url.pathname}`));
                document.body.appendChild(copy);
            });
        }), Promise.resolve());
    }

    async function navigate(url, { push = true, scrollY = 0 } = {}) {
        const pageData = await fetchPage(url);
        const finalUrl = sectionUrl(pageData.finalUrl);
        if (!pageData.ok || !finalUrl) {
            window.location.assign(pageData.finalUrl || url.href);
            return;
        }

        const page = new DOMParser().parseFromString(pageData.html, "text/html");
        const nextContent = page.getElementById("page-content");
        if (!nextContent) {
            window.location.assign(finalUrl.href);
            return;
        }

        const swap = () => {
            content.innerHTML = nextContent.innerHTML;
            content.removeAttribute("aria-busy");
            document.title = page.title;
            setActiveNavigation(finalUrl.pathname);
        };

        if (push) {
            window.history.pushState({ canopyNavigation: true, scrollY: 0 }, "", finalUrl.href);
        } else {
            window.history.replaceState({ canopyNavigation: true, scrollY }, "", finalUrl.href);
        }

        if (
            document.startViewTransition &&
            document.documentElement.dataset.reduceMotion !== "true" &&
            !window.matchMedia("(prefers-reduced-motion: reduce)").matches
        ) {
            document.startViewTransition(swap);
        } else {
            swap();
        }

        window.scrollTo(0, scrollY);
        const heading = content.querySelector("h1, h2");
        if (heading) {
            if (!heading.hasAttribute("tabindex")) heading.setAttribute("tabindex", "-1");
            heading.focus({ preventScroll: true });
        }
        document.dispatchEvent(new CustomEvent("canopy:page-swapped", { detail: { url: finalUrl.href } }));

        copyPageScripts(page).catch(() => window.location.assign(finalUrl.href));
    }

    document.addEventListener("pointerover", (event) => {
        const link = event.target.closest(navLinks);
        if (link) prefetch(link);
    }, { passive: true });
    document.addEventListener("focusin", (event) => {
        const link = event.target.closest(navLinks);
        if (link) prefetch(link);
    });
    document.addEventListener("touchstart", (event) => {
        const link = event.target.closest(navLinks);
        if (link) prefetch(link);
    }, { passive: true });

    document.addEventListener("click", (event) => {
        const link = event.target.closest(navLinks);
        if (!link || event.defaultPrevented || event.button !== 0 ||
            event.metaKey || event.ctrlKey || event.shiftKey || event.altKey ||
            link.target || link.hasAttribute("download")) return;
        const url = sectionUrl(link.href);
        if (!url) return;

        event.preventDefault();
        window.history.replaceState(
            { ...(window.history.state || {}), canopyNavigation: true, scrollY: window.scrollY },
            "",
            window.location.href,
        );
        setLoading();
        navigate(url).catch(() => window.location.assign(url.href));
    });

    window.addEventListener("popstate", (event) => {
        const url = sectionUrl(window.location.href);
        if (!url || !event.state?.canopyNavigation) {
            window.location.reload();
            return;
        }
        setLoading();
        navigate(url, { push: false, scrollY: event.state.scrollY || 0 })
            .catch(() => window.location.reload());
    });
})();
