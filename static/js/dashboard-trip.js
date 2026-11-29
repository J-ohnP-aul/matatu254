/**
 * Dashboard trip card — live next-stop / ETA / progress for the
 * signed-in passenger's active journey. Reads the same tracking-data
 * endpoint the journey page uses; shows nothing invented when the
 * feed is unavailable.
 */
(() => {
  const live = document.getElementById('trip-live');
  if (!live) return;
  const nextStage = document.getElementById('trip-next-stage');
  const eta = document.getElementById('trip-eta');
  const fill = document.getElementById('trip-progress-fill');
  const bar = live.querySelector('.trip-card-progress');
  let controller = null;
  let failed = false;

  function durationText(minutes) {
    const m = Math.max(0, Math.round(minutes));
    return m >= 60 ? `${Math.floor(m / 60)}h ${m % 60} min` : `${m} min`;
  }

  function apply(data) {
    if (data.at_destination) {
      nextStage.textContent = data.next_stage || 'your stop';
      eta.textContent = 'You have arrived — end your journey';
    } else if (data.next_stage) {
      nextStage.textContent = data.next_stage;
      eta.textContent = data.duration_minutes === null || data.duration_minutes === undefined
        ? 'ETA unavailable · vehicle location delayed'
        : `~${durationText(data.duration_minutes)} away`;
    } else {
      nextStage.textContent = 'waiting for the vehicle…';
      eta.textContent = data.gps_stale ? 'vehicle location delayed' : '';
    }
    const progress = Math.min(100, Math.max(0, Math.round(data.progress_percent || 0)));
    if (fill) fill.style.transform = `scaleX(${progress / 100})`;
    if (bar) bar.setAttribute('aria-valuenow', String(progress));
  }

  async function poll() {
    if (document.hidden || !navigator.onLine) return;
    controller?.abort();
    controller = new AbortController();
    try {
      const response = await fetch(live.dataset.trackingUrl, {
        headers: { Accept: 'application/json' },
        cache: 'no-store',
        signal: controller.signal,
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      apply(await response.json());
      failed = false;
    } catch (error) {
      if (error.name === 'AbortError') return;
      if (!failed) {
        failed = true;
        eta.textContent = 'live updates paused — open the journey for details';
      }
    }
  }

  poll();
  const timer = window.setInterval(poll, 8000);
  document.addEventListener('visibilitychange', poll);
  window.addEventListener('pagehide', () => {
    window.clearInterval(timer);
    controller?.abort();
  }, { once: true });
})();
