(function() {
  const params = new URLSearchParams(window.location.search);
  const key = params.get('key');
  if (key !== 'dr-access-2026') {
    document.addEventListener('DOMContentLoaded', () => {
      document.body.innerHTML = '<div style="height:100%;display:flex;align-items:center;justify-content:center;background:#0B1120;color:#94A3B8;font-family:sans-serif"><div style="text-align:center"><div style="font-size:20px;font-weight:600;color:#E2E8F0;margin-bottom:8px">Dynamic Resonance</div><div style="font-size:13px">Access this service through the portal</div></div></div>';
    });
    return;
  }
  if (params.get('embedded') === 'true') {
    document.addEventListener('DOMContentLoaded', () => {
      const topBar = document.querySelector('.top-bar');
      if (topBar) topBar.style.display = 'none';
      const logo = document.querySelector('.logo');
      if (logo) logo.style.display = 'none';
    });
  }
})();

// ── Countries ────────────────────────────────────────
const COUNTRIES = [
  // Top 10 — visible tabs
  { code: "LT", flag: "\u{1F1F1}\u{1F1F9}", name: "Lithuania", base: "eu" },
  { code: "RU", flag: "\u{1F1F7}\u{1F1FA}", name: "Russia", base: "ru" },
  { code: "US", flag: "\u{1F1FA}\u{1F1F8}", name: "USA", base: "eu" },
  { code: "CN", flag: "\u{1F1E8}\u{1F1F3}", name: "China", base: "eu" },
  { code: "ES", flag: "\u{1F1EA}\u{1F1F8}", name: "Spain", base: "eu" },
  { code: "IT", flag: "\u{1F1EE}\u{1F1F9}", name: "Italy", base: "eu" },
  { code: "DE", flag: "\u{1F1E9}\u{1F1EA}", name: "Germany", base: "eu" },
  { code: "FR", flag: "\u{1F1EB}\u{1F1F7}", name: "France", base: "eu" },
  { code: "GB", flag: "\u{1F1EC}\u{1F1E7}", name: "United Kingdom", base: "eu" },
  { code: "TR", flag: "\u{1F1F9}\u{1F1F7}", name: "Turkey", base: "eu" },
  // Dropdown
  { code: "KR", flag: "\u{1F1F0}\u{1F1F7}", name: "South Korea", base: "eu" },
  { code: "AE", flag: "\u{1F1E6}\u{1F1EA}", name: "UAE", base: "eu" },
  { code: "PL", flag: "\u{1F1F5}\u{1F1F1}", name: "Poland", base: "eu" },
  { code: "PT", flag: "\u{1F1F5}\u{1F1F9}", name: "Portugal", base: "eu" },
  { code: "FI", flag: "\u{1F1EB}\u{1F1EE}", name: "Finland", base: "eu" },
  { code: "IL", flag: "\u{1F1EE}\u{1F1F1}", name: "Israel", base: "eu" },
  { code: "VN", flag: "\u{1F1FB}\u{1F1F3}", name: "Vietnam", base: "eu" },
  { code: "KZ", flag: "\u{1F1F0}\u{1F1FF}", name: "Kazakhstan", base: "eu" },
  { code: "UZ", flag: "\u{1F1FA}\u{1F1FF}", name: "Uzbekistan", base: "eu" },
  { code: "BY", flag: "\u{1F1E7}\u{1F1FE}", name: "Belarus", base: "eu" },
  { code: "AM", flag: "\u{1F1E6}\u{1F1F2}", name: "Armenia", base: "eu" },
  { code: "AZ", flag: "\u{1F1E6}\u{1F1FF}", name: "Azerbaijan", base: "eu" },
  { code: "GE", flag: "\u{1F1EC}\u{1F1EA}", name: "Georgia", base: "eu" },
  { code: "KG", flag: "\u{1F1F0}\u{1F1EC}", name: "Kyrgyzstan", base: "eu" },
  { code: "LV", flag: "\u{1F1F1}\u{1F1FB}", name: "Latvia", base: "eu" },
];

const TOP_COUNT = 10;
const SUPPORTED_COUNTRIES = new Set(["LT", "RU"]);

// ── State ────────────────────────────────────────────
let tasks = {};          // { taskId: { ...taskData, logs: [], sse: EventSource|null } }
let activeTaskId = null; // currently viewed task
let currentCountry = 'LT';
let currentCodeBase = 'eu';
let timerInterval = null; // live elapsed timer for active task

// ── Phase-based progress mapping ─────────────────────
// Each phase maps to [startPct, endPct]
const PHASE_RANGES = {
    '1':   [0,   30],
    '1.5': [30,  40],
    '2':   [40,  50],
    '3':   [50,  70],
    '4':   [70,  85],
    '4.5': [85,  95],
    '5':   [95, 100],
};

const PHASE_NAMES = {
    '1':   'Fetching pages',
    '1.5': 'Extracting data',
    '2':   'Categorizing',
    '3':   'Classification',
    '4':   'Verification',
    '4.5': 'Arbitration',
    '5':   'Assembling output',
};

// ── DOM refs ─────────────────────────────────────────
const $fileList       = document.getElementById('file-list');
const $fileListEmpty  = document.getElementById('file-list-empty');
const $btnAddFile     = document.getElementById('btn-add-file');
const $countryTabs    = document.getElementById('country-tabs');
const $progressArea   = document.getElementById('progress-area');
const $progressFill   = document.getElementById('progress-bar-fill');
const $progressPct    = document.getElementById('progress-pct');
const $btnStop        = document.getElementById('btn-stop');
const $phaseStatus    = document.getElementById('phase-status');
const $phaseLabel     = document.getElementById('phase-label');
const $elapsedTimer   = document.getElementById('elapsed-timer');
const $console        = document.getElementById('console');
const $consoleEmpty   = document.getElementById('console-empty');
const $modalOverlay   = document.getElementById('modal-overlay');
const $dropzone       = document.getElementById('dropzone');
const $fileInput      = document.getElementById('file-input');
const $uploadForm     = document.getElementById('upload-form');
const $uploadFileName = document.getElementById('upload-file-name');
const $uploadFileRows = document.getElementById('upload-file-rows');
const $customFilename = document.getElementById('custom-filename');
const $btnModalCancel = document.getElementById('btn-modal-cancel');
const $btnModalStart  = document.getElementById('btn-modal-start');
const $btnDownload    = document.getElementById('btn-download');

// Dashboard refs
const $totalRows      = document.getElementById('dash-total-rows');
const $totalPct       = document.getElementById('dash-total-pct');
const $totalVerified  = document.getElementById('dash-total-verified');
const $totalFlagged   = document.getElementById('dash-total-flagged');
const $totalAiTime    = document.getElementById('dash-total-ai-time');
const $totalHumanTime = document.getElementById('dash-total-human-time');
const $totalBar       = document.getElementById('total-stacked-bar');
const $currRows       = document.getElementById('dash-current-rows');
const $currPct        = document.getElementById('dash-current-pct');
const $currVerified   = document.getElementById('dash-current-verified');
const $currFlagged    = document.getElementById('dash-current-flagged');
const $currAiTime     = document.getElementById('dash-current-ai-time');
const $currHumanTime  = document.getElementById('dash-current-human-time');
const $currBar        = document.getElementById('current-stacked-bar');

let pendingUploadFile = null;

// ── Utility ──────────────────────────────────────────

function formatTime(seconds) {
    if (!seconds || seconds < 0) return '0s';
    if (seconds < 60) return Math.round(seconds) + 's';
    if (seconds < 3600) return Math.floor(seconds / 60) + 'm ' + Math.round(seconds % 60) + 's';
    return (seconds / 3600).toFixed(1) + 'h';
}

function formatHumanTime(totalRows) {
    const mins = totalRows * 3;
    if (mins < 60) return mins + 'm';
    return (mins / 60).toFixed(1) + 'h';
}

function formatElapsed(seconds) {
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const s = seconds % 60;
    const mm = String(m).padStart(2, '0');
    const ss = String(s).padStart(2, '0');
    if (h > 0) return `${h}:${mm}:${ss}`;
    return `${mm}:${ss}`;
}

function startTimer() {
    stopTimer();
    timerInterval = setInterval(() => {
        const t = activeTaskId ? tasks[activeTaskId] : null;
        if (!t || t.status !== 'processing' || !t._timerStart) {
            stopTimer();
            return;
        }
        const elapsed = Math.floor((Date.now() - t._timerStart) / 1000);
        $elapsedTimer.textContent = formatElapsed(elapsed);
    }, 1000);
}

function stopTimer() {
    if (timerInterval) {
        clearInterval(timerInterval);
        timerInterval = null;
    }
}

function statusDotClass(status) {
    if (status === 'completed') return 'done';
    if (status === 'processing') return 'processing';
    if (status === 'failed') return 'failed';
    if (status === 'cancelled') return 'cancelled';
    return 'uploaded';
}

function statusLabel(status) {
    const s = (typeof I18N !== 'undefined' && typeof currentLang !== 'undefined')
        ? (I18N[currentLang] || I18N.en) : {};
    const map = {
        uploaded: s['status-ready'] || 'Ready',
        queued: s['status-queued'] || 'Queued',
        processing: s['status-processing'] || 'Processing...',
        completed: s['status-done'] || 'Done',
        failed: s['status-failed'] || 'Failed',
        cancelled: s['status-cancelled'] || 'Cancelled',
    };
    return map[status] || status;
}

function activeCount() {
    return Object.values(tasks).filter(t =>
        ['uploaded', 'queued', 'processing'].includes(t.status)
    ).length;
}

// ── Phase detection from log lines ───────────────────

function detectPhaseFromLine(line) {
    // Match patterns like "Фаза 1:", "Фаза 1.5:", "Фаза 4.5:", "Phase 3:"
    const m = line.match(/(?:Фаза|Phase)\s+(\d+(?:\.\d+)?)/i);
    if (m) return m[1];
    return null;
}

function parsePhaseProgress(task) {
    // Calculate progress percentage based on current phase + intra-phase progress
    const phase = task.currentPhase;
    if (!phase || !PHASE_RANGES[phase]) return 0;

    const [start, end] = PHASE_RANGES[phase];
    const total = task.progress_total || task.total_rows || 0;
    const current = task.progress_current || 0;

    if (total <= 0) return start;
    const intra = Math.min(current / total, 1);
    return Math.round(start + (end - start) * intra);
}

// ── Sidebar ──────────────────────────────────────────

function renderFileList() {
    $fileList.querySelectorAll('.file-item').forEach(el => el.remove());

    const ids = Object.keys(tasks);
    $fileListEmpty.classList.toggle('hidden', ids.length > 0);
    $btnAddFile.disabled = activeCount() >= 3;

    ids.forEach(id => {
        const t = tasks[id];
        const div = document.createElement('div');
        div.className = 'file-item' + (id === activeTaskId ? ' active' : '');
        div.dataset.taskId = id;
        div.innerHTML = `
            <div class="file-dot ${statusDotClass(t.status)}"></div>
            <div class="file-info">
                <div class="file-item-name">${escapeHtml(t.filename)}</div>
                <div class="file-item-meta">${t.total_rows} rows &middot; ${statusLabel(t.status)}</div>
            </div>
            <button class="file-delete" title="Remove">\u2715</button>`;
        div.querySelector('.file-info').addEventListener('click', () => switchToTask(id));
        div.querySelector('.file-dot').addEventListener('click', () => switchToTask(id));
        div.querySelector('.file-delete').addEventListener('click', (e) => {
            e.stopPropagation();
            deleteTask(id);
        });
        $fileList.appendChild(div);
    });
}

function escapeHtml(str) {
    const d = document.createElement('div');
    d.textContent = str;
    return d.innerHTML;
}

async function switchToTask(id) {
    if (!tasks[id]) return;
    activeTaskId = id;

    // Fetch logs if we don't have them yet (recovered tasks)
    const t = tasks[id];
    if (t.logs.length === 0 && t.status !== 'uploaded') {
        await fetchLogsForTask(id);
    }

    renderFileList();
    renderConsole();
    updateCurrentDashboard();
    updateProgressBar();
    updatePhaseStatus();
    updateDownloadButton();

    // Manage timer for the switched-to task
    stopTimer();
    if (t.status === 'processing' && t._timerStart) {
        const elapsed = Math.floor((Date.now() - t._timerStart) / 1000);
        $elapsedTimer.textContent = formatElapsed(elapsed);
        startTimer();
    }
}

// ── Console ──────────────────────────────────────────

function renderConsole() {
    // Remove all log lines, working indicator, but keep consoleEmpty
    $console.querySelectorAll('.log-line, .console-working').forEach(el => el.remove());

    if (!activeTaskId || !tasks[activeTaskId]) {
        $consoleEmpty.classList.remove('hidden');
        return;
    }

    const t = tasks[activeTaskId];
    if (t.logs.length === 0 && t.status === 'uploaded') {
        $consoleEmpty.classList.remove('hidden');
        return;
    }

    $consoleEmpty.classList.add('hidden');
    for (const line of t.logs) {
        appendLogLine(line, false);
    }

    // Terminal status lines
    if (t.status === 'completed' && (t.logs.length === 0 || !t.logs[t.logs.length - 1].startsWith('Done.'))) {
        appendLogLine(`\u2705 Done. ${t.verified} verified, ${t.flagged} flagged. Time: ${formatTime(t.elapsed_seconds)}`, false);
    }
    if (t.status === 'cancelled' && (t.logs.length === 0 || !t.logs[t.logs.length - 1].includes('Stopped'))) {
        appendLogLine('\u{1F6D1} Cancelled by user', false);
    }

    // "Working..." indicator for processing tasks with stale logs
    if (t.status === 'processing') {
        const workingDiv = document.createElement('div');
        workingDiv.className = 'console-working';
        workingDiv.textContent = 'Working...';
        workingDiv.id = 'console-working-indicator';
        $console.appendChild(workingDiv);
    }

    $console.scrollTop = $console.scrollHeight;
}

function appendLogLine(line, animate = true) {
    const div = document.createElement('div');
    div.className = 'log-line' + (line === '' ? ' empty' : '');
    if (!animate) div.style.animation = 'none';
    div.textContent = line;
    $console.appendChild(div);
}

function appendLogToActive(taskId, line) {
    if (taskId !== activeTaskId) return;
    $consoleEmpty.classList.add('hidden');
    // Remove working indicator before appending new line
    const w = document.getElementById('console-working-indicator');
    if (w) w.remove();
    appendLogLine(line, true);
    // Re-add working indicator if still processing
    const t = tasks[taskId];
    if (t && t.status === 'processing') {
        const workingDiv = document.createElement('div');
        workingDiv.className = 'console-working';
        workingDiv.textContent = 'Working...';
        workingDiv.id = 'console-working-indicator';
        $console.appendChild(workingDiv);
    }
    $console.scrollTop = $console.scrollHeight;
}

// ── Phase status (spinner + label) ───────────────────

function updatePhaseStatus() {
    const t = activeTaskId ? tasks[activeTaskId] : null;
    if (!t || !['processing'].includes(t.status)) {
        $phaseStatus.classList.add('hidden');
        stopTimer();
        return;
    }
    $phaseStatus.classList.remove('hidden');
    const phase = t.currentPhase;
    if (phase && PHASE_NAMES[phase]) {
        $phaseLabel.textContent = `Phase ${phase}: ${PHASE_NAMES[phase]}`;
    } else {
        $phaseLabel.textContent = 'Starting...';
    }
}

// ── Progress bar ─────────────────────────────────────

function updateProgressBar() {
    const t = activeTaskId ? tasks[activeTaskId] : null;
    if (!t || t.status !== 'processing') {
        $progressArea.classList.add('hidden');
        return;
    }
    $progressArea.classList.remove('hidden');

    const pct = parsePhaseProgress(t);
    $progressFill.style.width = pct + '%';
    $progressPct.textContent = pct + '%';
    $btnStop.classList.toggle('hidden', t.status !== 'processing');
}

// ── Dashboard ────────────────────────────────────────

function updateTotalDashboard() {
    let rows = 0, verified = 0, flagged = 0, elapsed = 0;
    Object.values(tasks).forEach(t => {
        rows += t.total_rows || 0;
        verified += t.verified || 0;
        flagged += t.flagged || 0;
        elapsed += t.elapsed_seconds || 0;
    });

    $totalRows.textContent = rows;
    const processed = verified + flagged;
    const pct = rows > 0 ? Math.round(verified / rows * 100) : 0;
    $totalPct.textContent = pct + '%';
    $totalVerified.textContent = verified;
    $totalFlagged.textContent = flagged;
    $totalAiTime.textContent = formatTime(elapsed);
    $totalHumanTime.textContent = formatHumanTime(rows);

    if (processed > 0) {
        $totalBar.querySelector('.bar-confirmed').style.width = (verified / processed * 100) + '%';
        $totalBar.querySelector('.bar-review').style.width = (flagged / processed * 100) + '%';
    } else {
        $totalBar.querySelector('.bar-confirmed').style.width = '0%';
        $totalBar.querySelector('.bar-review').style.width = '0%';
    }
}

function updateCurrentDashboard() {
    const t = activeTaskId ? tasks[activeTaskId] : null;
    if (!t) {
        $currRows.textContent = '0';
        $currPct.textContent = '0%';
        $currVerified.textContent = '0';
        $currFlagged.textContent = '0';
        $currAiTime.textContent = '0s';
        $currHumanTime.textContent = '0h';
        $currBar.querySelector('.bar-confirmed').style.width = '0%';
        $currBar.querySelector('.bar-review').style.width = '0%';
        return;
    }

    $currRows.textContent = t.total_rows || 0;
    const processed = (t.verified || 0) + (t.flagged || 0);
    const total = t.total_rows || 0;
    const pct = total > 0 ? Math.round((t.verified || 0) / total * 100) : 0;
    $currPct.textContent = pct + '%';
    $currVerified.textContent = t.verified || 0;
    $currFlagged.textContent = t.flagged || 0;
    $currAiTime.textContent = formatTime(t.elapsed_seconds || 0);
    $currHumanTime.textContent = formatHumanTime(total);

    if (processed > 0) {
        $currBar.querySelector('.bar-confirmed').style.width = ((t.verified || 0) / processed * 100) + '%';
        $currBar.querySelector('.bar-review').style.width = ((t.flagged || 0) / processed * 100) + '%';
    } else {
        $currBar.querySelector('.bar-confirmed').style.width = '0%';
        $currBar.querySelector('.bar-review').style.width = '0%';
    }
}

function updateDownloadButton() {
    const t = activeTaskId ? tasks[activeTaskId] : null;
    $btnDownload.disabled = !(t && t.status === 'completed');
}

// ── Upload modal ─────────────────────────────────────

function openModal() {
    pendingUploadFile = null;
    $uploadForm.classList.remove('show');
    $dropzone.style.display = '';
    $customFilename.value = '';
    $btnModalStart.disabled = true;
    $modalOverlay.classList.add('show');
}

function closeModal() {
    $modalOverlay.classList.remove('show');
    pendingUploadFile = null;
    $fileInput.value = '';
}

$btnAddFile.addEventListener('click', () => {
    if (!SUPPORTED_COUNTRIES.has(currentCountry)) {
        showUnsupportedPopup();
        return;
    }
    openModal();
});
$btnModalCancel.addEventListener('click', closeModal);
$modalOverlay.addEventListener('click', (e) => {
    if (e.target === $modalOverlay) closeModal();
});

// Dropzone
$dropzone.addEventListener('click', () => $fileInput.click());
$dropzone.addEventListener('dragover', (e) => {
    e.preventDefault();
    $dropzone.classList.add('dragover');
});
$dropzone.addEventListener('dragleave', () => $dropzone.classList.remove('dragover'));
$dropzone.addEventListener('drop', (e) => {
    e.preventDefault();
    $dropzone.classList.remove('dragover');
    if (e.dataTransfer.files[0]) selectFile(e.dataTransfer.files[0]);
});
$fileInput.addEventListener('change', () => {
    if ($fileInput.files[0]) selectFile($fileInput.files[0]);
});

function selectFile(file) {
    if (!file.name.endsWith('.xlsx')) {
        alert('Please select an .xlsx file');
        return;
    }
    pendingUploadFile = file;
    $uploadFileName.textContent = file.name;
    $uploadFileRows.textContent = '';
    $dropzone.style.display = 'none';
    $uploadForm.classList.add('show');
    $btnModalStart.disabled = false;
}

// Start button in modal — upload + start
$btnModalStart.addEventListener('click', async () => {
    if (!pendingUploadFile) return;
    $btnModalStart.disabled = true;
    $btnModalStart.textContent = 'Uploading...';

    try {
        const formData = new FormData();
        formData.append('file', pendingUploadFile);
        formData.append('code_base', currentCodeBase);
        const customName = $customFilename.value.trim();
        if (customName) formData.append('custom_filename', customName);

        const resp = await fetch('/api/upload', { method: 'POST', body: formData });
        const data = await resp.json();

        if (!resp.ok) {
            alert(data.error || 'Upload error');
            $btnModalStart.disabled = false;
            $btnModalStart.textContent = i18nStr('btn-start');
            return;
        }

        const id = data.task_id;
        tasks[id] = {
            task_id: id,
            filename: data.filename,
            total_rows: data.row_count,
            has_codes: data.has_codes,
            status: 'uploaded',
            verified: 0,
            flagged: 0,
            elapsed_seconds: 0,
            logs: [],
            sse: null,
            progress_current: 0,
            progress_total: data.row_count,
            currentPhase: null,
        };

        closeModal();
        $btnModalStart.textContent = i18nStr('btn-start');

        activeTaskId = id;
        renderFileList();
        renderConsole();
        updateCurrentDashboard();
        updateTotalDashboard();
        updateDownloadButton();

        await startTask(id);

    } catch (err) {
        alert('Error: ' + err.message);
        $btnModalStart.disabled = false;
        $btnModalStart.textContent = i18nStr('btn-start');
    }
});

// ── Start task processing ────────────────────────────

async function startTask(id) {
    const t = tasks[id];
    if (!t) return;

    try {
        const resp = await fetch(`/api/start/${id}`, { method: 'POST' });
        const data = await resp.json();

        if (!resp.ok) {
            t.logs.push('Error: ' + (data.error || 'Failed to start'));
            t.status = 'failed';
            renderFileList();
            renderConsole();
            return;
        }

        t.status = 'processing';
        t._timerStart = Date.now();
        renderFileList();
        updateProgressBar();
        updatePhaseStatus();
        if (id === activeTaskId) startTimer();

        connectSSE(id);
        startPolling(id);

    } catch (err) {
        t.logs.push('Error: ' + err.message);
        t.status = 'failed';
        renderFileList();
        renderConsole();
    }
}

// ── Process incoming log line (phase detection + stats) ──

function processLogLine(t, line) {
    t.logs.push(line);

    // Count stats
    if (line.startsWith('\u{1F7E2}')) t.verified++;       // 🟢
    else if (line.startsWith('\u{1F7E1}')) t.flagged++;   // 🟡

    // Detect phase change
    const phase = detectPhaseFromLine(line);
    if (phase) {
        t.currentPhase = phase;
        // Reset intra-phase progress when entering new phase
        t.progress_current = 0;
    }
}

// ── SSE ──────────────────────────────────────────────

function connectSSE(id) {
    const t = tasks[id];
    if (!t) return;
    if (t.sse) { t.sse.close(); t.sse = null; }

    const es = new EventSource(`/api/stream/${id}`);
    t.sse = es;

    es.addEventListener('log', (e) => {
        const data = JSON.parse(e.data);
        processLogLine(t, data.line);
        appendLogToActive(id, data.line);
        if (id === activeTaskId) {
            updatePhaseStatus();
            updateProgressBar();
        }
        updateCurrentDashboard();
        updateTotalDashboard();
    });

    es.addEventListener('progress', (e) => {
        const data = JSON.parse(e.data);
        t.progress_current = data.current || 0;
        t.progress_total = data.total || t.total_rows;
        if (data.verified !== undefined) t.verified = data.verified;
        if (data.flagged !== undefined) t.flagged = data.flagged;
        if (id === activeTaskId) {
            updateProgressBar();
            updatePhaseStatus();
        }
        updateCurrentDashboard();
        updateTotalDashboard();
    });

    es.addEventListener('complete', (e) => {
        const data = JSON.parse(e.data);
        t.status = 'completed';
        t.verified = data.verified || t.verified;
        t.flagged = data.flagged || t.flagged;
        t.elapsed_seconds = data.elapsed_seconds || 0;
        t.total_rows = data.total || t.total_rows;
        es.close();
        t.sse = null;
        stopPolling(id);
        onTaskDone(id);
    });

    es.addEventListener('error', (e) => {
        if (e.data) {
            const data = JSON.parse(e.data);
            t.logs.push(data.line || 'Error');
            appendLogToActive(id, data.line || 'Error');
        }
        es.close();
        t.sse = null;
    });
}

// ── Polling (fallback) ───────────────────────────────

const pollTimers = {};

function startPolling(id) {
    stopPolling(id);
    pollTimers[id] = setInterval(() => pollTask(id), 3000);
}

function stopPolling(id) {
    if (pollTimers[id]) {
        clearInterval(pollTimers[id]);
        delete pollTimers[id];
    }
}

async function pollTask(id) {
    const t = tasks[id];
    if (!t) { stopPolling(id); return; }
    if (!['processing', 'uploaded', 'queued'].includes(t.status)) { stopPolling(id); return; }

    try {
        const resp = await fetch(`/api/status/${id}?log_from=${t.logs.length}`);
        if (!resp.ok) return;
        const data = await resp.json();

        if (data.verified !== undefined) t.verified = data.verified;
        if (data.flagged !== undefined) t.flagged = data.flagged;
        if (data.elapsed_seconds) t.elapsed_seconds = data.elapsed_seconds;
        if (data.progress) {
            t.progress_current = data.progress.current || 0;
            t.progress_total = data.progress.total || t.total_rows;
        }
        // Update phase from polling data
        if (data.phase) {
            // Map backend phase string to phase number
            const phaseMap = {
                'Fetching URLs': '1',
                'Extracting data': '1.5',
                'Categorizing': '2',
                'Classifying': '3',
                'Assembling': '5',
            };
            const mapped = phaseMap[data.phase];
            if (mapped) t.currentPhase = mapped;
        }

        // New log lines from polling (only if SSE missed them)
        if (data.logs && data.logs.length > 0) {
            for (const line of data.logs) {
                processLogLine(t, line);
                appendLogToActive(id, line);
            }
        }

        // Terminal states
        if (data.status === 'completed' && t.status !== 'completed') {
            t.status = 'completed';
            if (data.stats) {
                t.verified = data.stats.verified_count || data.stats.verified || t.verified;
                t.flagged = data.stats.flagged_count || data.stats.flagged || t.flagged;
            }
            if (t.sse) { t.sse.close(); t.sse = null; }
            stopPolling(id);
            onTaskDone(id);
        } else if (data.status === 'failed' && t.status !== 'failed') {
            t.status = 'failed';
            t.logs.push('Error: ' + (data.error || 'Unknown error'));
            if (t.sse) { t.sse.close(); t.sse = null; }
            stopPolling(id);
            renderFileList();
            if (id === activeTaskId) {
                appendLogToActive(id, 'Error: ' + (data.error || 'Unknown error'));
                updateProgressBar();
                updatePhaseStatus();
            }
        } else if (data.status === 'cancelled' && t.status !== 'cancelled') {
            t.status = 'cancelled';
            t.logs.push('Processing stopped');
            if (t.sse) { t.sse.close(); t.sse = null; }
            stopPolling(id);
            renderFileList();
            if (id === activeTaskId) {
                appendLogToActive(id, 'Processing stopped');
                updateProgressBar();
                updatePhaseStatus();
            }
        }

        if (id === activeTaskId) {
            updateProgressBar();
            updatePhaseStatus();
        }
        updateCurrentDashboard();
        updateTotalDashboard();
        renderFileList();

    } catch (err) {
        // network error — keep polling
    }
}

// ── Task done handler ────────────────────────────────

function onTaskDone(id) {
    const t = tasks[id];
    if (!t) return;
    renderFileList();
    updateTotalDashboard();
    if (id === activeTaskId) {
        stopTimer();
        // Remove working indicator
        const w = document.getElementById('console-working-indicator');
        if (w) w.remove();
        updateProgressBar();
        updatePhaseStatus();
        updateCurrentDashboard();
        updateDownloadButton();
        appendLogToActive(id, '');
        appendLogToActive(id, `Done. ${t.verified} verified, ${t.flagged} flagged. Time: ${formatTime(t.elapsed_seconds)}`);
    }
}

// ── Stop button ──────────────────────────────────────

$btnStop.addEventListener('click', async () => {
    if (!activeTaskId) return;
    $btnStop.disabled = true;
    try {
        await fetch(`/api/cancel/${activeTaskId}`, { method: 'POST' });
    } catch (err) { /* ignore */ }
    $btnStop.disabled = false;
});

// ── Download button ──────────────────────────────────

$btnDownload.addEventListener('click', () => {
    if (activeTaskId && tasks[activeTaskId] && tasks[activeTaskId].status === 'completed') {
        window.location.href = `/api/download/${activeTaskId}`;
    }
});

// ── Unsupported country popup ────────────────────────

function showUnsupportedPopup() {
    const c = COUNTRIES.find(c => c.code === currentCountry);
    const name = c ? c.name : currentCountry;
    const overlay = document.createElement('div');
    overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,0.5);z-index:200;display:flex;align-items:center;justify-content:center;';
    const card = document.createElement('div');
    card.style.cssText = 'background:var(--bg-card);border:1px solid var(--border);border-radius:12px;padding:24px;max-width:400px;text-align:center;color:var(--text-primary);font-size:14px;line-height:1.6;';
    card.innerHTML = `
        <p style="margin-bottom:16px;">Classification for <strong>${escapeHtml(name)}</strong> is not available yet.</p>
        <p style="margin-bottom:20px;color:var(--text-muted);font-size:13px;">Currently supported: Lithuania (LT) and Russia (RU).<br>Please select a supported country to continue.</p>
        <button style="padding:8px 24px;border:none;border-radius:8px;background:var(--accent);color:#fff;font-size:13px;font-weight:600;cursor:pointer;">OK</button>`;
    card.querySelector('button').addEventListener('click', () => overlay.remove());
    overlay.addEventListener('click', (e) => { if (e.target === overlay) overlay.remove(); });
    overlay.appendChild(card);
    document.body.appendChild(overlay);
}

// ── Country tabs ─────────────────────────────────────

function selectCountry(code) {
    const c = COUNTRIES.find(c => c.code === code);
    if (!c) return;
    currentCountry = code;
    currentCodeBase = c.base;
    renderCountryTabs();
    // Close dropdown
    const dd = $countryTabs.querySelector('.country-dropdown');
    if (dd) dd.classList.remove('open');
}

function renderCountryTabs() {
    $countryTabs.innerHTML = '';
    const topCountries = COUNTRIES.slice(0, TOP_COUNT);
    const extraCountries = COUNTRIES.slice(TOP_COUNT);
    const isExtraSelected = extraCountries.some(c => c.code === currentCountry);

    // Top tabs
    for (const c of topCountries) {
        const btn = document.createElement('button');
        btn.className = 'country-tab' + (c.code === currentCountry ? ' active' : '');
        btn.textContent = `${c.flag} ${c.code}`;
        btn.addEventListener('click', () => selectCountry(c.code));
        $countryTabs.appendChild(btn);
    }

    // "+N" button
    const moreBtn = document.createElement('button');
    moreBtn.className = 'country-more' + (isExtraSelected ? ' has-selection' : '');
    if (isExtraSelected) {
        const sel = COUNTRIES.find(c => c.code === currentCountry);
        moreBtn.textContent = `${sel.flag} ${sel.code} \u25BE`;
    } else {
        moreBtn.textContent = `+${extraCountries.length}`;
    }
    moreBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const dd = $countryTabs.querySelector('.country-dropdown');
        if (dd) dd.classList.toggle('open');
    });
    $countryTabs.appendChild(moreBtn);

    // Dropdown
    const dropdown = document.createElement('div');
    dropdown.className = 'country-dropdown';
    for (const c of extraCountries) {
        const item = document.createElement('div');
        item.className = 'country-dropdown-item' + (c.code === currentCountry ? ' active' : '');
        item.textContent = `${c.flag} ${c.code}  ${c.name}`;
        item.addEventListener('click', (e) => {
            e.stopPropagation();
            selectCountry(c.code);
        });
        dropdown.appendChild(item);
    }
    $countryTabs.appendChild(dropdown);
}

// Close dropdown on outside click
document.addEventListener('click', (e) => {
    if (!e.target.closest('.country-tabs')) {
        const dd = document.querySelector('.country-dropdown.open');
        if (dd) dd.classList.remove('open');
    }
});

// ── Remove task ─────────────────────────────────────

async function deleteTask(id) {
    const t = tasks[id];
    if (!t) return;

    if (t.status === 'processing') {
        if (!confirm('Stop and delete this file?')) return;
        try { await fetch(`/api/cancel/${id}`, { method: 'POST' }); } catch (err) { /* ignore */ }
    }

    try { await fetch(`/api/tasks/${id}`, { method: 'DELETE' }); } catch (err) { /* ignore */ }

    if (t.sse) { t.sse.close(); t.sse = null; }
    stopPolling(id);
    delete tasks[id];

    if (activeTaskId === id) {
        const remaining = Object.keys(tasks);
        activeTaskId = remaining.length > 0 ? remaining[remaining.length - 1] : null;
    }

    renderFileList();
    renderConsole();
    updateCurrentDashboard();
    updateTotalDashboard();
    updateProgressBar();
    updatePhaseStatus();
    updateDownloadButton();
}

// ── i18n helper ──────────────────────────────────────

function i18nStr(key) {
    if (typeof I18N === 'undefined' || typeof currentLang === 'undefined') return key;
    const s = I18N[currentLang] || I18N.en;
    return s[key] || key;
}

// ── Init: load existing tasks from server ────────────

(async function init() {
    try {
        const resp = await fetch('/api/tasks');
        if (resp.ok) {
            const list = await resp.json();
            for (const t of list) {
                tasks[t.task_id] = {
                    ...t,
                    logs: [],
                    sse: null,
                    progress_current: t.processed_rows || 0,
                    progress_total: t.total_rows || 0,
                    currentPhase: null,
                };
                if (t.status === 'processing') {
                    tasks[t.task_id]._timerStart = Date.now() - ((t.elapsed_seconds || 0) * 1000);
                    connectSSE(t.task_id);
                    startPolling(t.task_id);
                }
            }
            const ids = Object.keys(tasks);
            if (ids.length > 0) {
                activeTaskId = ids[ids.length - 1];
                await fetchLogsForTask(activeTaskId);
            }
        }
    } catch (err) {
        // Server not available
    }

    renderCountryTabs();
    renderFileList();
    renderConsole();
    updateTotalDashboard();
    updateCurrentDashboard();
    updateProgressBar();
    updatePhaseStatus();
    updateDownloadButton();

    // Start timer if active task is processing
    const activeTask = activeTaskId ? tasks[activeTaskId] : null;
    if (activeTask && activeTask.status === 'processing' && activeTask._timerStart) {
        const elapsed = Math.floor((Date.now() - activeTask._timerStart) / 1000);
        $elapsedTimer.textContent = formatElapsed(elapsed);
        startTimer();
    }
})();

async function fetchLogsForTask(id) {
    try {
        const resp = await fetch(`/api/status/${id}?log_from=0`);
        if (!resp.ok) return;
        const data = await resp.json();
        const t = tasks[id];
        if (!t) return;
        if (data.logs) {
            t.logs = data.logs;
            // Scan logs for phase detection
            for (const line of data.logs) {
                const phase = detectPhaseFromLine(line);
                if (phase) t.currentPhase = phase;
            }
        }
        if (data.verified !== undefined) t.verified = data.verified;
        if (data.flagged !== undefined) t.flagged = data.flagged;
        if (data.elapsed_seconds) t.elapsed_seconds = data.elapsed_seconds;
        if (data.total_rows) t.total_rows = data.total_rows;
        if (data.status) t.status = data.status;
    } catch (err) { /* ignore */ }
}

// ── Corrections upload ──────────────────────────────────────
(function initCorrectionsUpload() {
  function init() {
    const dropzone = document.getElementById('corrections-dropzone');
    const fileInput = document.getElementById('corrections-file-input');
    const result = document.getElementById('corrections-result');

    if (!dropzone || !fileInput || !result) return;

    dropzone.addEventListener('click', () => fileInput.click());
    fileInput.addEventListener('change', (e) => {
      if (e.target.files && e.target.files[0]) handleUpload(e.target.files[0]);
    });

    ['dragenter', 'dragover'].forEach(ev => {
      dropzone.addEventListener(ev, (e) => {
        e.preventDefault();
        dropzone.classList.add('drag-over');
      });
    });
    ['dragleave', 'drop'].forEach(ev => {
      dropzone.addEventListener(ev, (e) => {
        e.preventDefault();
        dropzone.classList.remove('drag-over');
      });
    });
    dropzone.addEventListener('drop', (e) => {
      const files = e.dataTransfer.files;
      if (files && files[0]) handleUpload(files[0]);
    });

    async function handleUpload(file) {
      result.classList.add('hidden');
      result.classList.remove('success', 'error');
      dropzone.classList.add('uploading');

      const fd = new FormData();
      fd.append('file', file);

      try {
        const resp = await fetch('/api/upload-corrections', { method: 'POST', body: fd });
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
        renderSuccess(data);
      } catch (err) {
        renderError(err.message || String(err));
      } finally {
        dropzone.classList.remove('uploading');
        fileInput.value = '';
      }
    }

    function renderSuccess(data) {
      const unmatchedHtml = data.unmatched > 0
        ? `<div class="stat-line"><span class="label">Sample unmatched</span><span class="value" style="font-size:11px">${(data.unmatched_sample || []).slice(0, 5).join(', ')}${data.unmatched > 5 ? '…' : ''}</span></div>`
        : '';
      result.innerHTML = `
        <div class="stat-line"><span class="label">Total rows</span><span class="value">${data.rows_total}</span></div>
        <div class="stat-line"><span class="label">Matched</span><span class="value">${data.matched}</span></div>
        <div class="stat-line"><span class="label">Changed</span><span class="value changed-value">${data.changed}</span></div>
        <div class="stat-line"><span class="label">Unmatched</span><span class="value unmatched-value">${data.unmatched}</span></div>
        ${unmatchedHtml}
      `;
      result.classList.remove('hidden');
      result.classList.add('success');
    }

    function renderError(msg) {
      result.innerHTML = `<div>❌ ${msg}</div>`;
      result.classList.remove('hidden');
      result.classList.add('error');
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
