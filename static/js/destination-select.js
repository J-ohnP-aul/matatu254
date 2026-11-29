(() => {
  const search = document.getElementById('stage-search');
  const summary = document.getElementById('selected-stage-copy');
  const radios = document.querySelectorAll('input[name="destination_stage_id"]');
  if (search) {
    search.addEventListener('input', () => {
      const query = search.value.trim().toLocaleLowerCase();
      document.querySelectorAll('[data-stage-name]').forEach((row) => {
        row.hidden = !row.dataset.stageName.includes(query);
      });
    });
  }
  const confirmBtn = document.getElementById('confirm-destination-btn');
  radios.forEach((radio) => radio.addEventListener('change', () => {
    const label = radio.dataset.stageLabel || radio.closest('label')?.querySelector('strong')?.textContent;
    if (summary && label) summary.textContent = `Selected: ${label}`;
    if (confirmBtn && label) confirmBtn.textContent = `Start journey to ${label}`;
    navigator.vibrate?.(10);
  }));
})();
