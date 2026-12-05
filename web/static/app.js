// State Management
const appState = {
  currentStep: 1,
  availableSystems: {},
  selectedSystems: new Set(),
  plan: null,
  pollTimer: null,
  regionPriority: ["USA", "World", "Europe", "Japan"]
};

// DOM References
const nodes = [1, 2, 3, 4, 5].map(i => document.getElementById(`node-${i}`));
const steps = [1, 2, 3, 4, 5].map(i => document.getElementById(`step-${i}`));

// Stepper Navigation
function goToStep(stepNum) {
  appState.currentStep = stepNum;
  steps.forEach((s, idx) => {
    if (s) s.classList.toggle('active', idx + 1 === stepNum);
  });
  nodes.forEach((n, idx) => {
    if (n) {
      n.classList.toggle('active', idx + 1 === stepNum);
      n.classList.toggle('completed', idx + 1 < stepNum);
    }
  });
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

// Format byte sizes
function formatBytes(bytes) {
  if (bytes === 0) return '0 Bytes';
  const k = 1024;
  const sizes = ['Bytes', 'KB', 'MB', 'GB', 'TB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i];
}

// STEP 1: Systems Detection
async function detectSystems() {
  const path = document.getElementById('source-path').value.trim();
  const container = document.getElementById('systems-container');
  if (!path) {
    alert("Please enter a valid directory path.");
    return;
  }

  container.innerHTML = '<div class="empty-placeholder">Scanning directory structure...</div>';

  try {
    const res = await fetch(`/api/systems?path=${encodeURIComponent(path)}`);
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || "Failed to scan directory");
    }
    const data = await res.json();
    appState.availableSystems = data.systems || {};
    appState.selectedSystems = new Set(Object.keys(appState.availableSystems));
    renderSystems();
  } catch (err) {
    container.innerHTML = `<div class="empty-placeholder text-red">Error: ${err.message}</div>`;
  }
}

function renderSystems() {
  const container = document.getElementById('systems-container');
  const systems = Object.keys(appState.availableSystems);
  
  if (systems.length === 0) {
    container.innerHTML = '<div class="empty-placeholder">No ROM subfolders found. Files in root or unknown systems will be scanned.</div>';
    return;
  }

  container.innerHTML = '';
  systems.sort().forEach(sys => {
    const count = appState.availableSystems[sys];
    const chip = document.createElement('div');
    const isSelected = appState.selectedSystems.has(sys);
    chip.className = `system-chip ${isSelected ? 'selected' : ''}`;
    chip.innerHTML = `
      <span class="system-name">${sys}</span>
      <span class="system-count">${count} ROMs</span>
    `;
    chip.addEventListener('click', () => {
      if (appState.selectedSystems.has(sys)) {
        appState.selectedSystems.delete(sys);
        chip.classList.remove('selected');
      } else {
        appState.selectedSystems.add(sys);
        chip.classList.add('selected');
      }
    });
    container.appendChild(chip);
  });
}

// STEP 2: Configure & Launch Analysis
async function checkDatabaseStatus() {
  const badge = document.getElementById('db-status-badge');
  const pathHint = document.getElementById('db-status-path');
  if (!badge) return;

  try {
    const res = await fetch('/api/database/status');
    const data = await res.json();
    if (data.has_databases && data.database_count > 0) {
      badge.className = 'badge-keep';
      badge.innerText = `✓ ${data.database_count} Official Databases Detected (No-Intro / Libretro)`;
      pathHint.innerText = `Source: ${data.database_dir}`;
    } else {
      badge.className = 'badge-meta';
      badge.innerText = 'No local DAT databases detected';
      pathHint.innerText = 'You can provide a custom DAT folder or RetroArch rdb path below.';
    }
  } catch (e) {
    badge.innerText = 'Database check skipped';
  }
}

function buildPipelineConfig() {
  const sourcePath = document.getElementById('source-path').value.trim();
  const quarantinePath = document.getElementById('quarantine-path').value.trim() || null;
  const targetPath = document.getElementById('target-path').value.trim() || null;
  const searchDepth = parseInt(document.getElementById('search-depth').value, 10);
  const actionMode = document.getElementById('action-mode').value;

  const runDedup = document.getElementById('mod-dedup-toggle').checked;
  const dedupStrategy = document.getElementById('dedup-strategy').value;
  const hashAlgo = document.getElementById('hash-algorithm').value;
  const inspectArchives = document.getElementById('opt-inspect-archives')?.checked ?? true;
  const matchSerial = document.getElementById('opt-match-serial')?.checked ?? true;
  const matchGamelist = document.getElementById('opt-match-gamelist')?.checked ?? true;

  const runDatabaseAudit = document.getElementById('mod-database-toggle')?.checked ?? true;
  const customDatDir = document.getElementById('custom-dat-dir')?.value.trim() || null;

  const run1g1r = document.getElementById('mod-1g1r-toggle').checked;
  const prioritizeRevisions = document.getElementById('opt-revisions').checked;
  const excludeBetas = document.getElementById('opt-betas').checked;
  const excludeProtos = document.getElementById('opt-protos').checked;
  const excludeDemos = document.getElementById('opt-demos').checked;

  const runGamelist = document.getElementById('mod-gamelist-toggle').checked;

  return {
    source_path: sourcePath,
    quarantine_path: quarantinePath,
    target_path: targetPath,
    selected_systems: Array.from(appState.selectedSystems),
    search_depth: searchDepth,
    run_dedup: runDedup,
    dedup_strategy: dedupStrategy,
    hash_algorithm: hashAlgo,
    inspect_archives: inspectArchives,
    match_by_serial: matchSerial,
    match_by_gamelist: matchGamelist,
    run_database_audit: runDatabaseAudit,
    custom_dat_dir: customDatDir,
    run_1g1r: run1g1r,
    region_priority: appState.regionPriority,
    prioritize_revisions: prioritizeRevisions,
    exclude_betas: excludeBetas,
    exclude_prototypes: excludeProtos,
    exclude_demos: excludeDemos,
    run_gamelist_audit: runGamelist,
    action_mode: actionMode
  };
}

async function startAnalysis() {
  const config = buildPipelineConfig();
  goToStep(3);

  const logBox = document.getElementById('analysis-log-box');
  const bar = document.getElementById('analysis-progress-bar');
  const badge = document.getElementById('analysis-stage-badge');
  const percentText = document.getElementById('analysis-progress-percent');
  const btnToReview = document.getElementById('btn-to-review');

  logBox.innerHTML = '';
  bar.style.width = '0%';
  percentText.innerText = '0%';
  badge.innerText = 'Starting...';
  btnToReview.classList.add('hidden');

  try {
    const res = await fetch('/api/pipeline/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(config)
    });

    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || 'Failed to start pipeline analysis');
    }

    // Begin polling status
    if (appState.pollTimer) clearInterval(appState.pollTimer);
    appState.pollTimer = setInterval(pollAnalysisStatus, 600);
  } catch (err) {
    appendLog(`ERROR: ${err.message}`);
    badge.innerText = 'Failed';
  }
}

async function pollAnalysisStatus() {
  try {
    const res = await fetch('/api/pipeline/status');
    const status = await res.json();

    const bar = document.getElementById('analysis-progress-bar');
    const badge = document.getElementById('analysis-stage-badge');
    const percentText = document.getElementById('analysis-progress-percent');
    const btnToReview = document.getElementById('btn-to-review');

    bar.style.width = `${status.progress_pct}%`;
    percentText.innerText = `${status.progress_pct}%`;
    badge.innerText = status.stage;

    appendLog(`[${status.stage}] ${status.message}`);

    if (!status.is_running && status.has_plan) {
      clearInterval(appState.pollTimer);
      btnToReview.classList.remove('hidden');
      loadReviewPlan();
    } else if (status.stage === 'Error') {
      clearInterval(appState.pollTimer);
    }
  } catch (err) {
    console.error("Status poll error:", err);
  }
}

let lastLogMsg = "";
function appendLog(msg) {
  if (msg === lastLogMsg) return;
  lastLogMsg = msg;
  const logBox = document.getElementById('analysis-log-box');
  const line = document.createElement('div');
  line.className = 'terminal-line';
  const time = new Date().toLocaleTimeString();
  line.innerHTML = `<span class="term-time">[${time}]</span> ${msg}`;
  logBox.appendChild(line);
  logBox.scrollTop = logBox.scrollHeight;
}

// STEP 4: Interactive Review
async function loadReviewPlan() {
  try {
    const res = await fetch('/api/pipeline/plan');
    if (!res.ok) throw new Error("Could not load plan");
    const plan = await res.json();
    appState.plan = plan;

    // Update metrics
    document.getElementById('metric-scanned').innerText = plan.total_scanned;
    if (document.getElementById('metric-verified')) {
      document.getElementById('metric-verified').innerText = plan.total_verified_dats || 0;
    }
    if (document.getElementById('metric-mislabeled')) {
      document.getElementById('metric-mislabeled').innerText = plan.total_mislabeled || 0;
    }
    document.getElementById('metric-duplicates').innerText = plan.total_duplicates_found;
    document.getElementById('metric-1g1r').innerText = plan.total_pruned_1g1r;
    document.getElementById('metric-space-saved').innerText = `${plan.total_space_saved_gb} GB (${plan.total_space_saved_mb} MB)`;

    // Update tab counts
    document.getElementById('count-tab-dups').innerText = plan.duplicate_groups.length;
    document.getElementById('count-tab-1g1r').innerText = plan.oneg_groups.length;
    if (document.getElementById('count-tab-mislabeled')) {
      document.getElementById('count-tab-mislabeled').innerText = plan.mislabeled_items ? plan.mislabeled_items.length : 0;
    }
    document.getElementById('count-tab-gamelist').innerText = plan.gamelist_issues.length;
    document.getElementById('count-tab-actions').innerText = plan.items.length;

    renderDuplicatesTab(plan.duplicate_groups);
    render1G1RTab(plan.oneg_groups);
    renderMislabeledTab(plan.mislabeled_items || []);
    renderGamelistTab(plan.gamelist_issues);
    renderActionItemsTable(plan.items);
  } catch (err) {
    console.error("Failed to load review plan:", err);
  }
}

function renderDuplicatesTab(groups) {
  const container = document.getElementById('duplicate-groups-container');
  if (!groups || groups.length === 0) {
    container.innerHTML = '<div class="empty-placeholder">No duplicates found in this scan.</div>';
    return;
  }

  container.innerHTML = '';
  groups.forEach(group => {
    const card = document.createElement('div');
    card.className = 'group-card';
    card.id = `dup-card-${group.group_id}`;

    let itemsHtml = '';
    group.files.forEach(file => {
      const isKeep = file.path === group.recommended_keep;
      itemsHtml += `
        <div class="group-item-row ${isKeep ? 'keep' : ''}" id="row-${encodeURIComponent(file.path)}">
          <div class="item-info">
            <div class="item-name">${file.filename}</div>
            <div class="item-badges">
              <span class="badge-meta">${formatBytes(file.size_bytes)}</span>
              ${file.regions.map(r => `<span class="badge-meta">${r}</span>`).join('')}
              ${file.revision ? `<span class="badge-meta">${file.revision}</span>` : ''}
              ${file.tags.map(t => `<span class="badge-meta">${t}</span>`).join('')}
            </div>
          </div>
          <div>
            ${isKeep 
              ? `<span class="badge-keep">KEEP (Recommended)</span>` 
              : `<button class="btn btn-secondary btn-sm" onclick="overrideKeep('${encodeURIComponent(file.path)}', '${group.group_id}', 'duplicate')">Keep This Instead</button>`
            }
          </div>
        </div>
      `;
    });

    card.innerHTML = `
      <div class="group-header">
        <span class="group-title">${group.canonical_title}</span>
        <div>
          <span class="group-system-tag">${group.system}</span>
          <span class="badge-meta">${group.match_type.toUpperCase()} MATCH</span>
          <span class="badge-meta text-yellow">Wasted: ${group.total_wasted_mb} MB</span>
        </div>
      </div>
      <div class="group-items-list">${itemsHtml}</div>
    `;
    container.appendChild(card);
  });
}

function render1G1RTab(groups) {
  const container = document.getElementById('oneg-groups-container');
  if (!groups || groups.length === 0) {
    container.innerHTML = '<div class="empty-placeholder">No 1G1R pruning candidates found.</div>';
    return;
  }

  container.innerHTML = '';
  groups.forEach(group => {
    const card = document.createElement('div');
    card.className = 'group-card';
    card.id = `oneg-card-${group.group_id}`;

    let itemsHtml = '';
    group.files.forEach(file => {
      const isKeep = file.path === group.recommended_keep;
      itemsHtml += `
        <div class="group-item-row ${isKeep ? 'keep' : ''}">
          <div class="item-info">
            <div class="item-name">${file.filename}</div>
            <div class="item-badges">
              <span class="badge-meta">${formatBytes(file.size_bytes)}</span>
              ${file.regions.map(r => `<span class="badge-meta">${r}</span>`).join('')}
              ${file.revision ? `<span class="badge-meta">${file.revision}</span>` : ''}
              ${file.tags.map(t => `<span class="badge-meta">${t}</span>`).join('')}
              <span class="badge-meta">Score: ${file.score.toFixed(0)}</span>
            </div>
          </div>
          <div>
            ${isKeep 
              ? `<span class="badge-keep">KEEP (Best Version)</span>` 
              : `<button class="btn btn-secondary btn-sm" onclick="overrideKeep('${encodeURIComponent(file.path)}', '${group.group_id}', '1g1r')">Keep This Instead</button>`
            }
          </div>
        </div>
      `;
    });

    card.innerHTML = `
      <div class="group-header">
        <span class="group-title">${group.canonical_title}</span>
        <div>
          <span class="group-system-tag">${group.system}</span>
          <span class="badge-meta text-blue">1G1R GROUP</span>
        </div>
      </div>
      <div class="group-items-list">${itemsHtml}</div>
    `;
    container.appendChild(card);
  });
}

function renderMislabeledTab(items) {
  const container = document.getElementById('mislabeled-container');
  if (!container) return;
  if (!items || items.length === 0) {
    container.innerHTML = '<div class="empty-placeholder">No mislabeled ROMs detected. All matched official No-Intro standards!</div>';
    return;
  }

  let rows = items.map(item => `
    <tr>
      <td><span class="group-system-tag">${item.system}</span></td>
      <td><b>${item.current_name}</b></td>
      <td><span class="badge-keep">VERIFIED NO-INTRO</span> <span style="color: var(--accent-cyan); font-weight: 600;">${item.official_name}</span></td>
      <td><code class="badge-meta">${item.crc || 'N/A'}</code></td>
    </tr>
  `).join('');

  container.innerHTML = `
    <div class="table-card">
      <table class="data-table">
        <thead>
          <tr>
            <th>System</th>
            <th>Current Disk Filename</th>
            <th>Official Verified Name</th>
            <th>CRC32</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
  `;
}

function renderGamelistTab(issues) {
  const container = document.getElementById('gamelist-issues-container');
  if (!issues || issues.length === 0) {
    container.innerHTML = '<div class="empty-placeholder">No gamelist or media issues detected.</div>';
    return;
  }

  let rows = issues.map(iss => `
    <tr>
      <td><span class="badge-meta text-yellow">${iss.issue_type.toUpperCase()}</span></td>
      <td>${iss.system}</td>
      <td>${iss.details}</td>
      <td class="term-time">${iss.path}</td>
    </tr>
  `).join('');

  container.innerHTML = `
    <div class="table-card">
      <table class="data-table">
        <thead>
          <tr>
            <th>Type</th>
            <th>System</th>
            <th>Issue Details</th>
            <th>Path</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
  `;
}

function renderActionItemsTable(items) {
  const tbody = document.getElementById('action-items-tbody');
  tbody.innerHTML = '';
  if (!items || items.length === 0) {
    tbody.innerHTML = '<tr><td colspan="5" class="empty-placeholder">No actions required. Library is clean!</td></tr>';
    return;
  }

  items.forEach(item => {
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td><span class="badge-prune">${item.action.toUpperCase()}</span></td>
      <td><b>${item.filename}</b></td>
      <td class="subtitle">${item.reason}</td>
      <td>${formatBytes(item.size_bytes)}</td>
      <td>
        <button class="btn-text" onclick="toggleActionItem('${encodeURIComponent(item.source_path)}', '${item.action === 'keep' ? 'quarantine' : 'keep'}')">
          ${item.action === 'keep' ? 'Mark for Prune' : 'Keep (Do Not Touch)'}
        </button>
      </td>
    `;
    tbody.appendChild(tr);
  });
}

// Override Handler
async function overrideKeep(encodedPath, groupId, groupType) {
  const fullPath = decodeURIComponent(encodedPath);
  try {
    await fetch('/api/pipeline/override', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ source_path: fullPath, new_action: 'keep' })
    });
    // Reload plan to refresh calculations and UI
    await loadReviewPlan();
  } catch (err) {
    alert(`Failed to override: ${err}`);
  }
}

async function toggleActionItem(encodedPath, newAction) {
  const fullPath = decodeURIComponent(encodedPath);
  try {
    await fetch('/api/pipeline/override', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ source_path: fullPath, new_action: newAction })
    });
    await loadReviewPlan();
  } catch (err) {
    alert(`Failed to update item: ${err}`);
  }
}

// STEP 5: Execution
async function executeActionPlan() {
  const confirmed = confirm("Are you sure you want to execute the curation plan? Files marked for action will be processed.");
  if (!confirmed) return;

  goToStep(5);
  document.getElementById('executing-state').classList.remove('hidden');
  document.getElementById('finished-state').classList.add('hidden');
  document.getElementById('btn-restart').classList.add('hidden');

  try {
    const res = await fetch('/api/pipeline/execute', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({})
    });
    if (!res.ok) throw new Error("Execution request failed");

    // Poll execution status
    const pollExec = setInterval(async () => {
      const stRes = await fetch('/api/pipeline/execution_result');
      const st = await stRes.json();
      if (!st.is_executing && st.result) {
        clearInterval(pollExec);
        renderExecutionFinished(st.result);
      }
    }, 800);
  } catch (err) {
    alert(`Execution failed: ${err.message}`);
  }
}

function renderExecutionFinished(res) {
  document.getElementById('executing-state').classList.add('hidden');
  document.getElementById('finished-state').classList.remove('hidden');
  document.getElementById('btn-restart').classList.remove('hidden');

  const reportBox = document.getElementById('execution-report-box');
  const errorCount = res.errors ? res.errors.length : 0;

  reportBox.innerHTML = `
    <div style="margin-bottom: 12px;"><b>Status:</b> ${res.status.toUpperCase()}</div>
    <div style="margin-bottom: 12px;"><b>Processed Files:</b> ${res.processed}</div>
    <div style="margin-bottom: 12px;"><b>Errors Encountered:</b> ${errorCount}</div>
    ${errorCount > 0 ? `
      <div style="color: var(--accent-red); margin-top: 10px;">
        <b>Error Log:</b>
        <ul>${res.errors.map(e => `<li>${e}</li>`).join('')}</ul>
      </div>
    ` : ''}
  `;
}

// Event Listeners Initialization
document.addEventListener('DOMContentLoaded', () => {
  // Step 1
  document.getElementById('btn-detect-systems').addEventListener('click', detectSystems);
  document.getElementById('btn-select-all-systems').addEventListener('click', () => {
    appState.selectedSystems = new Set(Object.keys(appState.availableSystems));
    renderSystems();
  });
  document.getElementById('btn-deselect-all-systems').addEventListener('click', () => {
    appState.selectedSystems.clear();
    renderSystems();
  });
  document.getElementById('btn-to-step-2').addEventListener('click', () => goToStep(2));

  // Step 2
  document.getElementById('btn-back-to-step-1').addEventListener('click', () => goToStep(1));
  document.getElementById('btn-start-analysis').addEventListener('click', startAnalysis);

  // Action mode toggles
  document.getElementById('action-mode').addEventListener('change', (e) => {
    const val = e.target.value;
    document.getElementById('quarantine-path-group').classList.toggle('hidden', val !== 'quarantine');
    document.getElementById('target-path-group').classList.toggle('hidden', val !== 'copy');
  });

  // Step 3
  document.getElementById('btn-to-review').addEventListener('click', () => goToStep(4));

  // Step 4
  document.getElementById('btn-back-to-step-2-from-4').addEventListener('click', () => goToStep(2));
  document.getElementById('btn-execute-plan').addEventListener('click', executeActionPlan);

  // Review Tabs
  document.querySelectorAll('.tab-btn').forEach(btn => {
    btn.addEventListener('click', (e) => {
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
      document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
      const target = e.target.getAttribute('data-tab');
      e.target.classList.add('active');
      document.getElementById(target).classList.add('active');
    });
  });

  // Step 5
  document.getElementById('btn-restart').addEventListener('click', () => goToStep(1));

  // Initial detection check
  detectSystems();
  checkDatabaseStatus();
});


// === Feature Hub & Transfer / Directory Comparison ===
const compareState = {
  data: null,
  filterStatus: 'all',
  filterSystem: 'all',
  searchQuery: '',
  systemMasters: {},
  actions: {},
};

const ACTION_LABELS = {
  skip: 'Skip (Keep as-is)',
  copy_a_to_b: 'Copy A → B',
  copy_b_to_a: 'Copy B → A',
  move_a_to_b: 'Move A → B (Free A)',
  move_b_to_a: 'Move B → A (Free B)',
  replace_b_with_a: 'Replace B with A',
  replace_a_with_b: 'Replace A with B',
  delete_a: 'Delete from A',
  delete_b: 'Delete from B',
  delete_both: 'Delete from Both',
};

function openMode(mode) {
  const hubView = document.getElementById('view-hub');
  const transferView = document.getElementById('view-transfer');
  const stepper = document.getElementById('wizard-stepper');
  const backBtn = document.getElementById('btn-back-hub');

  hubView.classList.toggle('active', mode === 'hub');
  hubView.classList.toggle('hidden', mode !== 'hub');

  transferView.classList.toggle('active', mode === 'transfer');
  transferView.classList.toggle('hidden', mode !== 'transfer');

  const isCuration = mode === 'curation';
  stepper.classList.toggle('hidden', !isCuration);
  backBtn.classList.toggle('hidden', mode === 'hub');

  if (isCuration) {
    goToStep(appState.currentStep || 1);
  } else {
    steps.forEach(s => { if (s) s.classList.remove('active'); });
  }
}

function parseSystemMapping(raw) {
  const mapping = {};
  if (!raw) return mapping;
  raw.split(',').forEach(pair => {
    const [k, v] = pair.split('=').map(s => (s || '').trim().toLowerCase());
    if (k && v) mapping[k] = v;
  });
  return mapping;
}

function escapeHtml(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

let comparePollTimer = null;

function formatElapsed(seconds) {
  const s = Math.max(0, Number(seconds) || 0);
  if (s < 60) return `${s.toFixed(1)}s`;
  const totalSec = Math.floor(s);
  const hrs = Math.floor(totalSec / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const remSec = totalSec % 60;
  if (hrs > 0) return `${hrs}h ${String(mins).padStart(2, '0')}m ${String(remSec).padStart(2, '0')}s`;
  return `${mins}m ${String(remSec).padStart(2, '0')}s`;
}

async function pollComparisonStatus() {
  const statusEl = document.getElementById('cmp-status-msg');
  const btn = document.getElementById('btn-run-compare');
  const progressCard = document.getElementById('cmp-progress-card');
  const phaseEl = document.getElementById('cmp-progress-phase');
  const elapsedEl = document.getElementById('cmp-progress-elapsed');
  const countEl = document.getElementById('cmp-progress-count');
  const detailEl = document.getElementById('cmp-progress-detail');
  const cancelBtn = document.getElementById('btn-cancel-compare');

  try {
    const res = await fetch('/api/transfer/compare/status');
    const st = await res.json();

    phaseEl.textContent = st.phase || 'Scanning...';
    elapsedEl.textContent = formatElapsed(st.elapsed_seconds);
    countEl.textContent = `${st.count} files processed`;
    detailEl.textContent = st.detail || '';

    if (st.is_running) {
      comparePollTimer = setTimeout(pollComparisonStatus, 400);
      return;
    }

    progressCard.classList.add('hidden');
    btn.disabled = false;
    cancelBtn.disabled = false;

    if (st.status === 'completed' && st.result) {
      const data = st.result;
      compareState.data = data;
      compareState.actions = {};
      data.entries.forEach(entry => {
        compareState.actions[entry.id] = entry.recommended_action;
      });
      statusEl.textContent = `Compared ${data.entries.length} titles across ${Object.keys(data.systems).length} systems in ${formatElapsed(st.elapsed_seconds)}.`;
      document.getElementById('cmp-results').classList.remove('hidden');
      renderComparisonResults();
    } else if (st.status === 'cancelled') {
      statusEl.textContent = `Scan stopped by user after ${formatElapsed(st.elapsed_seconds)}.`;
    } else if (st.status === 'error') {
      statusEl.textContent = `Error: ${st.error || 'Comparison failed'}`;
    }
  } catch (err) {
    progressCard.classList.add('hidden');
    btn.disabled = false;
    statusEl.textContent = `Error polling status: ${err.message}`;
  }
}

async function cancelComparison() {
  const cancelBtn = document.getElementById('btn-cancel-compare');
  cancelBtn.disabled = true;
  document.getElementById('cmp-progress-phase').textContent = 'Stopping scan...';
  try {
    await fetch('/api/transfer/compare/cancel', { method: 'POST' });
  } catch (_) {
    // Polling will pick up final state
  }
}

async function runComparison() {
  const dirA = document.getElementById('cmp-dir-a').value.trim();
  const dirB = document.getElementById('cmp-dir-b').value.trim();
  const master = document.getElementById('cmp-master').value || null;
  const mode = document.getElementById('cmp-mode').value;
  const matchBy = document.getElementById('cmp-match-by').value;
  const sysMapRaw = document.getElementById('cmp-sys-map').value;
  const statusEl = document.getElementById('cmp-status-msg');
  const btn = document.getElementById('btn-run-compare');
  const progressCard = document.getElementById('cmp-progress-card');

  if (!dirA || !dirB) {
    alert('Please enter both Directory A and Directory B paths.');
    return;
  }

  if (comparePollTimer) clearTimeout(comparePollTimer);
  btn.disabled = true;
  document.getElementById('btn-cancel-compare').disabled = false;
  document.getElementById('cmp-results').classList.add('hidden');
  progressCard.classList.remove('hidden');
  document.getElementById('cmp-progress-phase').textContent = 'Starting scan...';
  document.getElementById('cmp-progress-elapsed').textContent = '0.0s';
  document.getElementById('cmp-progress-count').textContent = '0 files processed';
  document.getElementById('cmp-progress-detail').textContent = '';
  statusEl.textContent = 'Scan in progress...';

  try {
    const res = await fetch('/api/transfer/compare/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        dir_a: dirA,
        dir_b: dirB,
        master,
        system_masters: compareState.systemMasters,
        system_mapping: parseSystemMapping(sysMapRaw),
        mode,
        match_by: matchBy,
        use_cache: !document.getElementById('cmp-force-rescan').checked,
      }),
    });

    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || 'Failed to start comparison');
    }

    pollComparisonStatus();
  } catch (err) {
    progressCard.classList.add('hidden');
    btn.disabled = false;
    statusEl.textContent = `Error: ${err.message}`;
  }
}

function renderComparisonResults() {
  const data = compareState.data;
  if (!data) return;

  const s = data.summary;
  document.getElementById('cmp-stats-grid').innerHTML = `
    <div class="cmp-stat-box">
      <div class="cmp-stat-label">Directory A</div>
      <div class="cmp-stat-value">${s.count_a} ROMs</div>
      <div class="cmp-stat-sub">${formatBytes(s.size_a_bytes)} &bull; Free: ${formatBytes(data.free_space_a_bytes)}</div>
    </div>
    <div class="cmp-stat-box">
      <div class="cmp-stat-label">Directory B</div>
      <div class="cmp-stat-value">${s.count_b} ROMs</div>
      <div class="cmp-stat-sub">${formatBytes(s.size_b_bytes)} &bull; Free: ${formatBytes(data.free_space_b_bytes)}</div>
    </div>
    <div class="cmp-stat-box">
      <div class="cmp-stat-label">Conflicts</div>
      <div class="cmp-stat-value">${s.conflict}</div>
      <div class="cmp-stat-sub">Identical: ${s.identical}</div>
    </div>
    <div class="cmp-stat-box">
      <div class="cmp-stat-label">Unique</div>
      <div class="cmp-stat-value">${s.only_a} A / ${s.only_b} B</div>
      <div class="cmp-stat-sub">Unwanted flagged: ${s.unwanted}</div>
    </div>
  `;

  // Per-system breakdown & system filter options
  const sysListEl = document.getElementById('cmp-systems-list');
  const sysSelectEl = document.getElementById('cmp-filter-system');
  const sysNames = Object.keys(data.systems);

  sysSelectEl.innerHTML = '<option value="all">All Systems</option>' +
    sysNames.map(sys => `<option value="${escapeHtml(sys)}">${escapeHtml(sys.toUpperCase())}</option>`).join('');
  sysSelectEl.value = compareState.filterSystem;

  sysListEl.innerHTML = sysNames.map(sys => {
    const info = data.systems[sys];
    const override = compareState.systemMasters[sys] || '';
    return `
      <div class="cmp-sys-row">
        <div class="cmp-sys-top">
          <span>${escapeHtml(sys.toUpperCase())}</span>
          <select class="cmp-sys-master-select" data-system="${escapeHtml(sys)}">
            <option value="" ${override === '' ? 'selected' : ''}>Global (${escapeHtml(data.master || 'Score')})</option>
            <option value="a" ${override === 'a' ? 'selected' : ''}>Master: A</option>
            <option value="b" ${override === 'b' ? 'selected' : ''}>Master: B</option>
          </select>
        </div>
        <div class="cmp-sys-meta">
          <span>A: ${info.count_a} (${formatBytes(info.size_a_bytes)})</span>
          <span>B: ${info.count_b} (${formatBytes(info.size_b_bytes)})</span>
        </div>
        <div class="cmp-sys-meta">
          <span>Conflicts: ${info.conflict}</span>
          <span>Only A: ${info.only_a} &bull; Only B: ${info.only_b}</span>
        </div>
      </div>
    `;
  }).join('');

  document.querySelectorAll('.cmp-sys-master-select').forEach(sel => {
    sel.addEventListener('change', (e) => {
      const sys = e.target.getAttribute('data-system');
      const val = e.target.value;
      if (val) compareState.systemMasters[sys] = val;
      else delete compareState.systemMasters[sys];
      runComparison();
    });
  });

  renderComparisonTable();
}

function renderPlanSummaryBar() {
  const counts = {};
  Object.values(compareState.actions).forEach(act => {
    counts[act] = (counts[act] || 0) + 1;
  });
  const copyCount = (counts.copy_a_to_b || 0) + (counts.copy_b_to_a || 0);
  const moveCount = (counts.move_a_to_b || 0) + (counts.move_b_to_a || 0);
  const replaceCount = (counts.replace_b_with_a || 0) + (counts.replace_a_with_b || 0);
  const deleteCount = (counts.delete_a || 0) + (counts.delete_b || 0) + (counts.delete_both || 0);
  const skipCount = counts.skip || 0;

  document.getElementById('cmp-plan-bar').innerHTML = `
    <strong>Current Plan:</strong>
    <span>Copy: <strong>${copyCount}</strong></span>
    <span>Move: <strong>${moveCount}</strong></span>
    <span>Replace: <strong>${replaceCount}</strong></span>
    <span>Delete: <strong>${deleteCount}</strong></span>
    <span>Skip: <strong>${skipCount}</strong></span>
  `;
}

function formatRomCell(rom, isUnwanted) {
  if (!rom) return '<span class="hint">—</span>';
  const tags = (rom.tags || []).join(', ');
  const unwantedBadge = isUnwanted ? '<span class="badge-status badge-unwanted">Unwanted</span>' : '';
  return `
    <div class="cmp-file-name">${escapeHtml(rom.filename)} ${unwantedBadge}</div>
    <div class="cmp-file-meta">${formatBytes(rom.size_bytes)} &bull; Score: ${rom.score.toFixed(1)}${tags ? ' &bull; ' + escapeHtml(tags) : ''}</div>
  `;
}

function renderComparisonTable() {
  const data = compareState.data;
  if (!data) return;

  renderPlanSummaryBar();

  const q = compareState.searchQuery.toLowerCase();
  const filtered = data.entries.filter(e => {
    if (compareState.filterSystem !== 'all' && e.system !== compareState.filterSystem) return false;
    if (compareState.filterStatus === 'unwanted' && !e.unwanted_a && !e.unwanted_b) return false;
    if (compareState.filterStatus !== 'all' && compareState.filterStatus !== 'unwanted' && e.status !== compareState.filterStatus) return false;
    if (q) {
      const hay = `${e.key} ${e.rom_a?.filename || ''} ${e.rom_b?.filename || ''}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const tbody = document.getElementById('cmp-table-body');
  if (filtered.length === 0) {
    tbody.innerHTML = '<tr><td colspan="7" class="empty-placeholder">No entries match the current filters.</td></tr>';
    return;
  }

  tbody.innerHTML = filtered.slice(0, 500).map(e => {
    const currentAction = compareState.actions[e.id] || e.recommended_action;
    const options = Object.entries(ACTION_LABELS).map(([val, label]) =>
      `<option value="${val}" ${currentAction === val ? 'selected' : ''}>${label}</option>`
    ).join('');

    return `
      <tr>
        <td>${escapeHtml(e.system.toUpperCase())}</td>
        <td>${escapeHtml(e.key)}</td>
        <td>${formatRomCell(e.rom_a, e.unwanted_a)}</td>
        <td>${formatRomCell(e.rom_b, e.unwanted_b)}</td>
        <td><span class="badge-status badge-${escapeHtml(e.status)}">${escapeHtml(e.status.replace('_', ' '))}</span></td>
        <td><select class="cmp-action-select" data-entry-id="${escapeHtml(e.id)}">${options}</select></td>
        <td class="hint">${escapeHtml(e.reason)}</td>
      </tr>
    `;
  }).join('');

  document.querySelectorAll('.cmp-action-select').forEach(sel => {
    sel.addEventListener('change', (ev) => {
      const id = ev.target.getAttribute('data-entry-id');
      compareState.actions[id] = ev.target.value;
      renderPlanSummaryBar();
    });
  });
}

document.addEventListener('DOMContentLoaded', () => {
  document.getElementById('card-open-curation').addEventListener('click', () => openMode('curation'));
  document.getElementById('card-open-transfer').addEventListener('click', () => openMode('transfer'));
  document.getElementById('btn-back-hub').addEventListener('click', () => openMode('hub'));

  document.getElementById('btn-run-compare').addEventListener('click', runComparison);
  document.getElementById('btn-cancel-compare').addEventListener('click', cancelComparison);

  document.querySelectorAll('#cmp-filters .filter-pill').forEach(pill => {
    pill.addEventListener('click', (e) => {
      document.querySelectorAll('#cmp-filters .filter-pill').forEach(p => p.classList.remove('active'));
      e.target.classList.add('active');
      compareState.filterStatus = e.target.getAttribute('data-filter');
      renderComparisonTable();
    });
  });

  document.getElementById('cmp-filter-system').addEventListener('change', (e) => {
    compareState.filterSystem = e.target.value;
    renderComparisonTable();
  });

  document.getElementById('cmp-search').addEventListener('input', (e) => {
    compareState.searchQuery = e.target.value;
    renderComparisonTable();
  });

  // Start on Feature Hub
  openMode('hub');
});


// === In-App Folder Picker ===
const pickerState = {
  targetInputId: null,
  currentPath: '',
  parentPath: null,
};

async function loadPickerPath(path) {
  const listEl = document.getElementById('picker-list');
  const currentEl = document.getElementById('picker-current-path');
  const upBtn = document.getElementById('btn-picker-up');
  const selectBtn = document.getElementById('btn-picker-select');

  listEl.innerHTML = '<div class="empty-placeholder">Loading folders...</div>';

  try {
    const url = path ? `/api/fs/browse?path=${encodeURIComponent(path)}` : '/api/fs/browse';
    const res = await fetch(url);
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || 'Failed to browse path');
    }
    const data = await res.json();
    pickerState.currentPath = data.current || '';
    pickerState.parentPath = data.parent;

    currentEl.value = pickerState.currentPath || 'My Computer (Drives)';
    upBtn.disabled = pickerState.parentPath === null;
    selectBtn.disabled = !pickerState.currentPath;

    if (!data.entries.length) {
      listEl.innerHTML = '<div class="empty-placeholder">No subfolders in this directory.</div>';
      return;
    }

    listEl.innerHTML = data.entries.map(entry => `
      <div class="picker-item" data-path="${escapeHtml(entry.path)}">
        <span>📁</span>
        <span>${escapeHtml(entry.name)}</span>
      </div>
    `).join('');

    listEl.querySelectorAll('.picker-item').forEach(item => {
      item.addEventListener('click', () => {
        loadPickerPath(item.getAttribute('data-path'));
      });
    });
  } catch (err) {
    // If initial path doesn't exist, fall back to drive list
    if (path) {
      loadPickerPath('');
    } else {
      listEl.innerHTML = `<div class="empty-placeholder">Error: ${escapeHtml(err.message)}</div>`;
    }
  }
}

function openFolderPicker(targetInputId) {
  pickerState.targetInputId = targetInputId;
  const existing = document.getElementById(targetInputId).value.trim();
  document.getElementById('folder-picker-modal').classList.remove('hidden');
  loadPickerPath(existing);
}

function closeFolderPicker() {
  document.getElementById('folder-picker-modal').classList.add('hidden');
}

document.addEventListener('DOMContentLoaded', () => {
  document.getElementById('btn-browse-dir-a').addEventListener('click', () => openFolderPicker('cmp-dir-a'));
  document.getElementById('btn-browse-dir-b').addEventListener('click', () => openFolderPicker('cmp-dir-b'));
  document.getElementById('btn-picker-close').addEventListener('click', closeFolderPicker);
  document.getElementById('btn-picker-up').addEventListener('click', () => {
    if (pickerState.parentPath !== null) {
      loadPickerPath(pickerState.parentPath);
    }
  });
  document.getElementById('btn-picker-select').addEventListener('click', () => {
    if (pickerState.targetInputId && pickerState.currentPath) {
      document.getElementById(pickerState.targetInputId).value = pickerState.currentPath;
    }
    closeFolderPicker();
  });
});


// === Transfer Execution (Pre-Flight + Confirmed Execute + Progress) ===
let txPollTimer = null;

function buildTransferItemsPayload() {
  if (!compareState.data) return [];
  return compareState.data.entries.map(e => ({
    id: e.id,
    system: e.system,
    action: compareState.actions[e.id] || e.recommended_action || 'skip',
    rom_a: e.rom_a,
    rom_b: e.rom_b,
  }));
}

async function runTransferExecution() {
  if (!compareState.data) return;
  const items = buildTransferItemsPayload();
  const actionable = items.filter(it => it.action !== 'skip');
  if (actionable.length === 0) {
    alert('No actionable items in the current plan (everything is set to Skip).');
    return;
  }

  const deleteMode = document.getElementById('cmp-delete-mode').value;
  const execBtn = document.getElementById('btn-execute-transfer');
  const resultCard = document.getElementById('tx-result-card');
  execBtn.disabled = true;
  resultCard.classList.add('hidden');

  try {
    // 1. Pre-flight check
    const pfRes = await fetch('/api/transfer/preflight', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        dir_a: compareState.data.dir_a,
        dir_b: compareState.data.dir_b,
        items,
        delete_mode: deleteMode,
      }),
    });
    if (!pfRes.ok) {
      const err = await pfRes.json();
      throw new Error(err.detail || 'Pre-flight check failed');
    }
    const pf = await pfRes.json();
    if (!pf.ok) {
      alert('Pre-flight check blocked execution:\n\n' + pf.errors.join('\n'));
      execBtn.disabled = false;
      return;
    }

    const msg =
      `Ready to execute ${actionable.length} action(s).\n\n` +
      `Copy to A: ${formatBytes(pf.bytes_needed_a)} (Free: ${formatBytes(pf.free_space_a)})\n` +
      `Copy to B: ${formatBytes(pf.bytes_needed_b)} (Free: ${formatBytes(pf.free_space_b)})\n` +
      `Removal mode: ${deleteMode === 'quarantine' ? 'Move to _Quarantine (Safe)' : 'DELETE PERMANENTLY'}\n\n` +
      `Proceed?`;

    if (!confirm(msg)) {
      execBtn.disabled = false;
      return;
    }

    // 2. Start execution
    const startRes = await fetch('/api/transfer/execute/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        dir_a: compareState.data.dir_a,
        dir_b: compareState.data.dir_b,
        items,
        delete_mode: deleteMode,
        confirmed: true,
      }),
    });
    if (!startRes.ok) {
      const err = await startRes.json();
      throw new Error(err.detail || 'Failed to start transfer');
    }

    document.getElementById('tx-progress-card').classList.remove('hidden');
    document.getElementById('btn-cancel-transfer').disabled = false;
    pollTransferStatus();
  } catch (err) {
    alert(`Transfer error: ${err.message}`);
    execBtn.disabled = false;
  }
}

async function pollTransferStatus() {
  const progressCard = document.getElementById('tx-progress-card');
  const resultCard = document.getElementById('tx-result-card');
  const execBtn = document.getElementById('btn-execute-transfer');

  try {
    const res = await fetch('/api/transfer/execute/status');
    const st = await res.json();

    const pct = st.total > 0 ? Math.round((st.current / st.total) * 100) : 0;
    document.getElementById('tx-progress-bar').style.width = `${pct}%`;
    document.getElementById('tx-progress-elapsed').textContent = formatElapsed(st.elapsed_seconds);
    document.getElementById('tx-progress-count').textContent = `${st.current} / ${st.total} items (${pct}%)`;
    document.getElementById('tx-progress-detail').textContent = st.detail || '';

    if (st.is_running) {
      txPollTimer = setTimeout(pollTransferStatus, 400);
      return;
    }

    progressCard.classList.add('hidden');
    execBtn.disabled = false;
    resultCard.classList.remove('hidden');

    if (st.status === 'completed' && st.result) {
      const r = st.result;
      const hasErrors = r.failed > 0 || r.cancelled;
      const heading = r.cancelled
        ? 'Transfer Stopped by User'
        : r.failed > 0
          ? 'Transfer Completed with Errors'
          : 'Transfer Complete!';
      const errHtml = (r.errors && r.errors.length)
        ? `<div class="cmp-file-meta" style="color:var(--accent-red);margin-top:10px;"><strong>Errors:</strong><br>${r.errors.map(escapeHtml).join('<br>')}</div>`
        : '';

      resultCard.innerHTML = `
        <h3 style="color:${hasErrors ? 'var(--accent-yellow)' : 'var(--accent-green)'};margin-bottom:8px;">${heading}</h3>
        <div class="cmp-plan-bar" style="margin-bottom:0;">
          <span>Copied: <strong>${r.copied}</strong></span>
          <span>Moved: <strong>${r.moved}</strong></span>
          <span>Replaced: <strong>${r.replaced}</strong></span>
          <span>Deleted/Quarantined: <strong>${r.deleted}</strong></span>
          <span>Failed: <strong>${r.failed}</strong></span>
          <span>Freed A: <strong>${formatBytes(r.bytes_freed_a)}</strong></span>
          <span>Freed B: <strong>${formatBytes(r.bytes_freed_b)}</strong></span>
        </div>
        ${errHtml}
      `;
    } else {
      resultCard.innerHTML = `<h3 style="color:var(--accent-red);">Transfer Failed</h3><p class="hint">${escapeHtml(st.error || 'Unknown error')}</p>`;
    }
  } catch (err) {
    progressCard.classList.add('hidden');
    execBtn.disabled = false;
  }
}

async function cancelTransferExecution() {
  const btn = document.getElementById('btn-cancel-transfer');
  btn.disabled = true;
  document.getElementById('tx-progress-title').textContent = 'Stopping after current file...';
  try {
    await fetch('/api/transfer/execute/cancel', { method: 'POST' });
  } catch (_) {}
}

document.addEventListener('DOMContentLoaded', () => {
  document.getElementById('btn-execute-transfer').addEventListener('click', runTransferExecution);
  document.getElementById('btn-cancel-transfer').addEventListener('click', cancelTransferExecution);
});
