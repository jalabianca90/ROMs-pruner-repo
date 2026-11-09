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
