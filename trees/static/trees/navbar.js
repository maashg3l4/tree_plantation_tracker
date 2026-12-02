(() => {
    const closeMenus = (except = null) => {
        document.querySelectorAll('[data-menu-trigger][aria-expanded="true"]').forEach((trigger) => {
            if (trigger === except) return;
            trigger.setAttribute('aria-expanded', 'false');
            const menu = document.getElementById(trigger.getAttribute('aria-controls'));
            if (menu) menu.hidden = true;
        });
    };

    document.querySelectorAll('[data-menu-trigger]').forEach((trigger) => {
        trigger.addEventListener('click', (event) => {
            event.stopPropagation();
            const menu = document.getElementById(trigger.getAttribute('aria-controls'));
            if (!menu) return;
            const opening = trigger.getAttribute('aria-expanded') !== 'true';
            closeMenus(trigger);
            trigger.setAttribute('aria-expanded', String(opening));
            menu.hidden = !opening;
        });
    });

    document.addEventListener('click', (event) => {
        if (!event.target.closest('.canopy-menu')) closeMenus();
    });

    const drawerBackdrop = document.querySelector('[data-drawer-backdrop]');
    const drawerPanel = document.querySelector('[data-drawer-panel]');
    const drawerOpenButton = document.querySelector('[data-drawer-open]');
    const drawerCloseButton = document.querySelector('[data-drawer-close]');
    let drawerReturnFocus = null;
    let drawerPointerStart = null;

    const closeDrawer = () => {
        if (!drawerBackdrop || drawerBackdrop.hidden) return;
        drawerBackdrop.hidden = true;
        document.body.classList.remove('canopy-overlay-open');
        drawerOpenButton?.setAttribute('aria-expanded', 'false');
        drawerReturnFocus?.focus();
    };

    const openDrawer = () => {
        if (!drawerBackdrop) return;
        closeMenus();
        drawerReturnFocus = document.activeElement;
        drawerBackdrop.hidden = false;
        document.body.classList.add('canopy-overlay-open');
        drawerOpenButton?.setAttribute('aria-expanded', 'true');
        drawerPanel?.focus();
    };

    drawerOpenButton?.addEventListener('click', openDrawer);
    drawerCloseButton?.addEventListener('click', closeDrawer);
    drawerBackdrop?.addEventListener('click', (event) => {
        if (event.target === drawerBackdrop) closeDrawer();
    });
    drawerPanel?.addEventListener('pointerdown', (event) => {
        drawerPointerStart = { x: event.clientX, y: event.clientY };
    });
    drawerPanel?.addEventListener('pointerup', (event) => {
        if (!drawerPointerStart) return;
        const deltaX = event.clientX - drawerPointerStart.x;
        const deltaY = Math.abs(event.clientY - drawerPointerStart.y);
        if (deltaX > 75 && deltaY < 60) closeDrawer();
        drawerPointerStart = null;
    });

    const searchBackdrop = document.querySelector('[data-search-backdrop]');
    const searchInput = document.getElementById('canopy-search-input');
    const searchClose = document.querySelector('[data-search-close]');
    const searchResults = document.getElementById('canopy-command-results');
    const searchStatus = document.querySelector('[data-search-status]');
    const searchOpenButtons = document.querySelectorAll('[data-search-open]');
    let searchReturnFocus = null;
    let searchAbortController = null;
    let searchDebounce = null;
    let activeSuggestion = -1;

    const closeSearch = () => {
        if (!searchBackdrop || searchBackdrop.hidden) return;
        searchBackdrop.hidden = true;
        document.body.classList.remove('canopy-overlay-open');
        searchAbortController?.abort();
        searchReturnFocus?.focus();
    };

    const selectSuggestion = (index) => {
        const options = searchResults?.querySelectorAll('[role="option"]') || [];
        if (!options.length) return;
        activeSuggestion = (index + options.length) % options.length;
        options.forEach((option, optionIndex) => {
            const selected = optionIndex === activeSuggestion;
            option.setAttribute('aria-selected', String(selected));
            if (selected) searchInput?.setAttribute('aria-activedescendant', option.id);
        });
    };

    const renderSuggestions = (groups) => {
        if (!searchResults || !searchInput) return;
        searchResults.replaceChildren();
        activeSuggestion = -1;
        searchInput.removeAttribute('aria-activedescendant');
        let optionNumber = 0;

        groups.forEach((group) => {
            if (!group.items?.length) return;
            const groupElement = document.createElement('section');
            groupElement.className = 'canopy-command-group';
            const heading = document.createElement('h3');
            heading.className = 'canopy-command-group-title';
            heading.textContent = group.label;
            const optionGroup = document.createElement('div');
            optionGroup.setAttribute('role', 'group');
            optionGroup.setAttribute('aria-label', group.label);
            group.items.forEach((suggestion) => {
                const option = document.createElement(suggestion.action ? 'button' : 'a');
                option.className = 'canopy-command-option';
                option.id = `canopy-command-option-${optionNumber++}`;
                option.setAttribute('role', 'option');
                option.setAttribute('aria-selected', 'false');
                option.tabIndex = -1;
                if (suggestion.action === 'theme') {
                    option.type = 'button';
                    option.addEventListener('click', () => {
                        document.dispatchEvent(new Event('canopy:theme-toggle'));
                        closeSearch();
                    });
                } else {
                    option.href = suggestion.url;
                }
                const text = document.createElement('span');
                text.className = 'canopy-command-option-text';
                const title = document.createElement('strong');
                title.textContent = suggestion.title;
                const detail = document.createElement('small');
                detail.textContent = suggestion.detail || '';
                text.append(title, detail);
                const arrow = document.createElement('span');
                arrow.className = 'canopy-command-option-arrow';
                arrow.setAttribute('aria-hidden', 'true');
                arrow.textContent = suggestion.action ? '↗' : '→';
                option.append(text, arrow);
                optionGroup.append(option);
            });
            groupElement.append(heading, optionGroup);
            searchResults.append(groupElement);
        });
        searchInput.setAttribute('aria-expanded', String(Boolean(optionNumber)));
        if (searchStatus) {
            searchStatus.textContent = optionNumber ? '' : searchBackdrop.dataset.searchEmptyLabel;
        }
    };

    const loadSuggestions = async (query) => {
        if (!searchBackdrop || !searchResults) return;
        searchAbortController?.abort();
        searchAbortController = new AbortController();
        if (searchStatus) searchStatus.textContent = searchBackdrop.dataset.searchingLabel;
        const url = new URL(searchBackdrop.dataset.suggestionsUrl, window.location.origin);
        if (query) url.searchParams.set('q', query);
        try {
            const response = await fetch(url, {
                credentials: 'same-origin',
                headers: { Accept: 'application/json' },
                signal: searchAbortController.signal,
            });
            if (!response.ok) throw new Error('Suggestion request failed.');
            const payload = await response.json();
            renderSuggestions(payload.groups || []);
        } catch (error) {
            if (error.name === 'AbortError') return;
            console.warn('Command suggestions could not be loaded.', error);
            searchResults.replaceChildren();
            searchInput?.setAttribute('aria-expanded', 'false');
            if (searchStatus) searchStatus.textContent = searchBackdrop.dataset.searchErrorLabel;
        }
    };

    const openSearch = () => {
        if (!searchBackdrop) return;
        closeMenus();
        closeDrawer();
        searchReturnFocus = document.activeElement;
        searchBackdrop.hidden = false;
        document.body.classList.add('canopy-overlay-open');
        window.setTimeout(() => {
            searchInput?.focus();
            loadSuggestions(searchInput?.value.trim() || '');
        }, 0);
    };

    searchOpenButtons.forEach((button) => button.addEventListener('click', openSearch));
    searchClose?.addEventListener('click', closeSearch);
    searchBackdrop?.addEventListener('click', (event) => {
        if (event.target === searchBackdrop) closeSearch();
    });
    searchInput?.addEventListener('input', () => {
        window.clearTimeout(searchDebounce);
        searchDebounce = window.setTimeout(
            () => loadSuggestions(searchInput.value.trim()),
            140,
        );
    });
    searchInput?.addEventListener('keydown', (event) => {
        const options = searchResults?.querySelectorAll('[role="option"]') || [];
        if (event.key === 'ArrowDown' && options.length) {
            event.preventDefault();
            selectSuggestion(activeSuggestion + 1);
        } else if (event.key === 'ArrowUp' && options.length) {
            event.preventDefault();
            selectSuggestion(activeSuggestion < 0 ? options.length - 1 : activeSuggestion - 1);
        } else if (event.key === 'Enter' && activeSuggestion >= 0) {
            event.preventDefault();
            options[activeSuggestion].click();
        }
    });

    const postBackdrop = document.querySelector('[data-post-backdrop]');
    const postOpenButton = document.querySelector('[data-post-open]');
    const postCloseButtons = document.querySelectorAll('[data-post-close]');
    let postReturnFocus = null;

    const closePostSheet = () => {
        if (!postBackdrop || postBackdrop.hidden) return;
        postBackdrop.hidden = true;
        document.body.classList.remove('canopy-overlay-open');
        postReturnFocus?.focus();
    };
    document.addEventListener('canopy:close-post-sheet', closePostSheet);

    const openPostSheet = () => {
        if (!postBackdrop) return;
        closeMenus();
        closeDrawer();
        postReturnFocus = document.activeElement;
        postBackdrop.hidden = false;
        document.body.classList.add('canopy-overlay-open');
        postBackdrop.querySelector('a')?.focus();
    };

    postOpenButton?.addEventListener('click', openPostSheet);
    postCloseButtons.forEach((button) => button.addEventListener('click', closePostSheet));
    postBackdrop?.addEventListener('click', (event) => {
        if (event.target === postBackdrop) closePostSheet();
    });

    document.addEventListener('keydown', (event) => {
        if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
            event.preventDefault();
            openSearch();
            return;
        }

        if (event.key === 'Escape') {
            closeMenus();
            closeDrawer();
            closeSearch();
            closePostSheet();
        }

        const activeDialog = [drawerBackdrop, searchBackdrop, postBackdrop]
            .find((backdrop) => backdrop && !backdrop.hidden);
        if (event.key !== 'Tab' || !activeDialog) return;
        const focusable = [...activeDialog.querySelectorAll(
            'a[href], button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])',
        )].filter((element) => element.offsetParent !== null);
        if (!focusable.length) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first.focus();
        }
    });
})();
