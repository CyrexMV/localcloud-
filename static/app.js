/* LocalCloud Frontend Application (Phase 2: PC <-> Android Tablet) */

const state = {
  setupComplete: false,
  authenticated: false,
  deviceName: 'PC',
  activeDevice: 'local-pc',
  devices: [],
  currentPath: '',
  parentPath: null,
  items: [],
  selected: new Set(),
  clipboard: null, // { mode: 'copy' | 'cut', device: string, paths: string[] }
  view: localStorage.getItem('lc_view') || 'list',
  sort: localStorage.getItem('lc_sort') || 'name',
  order: localStorage.getItem('lc_order') || 'asc',
  showHidden: localStorage.getItem('lc_hidden') === '1',
  theme: localStorage.getItem('lc_theme') || 'dark',
  searchQuery: '',
  previewList: [],
  previewIndex: -1,
};

const $ = (id) => document.getElementById(id);
let devicePollTimer = null;

// ---------------------------------------------------------------------------
// Formatting & Icons
// ---------------------------------------------------------------------------

function formatBytes(bytes) {
  if (!bytes || bytes <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  const i = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  const val = bytes / Math.pow(1024, i);
  return `${val >= 100 || i === 0 ? val.toFixed(0) : val.toFixed(1)} ${units[i]}`;
}

function formatDate(ts) {
  if (!ts) return '—';
  const d = new Date(ts * 1000);
  return d.toLocaleString('de-DE', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function categoryIcon(category, size = 20) {
  const icons = {
    folder: `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="currentColor" fill-opacity="0.18" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>`,
    image: `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/></svg>`,
    video: `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="4" width="20" height="16" rx="2"/><polygon points="10 9 15 12 10 15 10 9" fill="currentColor"/></svg>`,
    audio: `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>`,
    pdf: `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="9" y1="15" x2="15" y2="15"/></svg>`,
    text: `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="13" y2="17"/></svg>`,
    archive: `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 8v13H3V8"/><path d="M1 3h22v5H1z"/><path d="M10 12h4"/></svg>`,
    other: `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>`,
  };
  return `<span class="cat-${category}" style="display:inline-flex;flex-shrink:0">${icons[category] || icons.other}</span>`;
}

function quickIcon(name) {
  const map = {
    home: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
    desktop: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="3" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/></svg>',
    documents: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>',
    downloads: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>',
    pictures: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/></svg>',
    videos: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="4" width="20" height="16" rx="2"/><polygon points="10 9 15 12 10 15 10 9"/></svg>',
    music: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>',
  };
  return map[name] || map.documents;
}

function toast(msg) {
  const el = document.createElement('div');
  el.className = 'toast';
  el.textContent = msg;
  $('toast-container').appendChild(el);
  setTimeout(() => el.remove(), 3200);
}

function devQuery(path) {
  return `device=${encodeURIComponent(state.activeDevice)}&path=${encodeURIComponent(path)}`;
}

// ---------------------------------------------------------------------------
// API Helper
// ---------------------------------------------------------------------------

async function api(url, opts = {}) {
  const res = await fetch(url, {
    credentials: 'same-origin',
    headers: opts.body && !(opts.body instanceof FormData)
      ? { 'Content-Type': 'application/json', ...(opts.headers || {}) }
      : opts.headers,
    ...opts,
  });
  if (res.status === 401 && !url.startsWith('/api/auth/')) {
    showAuthScreen();
    throw new Error('Nicht angemeldet');
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `Fehler (${res.status})`);
  }
  return data;
}

// ---------------------------------------------------------------------------
// Theme
// ---------------------------------------------------------------------------

function applyTheme(theme) {
  state.theme = theme;
  document.documentElement.setAttribute('data-theme', theme);
  localStorage.setItem('lc_theme', theme);
  $('theme-icon-sun').classList.toggle('hidden', theme !== 'dark');
  $('theme-icon-moon').classList.toggle('hidden', theme === 'dark');
}

// ---------------------------------------------------------------------------
// Auth Flow
// ---------------------------------------------------------------------------

async function checkAuth() {
  const status = await api('/api/auth/status');
  state.setupComplete = status.setup_complete;
  state.authenticated = status.authenticated;
  state.deviceName = status.device_name || 'PC';
  $('sidebar-device-name').textContent = state.deviceName;

  if (!status.authenticated) {
    showAuthScreen();
  } else {
    showApp();
  }
}

function showAuthScreen() {
  clearInterval(devicePollTimer);
  $('app-shell').classList.add('hidden');
  $('auth-screen').classList.remove('hidden');
  $('auth-error').classList.add('hidden');
  $('auth-password').value = '';
  $('auth-password-confirm').value = '';

  if (!state.setupComplete) {
    $('auth-title').textContent = 'LocalCloud einrichten';
    $('auth-subtitle').textContent = 'Lege ein Passwort zum Schutz deiner PC-Dateien fest';
    $('auth-password-label').textContent = 'Neues Passwort (min. 4 Zeichen)';
    $('auth-confirm-wrap').classList.remove('hidden');
    $('auth-submit-btn').textContent = 'Passwort speichern & starten';
  } else {
    $('auth-title').textContent = 'LocalCloud';
    $('auth-subtitle').textContent = `Verbunden mit ${state.deviceName}`;
    $('auth-password-label').textContent = 'Passwort';
    $('auth-confirm-wrap').classList.add('hidden');
    $('auth-submit-btn').textContent = 'Anmelden';
  }
  setTimeout(() => $('auth-password').focus(), 50);
}

async function handleAuthSubmit(e) {
  e.preventDefault();
  const pw = $('auth-password').value;
  const errEl = $('auth-error');
  errEl.classList.add('hidden');

  try {
    if (!state.setupComplete) {
      const confirmPw = $('auth-password-confirm').value;
      if (pw !== confirmPw) {
        throw new Error('Die Passwörter stimmen nicht überein.');
      }
      await api('/api/auth/setup', { method: 'POST', body: JSON.stringify({ password: pw }) });
      state.setupComplete = true;
      toast('LocalCloud eingerichtet');
    } else {
      await api('/api/auth/login', { method: 'POST', body: JSON.stringify({ password: pw }) });
    }
    state.authenticated = true;
    showApp();
  } catch (err) {
    errEl.textContent = err.message;
    errEl.classList.remove('hidden');
  }
}

async function showApp() {
  $('auth-screen').classList.add('hidden');
  $('app-shell').classList.remove('hidden');
  syncViewControls();
  await Promise.all([loadSidebar(), loadDevices()]);
  await navigateTo(state.currentPath || '');

  clearInterval(devicePollTimer);
  devicePollTimer = setInterval(loadDevices, 5000);
}

// ---------------------------------------------------------------------------
// Sidebar: Devices (PC + Android Tablet), Quick Access, Drives
// ---------------------------------------------------------------------------

async function loadDevices() {
  try {
    const data = await api('/api/devices');
    const devices = data.devices || [];
    state.devices = devices;
    const list = $('devices-list');
    const hasTablet = devices.some((d) => d.type === 'tablet');

    // If active device disconnected, fall back to local PC
    if (!devices.some((d) => d.id === state.activeDevice)) {
      state.activeDevice = 'local-pc';
      toast('Tablet getrennt — wechsle zu PC');
      await loadSidebar();
      await navigateTo('');
    }

    let html = devices.map((d) => `
      <button class="nav-item ${d.id === state.activeDevice ? 'active' : ''}" data-device-id="${escapeHtml(d.id)}">
        <span class="status-dot ${d.online ? 'online' : 'offline'}"></span>
        <div class="nav-item-main">
          <span class="nav-item-label">${escapeHtml(d.name)}</span>
          <span class="nav-item-sub">${escapeHtml(d.os)} · Online</span>
        </div>
      </button>
    `).join('');

    if (!hasTablet) {
      html += `
        <button class="nav-item muted" id="pair-tablet-hint" title="Öffnet Verbindungs-Token für die Android-App">
          <span class="status-dot offline"></span>
          <div class="nav-item-main">
            <span class="nav-item-label">Android-Tablet</span>
            <span class="nav-item-sub">Nicht verbunden · Tippen</span>
          </div>
        </button>
      `;
    }
    list.innerHTML = html;

    list.querySelectorAll('[data-device-id]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const devId = btn.dataset.deviceId;
        if (devId === state.activeDevice) return;
        closeMobileSidebar();
        await switchDevice(devId);
      });
    });

    const hintBtn = $('pair-tablet-hint');
    if (hintBtn) {
      hintBtn.addEventListener('click', () => {
        closeMobileSidebar();
        openConnectModal();
      });
    }
  } catch {
    // ignore background polling errors
  }
}

async function switchDevice(deviceId) {
  state.activeDevice = deviceId;
  state.currentPath = '';
  state.selected.clear();
  clearSearch(false);
  updateActionBar();
  await loadDevices();
  await loadSidebar();
  await navigateTo('');
}

async function loadSidebar() {
  try {
    const data = await api(`/api/drives?device=${encodeURIComponent(state.activeDevice)}`);
    const quickEl = $('quick-access-list');
    quickEl.innerHTML = (data.quick_access || []).map((q) => `
      <button class="nav-item" data-nav-path="${escapeHtml(q.path)}">
        ${quickIcon(q.icon)}
        <span class="nav-item-label">${escapeHtml(q.name)}</span>
      </button>
    `).join('');

    const drivesEl = $('drives-list');
    drivesEl.innerHTML = (data.drives || []).map((d) => {
      const pct = d.total > 0 ? Math.round((d.used / d.total) * 100) : 0;
      const cls = pct > 90 ? 'crit' : pct > 75 ? 'warn' : '';
      return `
        <button class="nav-item" data-nav-path="${escapeHtml(d.path)}">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><line x1="22" y1="12" x2="2" y2="12"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/><line x1="6" y1="16" x2="6.01" y2="16"/><line x1="10" y1="16" x2="10.01" y2="16"/></svg>
          <div class="nav-item-main">
            <span class="nav-item-label">${escapeHtml(d.name)}</span>
            <div class="drive-bar"><div class="drive-bar-fill ${cls}" style="width:${pct}%"></div></div>
            <span class="nav-item-sub">${formatBytes(d.free)} frei von ${formatBytes(d.total)}</span>
          </div>
        </button>
      `;
    }).join('');

    document.querySelectorAll('[data-nav-path]').forEach((btn) => {
      btn.addEventListener('click', () => {
        closeMobileSidebar();
        clearSearch(false);
        navigateTo(btn.dataset.navPath);
      });
    });
  } catch (err) {
    toast(err.message);
  }
}

function highlightActiveSidebar() {
  document.querySelectorAll('[data-nav-path]').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.navPath === state.currentPath);
  });
}

// ---------------------------------------------------------------------------
// File Navigation & Rendering
// ---------------------------------------------------------------------------

async function navigateTo(path) {
  state.selected.clear();
  updateActionBar();
  $('status-summary').textContent = 'Lade...';

  try {
    const params = new URLSearchParams({
      device: state.activeDevice,
      path: path || '',
      sort: state.sort,
      order: state.order,
      show_hidden: String(state.showHidden),
    });
    const data = await api(`/api/files?${params}`);
    state.currentPath = data.path;
    state.parentPath = data.parent;
    state.items = data.items || [];

    renderBreadcrumbs(data.breadcrumbs || []);
    $('nav-up-btn').disabled = !state.parentPath;
    $('nav-up-btn').style.opacity = state.parentPath ? '1' : '0.35';
    const activeDev = state.devices.find((d) => d.id === state.activeDevice);
    const devPrefix = activeDev ? `${activeDev.name} · ` : '';
    $('status-summary').textContent = `${devPrefix}${data.total_folders} Ordner · ${data.total_files} Dateien`;
    highlightActiveSidebar();
    renderFiles(state.items);
  } catch (err) {
    toast(err.message);
    $('status-summary').textContent = err.message;
  }
}

function renderBreadcrumbs(crumbs) {
  const el = $('breadcrumbs');
  el.innerHTML = crumbs.map((c, idx) => {
    const isLast = idx === crumbs.length - 1;
    return `
      ${idx > 0 ? '<span class="crumb-sep">/</span>' : ''}
      <button class="crumb ${isLast ? 'current' : ''}" data-crumb-path="${escapeHtml(c.path)}">${escapeHtml(c.name)}</button>
    `;
  }).join('');
  el.querySelectorAll('[data-crumb-path]').forEach((btn) => {
    btn.addEventListener('click', () => {
      clearSearch(false);
      navigateTo(btn.dataset.crumbPath);
    });
  });
  el.scrollLeft = el.scrollWidth;
}

function renderFiles(items) {
  const container = $('file-container');
  const empty = $('empty-state');

  if (!items.length) {
    container.innerHTML = '';
    container.classList.add('hidden');
    empty.classList.remove('hidden');
    $('empty-state-title').textContent = state.searchQuery
      ? `Keine Treffer für „${state.searchQuery}“`
      : 'Dieser Ordner ist leer';
    $('empty-state-sub').textContent = state.searchQuery
      ? 'Versuche einen anderen Suchbegriff.'
      : 'Ziehe Dateien hierher oder klicke auf „Hochladen“.';
    return;
  }

  empty.classList.add('hidden');
  container.classList.remove('hidden');
  container.className = state.view === 'grid' ? 'file-grid-view' : 'file-list-view';

  if (state.view === 'grid') {
    container.innerHTML = items.map((item, idx) => {
      const checked = state.selected.has(item.path);
      const thumb = item.category === 'image'
        ? `<img src="/api/raw?${devQuery(item.path)}" loading="lazy" alt="" />`
        : categoryIcon(item.category, 38);
      return `
        <div class="file-card ${checked ? 'selected' : ''}" data-idx="${idx}">
          <input type="checkbox" class="file-check file-card-check" ${checked ? 'checked' : ''} aria-label="Auswählen" />
          <div class="file-card-thumb">${thumb}</div>
          <div class="file-card-info">
            <div class="file-card-title" title="${escapeHtml(item.name)}">${escapeHtml(item.name)}</div>
            <div class="file-card-meta">${item.is_dir ? 'Ordner' : formatBytes(item.size)}</div>
          </div>
        </div>
      `;
    }).join('');
  } else {
    container.innerHTML = items.map((item, idx) => {
      const checked = state.selected.has(item.path);
      return `
        <div class="file-row ${checked ? 'selected' : ''}" data-idx="${idx}">
          <input type="checkbox" class="file-check" ${checked ? 'checked' : ''} aria-label="Auswählen" />
          <div class="file-name-cell">
            ${categoryIcon(item.category, 20)}
            <div class="file-name-text">
              <span class="file-title" title="${escapeHtml(item.name)}">${escapeHtml(item.name)}</span>
              ${item.rel_dir ? `<span class="file-subpath">${escapeHtml(item.rel_dir)}</span>` : ''}
            </div>
          </div>
          <span class="file-meta file-size">${item.is_dir ? '—' : formatBytes(item.size)}</span>
          <span class="file-meta file-date">${formatDate(item.mtime)}</span>
          <div class="file-row-actions">
            <a class="icon-btn icon-btn-sm row-dl" href="/api/download?${devQuery(item.path)}" title="Herunterladen" download>
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
            </a>
          </div>
        </div>
      `;
    }).join('');
  }

  container.querySelectorAll('[data-idx]').forEach((el) => {
    const idx = Number(el.dataset.idx);
    const item = items[idx];
    const chk = el.querySelector('.file-check');

    chk.addEventListener('click', (e) => {
      e.stopPropagation();
      toggleSelect(item.path, chk.checked);
      el.classList.toggle('selected', chk.checked);
    });

    const dlLink = el.querySelector('.row-dl');
    if (dlLink) {
      dlLink.addEventListener('click', (e) => e.stopPropagation());
    }

    el.addEventListener('click', () => {
      if (item.is_dir) {
        clearSearch(false);
        navigateTo(item.path);
      } else {
        openPreview(item);
      }
    });
  });
}

function toggleSelect(path, isSelected) {
  if (isSelected) state.selected.add(path);
  else state.selected.delete(path);
  updateActionBar();
}

function updateActionBar() {
  const count = state.selected.size;
  const hasClip = state.clipboard && state.clipboard.paths.length > 0;
  const bar = $('action-bar');

  if (count === 0 && !hasClip) {
    bar.classList.add('hidden');
    return;
  }
  bar.classList.remove('hidden');

  if (count > 0) {
    $('action-bar-count').textContent = `${count} ausgewählt`;
  } else {
    const srcDev = state.devices.find((d) => d.id === state.clipboard.device);
    const fromLabel = srcDev ? ` von ${srcDev.name}` : '';
    const crossHint = state.clipboard.device !== state.activeDevice ? ' → Direkttransfer' : '';
    $('action-bar-count').textContent = `${state.clipboard.paths.length} in Zwischenablage${fromLabel} (${state.clipboard.mode === 'cut' ? 'Verschieben' : 'Kopieren'}${crossHint})`;
  }

  $('act-download').classList.toggle('hidden', count === 0);
  $('act-copy').classList.toggle('hidden', count === 0);
  $('act-cut').classList.toggle('hidden', count === 0);
  $('act-rename').classList.toggle('hidden', count !== 1);
  $('act-delete').classList.toggle('hidden', count === 0);
  $('act-paste').classList.toggle('hidden', !hasClip);
}

// ---------------------------------------------------------------------------
// Search
// ---------------------------------------------------------------------------

let searchTimer = null;
function handleSearchInput() {
  const q = $('search-input').value.trim();
  state.searchQuery = q;
  $('search-clear-btn').classList.toggle('hidden', !q);
  clearTimeout(searchTimer);

  if (!q) {
    navigateTo(state.currentPath);
    return;
  }
  searchTimer = setTimeout(async () => {
    $('status-summary').textContent = `Suche nach „${q}“...`;
    try {
      const params = new URLSearchParams({
        device: state.activeDevice,
        path: state.currentPath,
        q,
        show_hidden: String(state.showHidden),
      });
      const data = await api(`/api/search?${params}`);
      state.items = data.items || [];
      $('status-summary').textContent = `${state.items.length} Treffer${data.truncated ? ' (begrenzt auf 200)' : ''}`;
      renderFiles(state.items);
    } catch (err) {
      toast(err.message);
    }
  }, 260);
}

function clearSearch(reload = true) {
  $('search-input').value = '';
  state.searchQuery = '';
  $('search-clear-btn').classList.add('hidden');
  if (reload) navigateTo(state.currentPath);
}

// ---------------------------------------------------------------------------
// Upload (Button + Drag & Drop — supports PC & Android Tablet)
// ---------------------------------------------------------------------------

function uploadFiles(fileList) {
  const files = Array.from(fileList || []);
  if (!files.length) return;

  const form = new FormData();
  form.append('path', state.currentPath);
  form.append('device', state.activeDevice);
  files.forEach((f) => form.append('files', f));

  const box = $('upload-progress');
  const label = $('upload-progress-label');
  const pctEl = $('upload-progress-pct');
  const bar = $('upload-progress-bar');

  box.classList.remove('hidden');
  label.textContent = files.length === 1 ? files[0].name : `${files.length} Dateien hochladen...`;
  pctEl.textContent = '0%';
  bar.style.width = '0%';

  const xhr = new XMLHttpRequest();
  xhr.open('POST', '/api/upload');
  xhr.withCredentials = true;

  xhr.upload.onprogress = (e) => {
    if (e.lengthComputable) {
      const pct = Math.round((e.loaded / e.total) * 100);
      pctEl.textContent = `${pct}%`;
      bar.style.width = `${pct}%`;
    }
  };

  xhr.onload = () => {
    box.classList.add('hidden');
    if (xhr.status >= 200 && xhr.status < 300) {
      toast(`${files.length} ${files.length === 1 ? 'Datei' : 'Dateien'} hochgeladen`);
      navigateTo(state.currentPath);
    } else {
      let msg = 'Upload fehlgeschlagen';
      try { msg = JSON.parse(xhr.responseText).detail || msg; } catch {}
      toast(msg);
    }
  };

  xhr.onerror = () => {
    box.classList.add('hidden');
    toast('Netzwerkfehler beim Hochladen');
  };

  xhr.send(form);
}

// ---------------------------------------------------------------------------
// File Actions (Download, Copy/Cut/Paste incl. Cross-Device, Mkdir, Rename, Delete)
// ---------------------------------------------------------------------------

async function downloadSelected() {
  const paths = Array.from(state.selected);
  if (!paths.length) return;
  if (paths.length === 1) {
    window.location.href = `/api/download?${devQuery(paths[0])}`;
    return;
  }
  toast('ZIP-Archiv wird erstellt...');
  const res = await fetch('/api/download-zip', {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ paths, device: state.activeDevice }),
  });
  if (!res.ok) {
    toast('Download fehlgeschlagen');
    return;
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'LocalCloud-Auswahl.zip';
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

async function pasteClipboard() {
  if (!state.clipboard || !state.clipboard.paths.length) return;
  const endpoint = state.clipboard.mode === 'cut' ? '/api/move' : '/api/copy';
  const cross = state.clipboard.device !== state.activeDevice;
  if (cross) toast('Übertrage Dateien zwischen PC und Tablet...');

  try {
    await api(endpoint, {
      method: 'POST',
      body: JSON.stringify({
        sources: state.clipboard.paths,
        destination: state.currentPath,
        source_device: state.clipboard.device,
        destination_device: state.activeDevice,
      }),
    });
    toast(state.clipboard.mode === 'cut' ? 'Verschoben' : 'Kopiert');
    if (state.clipboard.mode === 'cut') state.clipboard = null;
    await navigateTo(state.currentPath);
  } catch (err) {
    toast(err.message);
  }
}

// Reusable Modal Dialog
let dialogResolver = null;
function openDialog({ title, message = '', inputValue = null, confirmText = 'OK', danger = false }) {
  $('dialog-title').textContent = title;
  $('dialog-message').textContent = message;
  $('dialog-message').classList.toggle('hidden', !message);

  const hasInput = inputValue !== null;
  $('dialog-input-wrap').classList.toggle('hidden', !hasInput);
  if (hasInput) $('dialog-input').value = inputValue;

  const btn = $('dialog-confirm-btn');
  btn.textContent = confirmText;
  btn.className = `btn ${danger ? 'btn-danger' : 'btn-primary'}`;

  $('dialog-modal').classList.remove('hidden');
  if (hasInput) {
    setTimeout(() => {
      $('dialog-input').focus();
      $('dialog-input').select();
    }, 30);
  }

  return new Promise((resolve) => {
    dialogResolver = resolve;
  });
}

function closeDialog(result = null) {
  $('dialog-modal').classList.add('hidden');
  if (dialogResolver) {
    const r = dialogResolver;
    dialogResolver = null;
    r(result);
  }
}

async function createNewFolder() {
  const name = await openDialog({
    title: 'Neuer Ordner',
    inputValue: 'Neuer Ordner',
    confirmText: 'Erstellen',
  });
  if (!name) return;
  try {
    await api('/api/mkdir', {
      method: 'POST',
      body: JSON.stringify({ path: state.currentPath, name, device: state.activeDevice }),
    });
    toast('Ordner erstellt');
    await navigateTo(state.currentPath);
  } catch (err) {
    toast(err.message);
  }
}

async function renameSelected() {
  const paths = Array.from(state.selected);
  if (paths.length !== 1) return;
  const item = state.items.find((i) => i.path === paths[0]);
  if (!item) return;

  const newName = await openDialog({
    title: 'Umbenennen',
    inputValue: item.name,
    confirmText: 'Speichern',
  });
  if (!newName || newName === item.name) return;
  try {
    await api('/api/rename', {
      method: 'POST',
      body: JSON.stringify({ path: item.path, new_name: newName, device: state.activeDevice }),
    });
    toast('Umbenannt');
    await navigateTo(state.currentPath);
  } catch (err) {
    toast(err.message);
  }
}

async function deleteSelected() {
  const paths = Array.from(state.selected);
  if (!paths.length) return;
  const targetLabel = state.activeDevice === 'local-pc' ? 'vom PC' : 'vom Android-Tablet';
  const ok = await openDialog({
    title: 'Endgültig löschen?',
    message: `${paths.length} ${paths.length === 1 ? 'Element wird' : 'Elemente werden'} dauerhaft ${targetLabel} gelöscht.`,
    confirmText: 'Löschen',
    danger: true,
  });
  if (!ok) return;
  try {
    await api('/api/delete', {
      method: 'POST',
      body: JSON.stringify({ paths, device: state.activeDevice }),
    });
    toast('Gelöscht');
    await navigateTo(state.currentPath);
  } catch (err) {
    toast(err.message);
  }
}

// ---------------------------------------------------------------------------
// Rich File Preview Modal
// ---------------------------------------------------------------------------

async function openPreview(item) {
  state.previewList = state.items.filter((i) => !i.is_dir);
  state.previewIndex = state.previewList.findIndex((i) => i.path === item.path);
  await renderPreviewItem(item);
  $('preview-modal').classList.remove('hidden');
}

async function renderPreviewItem(item) {
  $('preview-title').textContent = item.name;
  $('preview-info').textContent = `${formatBytes(item.size)} · ${formatDate(item.mtime)}`;
  $('preview-download-btn').href = `/api/download?${devQuery(item.path)}`;
  $('preview-prev-btn').disabled = state.previewIndex <= 0;
  $('preview-next-btn').disabled = state.previewIndex >= state.previewList.length - 1;

  const body = $('preview-body');
  const rawUrl = `/api/raw?${devQuery(item.path)}`;

  if (item.category === 'image') {
    body.innerHTML = `<img src="${rawUrl}" alt="${escapeHtml(item.name)}" />`;
  } else if (item.category === 'video') {
    body.innerHTML = `<video src="${rawUrl}" controls autoplay playsinline></video>`;
  } else if (item.category === 'audio') {
    body.innerHTML = `<audio src="${rawUrl}" controls autoplay></audio>`;
  } else if (item.category === 'pdf') {
    body.innerHTML = `<iframe src="${rawUrl}" title="${escapeHtml(item.name)}"></iframe>`;
  } else if (item.category === 'text') {
    body.innerHTML = '<p class="muted-text">Lade Textvorschau...</p>';
    try {
      const data = await api(`/api/text?${devQuery(item.path)}`);
      body.innerHTML = `<pre class="preview-code">${escapeHtml(data.content)}${data.truncated ? '\n\n--- Vorschau nach 512 KB gekürzt ---' : ''}</pre>`;
    } catch (err) {
      body.innerHTML = `<p class="muted-text">${escapeHtml(err.message)}</p>`;
    }
  } else {
    body.innerHTML = `
      <div class="empty-state">
        ${categoryIcon(item.category, 48)}
        <p>${escapeHtml(item.name)}</p>
        <span>Keine direkte Vorschau für diesen Dateityp. Klicke oben auf „Herunterladen“.</span>
      </div>
    `;
  }
}

function stepPreview(delta) {
  const nextIdx = state.previewIndex + delta;
  if (nextIdx < 0 || nextIdx >= state.previewList.length) return;
  state.previewIndex = nextIdx;
  renderPreviewItem(state.previewList[nextIdx]);
}

function closePreview() {
  $('preview-modal').classList.add('hidden');
  $('preview-body').innerHTML = '';
}

// ---------------------------------------------------------------------------
// Connect (WLAN & Tailscale + Tablet Token) Modal
// ---------------------------------------------------------------------------

async function openConnectModal() {
  $('connect-modal').classList.remove('hidden');
  $('connect-lan-list').innerHTML = '<span class="muted-text">Erkenne Adressen...</span>';
  $('connect-ts-list').innerHTML = '';
  $('connect-token-wrap').innerHTML = '';

  try {
    const data = await api('/api/network');
    renderUrlRows($('connect-lan-list'), data.lan_urls, 'Keine lokale WLAN-IP erkannt.');
    renderUrlRows(
      $('connect-ts-list'),
      data.tailscale_urls,
      'Tailscale scheint auf diesem PC noch nicht aktiv zu sein. Nach Installation von Tailscale erscheint deine 100.x.x.x-Adresse automatisch hier.'
    );
    if (data.agent_token) {
      renderUrlRows($('connect-token-wrap'), [data.agent_token], '');
    }
  } catch (err) {
    toast(err.message);
  }
}

function renderUrlRows(container, urls, emptyMsg) {
  if (!urls || !urls.length) {
    container.innerHTML = `<p class="muted-text">${escapeHtml(emptyMsg)}</p>`;
    return;
  }
  container.innerHTML = urls.map((u) => `
    <div class="url-row">
      <code>${escapeHtml(u)}</code>
      <button class="btn btn-secondary btn-sm copy-url-btn" data-url="${escapeHtml(u)}">Kopieren</button>
    </div>
  `).join('');
  container.querySelectorAll('.copy-url-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      await navigator.clipboard.writeText(btn.dataset.url);
      toast('Kopiert');
    });
  });
}

// ---------------------------------------------------------------------------
// View Controls & Mobile Sidebar
// ---------------------------------------------------------------------------

function syncViewControls() {
  $('view-list-btn').classList.toggle('active', state.view === 'list');
  $('view-grid-btn').classList.toggle('active', state.view === 'grid');
  $('hidden-toggle-btn').classList.toggle('active', state.showHidden);
  $('sort-select').value = state.sort;
}

function openMobileSidebar() {
  $('sidebar').classList.add('open');
  $('sidebar-backdrop').classList.remove('hidden');
}

function closeMobileSidebar() {
  $('sidebar').classList.remove('open');
  $('sidebar-backdrop').classList.add('hidden');
}

// ---------------------------------------------------------------------------
// Event Wiring & Init
// ---------------------------------------------------------------------------

function initEvents() {
  $('auth-form').addEventListener('submit', handleAuthSubmit);

  $('sidebar-open-btn').addEventListener('click', openMobileSidebar);
  $('sidebar-close-btn').addEventListener('click', closeMobileSidebar);
  $('sidebar-backdrop').addEventListener('click', closeMobileSidebar);

  $('nav-up-btn').addEventListener('click', () => {
    if (state.parentPath) {
      clearSearch(false);
      navigateTo(state.parentPath);
    }
  });

  $('search-input').addEventListener('input', handleSearchInput);
  $('search-clear-btn').addEventListener('click', () => clearSearch(true));

  $('view-list-btn').addEventListener('click', () => {
    state.view = 'list';
    localStorage.setItem('lc_view', 'list');
    syncViewControls();
    renderFiles(state.items);
  });
  $('view-grid-btn').addEventListener('click', () => {
    state.view = 'grid';
    localStorage.setItem('lc_view', 'grid');
    syncViewControls();
    renderFiles(state.items);
  });

  $('hidden-toggle-btn').addEventListener('click', () => {
    state.showHidden = !state.showHidden;
    localStorage.setItem('lc_hidden', state.showHidden ? '1' : '0');
    syncViewControls();
    navigateTo(state.currentPath);
  });

  $('sort-select').addEventListener('change', (e) => {
    state.sort = e.target.value;
    localStorage.setItem('lc_sort', state.sort);
    navigateTo(state.currentPath);
  });

  $('sort-order-btn').addEventListener('click', () => {
    state.order = state.order === 'asc' ? 'desc' : 'asc';
    localStorage.setItem('lc_order', state.order);
    navigateTo(state.currentPath);
  });

  $('theme-toggle-btn').addEventListener('click', () => {
    applyTheme(state.theme === 'dark' ? 'light' : 'dark');
  });

  $('new-folder-btn').addEventListener('click', createNewFolder);
  $('upload-btn').addEventListener('click', () => $('file-upload-input').click());
  $('file-upload-input').addEventListener('change', (e) => {
    uploadFiles(e.target.files);
    e.target.value = '';
  });

  // Drag & Drop Upload
  let dragDepth = 0;
  window.addEventListener('dragenter', (e) => {
    if (!state.authenticated) return;
    e.preventDefault();
    dragDepth++;
    $('drop-overlay').classList.remove('hidden');
  });
  window.addEventListener('dragover', (e) => {
    if (!state.authenticated) return;
    e.preventDefault();
  });
  window.addEventListener('dragleave', () => {
    dragDepth = Math.max(0, dragDepth - 1);
    if (dragDepth === 0) $('drop-overlay').classList.add('hidden');
  });
  window.addEventListener('drop', (e) => {
    if (!state.authenticated) return;
    e.preventDefault();
    dragDepth = 0;
    $('drop-overlay').classList.add('hidden');
    if (e.dataTransfer && e.dataTransfer.files.length) {
      uploadFiles(e.dataTransfer.files);
    }
  });

  // Action bar buttons
  $('action-select-all').addEventListener('click', () => {
    state.items.forEach((i) => state.selected.add(i.path));
    renderFiles(state.items);
    updateActionBar();
  });
  $('action-clear').addEventListener('click', () => {
    state.selected.clear();
    state.clipboard = null;
    renderFiles(state.items);
    updateActionBar();
  });
  $('act-download').addEventListener('click', downloadSelected);
  $('act-copy').addEventListener('click', () => {
    state.clipboard = { mode: 'copy', device: state.activeDevice, paths: Array.from(state.selected) };
    state.selected.clear();
    renderFiles(state.items);
    updateActionBar();
    toast('Kopiert — Zielordner (auch auf anderem Gerät!) öffnen und einfügen');
  });
  $('act-cut').addEventListener('click', () => {
    state.clipboard = { mode: 'cut', device: state.activeDevice, paths: Array.from(state.selected) };
    state.selected.clear();
    renderFiles(state.items);
    updateActionBar();
    toast('Ausgeschnitten — Zielordner (auch auf anderem Gerät!) öffnen und einfügen');
  });
  $('act-paste').addEventListener('click', pasteClipboard);
  $('act-rename').addEventListener('click', renameSelected);
  $('act-delete').addEventListener('click', deleteSelected);

  // Preview Modal
  $('preview-close-btn').addEventListener('click', closePreview);
  $('preview-prev-btn').addEventListener('click', () => stepPreview(-1));
  $('preview-next-btn').addEventListener('click', () => stepPreview(1));
  $('preview-modal').addEventListener('click', (e) => {
    if (e.target === $('preview-modal')) closePreview();
  });

  // Connect & Settings Modals
  $('open-connect-btn').addEventListener('click', openConnectModal);
  $('open-settings-btn').addEventListener('click', () => {
    $('settings-msg').classList.add('hidden');
    $('cur-pw').value = '';
    $('new-pw').value = '';
    $('settings-modal').classList.remove('hidden');
  });

  $('change-pw-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const msg = $('settings-msg');
    msg.classList.add('hidden');
    try {
      await api('/api/auth/password', {
        method: 'POST',
        body: JSON.stringify({
          current_password: $('cur-pw').value,
          new_password: $('new-pw').value,
        }),
      });
      $('settings-modal').classList.add('hidden');
      toast('Passwort erfolgreich geändert');
    } catch (err) {
      msg.textContent = err.message;
      msg.classList.remove('hidden');
    }
  });

  $('logout-btn').addEventListener('click', async () => {
    await api('/api/auth/logout', { method: 'POST' });
    state.authenticated = false;
    showAuthScreen();
  });

  // PC Power Options Modal
  let powerTimer = null;
  function clearPowerCountdown() {
    clearInterval(powerTimer);
    powerTimer = null;
    $('power-countdown-box').classList.add('hidden');
  }

  async function triggerPowerAction(action, label, confirmMsg) {
    const ok = await openDialog({
      title: label,
      message: confirmMsg,
      confirmText: label,
      danger: action === 'shutdown',
    });
    if (!ok) return;
    try {
      const res = await api('/api/system/power', {
        method: 'POST',
        body: JSON.stringify({ action, delay_seconds: 10 }),
      });
      toast(res.message || 'Ausgeführt');
      if (action === 'shutdown' || action === 'restart') {
        let secs = res.delay ?? 10;
        const verb = action === 'shutdown' ? 'fährt herunter' : 'startet neu';
        $('power-countdown-box').classList.remove('hidden');
        $('power-countdown-text').textContent = `PC ${verb} in ${secs} s...`;
        clearInterval(powerTimer);
        powerTimer = setInterval(() => {
          secs -= 1;
          if (secs <= 0) {
            clearInterval(powerTimer);
            $('power-countdown-text').textContent = `PC ${verb}...`;
          } else {
            $('power-countdown-text').textContent = `PC ${verb} in ${secs} s...`;
          }
        }, 1000);
      } else {
        $('power-modal').classList.add('hidden');
      }
    } catch (err) {
      toast(err.message);
    }
  }

  $('open-power-btn').addEventListener('click', () => {
    closeMobileSidebar();
    $('power-modal').classList.remove('hidden');
  });
  $('power-shutdown-btn').addEventListener('click', () =>
    triggerPowerAction(
      'shutdown',
      'PC herunterfahren',
      'Dein Windows-11-PC wird in 10 Sekunden heruntergefahren. Danach ist LocalCloud offline, bis du den PC wieder einschaltest.'
    )
  );
  $('power-restart-btn').addEventListener('click', () =>
    triggerPowerAction(
      'restart',
      'PC neu starten',
      'Dein Windows-11-PC wird in 10 Sekunden neu gestartet.'
    )
  );
  $('power-sleep-btn').addEventListener('click', () =>
    triggerPowerAction(
      'sleep',
      'Energiesparmodus',
      'Dein Windows-11-PC wechselt in den Energiesparmodus (Standby).'
    )
  );
  $('power-cancel-btn').addEventListener('click', async () => {
    try {
      const res = await api('/api/system/power', {
        method: 'POST',
        body: JSON.stringify({ action: 'cancel' }),
      });
      clearPowerCountdown();
      toast(res.message || 'Abgebrochen');
    } catch (err) {
      toast(err.message);
    }
  });

  // Generic Modal Close Buttons
  document.querySelectorAll('.modal-close').forEach((btn) => {
    btn.addEventListener('click', () => {
      const targetId = btn.dataset.close;
      if (targetId === 'dialog-modal') closeDialog(null);
      else $(targetId).classList.add('hidden');
    });
  });

  $('dialog-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const hasInput = !$('dialog-input-wrap').classList.contains('hidden');
    closeDialog(hasInput ? $('dialog-input').value.trim() : true);
  });

  // Keyboard shortcuts
  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      if (!$('preview-modal').classList.contains('hidden')) closePreview();
      if (!$('connect-modal').classList.contains('hidden')) $('connect-modal').classList.add('hidden');
      if (!$('settings-modal').classList.contains('hidden')) $('settings-modal').classList.add('hidden');
      if (!$('power-modal').classList.contains('hidden')) $('power-modal').classList.add('hidden');
      if (!$('dialog-modal').classList.contains('hidden')) closeDialog(null);
    } else if (!$('preview-modal').classList.contains('hidden')) {
      if (e.key === 'ArrowLeft') stepPreview(-1);
      if (e.key === 'ArrowRight') stepPreview(1);
    }
  });
}

applyTheme(state.theme);
initEvents();
checkAuth();
