const selectPending = document.getElementById('pick');
function updateSelectionSummary() {
  const count = document.querySelectorAll('input[name=files]:checked').length;
  const summary = document.getElementById('selection-summary');
  if (summary) summary.textContent = count
    ? `${count} video${count === 1 ? '' : 's'} selected · settings above apply to this selection.`
    : 'Select videos to process. Audio and previews are set per file.';
  const button = document.getElementById('process');
  if (button) {
    button.textContent = count ? `Process selected (${count})` : 'Process selected';
    const provider = document.getElementById('provider');
    button.disabled = !count || provider?.selectedOptions[0].dataset.ready !== 'yes';
  }
}
document.querySelectorAll('input[name=files]').forEach(input =>
  input.addEventListener('change', updateSelectionSummary));
const computeStatus = document.getElementById('compute-status');
if (computeStatus) {
  const refreshCompute = async () => {
    try {
      const response = await fetch('/compute', {cache: 'no-store'});
      if (!response.ok || response.redirected) return;
      const state = await response.json();
      const badge = computeStatus.querySelector('[data-compute-backend]');
      badge.textContent = state.backend === 'cuda' ? 'CUDA · GPU transcription' : 'CPU transcription';
      badge.className = 'status ' + (state.backend === 'cuda' ? 'ok' : 'warn');
      computeStatus.querySelector('[data-compute-detail]').textContent =
        state.device || state.detail;
      computeStatus.querySelector('[data-compute-detail]').title = state.detail;
    } catch (_) { /* Keep the last known status during a temporary disconnect. */ }
  };
  refreshCompute();
  setInterval(refreshCompute, 5000);
}
if (selectPending) {
  selectPending.addEventListener('change', () => {
    const mode = document.getElementById('mode').value;
    for (const input of document.querySelectorAll('input[name=files]')) {
      input.checked = selectPending.checked && input.getAttribute(`data-${mode}`) === 'pending';
    }
    updateSelectionSummary();
  });
  document.getElementById('mode').addEventListener('change', () => {
    if (selectPending.checked) selectPending.dispatchEvent(new Event('change'));
  });
}
if (document.querySelector('[data-device-pending]')) {
  setTimeout(() => location.reload(), 3000);
}
const jobRows = new Map([...document.querySelectorAll('[data-job]')]
  .map(row => [row.dataset.job, row]));

function showProgress(container, snapshot) {
  if (!snapshot?.stages) return;
  container.replaceChildren();
  for (const key of ['ocr', 'transcribe', 'align', 'recovery', 'annotate', 'validate', 'enrich', 'render']) {
    const stage = snapshot.stages[key];
    if (!stage) continue;
    const row = document.createElement('div');
    row.className = 'progress-stage';
    const label = document.createElement('span');
    label.textContent = stage.label;
    const state = document.createElement('span');
    state.className = 'muted';
    state.textContent = stage.status === 'running'
      ? stage.percent > 0
        ? `${Math.round(stage.percent)}% · ${stage.detail}`
        : stage.label === 'Japanese transcription'
          ? 'Processing first audio chunk · waiting for decoder progress'
          : stage.detail || 'Processing…'
      : stage.reused ? 'Reused saved result' : stage.status;
    row.append(label, state);
    if (stage.status === 'running' || stage.status === 'completed') {
      const bar = document.createElement('progress');
      bar.max = 100;
      if (stage.percent > 0 || stage.status === 'completed') bar.value = stage.percent;
      else bar.removeAttribute('value');
      row.append(bar);
    }
    container.append(row);
  }
  const resources = document.createElement('p');
  resources.className = 'muted';
  const elapsed = Math.floor(snapshot.elapsed_seconds || 0);
  resources.textContent = `${Math.floor(elapsed / 60)}m ${elapsed % 60}s · CPU ${snapshot.cpu_percent || 0}% · ${Math.round((snapshot.memory_bytes || 0) / 1048576)} MiB`;
  container.append(resources);
}
if (jobRows.size) {
  const pollJobs = async () => {
    try {
      const response = await fetch('/jobs', {cache: 'no-store'});
      if (!response.ok || response.redirected) return;
      for (const job of (await response.json()).jobs) {
        const row = jobRows.get(job.id);
        if (!row) continue;
        const status = row.querySelector('[data-status]');
        const wasActive = ['queued', 'running'].includes(status.textContent.trim());
        status.textContent = job.status.replaceAll('_', ' ');
        const progress = row.querySelector('[data-progress]');
        if (['queued', 'running'].includes(job.status)) showProgress(progress, job.progress);
        else progress.replaceChildren();
        if (wasActive && !['queued', 'running'].includes(job.status)) {
          const cell = row.lastElementChild;
          cell.replaceChildren();
          const params = new URLSearchParams({source: job.source, mode: job.mode});
          if (job.status !== 'interrupted') {
            const stats = document.createElement('a');
            stats.href = '/stats?' + params;
            stats.textContent = 'Stats';
            cell.append(stats);
          }
          if (['completed', 'completed_with_warnings', 'partial'].includes(job.status)) {
            const video = document.createElement('a');
            video.href = '/artifact?' + params;
            video.textContent = 'MP4';
            cell.append(video);
          }
          if (['failed', 'interrupted', 'partial', 'completed_with_warnings'].includes(job.status)) {
            const retry = document.createElement('form');
            retry.method = 'post';
            retry.action = '/retry/' + job.id;
            retry.className = 'inline';
            const csrf = document.createElement('input');
            csrf.type = 'hidden';
            csrf.name = 'csrf';
            csrf.value = document.querySelector('input[name=csrf]').value;
            const button = document.createElement('button');
            button.className = 'link';
            button.textContent = 'Retry';
            retry.append(csrf, button);
            cell.append(retry);
          }
          if (job.detail) {
            const detail = document.createElement('p');
            detail.className = 'muted';
            detail.textContent = job.detail;
            cell.append(detail);
          }
        }
      }
    } catch (error) {
      // Retry the status request after a temporary connection failure.
    }
  };
  pollJobs();
  setInterval(pollJobs, 1000);
}

const provider = document.getElementById('provider');
if (provider) {
  const updateProvider = () => {
    for (const label of document.querySelectorAll('[data-model-provider]')) {
      const active = label.dataset.modelProvider === provider.value;
      label.hidden = !active;
      label.querySelector('select').disabled = !active;
    }
    for (const config of document.querySelectorAll('[data-provider-config]')) {
      config.hidden = config.dataset.providerConfig !== provider.value;
    }
    updateSelectionSummary();
  };
  provider.addEventListener('change', updateProvider);
  updateProvider();
}

const regionHelp = document.getElementById('region-help');
if (regionHelp) {
  regionHelp.addEventListener('click', () => {
    const instructions = document.getElementById('region-instructions');
    instructions.hidden = !instructions.hidden;
    regionHelp.setAttribute('aria-expanded', String(!instructions.hidden));
  });
}
const library = document.getElementById('batch');
if (library) {
  const framesDialog = document.getElementById('frames-dialog');
  const videoDialog = document.getElementById('video-dialog');
  const regionInput = document.getElementById('subtitle-region');
  const player = document.getElementById('preview-player');
  const toggle = document.getElementById('play-toggle');
  const slider = document.getElementById('play-position');
  const playTime = document.getElementById('play-time');
  const playStatus = document.getElementById('video-preview-status');
  let source, track, offset, duration, scrubbing, resumeAfterScrub;
  let frameRequest;

  const timestamp = time => `${Math.floor(time / 60)}:${String(Math.floor(time % 60)).padStart(2, '0')}`;

  function updateTime(time) {
    playTime.textContent = `${timestamp(time)} / ${timestamp(duration)}`;
  }

  function previewRegion() {
    const values = regionInput.value.trim().split(/\s+/).map(Number);
    const [left, top, right, bottom] = values;
    if (values.length !== 4 || !(0 <= left && left < right && right <= 1 &&
        0 <= top && top < bottom && bottom <= 1)) {
      regionInput.setCustomValidity('Enter four ordered coordinates between 0 and 1.');
      regionInput.reportValidity();
      return null;
    }
    return {left, top, right, bottom};
  }
  regionInput.addEventListener('input', () => regionInput.setCustomValidity(''));

  async function showFrames(row) {
    frameRequest?.abort();
    const request = new AbortController();
    frameRequest = request;
    const status = document.getElementById('preview-status');
    const grid = document.getElementById('preview-frames');
    document.getElementById('frames-title').textContent = row.dataset.filename;
    grid.replaceChildren();
    status.textContent = 'Sampling three frames…';
    framesDialog.showModal();
    try {
      const body = new URLSearchParams({source: row.dataset.source, roi: regionInput.value,
        csrf: library.elements.csrf.value});
      const response = await fetch(framesDialog.dataset.url, {method: 'POST', body, signal: request.signal});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Could not load the preview.');
      status.textContent = '';
      for (const frame of result.frames) {
        const figure = document.createElement('figure');
        const image = document.createElement('img');
        image.src = 'data:image/jpeg;base64,' + frame.jpeg;
        image.alt = `Subtitle region at ${frame.seconds.toFixed(2)} seconds`;
        const time = document.createElement('figcaption');
        time.textContent = `${frame.seconds.toFixed(2)} s`;
        figure.append(image, time);
        grid.append(figure);
      }
    } catch (error) {
      if (error.name !== 'AbortError') status.textContent = error instanceof SyntaxError
        ? 'Could not load the preview.' : error.message;
    }
  }
  framesDialog.addEventListener('close', () => frameRequest?.abort());

  function startVideo(time, play) {
    offset = Math.max(0, Math.min(time, duration - 0.1));
    slider.value = offset;
    updateTime(offset);
    playStatus.textContent = 'Loading preview…';
    player.pause();
    const url = new URL(videoDialog.dataset.url, location.origin);
    url.search = new URLSearchParams({source, track, start: offset});
    player.src = url.href;
    if (play) {
      player.play().catch(error => {
        if (error.name === 'NotAllowedError') playStatus.textContent = 'Press Play to start the preview.';
      });
    }
  }

  library.addEventListener('click', event => {
    const button = event.target.closest('[data-preview-frames], [data-preview-video]');
    if (!button) return;
    const box = previewRegion();
    if (!box) return;
    const row = button.closest('[data-source]');
    if (button.hasAttribute('data-preview-frames')) {
      showFrames(row);
      return;
    }
    source = row.dataset.source;
    track = row.querySelector('[data-track]').value;
    duration = Number(row.dataset.duration);
    document.getElementById('video-title').textContent = row.dataset.filename;
    player.style.aspectRatio = `${row.dataset.width} / ${row.dataset.height}`;
    Object.assign(document.getElementById('preview-region-box').style, {
      left: `${box.left * 100}%`, top: `${box.top * 100}%`,
      width: `${(box.right - box.left) * 100}%`, height: `${(box.bottom - box.top) * 100}%`,
    });
    slider.max = Math.max(0, duration - 0.1);
    scrubbing = false;
    videoDialog.showModal();
    startVideo(0, true);
  });

  slider.addEventListener('input', () => {
    if (!scrubbing) resumeAfterScrub = !player.paused;
    scrubbing = true;
    updateTime(Number(slider.value));
  });
  slider.addEventListener('change', () => {
    const time = Number(slider.value);
    scrubbing = false;
    startVideo(time, resumeAfterScrub);
  });
  player.addEventListener('timeupdate', () => {
    if (!scrubbing && videoDialog.open) {
      const time = Math.min(duration, offset + player.currentTime);
      slider.value = time;
      updateTime(time);
    }
  });
  player.addEventListener('canplay', () => { playStatus.textContent = ''; });
  player.addEventListener('error', () => {
    if (videoDialog.open) playStatus.textContent = 'Could not play the selected audio track.';
  });
  player.addEventListener('play', () => { toggle.textContent = 'Pause'; });
  player.addEventListener('pause', () => { toggle.textContent = 'Play'; });
  player.addEventListener('ended', () => { toggle.textContent = 'Replay'; });
  toggle.addEventListener('click', () => {
    if (player.ended) startVideo(0, true);
    else if (player.paused) player.play().catch(() => {});
    else player.pause();
  });
  videoDialog.addEventListener('close', () => {
    player.pause();
    player.removeAttribute('src');
    player.load();
  });
}
