(() => {
  const card = document.querySelector("[data-payment-status-url]");
  if (!card) return;

  const statusUrl = card.dataset.paymentStatusUrl;
  const statusLabel = document.querySelector("[data-payment-status-label]");
  const terminalStatuses = new Set(["success", "failed", "cancelled", "timed_out"]);

  async function refreshStatus() {
    try {
      const response = await fetch(statusUrl, { cache: "no-store", credentials: "same-origin" });
      if (!response.ok) return;
      const data = await response.json();
      if (statusLabel) statusLabel.textContent = data.status.replaceAll("_", " ");
      if (data.status === "success" && data.journey_id) {
        window.location.reload();
      } else if (terminalStatuses.has(data.status)) {
        window.location.reload();
      } else {
        window.setTimeout(refreshStatus, 3000);
      }
    } catch (_) {
      window.setTimeout(refreshStatus, 3000);
    }
  }

  refreshStatus();
})();
