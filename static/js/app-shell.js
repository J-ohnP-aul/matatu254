(() => {
  const root = document.documentElement;
  const supportsTransitions = "startViewTransition" in document;
  root.classList.add(
    supportsTransitions
      ? "has-view-transitions"
      : "has-page-transition-fallback",
  );

  // Browsers without cross-document View Transitions use one short compositor-only entrance.
  const back = sessionStorage.getItem("matatu-nav-direction") === "back";
  if (back) root.dataset.navDirection = "back";
  sessionStorage.removeItem("matatu-nav-direction");
  document.addEventListener("click", (event) => {
    const link = event.target.closest("a[data-nav-direction]");
    if (link)
      sessionStorage.setItem("matatu-nav-direction", link.dataset.navDirection);
  });

  const tabBar = document.querySelector(".bottom-tabs");
  if (tabBar) {
    let lastY = window.scrollY;
    let scheduled = false;
    window.addEventListener(
      "scroll",
      () => {
        if (scheduled) return;
        scheduled = true;
        requestAnimationFrame(() => {
          const nextY = window.scrollY;
          const movingDown = nextY > lastY && nextY > 144;
          tabBar.classList.toggle("is-hidden", movingDown);
          tabBar.classList.toggle("is-visible", !movingDown);
          lastY = nextY;
          scheduled = false;
        });
      },
      { passive: true },
    );
  }

  const offlineBanner = document.getElementById("offline-banner");
  const refreshConnectivity = () => {
    if (offlineBanner) offlineBanner.hidden = navigator.onLine;
  };
  window.addEventListener("online", refreshConnectivity);
  window.addEventListener("offline", refreshConnectivity);
  refreshConnectivity();

  let installPrompt = null;
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    installPrompt = event;
    document.querySelectorAll("[data-install-app]").forEach((button) => {
      button.hidden = false;
      button.addEventListener(
        "click",
        async () => {
          if (!installPrompt) return;
          installPrompt.prompt();
          await installPrompt.userChoice;
          installPrompt = null;
          button.hidden = true;
        },
        { once: true },
      );
    });
  });

  if ("serviceWorker" in navigator) {
    window.addEventListener(
      "load",
      () => {
        navigator.serviceWorker.register("/sw.js").catch((error) => {
          console.warn("Matatu254 offline support could not start.", error);
        });
      },
      { once: true },
    );
  }

  // Destructive-action confirmation: one shared <dialog> replaces
  // window.confirm so the PWA stays visually consistent.
  let confirmDialog = null;
  const ensureConfirmDialog = () => {
    if (confirmDialog) return confirmDialog;
    confirmDialog = document.createElement("dialog");
    confirmDialog.className = "confirm-dialog";
    confirmDialog.innerHTML =
      '<p data-confirm-body></p><div class="dialog-actions">' +
      '<button type="button" class="btn btn-outline" data-confirm-cancel>Cancel</button>' +
      '<button type="button" class="btn btn-danger" data-confirm-confirm>Confirm</button></div>';
    document.body.append(confirmDialog);
    return confirmDialog;
  };
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (form.dataset.confirmed === "true") {
        delete form.dataset.confirmed;
        const submitter = form.querySelector('button[type="submit"]');
        if (submitter) {
          submitter.classList.add("is-busy");
          submitter.setAttribute("aria-busy", "true");
        }
        return;
      }
      event.preventDefault();
      const dialog = ensureConfirmDialog();
      dialog.querySelector("[data-confirm-body]").textContent =
        form.dataset.confirm;
      dialog.querySelector("[data-confirm-cancel]").onclick = () =>
        dialog.close();
      dialog.querySelector("[data-confirm-confirm]").onclick = () => {
        form.dataset.confirmed = "true";
        dialog.close();
        form.requestSubmit();
      };
      dialog.showModal();
      dialog.querySelector("[data-confirm-confirm]").focus();
    });
  });

  // Toasts: close button on every server flash; success/info auto-dismiss.
  const dismissToast = (toast) => {
    if (toast.dataset.leaving) return;
    toast.dataset.leaving = "true";
    toast.classList.add("is-leaving");
    toast.addEventListener("transitionend", () => toast.remove(), {
      once: true,
    });
    window.setTimeout(() => toast.remove(), 400);
  };
  document.querySelectorAll(".flash-messages li").forEach((toast) => {
    const close = document.createElement("button");
    close.type = "button";
    close.className = "toast-close";
    close.setAttribute("aria-label", "Dismiss notification");
    close.innerHTML =
      '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>';
    close.addEventListener("click", () => dismissToast(toast));
    toast.append(close);
    if (!toast.classList.contains("error") && !toast.classList.contains("warning")) {
      window.setTimeout(() => dismissToast(toast), 6500);
    }
  });

  document.querySelectorAll("[data-vibrate]").forEach((control) => {
    control.addEventListener("click", () => navigator.vibrate?.(10));
  });
})();
