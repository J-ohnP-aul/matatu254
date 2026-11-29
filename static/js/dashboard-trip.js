/**
 * Dashboard trip card — live next-stop / ETA / progress for the
 * signed-in passenger's active journey, plus the segmented stage bar
 * and the fleet bulletin. Reads the same tracking-data endpoint the
 * journey page uses and the public /trips/live/ feed; shows nothing
 * invented when feeds are unavailable.
 */
(() => {
  const live = document.getElementById('trip-live');
  const nextStage = document.getElementById('trip-next-stage');
  const eta = document.getElementById('trip-eta');
  const fill = document.getElementById('trip-progress-fill');
  const bar = live?.querySelector('.trip-card-progress');
  const segments = document.getElementById('trip-segments');
  const segLeft = document.getElementById('trip-seg-left');
  let controller = null;
  let failed = false;

  const stageTotal = Number(live?.dataset.stageTotal || 0);
  const destName = live?.dataset.stageDest || '';

  function durationText(minutes) {
    const m = Math.max(0, Math.round(minutes));
    return m >= 60 ? `${Math.floor(m / 60)}h ${m % 60} min` : `${m} min`;
  }

  function buildSegments(total) {
    if (!segments || !total) return 0;
    segments.innerHTML = '';
    const count = Math.min(Math.max(total, 2), 9);
    for (let i = 0; i < count; i += 1) {
      const seg = document.createElement('span');
      seg.className = 'stage-segment';
      segments.append(seg);
    }
    return count;
  }

  const segCount = buildSegments(stageTotal);

  function apply(data) {
    const total = stageTotal || (data.next_stage_order || 0) + 1;
    const currentIndex = data.current_stage_index ?? 0;
    const left = Math.max(0, total - currentIndex - 1);

    if (data.at_destination) {
      nextStage.textContent = data.next_stage || destName || 'your stop';
      eta.textContent = 'You have arrived — end your journey';
      if (segLeft) segLeft.textContent = 'arrived';
    } else if (data.next_stage) {
      nextStage.textContent = data.next_stage;
      eta.textContent = data.duration_minutes === null || data.duration_minutes === undefined
        ? 'ETA unavailable · vehicle location delayed'
        : `~${durationText(data.duration_minutes)} away`;
      if (segLeft) segLeft.textContent = `${left} stage${left === 1 ? '' : 's'} left`;
    } else {
      nextStage.textContent = 'waiting for the vehicle…';
      eta.textContent = data.gps_stale ? 'vehicle location delayed' : '';
      if (segLeft) segLeft.textContent = `${total} stages on route`;
    }

    const progress = Math.min(100, Math.max(0, Math.round(data.progress_percent || 0)));
    if (fill) fill.style.transform = `scaleX(${progress / 100})`;
    if (bar) bar.setAttribute('aria-valuenow', String(progress));

    // Segmented bar: fill completed stages, park the bus on the
    // current one, keep the rest faint.
    if (segments && segCount) {
      const fillUpTo = data.at_destination
        ? segCount
        : Math.min(segCount - 1, Math.round(((data.current_stage_order || 0) / Math.max(total, 1)) * segCount));
      [...segments.children].forEach((seg, i) => {
        seg.classList.toggle('is-filled', i < fillUpTo || (data.at_destination && true));
        seg.classList.toggle('is-current', !data.at_destination && i === fillUpTo);
        if (seg.classList.contains('is-current')) {
          seg.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 6a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1h1.5a1.5 1.5 0 0 1 1.5 1.5V14a2 2 0 0 1-2 2h-.5"/><path d="M4 6v10a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2V6"/><circle cx="7.5" cy="18.5" r="1.5"/><circle cx="15.5" cy="18.5" r="1.5"/></svg>';
        } else {
          seg.innerHTML = '';
        }
      });
    }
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

  // Fleet bulletin — same public feed the live map uses.
  const status = document.getElementById('traffic-status');
  const title = document.getElementById('traffic-title');
  const sub = document.getElementById('traffic-sub');
  const badge = document.getElementById('traffic-badge');
  const liveUrl = live?.dataset.liveUrl || '/trips/live/';
  if (status && badge) {
    fetch(liveUrl, { headers: { Accept: 'application/json' }, cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error('feed'))))
      .then((data) => {
        const vehicles = data.vehicles || [];
        const fresh = vehicles.filter((v) => !v.is_stale);
        const routes = new Set(vehicles.map((v) => v.route_name).filter(Boolean));
        if (fresh.length) {
          status.textContent = 'Smooth flowing';
          status.classList.add('is-good');
          title.textContent = `${fresh[0].route_name} corridor`;
          sub.textContent = `${fresh.length} vehicle${fresh.length === 1 ? '' : 's'} live · ${routes.size} route${routes.size === 1 ? '' : 's'} on the board`;
          badge.textContent = `${fresh.length} live`;
          badge.classList.add('is-good');
        } else {
          const age = vehicles.length
            ? `${Math.round(Math.min(...vehicles.map((v) => v.gps_age_seconds || 0)) / 3600)}h ago`
            : '—';
          status.textContent = 'Off peak';
          title.textContent = 'No live vehicles right now';
          sub.textContent = vehicles.length ? `Last vehicle ping ${age}` : 'Awaiting the first vehicle ping';
          badge.textContent = 'Quiet';
        }
      })
      .catch(() => {
        status.textContent = 'Fleet status';
        sub.textContent = 'Live feed unavailable';
        badge.textContent = '—';
      });
  }
})();
