document.addEventListener("DOMContentLoaded", () => {
  document.addEventListener("click", (event) => {
    const button = event.target.closest("button, .primary-action, .secondary-action");
    if (button && !button.disabled) {
      button.classList.remove("tap-feedback");
      void button.offsetWidth;
      button.classList.add("tap-feedback");
    }
  });

  const cards = document.querySelectorAll(
    ".tree-card, .profile-post-tile, .discover-person, .landing-impact > div, .audience-card, .landing-feature, .landing-join",
  );
  if ("IntersectionObserver" in window && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    cards.forEach((card) => card.classList.add("reveal-pending"));
    const observer = new IntersectionObserver(
      (entries) => entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }
      }),
      { threshold: 0.08 },
    );
    cards.forEach((card) => observer.observe(card));
  } else {
    cards.forEach((card) => card.classList.add("is-visible"));
  }

  let deferredPrompt;
  const prompt = document.getElementById("install-app-prompt");
  const installButton = document.getElementById("install-app-button");
  const dismissButton = document.getElementById("dismiss-install-button");
  const footerInstallButton = document.querySelector("[data-install-app]");
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    deferredPrompt = event;
    if (footerInstallButton) footerInstallButton.disabled = false;
    if (prompt && localStorage.getItem("install-prompt-dismissed") !== "true") {
      prompt.hidden = false;
    }
  });
  installButton?.addEventListener("click", async () => {
    if (!deferredPrompt) return;
    deferredPrompt.prompt();
    await deferredPrompt.userChoice;
    deferredPrompt = null;
    prompt.hidden = true;
    if (footerInstallButton) footerInstallButton.disabled = true;
  });
  footerInstallButton?.addEventListener("click", async () => {
    if (!deferredPrompt) return;
    deferredPrompt.prompt();
    await deferredPrompt.userChoice;
    deferredPrompt = null;
    footerInstallButton.disabled = true;
    if (prompt) prompt.hidden = true;
  });
  window.addEventListener("appinstalled", () => {
    deferredPrompt = null;
    if (footerInstallButton) {
      footerInstallButton.disabled = true;
      footerInstallButton.querySelector("span").textContent = "App installed";
    }
  });
  dismissButton?.addEventListener("click", () => {
    prompt.hidden = true;
    localStorage.setItem("install-prompt-dismissed", "true");
  });

  document.querySelectorAll("[data-follow-url]").forEach((button) => {
    button.addEventListener("click", async () => {
      if (button.disabled) return;
      const csrfCookie = document.cookie.split("; ").find((item) => item.startsWith("csrftoken="));
      const csrf = csrfCookie?.split("=")[1] || document.querySelector('meta[name="csrf-token"]')?.content;
      const previousFollowing = button.dataset.following === "true";
      const nextFollowing = !previousFollowing;
      const followerCount = document.getElementById("follower-count");
      const viewerFollowingCount = document.querySelector("[data-viewer-following-count]");
      const previousFollowerCount = followerCount ? Number(followerCount.textContent) : null;
      const previousViewerFollowingCount = viewerFollowingCount
        ? Number(viewerFollowingCount.textContent)
        : null;
      const updateState = (following, followers, viewerFollowing) => {
        button.dataset.following = String(following);
        button.setAttribute("aria-pressed", String(following));
        button.classList.toggle("is-following", following);
        button.textContent = `${following ? button.dataset.followingLabel : button.dataset.followLabel}${following ? " ✓" : ""}`;
        if (followerCount && followers !== null) followerCount.textContent = String(followers);
        if (viewerFollowingCount && viewerFollowing !== null) {
          viewerFollowingCount.textContent = String(viewerFollowing);
        }
      };

      updateState(
        nextFollowing,
        previousFollowerCount === null
          ? null
          : Math.max(0, previousFollowerCount + (nextFollowing ? 1 : -1)),
        previousViewerFollowingCount === null
          ? null
          : Math.max(0, previousViewerFollowingCount + (nextFollowing ? 1 : -1)),
      );
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
      button.classList.add("is-loading");
      try {
        const response = await fetch(button.dataset.followUrl, {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "X-CSRFToken": csrf || "",
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
          },
          body: new URLSearchParams({ following: String(nextFollowing) }),
        });
        const contentType = response.headers.get("content-type") || "";
        if (!contentType.includes("application/json")) {
          throw new Error(button.dataset.followError);
        }
        const result = await response.json();
        if (response.status === 401 && result.login_required) {
          updateState(previousFollowing, previousFollowerCount, previousViewerFollowingCount);
          document.getElementById("follow-login-sheet")?.showModal();
          return;
        }
        if (!response.ok || !result.success) {
          throw new Error(result.error || button.dataset.followError);
        }
        updateState(result.following, result.follower_count, result.following_count);
        showCommunityToast(
          result.following
            ? button.dataset.followSuccess
            : button.dataset.unfollowSuccess,
        );
      } catch (error) {
        updateState(previousFollowing, previousFollowerCount, previousViewerFollowingCount);
        showCommunityToast(error.message || button.dataset.followError);
      } finally {
        button.disabled = false;
        button.setAttribute("aria-busy", "false");
        button.classList.remove("is-loading");
      }
    });
  });

  const loginSheet = document.getElementById("follow-login-sheet");
  document.querySelector("[data-login-sheet-open]")?.addEventListener("click", () => {
    loginSheet?.showModal();
  });
  loginSheet?.querySelector("[data-login-sheet-close]")?.addEventListener("click", () => {
    loginSheet.close();
  });
  loginSheet?.addEventListener("click", (event) => {
    if (event.target === loginSheet) loginSheet.close();
  });

  document.querySelectorAll(".tree-card, .discover-person").forEach((card) => {
    card.addEventListener("touchstart", () => card.classList.add("is-touching"), { passive: true });
    ["touchend", "touchcancel"].forEach((name) => card.addEventListener(name, () => card.classList.remove("is-touching"), { passive: true }));
  });
});

function showCommunityToast(message) {
  let toast = document.getElementById("community-toast");
  if (!toast) {
    toast = document.createElement("div");
    toast.id = "community-toast";
    toast.className = "community-toast";
    toast.setAttribute("role", "status");
    toast.setAttribute("aria-live", "polite");
    document.body.append(toast);
  }
  toast.textContent = message;
  toast.classList.add("is-visible");
  window.clearTimeout(toast.hideTimer);
  toast.hideTimer = window.setTimeout(() => toast.classList.remove("is-visible"), 2600);
}
