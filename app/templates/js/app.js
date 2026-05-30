'use strict';

// ── State ──────────────────────────────────────────────────────────────────
const state = {
  files: [], configs: [],
  metric: 'mean_target', nWorkers: 10, cpuCount: 10,
  is_ratio: 0.80,
  jobId: null, jobStatus: 'idle', results: null,
  ws: null, activeResultFile: 0,
};

// ── Utilities ───────────────────────────────────────────────────────────────
const $ = id => document.getElementById(id);
const fmt = (v, d = 4) => (v == null || isNaN(v)) ? '—' : Number(v).toFixed(d);
const fmtPct = v => (v == null || isNaN(v)) ? '—' : (v * 100).toFixed(1) + '%';

function showToast(msg, type = 'info') {
  const c = document.querySelector('.toast-container');
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  const icons = { info: 'ℹ️', success: '✅', error: '❌', warn: '⚠️' };
  el.innerHTML = `<span>${icons[type] || ''}</span><span>${msg}</span>`;
  c.appendChild(el);
  setTimeout(() => el.remove(), 4500);
}

function log(msg, type = 'info') {
  const el = $('log-console');
  if (!el) return;
  const line = document.createElement('div');
  line.className = `log-line ${type}`;
  line.textContent = `[${new Date().toLocaleTimeString()}] ${msg}`;
  el.appendChild(line);
  el.scrollTop = el.scrollHeight;
}

function setProgress(pct, msg) {
  const isFill = $('is-progress-fill');
  const isPct  = $('is-progress-pct');
  const oosFill = $('oos-progress-fill');
  const oosPct  = $('oos-progress-pct');
  const msgEl = $('progress-msg');

  let isVal = 0;
  let oosVal = 0;

  if (pct >= 100) {
    isVal = 100;
    oosVal = 100;
  } else if (pct >= 85) {
    isVal = 100;
    oosVal = Math.min(100, ((pct - 85) / 14) * 100);
  } else {
    isVal = Math.min(100, (pct / 85) * 100);
    oosVal = 0;
  }

  if (isFill) isFill.style.width = isVal.toFixed(1) + '%';
  if (isPct)  isPct.textContent = isVal.toFixed(1) + '%';
  if (oosFill) oosFill.style.width = oosVal.toFixed(1) + '%';
  if (oosPct)  oosPct.textContent = oosVal.toFixed(1) + '%';
  if (msgEl) msgEl.textContent = msg;
}

// ── Tab navigation ──────────────────────────────────────────────────────────
function switchTab(tab) {
  document.querySelectorAll('.tab-btn[data-tab]').forEach(b =>
    b.classList.toggle('active', b.dataset.tab === tab));
  document.querySelectorAll('.tab-panel').forEach(p =>
    p.style.display = p.dataset.panel === tab ? 'block' : 'none');
}

// ── File upload ─────────────────────────────────────────────────────────────
function initDropzone() {
  const zone  = $('dropzone');
  const input = $('file-input');
  zone.addEventListener('click', () => input.click());
  zone.addEventListener('dragover', e => { e.preventDefault(); zone.classList.add('drag-over'); });
  zone.addEventListener('dragleave', () => zone.classList.remove('drag-over'));
  zone.addEventListener('drop', e => { e.preventDefault(); zone.classList.remove('drag-over'); handleFiles(e.dataTransfer.files); });
  input.addEventListener('change', e => handleFiles(e.target.files));
}

async function handleFiles(fileList) {
  const fd = new FormData();
  let count = 0;
  for (const f of fileList) { if (f.name.endsWith('.csv')) { fd.append('files', f); count++; } }
  if (!count) { showToast('Please upload .csv files only.', 'warn'); return; }
  showToast(`Uploading ${count} file(s)…`, 'info');
  try {
    const res  = await fetch('/api/upload', { method: 'POST', body: fd });
    const data = await res.json();
    for (const f of data.files) {
      if (f.error) { showToast(`${f.filename}: ${f.error}`, 'error'); continue; }
      state.files.push(f);
      state.configs.push(buildDefaultConfig(f));
    }
    renderFileChips();
    renderColumnConfigs();
    if (state.files.length > 0) { showToast(`${state.files.length} file(s) ready.`, 'success'); switchTab('configure'); }
  } catch (e) { showToast('Upload failed: ' + e.message, 'error'); }
}

function buildDefaultConfig(fi) {
  const cols = fi.numeric_columns || fi.columns;
  const targetCol = cols[cols.length - 1];
  const targetMean = fi.column_stats?.[targetCol]?.mean ?? 0;
  const defaultTargetMin = Math.round(targetMean * 1.01);
  return {
    file_id: fi.file_id, filename: fi.filename,
    target_col: targetCol, target_min: defaultTargetMin,
    min_rows: 100,
    target_min_pct: 50,
    features: cols.map(c => ({
      name: c,
      role: c === targetCol ? 'target' : 'feature',
      range_min: fi.column_stats?.[c]?.min ?? 0,
      range_max: fi.column_stats?.[c]?.max ?? 1,
      step: 0.2,
    }))
  };
}

function renderFileChips() {
  const list = $('file-list');
  list.innerHTML = '';
  state.files.forEach((f, i) => {
    const chip = document.createElement('div');
    chip.className = 'file-chip';
    chip.innerHTML = `📄 ${f.filename} <span class="remove" data-idx="${i}">✕</span>`;
    chip.querySelector('.remove').addEventListener('click', () => { state.files.splice(i, 1); state.configs.splice(i, 1); renderFileChips(); renderColumnConfigs(); });
    list.appendChild(chip);
  });
}

// ── Column configuration ────────────────────────────────────────────────────
function calculateTotalRules(cfg) {
  const activeFeatures = cfg.features.filter(f => f.role === 'feature');
  if (!activeFeatures.length) return 0;
  return Math.pow(91, activeFeatures.length);
}

// ── Column configuration ────────────────────────────────────────────────────
function renderColumnConfigs() {
  const wrap = $('col-configs');
  wrap.innerHTML = '';
  if (!state.files.length) {
    wrap.innerHTML = '<div class="empty-state"><div class="empty-state-icon">📂</div><div class="empty-state-title">No files uploaded yet</div></div>';
    return;
  }
  state.files.forEach((f, fi) => {
    const cfg   = state.configs[fi];
    const stats = f.column_stats || {};
    const rows  = cfg.features.map((feat, ci) => {
      const s = stats[feat.name] || {};
      return `<tr>
        <td><span class="col-name">${feat.name}</span></td>
        <td><select class="col-role-select" data-fi="${fi}" data-ci="${ci}" data-field="role">
          <option value="feature" ${feat.role === 'feature' ? 'selected' : ''}>Feature</option>
          <option value="target"  ${feat.role === 'target'  ? 'selected' : ''}>Target</option>
          <option value="ignore"  ${feat.role === 'ignore'  ? 'selected' : ''}>Ignore</option>
        </select></td>
        <td style="color:var(--text-s);font-size:.78rem;text-align:right">${fmt(s.min, 2)} / ${fmt(s.max, 2)}</td>
      </tr>`;
    }).join('');

    const totalRules = calculateTotalRules(cfg);
    const sec = document.createElement('div');
    sec.className = 'card';
    sec.style.marginBottom = '1.5rem';
    sec.innerHTML = `
      <div class="card-header" style="display:flex;justify-content:space-between;align-items:center">
        <div class="card-title"><span class="icon">📄</span>${f.filename}</div>
        <div style="font-size:.78rem;color:var(--text-s);text-align:right">
          <div>${f.shape[0]} rows × ${f.shape[1]} cols</div>
          <div style="margin-top:0.25rem">Estimated Rules: <strong style="color:var(--accent-l)">${totalRules.toLocaleString()}</strong></div>
        </div>
      </div>
      <div class="card-body">
        <div class="grid-2" style="gap:2.5rem;align-items:start">
          
          <!-- Column 1: Config Table -->
          <div>
            <div style="overflow-x:auto">
              <table class="col-table">
                <thead>
                  <tr>
                    <th>Column</th>
                    <th>Role</th>
                    <th style="text-align:right">Data Min/Max</th>
                  </tr>
                </thead>
                <tbody>${rows}</tbody>
              </table>
            </div>
          </div>
          
          <!-- Column 2: Parameters -->
          <div style="background:rgba(255,255,255,0.015);border:1px solid var(--border);border-radius:var(--r-md);padding:1.5rem;display:flex;flex-direction:column;gap:1.5rem">
            <div class="form-group" style="margin-bottom:0">
              <label class="form-label">Target Column Minimum Value</label>
              <input type="number" step="any" class="form-input" style="max-width:100%"
                 value="${cfg.target_min}" id="tmin-${fi}">
            </div>
            <div class="form-group" style="margin-bottom:0">
              <label class="form-label">Target Minimum Percentage (%)</label>
              <input type="number" step="1" min="0" max="100" class="form-input" style="max-width:100%"
                 value="${cfg.target_min_pct != null ? cfg.target_min_pct : 50}" id="tminpct-${fi}">
            </div>
            <div class="form-group" style="margin-bottom:0">
              <label class="form-label">Minimum Rows Number</label>
              <input type="number" step="1" min="1" class="form-input" style="max-width:100%"
                 value="${cfg.min_rows || 100}" id="minrows-${fi}">
            </div>
          </div>

        </div>
      </div>`;
    wrap.appendChild(sec);
  });

  wrap.querySelectorAll('[data-field]').forEach(el => {
    el.addEventListener('change', e => {
      const fi = +e.target.dataset.fi, ci = +e.target.dataset.ci, field = e.target.dataset.field;
      if (field === 'role') {
        state.configs[fi].features[ci].role = e.target.value;
        if (e.target.value === 'target') {
          state.configs[fi].features.forEach((feat, idx) => {
            if (idx !== ci && feat.role === 'target') {
              feat.role = 'feature';
            }
          });
          state.configs[fi].target_col = state.configs[fi].features[ci].name;
          const targetMean = state.files[fi]?.column_stats?.[state.configs[fi].target_col]?.mean ?? 0;
          state.configs[fi].target_min = Math.round(targetMean * 1.01);
        }
        renderColumnConfigs();
      } else {
        state.configs[fi].features[ci][field] = parseFloat(e.target.value);
        renderColumnConfigs();
      }
    });
  });

  state.files.forEach((_, fi) => {
    const el = $(`tmin-${fi}`);
    if (el) el.addEventListener('change', e => { state.configs[fi].target_min = parseFloat(e.target.value) || 0; });
    const mrEl = $(`minrows-${fi}`);
    if (mrEl) mrEl.addEventListener('change', e => { state.configs[fi].min_rows = parseInt(e.target.value) || 100; });
    const tmpEl = $(`tminpct-${fi}`);
    if (tmpEl) tmpEl.addEventListener('change', e => { state.configs[fi].target_min_pct = parseFloat(e.target.value) || 0; });
  });
}

// ── Worker slider ───────────────────────────────────────────────────────────
async function initWorkerSlider() {
  try {
    const data = await fetch('/api/cpu-count').then(r => r.json());
    state.cpuCount = data.max; state.nWorkers = data.default;
  } catch (_) {}
  const slider = $('workers-slider'), valEl = $('workers-val');
  if (slider) {
    slider.max = state.cpuCount; slider.value = state.nWorkers;
    valEl.textContent = state.nWorkers;
    slider.addEventListener('input', () => { state.nWorkers = +slider.value; valEl.textContent = state.nWorkers; });
  }
  const maxEl = $('cpu-max');
  if (maxEl) maxEl.textContent = state.cpuCount;
}

// ── Metric selector ──────────────────────────────────────────────────────────
function initMetricSelector() {
  const items = document.querySelectorAll('.metric-radio-item');
  items.forEach(item => {
    item.addEventListener('click', () => {
      const metric = item.dataset.metric;
      if (!metric) return;
      state.metric = metric;
      items.forEach(el => el.classList.remove('selected'));
      item.classList.add('selected');
    });
  });
  // Sync initial visual state with state.metric
  const initial = document.querySelector(`.metric-radio-item[data-metric="${state.metric}"]`);
  if (initial) {
    items.forEach(el => el.classList.remove('selected'));
    initial.classList.add('selected');
  }
}

// ── IS/OOS Split Bar ────────────────────────────────────────────────────────
function initSplitBar() {
  const track  = $('split-bar-track');
  const handle = $('split-bar-handle');
  const isBar  = $('split-bar-is');
  const oosBar = $('split-bar-oos');
  if (!track || !handle) return;

  function applyRatio(ratio) {
    ratio = Math.max(0.50, Math.min(1.0, ratio));
    state.is_ratio = ratio;
    const isOnly = ratio >= 1.0;
    const pct    = isOnly ? 100 : (ratio * 100).toFixed(1);
    const oosPct = isOnly ? 0   : (100 - ratio * 100).toFixed(1);

    isBar.style.width  = pct + '%';
    oosBar.style.width = oosPct + '%';
    handle.style.left  = pct + '%';
    handle.style.display = isOnly ? 'none' : '';

    const isPctEl   = $('split-is-pct'),   oosPctEl   = $('split-oos-pct');
    const isPct2El  = $('split-is-pct2'),  oosPct2El  = $('split-oos-pct2');
    const badge     = $('split-oos-badge');
    const oosLabel  = $('split-label-oos');
    const oosReadout = $('split-oos-readout');

    if (isPctEl)  isPctEl.textContent  = pct + '%';
    if (isPct2El) isPct2El.textContent = pct + '%';

    if (isOnly) {
      if (oosPctEl)  oosPctEl.textContent  = '';
      if (oosPct2El) oosPct2El.textContent = '';
      if (badge)     { badge.textContent = '⚡ Training Only — OOS Skipped'; badge.style.color = 'var(--yellow)'; }
      if (oosLabel)  oosLabel.style.display  = 'none';
      if (oosReadout) oosReadout.style.display = 'none';
    } else {
      if (oosPctEl)  oosPctEl.textContent  = oosPct + '%';
      if (oosPct2El) oosPct2El.textContent = oosPct + '%';
      if (badge)     { badge.textContent = ''; }
      if (oosLabel)  oosLabel.style.display  = '';
      if (oosReadout) oosReadout.style.display = '';
    }
  }

  // Initialise
  applyRatio(state.is_ratio);

  function onMove(clientX) {
    const rect  = track.getBoundingClientRect();
    const ratio = (clientX - rect.left) / rect.width;
    applyRatio(ratio);
  }

  // Mouse
  track.addEventListener('mousedown', e => {
    handle.classList.add('dragging');
    onMove(e.clientX);
    const onMouseMove = e2 => onMove(e2.clientX);
    const onMouseUp   = () => {
      handle.classList.remove('dragging');
      window.removeEventListener('mousemove', onMouseMove);
      window.removeEventListener('mouseup',   onMouseUp);
    };
    window.addEventListener('mousemove', onMouseMove);
    window.addEventListener('mouseup',   onMouseUp);
  });

  // Touch
  track.addEventListener('touchstart', e => {
    handle.classList.add('dragging');
    onMove(e.touches[0].clientX);
    const onTouchMove = e2 => onMove(e2.touches[0].clientX);
    const onTouchEnd  = () => {
      handle.classList.remove('dragging');
      window.removeEventListener('touchmove', onTouchMove);
      window.removeEventListener('touchend',  onTouchEnd);
    };
    window.addEventListener('touchmove', onTouchMove);
    window.addEventListener('touchend',  onTouchEnd);
  }, { passive: true });
}

// ── Run ─────────────────────────────────────────────────────────────────────
async function startRun() {
  if (!state.files.length) { showToast('Upload CSV files first.', 'warn'); return; }

  const payload = {
    metric: state.metric, n_workers: state.nWorkers,
    is_ratio: state.is_ratio,
    files: state.configs.map(cfg => ({
      file_id: cfg.file_id, filename: cfg.filename,
      target_col: cfg.target_col, target_min: cfg.target_min,
      min_rows: cfg.min_rows || 100,
      target_min_pct: (cfg.target_min_pct != null ? cfg.target_min_pct : 50) / 100.0,
      features: cfg.features.filter(f => f.role === 'feature')
        .map(f => ({ name: f.name, range_min: f.range_min, range_max: f.range_max, step: f.step }))
    }))
  };

  for (const fc of payload.files) {
    if (!fc.target_col) { showToast(`No target column for ${fc.filename}`, 'error'); return; }
    if (!fc.features.length) { showToast(`No features for ${fc.filename}`, 'error'); return; }
  }

  switchTab('run');
  $('run-btn').disabled = true;
  if ($('stop-btn')) $('stop-btn').style.display = 'inline-flex';
  state.jobStatus = 'running';
  setProgress(0, 'Starting…');
  $('log-console').innerHTML = '';
  log('Job submitted.', 'info');

  try {
    const data = await fetch('/api/run', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }).then(r => r.json());
    state.jobId = data.job_id;
    log(`Job ID: ${state.jobId}`, 'info');
    connectWebSocket(state.jobId);
  } catch (e) {
    showToast('Failed to start: ' + e.message, 'error');
    $('run-btn').disabled = false;
    if ($('stop-btn')) $('stop-btn').style.display = 'none';
  }
}

async function stopRun() {
  if (!state.jobId) return;
  log('Stopping search...', 'warn');
  showToast('Stopping search...', 'info');
  try {
    await fetch(`/api/cancel/${state.jobId}`, { method: 'POST' });
  } catch (e) {
    log('Error stopping search: ' + e.message, 'error');
  }
  if (state.ws) {
    state.ws.close();
  }
  state.jobStatus = 'idle';
  setProgress(0, '⏹️ Stopped by user.');
  $('run-btn').disabled = false;
  if ($('stop-btn')) $('stop-btn').style.display = 'none';
}
window.stopRun = stopRun;

// ── WebSocket ───────────────────────────────────────────────────────────────
function connectWebSocket(jobId) {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  const ws = new WebSocket(`${proto}://${location.host}/ws/${jobId}`);
  state.ws = ws;
  
  const pingId = setInterval(() => {
    if (ws.readyState === WebSocket.OPEN) {
      ws.send('ping');
    }
  }, 15000);

  ws.onmessage = e => {
    const msg = JSON.parse(e.data);
    if (msg.type === 'progress') { setProgress(msg.pct, msg.msg); log(msg.msg, 'info'); }
    else if (msg.type === 'done') {
      setProgress(100, '✅ Complete!');
      log('All files processed!', 'success');
      state.jobStatus = 'done';
      if ($('stop-btn')) $('stop-btn').style.display = 'none';
      showToast('Analysis complete! View results.', 'success');
      loadResults(jobId);
    } else if (msg.type === 'error') {
      log('ERROR: ' + msg.msg, 'error');
      if ($('stop-btn')) $('stop-btn').style.display = 'none';
      showToast(msg.msg, 'error');
    }
  };
  ws.onerror = () => {
    log('WebSocket error.', 'error');
    if ($('stop-btn')) $('stop-btn').style.display = 'none';
  };
  ws.onclose = () => {
    clearInterval(pingId);
    if ($('stop-btn')) $('stop-btn').style.display = 'none';
  };
}

// ── Results ─────────────────────────────────────────────────────────────────
async function loadResults(jobId) {
  try {
    const data = await fetch(`/api/results/${jobId}`).then(r => r.json());
    state.results = data.results || [];
    state.activeResultFile = 0;
    renderResults();
    switchTab('results');
    $('run-btn').disabled = false;
  } catch (e) { showToast('Failed to load results: ' + e.message, 'error'); }
}

function renderResults() {
  const wrap = $('results-wrap');
  if (!state.results?.length) {
    wrap.innerHTML = '<div class="empty-state"><div class="empty-state-icon">📭</div><div class="empty-state-title">No results yet</div></div>';
    return;
  }
  const fr    = state.results[state.activeResultFile];
  if (!fr) return;
  const rules = fr.rules || [];
  const best  = rules[0] || {};
  const bOos  = best.oos || {};

  const fileTabs = state.results.map((r, i) =>
    `<button class="tab-btn ${i === state.activeResultFile ? 'active' : ''}" onclick="selectResultFile(${i})">${r.filename}</button>`
  ).join('');

  const statsHtml = ``;

  // ── Build Out-of-Sample Robustness Summary and Discovered Rules Details ──
  let broadestSupportIdx = -1;
  let maxSupport = -1;
  let bestBalanceIdx = -1;
  let maxLift = -Infinity;

  const topRules = rules.slice(0, 10);

  topRules.forEach((rule, idx) => {
    if (rule.n_rows > maxSupport) {
      maxSupport = rule.n_rows;
      broadestSupportIdx = idx;
    }
    const oos = rule.oos || {};
    const baseline = rule.baseline_oos_win_rate || 0.0;
    if (oos.win_rate != null) {
      const lift = oos.win_rate - baseline;
      if (lift > maxLift) {
        maxLift = lift;
        bestBalanceIdx = idx;
      }
    }
  });

  const oosSummaryRows = topRules.map((rule, idx) => {
    const oos = rule.oos || {};
    const baseline = rule.baseline_oos_win_rate || 0.0;
    const hasOos = oos.win_rate != null && !isNaN(oos.win_rate);
    const trainConfidence = rule.win_rate != null ? (rule.win_rate * 100).toFixed(2) + '%' : '—';
    const trainSupport = rule.n_rows != null ? `${rule.n_rows} rows` : '—';
    const scoreVal = fmt(rule.score, 4);
    const confidence = hasOos ? (oos.win_rate * 100).toFixed(2) + '%' : '—';
    const support = oos.n_rows != null ? `${oos.n_rows} rows` : '—';
    
    let liftHtml = '—';
    let statusHtml = '—';
    
    if (hasOos) {
      const lift = (oos.win_rate - baseline) * 100;
      liftHtml = lift >= 0 ? `+${lift.toFixed(2)}%` : `${lift.toFixed(2)}%`;
      
      if (lift < 1.0) {
        statusHtml = `<span style="color:var(--red);font-weight:600">❌ Overfitted (Collapses to baseline)</span>`;
      } else if (lift < 5.0) {
        statusHtml = `<span style="color:var(--yellow);font-weight:600">⚠️ Moderate</span>`;
      } else if (lift < 7.0) {
        statusHtml = `<span style="color:var(--green);font-weight:600">✅ Robust</span>`;
      } else {
        statusHtml = `<span style="color:var(--green);font-weight:700">✅ Extremely Robust</span>`;
      }
    }
    
    return `<tr>
      <td style="font-weight:700">Rule ${idx + 1}</td>
      <td style="font-family:'JetBrains Mono',monospace;">${scoreVal}</td>
      <td>${trainConfidence}</td>
      <td>${trainSupport}</td>
      <td>${confidence}</td>
      <td>${support}</td>
      <td style="font-family:'JetBrains Mono',monospace;font-weight:600">${liftHtml}</td>
      <td>${statusHtml}</td>
    </tr>`;
  }).join('');

  const ruleDescItems = topRules.map((rule, idx) => {
    let sublabel = '';
    if (idx === 0) {
      sublabel = ' (Highest In-Sample Probability)';
    } else if (idx === bestBalanceIdx && bestBalanceIdx !== 0) {
      sublabel = ' (Best Balance & Most Robust)';
    } else if (idx === broadestSupportIdx && broadestSupportIdx !== 0 && broadestSupportIdx !== bestBalanceIdx) {
      sublabel = ' (Broadest Support)';
    }
    
    const condsHtml = (rule.conditions || []).map(c => {
      if (c.mode === 'lower') {
        return `<code class="rule-code">${c.column} &gt;= ${c.lower}</code>`;
      }
      if (c.mode === 'upper') {
        return `<code class="rule-code">${c.column} &lt; ${c.upper}</code>`;
      }
      return `<code class="rule-code">${c.lower} &lt;= ${c.column} &lt; ${c.upper}</code>`;
    }).join(' <span style="color:var(--text-s);font-weight:500">and</span> ') || '(all rows)';
    
    return `<div class="rule-desc-item" style="margin-bottom:0">
      <div style="font-weight:700;font-size:0.92rem;color:var(--text);margin-bottom:0.4rem">Rule ${idx + 1}${sublabel}</div>
      <ul style="padding-left:1.2rem;color:var(--text-s);font-size:0.83rem;list-style-type:disc">
        <li style="margin-bottom:0.3rem"><strong>Interval</strong>: ${condsHtml}</li>
        <li><strong>In-Sample Chance (Train)</strong>: ${(rule.win_rate * 100).toFixed(2)}% (Support: ${rule.n_rows} rows)</li>
      </ul>
    </div>`;
  }).join('');

  const fileMeta = state.files.find(x => x.filename === fr.filename);
  const stats = fileMeta?.column_stats?.[fr.target_col] || {};
  const avgTarget = stats.mean != null ? stats.mean : 0.0;
  const totalRows = fr.is_rows + fr.oos_rows;
  const baselineOos = best.baseline_oos_win_rate || 0.0;
  const baselineIs = best.baseline_is_win_rate || 0.0;
  const durationVal = fr.duration != null ? fr.duration : 0.0;

  const pillowsHtml = `
    <div class="pillows-row" style="display:flex;gap:0.75rem;margin-bottom:1.5rem;flex-wrap:wrap">
      <div class="result-pill" style="background:rgba(124,106,247,0.15);border:1px solid rgba(124,106,247,0.3);color:#a78bfa;padding:0.4rem 1.0rem;border-radius:999px;font-size:0.8rem;font-weight:600;display:inline-flex;align-items:center;gap:0.35rem">
        ⏱️ Processing Time: <strong style="color:#fff">${fmt(durationVal, 2)}s</strong>
      </div>
      <div class="result-pill" style="background:rgba(34,211,238,0.15);border:1px solid rgba(34,211,238,0.3);color:#22d3ee;padding:0.4rem 1.0rem;border-radius:999px;font-size:0.8rem;font-weight:600;display:inline-flex;align-items:center;gap:0.35rem">
        🔢 Number of Rows: <strong style="color:#fff">${totalRows.toLocaleString()}</strong>
      </div>
      <div class="result-pill" style="background:rgba(236,72,153,0.15);border:1px solid rgba(236,72,153,0.3);color:#f472b6;padding:0.4rem 1.0rem;border-radius:999px;font-size:0.8rem;font-weight:600;display:inline-flex;align-items:center;gap:0.35rem">
        🎯 Baseline (Train): <strong style="color:#fff">${fmtPct(baselineIs)}</strong>
      </div>
      <div class="result-pill" style="background:rgba(52,211,153,0.15);border:1px solid rgba(52,211,153,0.3);color:#34d399;padding:0.4rem 1.0rem;border-radius:999px;font-size:0.8rem;font-weight:600;display:inline-flex;align-items:center;gap:0.35rem">
        🎯 Baseline (OOS): <strong style="color:#fff">${fmtPct(baselineOos)}</strong>
      </div>
      <div class="result-pill" style="background:rgba(251,191,36,0.15);border:1px solid rgba(251,191,36,0.3);color:#fbbf24;padding:0.4rem 1.0rem;border-radius:999px;font-size:0.8rem;font-weight:600;display:inline-flex;align-items:center;gap:0.35rem">
        📊 Avg Target Value: <strong style="color:#fff">${fmt(avgTarget, 4)}</strong>
      </div>
    </div>
  `;

  wrap.innerHTML = `
    <div class="tabs" style="flex-wrap:wrap; margin-bottom:1.5rem">${fileTabs}</div>
    ${pillowsHtml}
    
    <div style="display:flex;flex-direction:column;gap:1.5rem;margin-bottom:1.5rem">
      <div class="card">
        <div class="card-header">
          <div class="card-title"><span class="icon">🛡️</span>Out-of-Sample Robustness Summary</div>
        </div>
        <div class="card-body" style="padding:0">
          <div style="overflow-x:auto">
            <table class="results-table" style="margin:0;width:100%">
              <thead>
                <tr>
                  <th>Rule</th>
                  <th>Score</th>
                  <th>Train Confidence</th>
                  <th>Support (Train)</th>
                  <th>Out-of-Sample Confidence</th>
                  <th>Support (Out-of-Sample)</th>
                  <th>Lift over Baseline</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                ${oosSummaryRows}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div class="card-title"><span class="icon">📜</span>Discovered Rules Details</div>
        </div>
        <div class="card-body">
          <div style="display:flex;flex-direction:column;gap:1.25rem">
            ${ruleDescItems}
          </div>
        </div>
      </div>
    </div>
    
    <div style="display:flex;gap:1rem;margin-top:1.5rem;flex-wrap:wrap">
      <a href="/api/report/${state.jobId}/${state.activeResultFile}/html" target="_blank">
        <button class="btn btn-ghost btn-sm">⬇️ Download HTML Report</button>
      </a>
    </div>`;
}

function selectResultFile(idx) { state.activeResultFile = idx; renderResults(); }

// ── Bootstrap ────────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', async () => {
  document.querySelectorAll('.tab-btn[data-tab]').forEach(btn =>
    btn.addEventListener('click', () => switchTab(btn.dataset.tab)));
  initDropzone();
  await initWorkerSlider();
  initMetricSelector();
  initSplitBar();
  $('run-btn').addEventListener('click', startRun);
  switchTab('upload');
});
