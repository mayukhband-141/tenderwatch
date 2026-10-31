// TenderWatch Geospatial Infrastructure Audit Console (v0.8.0-RELEASE)

let map;
let markerLayer = null;
let bufferLayer = null;
let snapVectorLayer = null;
let satelliteOverlayLayer = null;
let tenders = [];
let currentTender = null;
let activeFilter = 'all';
let currentPanelTab = 'scores';
let compareMode = 'curtain';
let blinkInterval = null;
let blinkState = false;

// Modal Compare State
let modalCompareMode = 'curtain';
let modalBlinkInterval = null;
let modalBlinkState = false;

// Search & Webhook Scraper State
let searchQuery = '';
let isContinuousScraping = false;


// Initialize Map with Multi-Provider Basemaps
function initMap() {
  map = L.map('map-container', {
    zoomControl: false
  }).setView([20.5937, 78.9629], 5);

  L.control.zoom({ position: 'bottomright' }).addTo(map);

  // 1. High-Res Satellite Basemap (Esri World Imagery)
  const esriSatellite = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
    attribution: 'Tiles: Esri, Maxar, Earthstar Geographics',
    maxZoom: 19
  });

  // 2. Vector Dark Cartographic Basemap
  const cartoLayer = L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', {
    attribution: 'OpenStreetMap, CARTO',
    subdomains: 'abcd',
    maxZoom: 19
  });

  // 3. OpenStreetMap
  const osmLayer = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: 'OpenStreetMap contributors',
    maxZoom: 19
  });

  // 4. Optional Google Satellite Basemap (loaded only when selected from layer switcher, Esri remains default)
  const googleSatellite = L.tileLayer('https://mt1.google.com/vt/lyrs=s&x={x}&y={y}&z={z}', {
    attribution: 'Imagery © Google',
    maxZoom: 20
  });

  const baseMaps = {
    "High-Res Satellite (Esri)": esriSatellite,
    "Google Satellite (Optional)": googleSatellite,
    "Vector Dark (CARTO)": cartoLayer,
    "OpenStreetMap": osmLayer
  };

  L.control.layers(baseMaps, null, { position: 'topright' }).addTo(map);
  esriSatellite.addTo(map);

  // Live Cursor Coordinates Tracking
  map.on('mousemove', (e) => {
    const coordsEl = document.getElementById('map-cursor-coords');
    if (coordsEl) {
      coordsEl.textContent = `CURSOR: ${e.latlng.lat.toFixed(4)}°N, ${e.latlng.lng.toFixed(4)}°E | ZOOM: ${map.getZoom()}`;
    }
  });

  map.on('click', (e) => {
    if (e.originalEvent.ctrlKey && currentTender) {
      repinTender(e.latlng.lat, e.latlng.lng);
    }
  });

  initCompareSlider();
  initModalCompareSlider();
}

// Interactive Before/After Compare Slider Logic
function initCompareSlider() {
  const stage = document.getElementById('compare-stage');
  const handle = document.getElementById('slider-handle');
  if (!stage || !handle) return;

  let isDragging = false;

  const onMove = (clientX) => {
    const rect = stage.getBoundingClientRect();
    let offsetX = clientX - rect.left;
    offsetX = Math.max(0, Math.min(offsetX, rect.width));
    const pct = (offsetX / rect.width) * 100;
    updateCurtainPosition(pct);
  };

  // Drag on handle or click/drag anywhere on stage
  stage.addEventListener('mousedown', (e) => {
    if (compareMode !== 'curtain') return;
    isDragging = true;
    onMove(e.clientX);
    e.preventDefault();
  });

  window.addEventListener('mousemove', (e) => {
    if (!isDragging) return;
    onMove(e.clientX);
  });

  window.addEventListener('mouseup', () => {
    isDragging = false;
  });

  // Touch Support
  stage.addEventListener('touchstart', (e) => {
    if (compareMode !== 'curtain' || !e.touches.length) return;
    isDragging = true;
    onMove(e.touches[0].clientX);
  }, { passive: true });

  window.addEventListener('touchmove', (e) => {
    if (!isDragging || !e.touches.length) return;
    onMove(e.touches[0].clientX);
  });

  window.addEventListener('touchend', () => {
    isDragging = false;
  });
}

function updateCurtainPosition(pct) {
  const layerBefore = document.getElementById('layer-before');
  const divider = document.getElementById('slider-divider');
  const handle = document.getElementById('slider-handle');
  const rangeInput = document.getElementById('compare-range-input');
  const stage = document.getElementById('compare-stage');
  const imgBefore = document.getElementById('img-compare-before');

  if (layerBefore) layerBefore.style.width = `${pct}%`;
  if (divider) divider.style.left = `${pct}%`;
  if (handle) handle.style.left = `${pct}%`;
  if (rangeInput && rangeInput.value !== String(pct)) rangeInput.value = pct;

  // Keep before image perfectly registered with stage width
  if (stage && imgBefore) {
    imgBefore.style.width = `${stage.offsetWidth}px`;
  }
}

function stopBlinking() {
  if (blinkInterval) {
    clearInterval(blinkInterval);
    blinkInterval = null;
  }
}

function setCompareMode(mode) {
  compareMode = mode;
  stopBlinking();

  const stage = document.getElementById('compare-stage');
  const dualContainer = document.getElementById('compare-dual-container');
  const layerBefore = document.getElementById('layer-before');
  const divider = document.getElementById('slider-divider');
  const handle = document.getElementById('slider-handle');
  const tagLeft = document.getElementById('tag-curtain-left');
  const tagRight = document.getElementById('tag-curtain-right');
  const imgAfter = document.getElementById('img-compare-after');
  const imgBefore = document.getElementById('img-compare-before');
  const rangeWrap = document.getElementById('compare-range-wrap');

  ['curtain', 'split', 'blink', 'hud'].forEach(m => {
    const btn = document.getElementById(`btn-mode-${m}`);
    if (btn) btn.classList.toggle('active', m === mode);
  });

  if (!currentTender) return;
  const id = currentTender.id;
  const t = Date.now();

  if (mode === 'curtain') {
    stage.style.display = 'block';
    dualContainer.style.display = 'none';
    if (rangeWrap) rangeWrap.style.display = 'flex';
    layerBefore.style.display = 'block';
    layerBefore.style.width = '50%';
    divider.style.display = 'block';
    handle.style.display = 'flex';
    tagLeft.style.display = 'block';
    tagRight.style.display = 'block';
    tagLeft.textContent = 'T0 Baseline (Pre-Award)';
    tagRight.textContent = 'T2 Detection (Post-Award)';
    imgAfter.src = `/api/tenders/${id}/imagery/render/diff_overlay?t=${t}`;
    imgBefore.src = `/api/tenders/${id}/imagery/render/before?t=${t}`;
    updateCurtainPosition(50);
  } else if (mode === 'split') {
    stage.style.display = 'none';
    dualContainer.style.display = 'flex';
    if (rangeWrap) rangeWrap.style.display = 'none';
    const dBefore = document.getElementById('img-dual-before');
    const dAfter = document.getElementById('img-dual-after');
    if (dBefore) dBefore.src = `/api/tenders/${id}/imagery/render/before?t=${t}`;
    if (dAfter) dAfter.src = `/api/tenders/${id}/imagery/render/diff_overlay?t=${t}`;
  } else if (mode === 'blink') {
    stage.style.display = 'block';
    dualContainer.style.display = 'none';
    if (rangeWrap) rangeWrap.style.display = 'none';
    divider.style.display = 'none';
    handle.style.display = 'none';
    tagLeft.style.display = 'none';
    tagRight.style.display = 'block';

    blinkState = false;
    const updateBlink = () => {
      blinkState = !blinkState;
      if (blinkState) {
        layerBefore.style.display = 'none';
        tagRight.textContent = 'T2 Post-Award (Blink Active)';
        tagRight.style.color = '#6AAF8C';
      } else {
        layerBefore.style.display = 'block';
        layerBefore.style.width = '100%';
        tagRight.textContent = 'T0 Pre-Award (Blink Active)';
        tagRight.style.color = '#6B9FD4';
      }
    };
    updateBlink();
    blinkInterval = setInterval(updateBlink, 450);
  } else if (mode === 'hud') {
    stage.style.display = 'block';
    dualContainer.style.display = 'none';
    if (rangeWrap) rangeWrap.style.display = 'none';
    layerBefore.style.display = 'none';
    divider.style.display = 'none';
    handle.style.display = 'none';
    tagLeft.style.display = 'none';
    tagRight.style.display = 'block';
    tagRight.textContent = 'Gemini AI Vision Target HUD';
    imgAfter.src = `/api/tenders/${id}/imagery/render/diff_overlay?t=${t}`;
  }
}

// Fullscreen Compare Studio Modal Logic
function openCompareStudioModal() {
  if (!currentTender) return;
  const modal = document.getElementById('compare-studio-modal');
  modal.style.display = 'flex';
  document.getElementById('modal-studio-title').textContent = `Compare Studio — ${currentTender.title}`;

  refreshModalSatelliteImages(currentTender.id);
  setModalCompareMode('curtain');
}

function closeCompareStudioModal() {
  const modal = document.getElementById('compare-studio-modal');
  modal.style.display = 'none';
  if (modalBlinkInterval) {
    clearInterval(modalBlinkInterval);
    modalBlinkInterval = null;
  }
}

function initModalCompareSlider() {
  const stage = document.getElementById('modal-compare-stage');
  const handle = document.getElementById('modal-slider-handle');
  if (!stage || !handle) return;

  let isDragging = false;

  const onMove = (clientX) => {
    const rect = stage.getBoundingClientRect();
    let offsetX = clientX - rect.left;
    offsetX = Math.max(0, Math.min(offsetX, rect.width));
    const pct = (offsetX / rect.width) * 100;
    updateModalCurtainPosition(pct);
  };

  stage.addEventListener('mousedown', (e) => {
    if (modalCompareMode !== 'curtain') return;
    isDragging = true;
    onMove(e.clientX);
    e.preventDefault();
  });

  window.addEventListener('mousemove', (e) => {
    if (!isDragging) return;
    onMove(e.clientX);
  });

  window.addEventListener('mouseup', () => {
    isDragging = false;
  });

  stage.addEventListener('touchstart', (e) => {
    if (modalCompareMode !== 'curtain' || !e.touches.length) return;
    isDragging = true;
    onMove(e.touches[0].clientX);
  }, { passive: true });

  window.addEventListener('touchmove', (e) => {
    if (!isDragging || !e.touches.length) return;
    onMove(e.touches[0].clientX);
  });

  window.addEventListener('touchend', () => {
    isDragging = false;
  });
}

function updateModalCurtainPosition(pct) {
  const layerBefore = document.getElementById('modal-layer-before');
  const divider = document.getElementById('modal-slider-divider');
  const handle = document.getElementById('modal-slider-handle');
  const rangeInput = document.getElementById('modal-compare-range-input');
  const stage = document.getElementById('modal-compare-stage');
  const imgBefore = document.getElementById('modal-img-compare-before');

  if (layerBefore) layerBefore.style.width = `${pct}%`;
  if (divider) divider.style.left = `${pct}%`;
  if (handle) handle.style.left = `${pct}%`;
  if (rangeInput && rangeInput.value !== String(pct)) rangeInput.value = pct;

  if (stage && imgBefore) {
    imgBefore.style.width = `${stage.offsetWidth}px`;
  }
}

function refreshModalSatelliteImages(id) {
  const t = Date.now();
  const mBefore = document.getElementById('modal-img-compare-before');
  const mAfter = document.getElementById('modal-img-compare-after');
  const mdBefore = document.getElementById('modal-img-dual-before');
  const mdAfter = document.getElementById('modal-img-dual-after');

  if (mBefore) mBefore.src = `/api/tenders/${id}/imagery/render/before?t=${t}`;
  if (mAfter) mAfter.src = `/api/tenders/${id}/imagery/render/diff_overlay?t=${t}`;
  if (mdBefore) mdBefore.src = `/api/tenders/${id}/imagery/render/before?t=${t}`;
  if (mdAfter) mdAfter.src = `/api/tenders/${id}/imagery/render/diff_overlay?t=${t}`;
}

function setModalCompareMode(mode) {
  modalCompareMode = mode;
  if (modalBlinkInterval) {
    clearInterval(modalBlinkInterval);
    modalBlinkInterval = null;
  }

  const stage = document.getElementById('modal-compare-stage');
  const dual = document.getElementById('modal-compare-dual-container');
  const layerBefore = document.getElementById('modal-layer-before');
  const divider = document.getElementById('modal-slider-divider');
  const handle = document.getElementById('modal-slider-handle');
  const rangeWrap = document.getElementById('modal-compare-range-wrap');
  const imgAfter = document.getElementById('modal-img-compare-after');

  ['curtain', 'split', 'blink', 'hud'].forEach(m => {
    const btn = document.getElementById(`modal-btn-mode-${m}`);
    if (btn) btn.classList.toggle('active', m === mode);
  });

  if (!currentTender) return;
  const id = currentTender.id;
  const t = Date.now();

  if (mode === 'curtain') {
    stage.style.display = 'block';
    dual.style.display = 'none';
    if (rangeWrap) rangeWrap.style.display = 'flex';
    layerBefore.style.display = 'block';
    layerBefore.style.width = '50%';
    divider.style.display = 'block';
    handle.style.display = 'flex';
    imgAfter.src = `/api/tenders/${id}/imagery/render/diff_overlay?t=${t}`;
    updateModalCurtainPosition(50);
  } else if (mode === 'split') {
    stage.style.display = 'none';
    dual.style.display = 'flex';
    if (rangeWrap) rangeWrap.style.display = 'none';
  } else if (mode === 'blink') {
    stage.style.display = 'block';
    dual.style.display = 'none';
    if (rangeWrap) rangeWrap.style.display = 'none';
    divider.style.display = 'none';
    handle.style.display = 'none';

    modalBlinkState = false;
    const updateModalBlink = () => {
      modalBlinkState = !modalBlinkState;
      layerBefore.style.display = modalBlinkState ? 'none' : 'block';
      if (!modalBlinkState) layerBefore.style.width = '100%';
    };
    updateModalBlink();
    modalBlinkInterval = setInterval(updateModalBlink, 450);
  } else if (mode === 'hud') {
    stage.style.display = 'block';
    dual.style.display = 'none';
    if (rangeWrap) rangeWrap.style.display = 'none';
    layerBefore.style.display = 'none';
    divider.style.display = 'none';
    handle.style.display = 'none';
    imgAfter.src = `/api/tenders/${id}/imagery/render/diff_overlay?t=${t}`;
  }
}

// =========================================================================
// Multi-View Navigation Router & Page Controllers
// =========================================================================

let currentActiveView = 'landing';
let registryRegionFilter = 'all';
let registrySectorFilter = 'all';
let registryTableQuery = '';

function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

function switchAppView(viewName) {
  currentActiveView = viewName;
  const views = ['landing', 'discovery', 'registry', 'auth'];
  views.forEach(v => {
    const el = document.getElementById(`view-${v}`);
    const navBtn = document.getElementById(`nav-btn-${v}`);
    if (el) {
      if (v === viewName) {
        el.classList.add('active');
      } else {
        el.classList.remove('active');
      }
    }
    if (navBtn) {
      if (v === viewName) {
        navBtn.classList.add('active');
      } else {
        navBtn.classList.remove('active');
      }
    }
  });

  if (viewName === 'landing') {
    initLandingPageGraphics();
  }

  if (viewName === 'discovery' && map) {
    setTimeout(() => {
      map.invalidateSize();
    }, 180);
  }

  if (viewName === 'registry') {
    renderRegistryTable();
  }
}

function filterRegistryRegion(region) {
  registryRegionFilter = region;
  ['all', 'in', 'us', 'ru', 'global'].forEach(r => {
    const pill = document.getElementById(`reg-pill-${r}`);
    if (pill) {
      if (r === region.toLowerCase()) {
        pill.classList.add('active');
      } else {
        pill.classList.remove('active');
      }
    }
  });
  renderRegistryTable();
}

function openRegistryWithRegion(region) {
  switchAppView('registry');
  filterRegistryRegion(region);
}

function filterRegistrySector(sector) {
  registrySectorFilter = sector;
  renderRegistryTable();
}

function handleRegistryTableSearch(q) {
  registryTableQuery = (q || '').trim().toLowerCase();
  renderRegistryTable();
}

function inspectTenderInGIS(tenderId) {
  switchAppView('discovery');
  selectTender(tenderId);
}

function formatCapitalValue(val, region) {
  if (!val) return '₹ -- Cr';
  const reg = (region || 'IN').toUpperCase();
  if (reg === 'US') {
    const millions = (val / 1000000).toFixed(1);
    return `$${millions}M`;
  } else if (reg === 'RU') {
    const billions = (val / 1000000000).toFixed(1);
    return `₽${billions}B`;
  } else if (reg === 'GLOBAL') {
    const millions = (val / 1000000).toFixed(1);
    return `$${millions}M`;
  } else {
    const cr = (val / 10000000).toFixed(1);
    return `₹${cr} Cr`;
  }
}

function getRegionBadge(region) {
  const reg = (region || 'IN').toUpperCase();
  if (reg === 'IN') return '<span class="tbl-region-badge">🇮🇳 IN</span>';
  if (reg === 'US') return '<span class="tbl-region-badge" style="border-color: #2D4C6E; color: #8DBAE8;">🇺🇸 US</span>';
  if (reg === 'RU') return '<span class="tbl-region-badge" style="border-color: #5B3535; color: #E89D9D;">🇷🇺 RU</span>';
  if (reg === 'GLOBAL') return '<span class="tbl-region-badge" style="border-color: #295442; color: #7BC9A5;">🌐 GLOBAL</span>';
  return `<span class="tbl-region-badge">${reg}</span>`;
}

function renderRegistryTable() {
  const tbody = document.getElementById('registry-table-body');
  if (!tbody) return;

  let filtered = tenders.filter(t => {
    // Region filter
    if (registryRegionFilter !== 'all') {
      const tReg = (t.region || 'IN').toUpperCase();
      if (tReg !== registryRegionFilter.toUpperCase()) return false;
    }
    // Sector filter
    if (registrySectorFilter !== 'all') {
      const proj = t.projects && t.projects[0];
      const pType = proj ? proj.project_type : '';
      if (!pType.toLowerCase().includes(registrySectorFilter.toLowerCase())) return false;
    }
    // Search query
    if (registryTableQuery) {
      const matchTitle = (t.title || '').toLowerCase().includes(registryTableQuery);
      const matchNum = (t.tender_number || '').toLowerCase().includes(registryTableQuery);
      const matchOrg = (t.organization || t.department || '').toLowerCase().includes(registryTableQuery);
      if (!matchTitle && !matchNum && !matchOrg) return false;
    }
    return true;
  });

  if (filtered.length === 0) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align: center; padding: 28px; color: var(--text-tertiary);">No tenders match the specified regional and search criteria.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered.map(t => {
    const loc = t.locations && t.locations[0];
    const coordsStr = loc ? `${loc.lat.toFixed(4)}°N, ${loc.lon.toFixed(4)}°E` : 'Pending GPS';
    const org = t.organization || t.department || 'Government Agency';
    const capStr = formatCapitalValue(t.estimated_value, t.region);
    const regBadge = getRegionBadge(t.region);

    // Run status badge
    let verdictBadge = '<span style="font-size: 0.65rem; color: var(--text-tertiary); font-family: monospace;">UNAUDITED</span>';
    if (t.verification_runs && t.verification_runs.length > 0) {
      const lastRun = t.verification_runs[t.verification_runs.length - 1];
      const v = lastRun.verdict || 'INCONCLUSIVE';
      if (v === 'CONSISTENT') {
        verdictBadge = '<span style="font-size: 0.65rem; color: var(--status-consistent); font-weight: 700; font-family: monospace;">CONSISTENT</span>';
      } else if (v === 'POTENTIAL_MISMATCH') {
        verdictBadge = '<span style="font-size: 0.65rem; color: var(--status-mismatch); font-weight: 700; font-family: monospace;">MISMATCH</span>';
      } else {
        verdictBadge = '<span style="font-size: 0.65rem; color: var(--status-inconclusive); font-weight: 700; font-family: monospace;">INCONCLUSIVE</span>';
      }
    }

    return `
      <tr>
        <td><span class="tbl-ref">${escapeHtml(t.tender_number)}</span></td>
        <td>
          <div class="tbl-title">${escapeHtml(t.title)}</div>
          <div style="font-size: 0.65rem; color: var(--text-tertiary);">${escapeHtml(t.description ? t.description.slice(0, 75) + '...' : '')}</div>
        </td>
        <td>${regBadge}</td>
        <td><span style="font-size: 0.70rem; color: var(--text-secondary);">${escapeHtml(org)}</span></td>
        <td><strong style="color: var(--text-primary); font-family: 'JetBrains Mono', monospace;">${capStr}</strong></td>
        <td><span style="font-size: 0.68rem; font-family: 'JetBrains Mono', monospace; color: var(--accent-blue-lt);">${coordsStr}</span></td>
        <td>${verdictBadge}</td>
        <td style="text-align: right;">
          <button class="btn btn-primary" style="padding: 4px 9px; font-size: 0.65rem;" onclick="inspectTenderInGIS(${t.id})">
            Inspect in GIS &rarr;
          </button>
        </td>
      </tr>
    `;
  }).join('');
}

// Security Clearance & Demo Personas
function selectPersona(level) {
  const officerInput = document.getElementById('auth-officer-id');
  const agencySelect = document.getElementById('auth-agency-select');
  const userLabel = document.getElementById('nav-user-label');
  const badgeDot = document.getElementById('badge-dot');

  if (level === 'L4') {
    if (officerInput) officerInput.value = 'CAG-DL-INV-8092';
    if (agencySelect) agencySelect.value = 'cag';
    if (userLabel) userLabel.textContent = 'Auditor L4 (CAG Active)';
    if (badgeDot) badgeDot.style.background = 'var(--status-consistent)';
    alert('Security Clearance Level 4 (CAG) Granted. Full forensic audit, re-pinning, and neural fine-tuning enabled.');
  } else if (level === 'L3') {
    if (officerInput) officerInput.value = 'CVC-VIG-4019';
    if (agencySelect) agencySelect.value = 'cvc';
    if (userLabel) userLabel.textContent = 'Vigilance L3 (CVC Active)';
    if (badgeDot) badgeDot.style.background = 'var(--accent-amber)';
    alert('Security Clearance Level 3 (CVC Vigilance) Granted. Discrepancy flagging and audit trail investigation enabled.');
  } else if (level === 'L1') {
    if (officerInput) officerInput.value = 'CITIZEN-OBS-0104';
    if (agencySelect) agencySelect.value = 'transparency';
    if (userLabel) userLabel.textContent = 'Observer L1 (Public Active)';
    if (badgeDot) badgeDot.style.background = 'var(--accent-blue-lt)';
    alert('Public Observer Level 1 Granted. Read-only transparency session active.');
  }
  switchAppView('discovery');
}

function submitAuthForm() {
  const officerInput = document.getElementById('auth-officer-id');
  const agencySelect = document.getElementById('auth-agency-select');
  const userLabel = document.getElementById('nav-user-label');

  const officerId = officerInput ? officerInput.value : 'OFFICER-01';
  const agency = agencySelect ? agencySelect.options[agencySelect.selectedIndex].text : 'Agency';

  if (userLabel) {
    userLabel.textContent = `${officerId.slice(0, 10)} (${agency.slice(0, 6)})`;
  }
  alert(`Session Established for ${officerId}. Integrity credentials verified.`);
  switchAppView('discovery');
}

// Load and Seed Tenders
async function loadTenders() {
  try {
    let res = await fetch('/api/tenders');
    tenders = await res.json();

    if (tenders.length === 0) {
      await fetch('/api/seed', { method: 'POST' });
      res = await fetch('/api/tenders');
      tenders = await res.json();
    }

    renderTenderList();
    renderRegistryTable();
    updateKpiSummary();
    if (tenders.length > 0) {
      selectTender(tenders[0].id);
    }
  } catch (err) {
    console.error("Failed to load tenders:", err);
  }
}

function updateKpiSummary() {
  let totalVal = 0;
  tenders.forEach(t => {
    if (t.estimated_value) totalVal += t.estimated_value;
  });
  const cr = (totalVal / 10000000).toFixed(0);
  const formattedVal = `₹${Number(cr).toLocaleString('en-IN')} Cr`;

  const kpiEl = document.getElementById('kpi-capital');
  if (kpiEl) kpiEl.textContent = formattedVal;

  const landingCapEl = document.getElementById('landing-stat-capital');
  if (landingCapEl) landingCapEl.textContent = formattedVal;

  const countEl = document.getElementById('tenders-count');
  if (countEl) countEl.textContent = `${tenders.length} Active Records`;
}

// Search Input Handlers
function handleTenderSearch(val) {
  searchQuery = (val || '').trim().toLowerCase();
  const clearBtn = document.getElementById('search-clear-btn');
  if (clearBtn) clearBtn.style.display = searchQuery ? 'inline-block' : 'none';
  renderTenderList();
}

function clearSearchInput() {
  searchQuery = '';
  const input = document.getElementById('tender-search-input');
  if (input) input.value = '';
  const clearBtn = document.getElementById('search-clear-btn');
  if (clearBtn) clearBtn.style.display = 'none';
  renderTenderList();
}

// Render Left Sidebar Registry with Real-Time Filtering
function renderTenderList() {
  const container = document.getElementById('tender-list');
  container.innerHTML = '';

  let filtered = activeFilter === 'all' 
    ? tenders 
    : tenders.filter(t => (t.projects?.[0]?.project_type || '').toLowerCase() === activeFilter.toLowerCase());

  if (searchQuery) {
    filtered = filtered.filter(t => {
      const title = (t.title || '').toLowerCase();
      const num = (t.tender_number || '').toLowerCase();
      const dept = (t.department || '').toLowerCase();
      const loc = (t.locations?.[0]?.location_text || '').toLowerCase();
      const ptype = (t.projects?.[0]?.project_type || '').toLowerCase();
      return title.includes(searchQuery) || num.includes(searchQuery) || dept.includes(searchQuery) || loc.includes(searchQuery) || ptype.includes(searchQuery);
    });
  }

  const countEl = document.getElementById('tenders-count');
  if (countEl) countEl.textContent = `${filtered.length} / ${tenders.length} Records`;

  if (filtered.length === 0) {
    const emptyCard = document.createElement('div');
    emptyCard.className = 'tender-record';
    emptyCard.style.textAlign = 'center';
    emptyCard.style.padding = '14px 10px';
    emptyCard.innerHTML = `
      <div style="font-size: 0.68rem; color: var(--text-tertiary); margin-bottom: 8px;">
        No local records for "${searchQuery || activeFilter}"
      </div>
      <button class="btn btn-primary" style="font-size: 0.64rem; width: 100%; justify-content: center; padding: 5px 8px;" onclick="triggerWebSearchAndScrape('${searchQuery}')">
        Scrape Web via Firecrawl
      </button>
    `;
    container.appendChild(emptyCard);
    return;
  }

  filtered.forEach(t => {
    const projType = t.projects?.[0]?.project_type || 'bridge';
    const card = document.createElement('div');
    card.className = `tender-record ${currentTender?.id === t.id ? 'active' : ''}`;
    card.onclick = () => selectTender(t.id);

    const formattedVal = t.estimated_value 
      ? `₹${(t.estimated_value / 10000000).toFixed(0)} Cr`
      : 'Undisclosed';

    card.innerHTML = `
      <div class="tender-row-top">
        <span class="tag-type tag-${projType}">${projType.replace('_', ' ')}</span>
        <span style="color: var(--accent-blue-lt); font-family: 'JetBrains Mono', monospace; font-size: 0.7rem; font-weight: 700;">${formattedVal}</span>
      </div>
      <div class="tender-record-title">${t.title}</div>
      <div class="tender-record-meta">
        <span>${t.tender_number}</span>
      </div>
    `;
    container.appendChild(card);
  });
}

function filterTenders(type) {
  activeFilter = type;
  document.querySelectorAll('.filter-group .filter-btn').forEach(btn => {
    const text = btn.textContent.toLowerCase();
    btn.classList.toggle('active', text.includes(type) || (type === 'all' && text === 'all'));
  });
  renderTenderList();
}

// Collapsible Sidebar & Map HUD Controls
function toggleSidebar(collapse) {
  const grid = document.querySelector('.workspace-grid');
  const expandBtn = document.getElementById('btn-expand-sidebar');
  if (!grid) return;

  if (collapse) {
    grid.classList.add('sidebar-collapsed');
    if (expandBtn) expandBtn.style.display = 'flex';
  } else {
    grid.classList.remove('sidebar-collapsed');
    if (expandBtn) expandBtn.style.display = 'none';
  }

  setTimeout(() => {
    if (map) map.invalidateSize();
  }, 240);
}

let isHudCollapsed = false;

function toggleMapHud() {
  const hud = document.getElementById('map-overlay-card');
  const icon = document.getElementById('hud-chevron-icon');
  if (!hud) return;

  isHudCollapsed = !isHudCollapsed;
  hud.classList.toggle('hud-collapsed', isHudCollapsed);

  if (icon) {
    icon.innerHTML = isHudCollapsed 
      ? '<polyline points="6 9 12 15 18 9"></polyline>' 
      : '<polyline points="18 15 12 9 6 15"></polyline>';
  }
}

function applySearchQuery(query) {
  const input = document.getElementById('tender-search-input');
  if (input) input.value = query;
  handleTenderSearch(query);

  const matched = tenders.some(t => 
    (t.title || '').toLowerCase().includes(query.toLowerCase()) ||
    (t.tender_number || '').toLowerCase().includes(query.toLowerCase())
  );

  if (!matched) {
    triggerWebSearchAndScrape(query);
  }
}

// Scrape Web via Firecrawl / Resilient Stealth Engine with Animated Stepper
async function triggerWebSearchAndScrape(customQuery) {
  const input = document.getElementById('tender-search-input');
  const q = customQuery || (input ? input.value.trim() : '') || 'infrastructure construction tender NIT';
  const btn = document.getElementById('btn-scrape-trigger');
  const progressModal = document.getElementById('scrape-progress-modal');
  const progressTitle = document.getElementById('scrape-progress-title');
  const progressSub = document.getElementById('scrape-progress-subtitle');
  const step1 = document.getElementById('prog-step-1');
  const step2 = document.getElementById('prog-step-2');
  const step3 = document.getElementById('prog-step-3');

  if (progressModal) {
    progressModal.style.display = 'flex';
    if (progressTitle) progressTitle.textContent = `Crawling: "${q}"`;
    if (progressSub) progressSub.textContent = `Connecting to Firecrawl & government e-procurement portals...`;
    if (step1) step1.textContent = `[OK] Dispatched crawl query to Firecrawl engine`;
    if (step2) step2.textContent = `[RUN] Ingesting NIT tender specifications & geocoding site...`;
    if (step3) step3.textContent = `[ ] Indexing Copernicus Sentinel-2 STAC constellation`;
  }

  if (btn) {
    btn.innerHTML = `SCRAPING...`;
    btn.disabled = true;
  }

  try {
    const res = await fetch(`/api/crawler/search?query=${encodeURIComponent(q)}&limit=3`, { method: 'POST' });
    const data = await res.json();

    if (step2) step2.textContent = `[OK] Ingested ${data.ingested_count} tender notice(s)`;
    if (step3) step3.textContent = `[OK] Retrieved satellite scenes & search geometry`;

    await loadTenders();

    const noteEl = document.getElementById('snap-offset-telemetry');
    if (noteEl && data.ingested_count > 0) {
      noteEl.innerHTML = `<span style="color: var(--status-consistent); font-weight: 700;">FIRECRAWL SCRAPED (${data.ingested_count} NEW)</span>: ${data.tenders[0]?.title?.slice(0, 50)}...`;
    }

    if (data.ingested_count > 0 && data.tenders?.[0]?.tender_id) {
      selectTender(data.tenders[0].tender_id);
    }
  } catch (err) {
    console.error("Scrape error:", err);
  } finally {
    if (progressModal) {
      setTimeout(() => {
        progressModal.style.display = 'none';
      }, 500);
    }
    if (btn) {
      btn.innerHTML = `<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><circle cx="12" cy="12" r="10"></circle><polygon points="12 8 8 12 12 16 12 8"></polygon></svg> Scrape`;
      btn.disabled = false;
    }
    setTimeout(() => {
      if (map) map.invalidateSize();
    }, 150);
  }
}

// Continuous Background Scraper Service & Webhooks
async function toggleContinuousScraper() {
  try {
    const nextState = !isContinuousScraping;
    const res = await fetch(`/api/crawler/continuous/toggle?enable=${nextState}`, { method: 'POST' });
    const data = await res.json();
    updateCrawlerUi(data.continuous_scraping_active);
  } catch (err) {
    console.error("Toggle crawler error:", err);
  }
}

async function fetchCrawlerStatus() {
  try {
    const res = await fetch('/api/crawler/status');
    if (res.ok) {
      const data = await res.json();
      updateCrawlerUi(data.continuous_scraping_active, data.engine);
    }
  } catch (err) {
    console.error("Crawler status fetch error:", err);
  }
}

function updateCrawlerUi(isActive, engine) {
  isContinuousScraping = !!isActive;
  const dot = document.getElementById('crawler-dot');
  const text = document.getElementById('crawler-status-text');
  const engineTag = document.getElementById('crawler-engine-tag');

  if (dot) dot.classList.toggle('active', isContinuousScraping);
  if (text) text.textContent = isContinuousScraping ? 'Continuous: Active (Webhook)' : 'Continuous: Idle';
  if (engineTag && engine) {
    engineTag.textContent = engine === 'firecrawl-api' ? 'Firecrawl API' : 'Stealth Webhook';
  }
}


// Select and Display Tender
async function selectTender(id) {
  currentTender = tenders.find(t => t.id === id);
  if (!currentTender) return;

  renderTenderList();

  // Overlay HUD Header
  document.getElementById('ov-title').textContent = currentTender.title;
  const loc = currentTender.locations?.[0];
  const locText = loc?.location_text || 'Coordinates Identified';
  document.getElementById('ov-desc').textContent = `${currentTender.department || 'Authority'} • ${locText}`;

  // Ground Truth Verification Link
  const gmapsLink = document.getElementById('ov-gmaps-link');
  const staticMapBtn = document.getElementById('btn-load-staticmap');
  const staticMapWrap = document.getElementById('static-map-preview-wrap');
  if (gmapsLink && loc) {
    gmapsLink.href = `https://www.google.com/maps/@${loc.lat},${loc.lon},16z/data=!3m1!1e3`;
    gmapsLink.innerHTML = `Verify Ground Truth [${loc.lat.toFixed(4)}°N, ${loc.lon.toFixed(4)}°E]`;
    gmapsLink.style.display = 'inline-flex';
    if (staticMapBtn) staticMapBtn.style.display = 'inline-flex';
  } else if (gmapsLink) {
    gmapsLink.style.display = 'none';
    if (staticMapBtn) staticMapBtn.style.display = 'none';
  }
  if (staticMapWrap) staticMapWrap.style.display = 'none';

  // Telemetry Note
  const noteEl = document.getElementById('snap-offset-telemetry');
  if (noteEl && loc?.resolution_method) {
    noteEl.textContent = `STATUS: ${loc.resolution_method.toUpperCase()}`;
  }

  // Timeline
  document.getElementById('time-before').textContent = currentTender.published_at || 'Pre-Award';
  document.getElementById('time-during').textContent = `${currentTender.work_start || '2017'} -> ${currentTender.work_end || '2019'}`;
  document.getElementById('time-after').textContent = currentTender.work_end ? `${currentTender.work_end} + 90d` : 'Post-2021';

  // Value Spec
  const specVal = document.getElementById('spec-value');
  if (specVal) {
    specVal.textContent = currentTender.estimated_value ? `₹${(currentTender.estimated_value / 10000000).toFixed(0)} Cr` : '--';
  }

  // Load Satellite Imagery in Compare Slider and Quick View
  refreshSatelliteImages(id);

  // Clear Map Overlay Layer if active
  if (satelliteOverlayLayer) {
    map.removeLayer(satelliteOverlayLayer);
    satelliteOverlayLayer = null;
    const btn = document.getElementById('btn-toggle-overlay');
    if (btn) btn.classList.remove('active');
  }

  // Map Representation with Draggable Crosshair Pin
  await updateMapGeospatial(currentTender);

  // Trigger Forensic Verification
  await fetchVerification(currentTender.id);

  // Fetch Multi-Year Timeline Scenes (Dry-Season Filtered)
  loadTenderTimelineScenes(currentTender.id);
}

async function loadTenderTimelineScenes(tenderId, drySeasonOnly = true, maxCloud = 15.0) {
  try {
    const res = await fetch(`/api/tenders/${tenderId}/timeline-scenes?dry_season_only=${drySeasonOnly}&max_cloud_cover=${maxCloud}`);
    if (!res.ok) return null;
    const data = await res.json();
    const coverageEl = document.getElementById('compare-resolution-spec');
    if (coverageEl && data.years_spanned && data.years_spanned.length > 0) {
      coverageEl.textContent = `${data.retained_count} clear dry-season scenes (${data.years_spanned.join('–')})`;
    }
    return data;
  } catch (err) {
    console.debug("Timeline scenes load error:", err);
    return null;
  }
}

function refreshSatelliteImages(id) {
  const t = Date.now();
  const imgCompareBefore = document.getElementById('img-compare-before');
  const imgCompareAfter = document.getElementById('img-compare-after');
  const imgQuick = document.getElementById('img-quick-preview');

  if (imgCompareBefore) {
    imgCompareBefore.src = `/api/tenders/${id}/imagery/render/before?t=${t}`;
  }
  if (imgCompareAfter) {
    imgCompareAfter.src = `/api/tenders/${id}/imagery/render/diff_overlay?t=${t}`;
  }
  if (imgQuick) {
    imgQuick.src = `/api/tenders/${id}/imagery/render/diff_overlay?t=${t}`;
    imgQuick.style.display = 'block';
  }

  setTimeout(() => updateCurtainPosition(50), 100);

  // Load Year-wise Timeline Composites (Phase 6 / Task A)
  loadYearTimelineComposites(id);
}

let activeTimelineComposites = null;

async function loadYearTimelineComposites(tenderId) {
  const slider = document.getElementById('timeline-year-slider');
  const minLabel = document.getElementById('slider-min-year-label');
  const maxLabel = document.getElementById('slider-max-year-label');
  const badge = document.getElementById('timeline-slider-year-badge');
  const cacheStatus = document.getElementById('timeline-composite-cache-status');

  if (!slider) return;

  try {
    if (cacheStatus) cacheStatus.textContent = 'FETCHING COMPOSITES...';
    const res = await fetch(`/api/tenders/${tenderId}/timeline-composites`);
    if (!res.ok) {
      if (cacheStatus) cacheStatus.textContent = 'TIMELINE N/A';
      return;
    }
    const data = await res.json();
    activeTimelineComposites = data;

    const years = data.years || [];
    if (years.length > 0) {
      const minYr = Math.min(...years);
      const maxYr = Math.max(...years);
      slider.min = minYr;
      slider.max = maxYr;
      if (minLabel) minLabel.textContent = minYr;
      if (maxLabel) maxLabel.textContent = maxYr;

      // Select the latest year by default
      const defaultYr = maxYr;
      slider.value = defaultYr;
      handleYearSliderChange(defaultYr);
    }
  } catch (err) {
    console.debug('Failed to load timeline composites:', err);
    if (cacheStatus) cacheStatus.textContent = 'OFFLINE';
  }
}

function handleYearSliderChange(yearVal) {
  const yr = parseInt(yearVal, 10);
  const badge = document.getElementById('timeline-slider-year-badge');
  const img = document.getElementById('img-year-composite');
  const placeholder = document.getElementById('year-composite-placeholder');
  const sceneBadge = document.getElementById('year-composite-badge');
  const cacheStatus = document.getElementById('timeline-composite-cache-status');

  if (badge) badge.textContent = `Year: ${yr}`;

  if (!activeTimelineComposites || !activeTimelineComposites.composites) {
    return;
  }

  const comp = activeTimelineComposites.composites[String(yr)];
  if (!comp) {
    if (img) img.style.display = 'none';
    if (placeholder) {
      placeholder.textContent = `No scene records registered for ${yr}`;
      placeholder.style.display = 'block';
    }
    if (sceneBadge) sceneBadge.style.display = 'none';
    if (cacheStatus) cacheStatus.textContent = 'STATUS: UNKNOWN';
    return;
  }

  if (comp.status === 'available' && comp.composite_filename) {
    if (img) {
      img.src = `/api/composites/${comp.composite_filename}?t=${Date.now()}`;
      img.style.display = 'block';
    }
    if (placeholder) placeholder.style.display = 'none';
    if (sceneBadge) {
      sceneBadge.textContent = `${yr} Dry-Season Median | ${comp.clean_scene_count} scene(s) | Score: ${comp.quality_score || 0.9}`;
      sceneBadge.style.display = 'block';
    }
    if (cacheStatus) {
      cacheStatus.textContent = comp.cached ? 'DISK CACHE: HIT' : 'DISK CACHE: SAVED';
    }
  } else {
    // Missing or cloudy year: handle gracefully without crashing
    if (img) img.style.display = 'none';
    if (placeholder) {
      placeholder.innerHTML = `<span style="color: var(--status-inconclusive); font-weight: 600;">NO CLEAN SCENE AVAILABLE</span><br><span style="font-size: 0.58rem; color: var(--text-tertiary);">${comp.message || 'Monsoon cloud cover exceeded threshold'} (${yr})</span>`;
      placeholder.style.display = 'block';
    }
    if (sceneBadge) {
      sceneBadge.textContent = `No Clean Scene (${yr})`;
      sceneBadge.style.display = 'block';
    }
    if (cacheStatus) {
      cacheStatus.textContent = 'DISK CACHE: NO SCENE';
    }
  }
}

async function requestWaybackConfirmation() {
  if (!currentTender) return;
  const slider = document.getElementById('timeline-year-slider');
  const yr = slider ? parseInt(slider.value, 10) : 2022;
  const cacheStatus = document.getElementById('timeline-composite-cache-status');
  const img = document.getElementById('img-year-composite');
  const placeholder = document.getElementById('year-composite-placeholder');
  const sceneBadge = document.getElementById('year-composite-badge');

  if (cacheStatus) cacheStatus.textContent = `REQUESTING WAYBACK (${yr})...`;

  try {
    const res = await fetch(`/api/tenders/${currentTender.id}/wayback-confirmation?year=${yr}`);
    if (!res.ok) {
      if (cacheStatus) cacheStatus.textContent = 'WAYBACK UNAVAILABLE';
      return;
    }
    const data = await res.json();
    if (data.status === 'confirmed' && data.composite_filename) {
      if (img) {
        img.src = `/api/composites/${data.composite_filename}?t=${Date.now()}`;
        img.style.display = 'block';
      }
      if (placeholder) placeholder.style.display = 'none';
      if (sceneBadge) {
        sceneBadge.textContent = `Esri Wayback High-Res 0.6m | ${yr} Confirmed`;
        sceneBadge.style.display = 'block';
      }
      if (cacheStatus) {
        cacheStatus.textContent = data.cached ? 'WAYBACK: DISK HIT' : 'WAYBACK: CONFIRMED';
      }
    } else {
      if (cacheStatus) cacheStatus.textContent = 'WAYBACK: NO TILE';
    }
  } catch (err) {
    console.debug('Wayback confirmation error:', err);
    if (cacheStatus) cacheStatus.textContent = 'WAYBACK ERROR';
  }
}

// Google Street View Human Evidence Lookup (Item A)
async function checkGoogleStreetView() {
  if (!currentTender) return;
  const statusBadge = document.getElementById('gsv-status-badge');
  const dateSpan = document.getElementById('gsv-capture-date');
  const previewWrap = document.getElementById('gsv-preview-container');
  const thumbImg = document.getElementById('gsv-thumb-img');
  const bearingTag = document.getElementById('gsv-bearing-tag');
  const disclaimer = document.getElementById('gsv-compliance-disclaimer');
  const btn = document.getElementById('btn-check-streetview');

  if (statusBadge) statusBadge.textContent = 'CHECKING...';
  if (btn) btn.disabled = true;

  try {
    const res = await fetch(`/api/tenders/${currentTender.id}/google-streetview-metadata`);
    if (!res.ok) {
      if (statusBadge) statusBadge.textContent = 'UNAVAILABLE';
      if (disclaimer) disclaimer.textContent = 'Google Street View lookup failed or is disabled.';
      return;
    }
    const data = await res.json();
    if (data.coverage === 'available') {
      if (statusBadge) {
        statusBadge.textContent = 'COVERAGE CONFIRMED';
        statusBadge.style.color = 'var(--status-consistent)';
      }
      if (dateSpan) dateSpan.textContent = `Date: ${data.capture_date || 'Unknown'}`;
      if (bearingTag) bearingTag.textContent = `BEARING: ${data.bearing_to_pin_deg}°`;
      if (disclaimer) {
        disclaimer.textContent = `Photo dated ${data.capture_date || 'N/A'}. May predate construction or the pin may be offset. For human review only.`;
      }
      if (data.proxy_thumbnail_url && thumbImg && previewWrap) {
        thumbImg.src = data.proxy_thumbnail_url;
        previewWrap.style.display = 'flex';
      }
    } else {
      if (statusBadge) {
        statusBadge.textContent = 'NO COVERAGE';
        statusBadge.style.color = 'var(--text-tertiary)';
      }
      if (dateSpan) dateSpan.textContent = 'Date: None';
      if (previewWrap) previewWrap.style.display = 'none';
      if (disclaimer) {
        disclaimer.textContent = data.message || 'No roadside Street View coverage available. For human review only.';
      }
    }
  } catch (err) {
    console.debug('Street View check error:', err);
    if (statusBadge) statusBadge.textContent = 'CHECK ERROR';
  } finally {
    if (btn) btn.disabled = false;
  }
}

// Google Static Maps Thumbnail (Loaded only on explicit user click, proxied in memory)
async function loadGoogleStaticMapThumbnail() {
  if (!currentTender) return;
  const wrap = document.getElementById('static-map-preview-wrap');
  const img = document.getElementById('static-map-img');
  const btn = document.getElementById('btn-load-staticmap');

  if (btn) btn.disabled = true;
  try {
    const res = await fetch(`/api/tenders/${currentTender.id}/google-static-map?zoom=16`);
    if (res.ok) {
      const blob = await res.blob();
      const objectUrl = URL.createObjectURL(blob);
      if (img) img.src = objectUrl;
      if (wrap) wrap.style.display = 'block';
    } else {
      console.warn('Static map fetch returned non-200');
    }
  } catch (err) {
    console.debug('Static map error:', err);
  } finally {
    if (btn) btn.disabled = false;
  }
}


// Update Map with Draggable Pin and Search Geometry
async function updateMapGeospatial(tender) {
  if (markerLayer) map.removeLayer(markerLayer);
  if (bufferLayer) map.removeLayer(bufferLayer);
  if (snapVectorLayer) map.removeLayer(snapVectorLayer);

  const loc = tender.locations?.[0];
  if (!loc) return;

  const lat = loc.lat;
  const lon = loc.lon;

  // Tactical Crosshair Marker
  const crosshairIcon = L.divIcon({
    className: 'tactical-marker',
    html: `
      <div style="position: relative; width: 22px; height: 22px; display: flex; align-items: center; justify-content: center; cursor: grab;">
        <div style="width: 14px; height: 14px; border: 2px solid var(--accent-blue-lt); border-radius: 50%; background: rgba(107, 159, 212, 0.25); box-shadow: 0 0 8px rgba(107, 159, 212, 0.5);"></div>
        <div style="position: absolute; width: 22px; height: 1px; background: rgba(107, 159, 212, 0.7);"></div>
        <div style="position: absolute; height: 22px; width: 1px; background: rgba(107, 159, 212, 0.7);"></div>
      </div>
    `,
    iconSize: [22, 22],
    iconAnchor: [11, 11]
  });

  markerLayer = L.marker([lat, lon], {
    draggable: true,
    icon: crosshairIcon
  }).addTo(map);

  markerLayer.bindPopup(`
    <div style="font-size: 0.72rem; font-family: 'JetBrains Mono', monospace;">
      <strong>${tender.tender_number}</strong><br>
      ${tender.title}<br>
      <i>${loc.location_text || ''}</i><br>
      <span style="color: var(--accent-blue-lt);">DRAG PIN TO RE-CALIBRATE COORDINATES</span>
    </div>
  `);

  markerLayer.on('dragend', async (e) => {
    const pos = e.target.getLatLng();
    await repinTender(pos.lat, pos.lng);
  });

  // Fetch Search Area Geometry
  try {
    const res = await fetch(`/api/tenders/${tender.id}/search-area`);
    if (res.ok) {
      const areaData = await res.json();
      bufferLayer = L.geoJSON(areaData.geometry_geojson, {
        style: {
          color: '#4A7FC1',
          weight: 1.5,
          dashArray: '4, 4',
          fillColor: '#4A7FC1',
          fillOpacity: 0.1
        }
      }).addTo(map);

      map.flyToBounds(bufferLayer.getBounds(), { padding: [50, 50], maxZoom: 15, duration: 0.9 });
    } else {
      map.flyTo([lat, lon], 14, { duration: 0.8 });
    }
  } catch (e) {
    map.flyTo([lat, lon], 14, { duration: 0.8 });
  }
}

// Smart Topological Snapping
async function triggerSmartSnap() {
  if (!currentTender) return;

  const btnHeader = document.getElementById('btn-smart-snap');
  const btnCard = document.getElementById('card-btn-snap');
  const originalHeaderHtml = btnHeader.innerHTML;

  btnHeader.innerHTML = `SNAPPING TO CORRIDOR...`;
  btnHeader.disabled = true;
  if (btnCard) btnCard.disabled = true;

  try {
    const res = await fetch(`/api/tenders/${currentTender.id}/smart-snap`, { method: 'POST' });
    const data = await res.json();

    if (data.status === 'snapped') {
      const orig = data.original_coords;
      const snap = data.snapped_coords;

      // Draw dashed vector line on map
      if (snapVectorLayer) map.removeLayer(snapVectorLayer);
      snapVectorLayer = L.polyline([orig, snap], {
        color: '#C8882A',
        weight: 2,
        dashArray: '5, 5'
      }).addTo(map);

      // Re-fetch tender data to update state
      const tRes = await fetch(`/api/tenders/${currentTender.id}`);
      currentTender = await tRes.json();
      const idx = tenders.findIndex(t => t.id === currentTender.id);
      if (idx !== -1) tenders[idx] = currentTender;

      map.flyTo(snap, 15, { duration: 1.0 });
      await updateMapGeospatial(currentTender);
      refreshSatelliteImages(currentTender.id);

      const noteEl = document.getElementById('snap-offset-telemetry');
      if (noteEl) {
        noteEl.innerHTML = `<span style="color: #f59e0b; font-weight: 700;">TOPOLOGICAL SNAP (+${data.offset_km} KM)</span>: ${data.reason.toUpperCase()}`;
      }

      await fetchVerification(currentTender.id);
      switchPanelTab('vision');
    } else {
      alert(`Corridor Analysis Result: ${data.reason}`);
    }
  } catch (err) {
    console.error("Smart snap error:", err);
  } finally {
    btnHeader.innerHTML = originalHeaderHtml;
    btnHeader.disabled = false;
    if (btnCard) btnCard.disabled = false;
  }
}

// Human Dragged Re-pinning & Adaptive Recalibration with Fallback
async function repinTender(lat, lon) {
  if (!currentTender) return;

  try {
    const res = await fetch(`/api/tenders/${currentTender.id}/repin?lat=${lat}&lon=${lon}`, { method: 'POST' });
    const data = await res.json();

    // Check if rejected out of bounds
    if (data.status === 'rejected_out_of_bounds') {
      if (markerLayer && data.coords) {
        markerLayer.setLatLng(data.coords);
      }
      const noteEl = document.getElementById('snap-offset-telemetry');
      if (noteEl) {
        noteEl.innerHTML = `<span style="color: var(--status-mismatch); font-weight: 700;">OUT OF BOUNDS (+${data.offset_km} KM)</span>: ${data.reason}`;
      }
      return;
    }

    const tRes = await fetch(`/api/tenders/${currentTender.id}`);
    currentTender = await tRes.json();
    const idx = tenders.findIndex(t => t.id === currentTender.id);
    if (idx !== -1) tenders[idx] = currentTender;

    // Cost-control: Do not re-trigger Gemini on pin drop; display local topology evidence
    const noteEl = document.getElementById('snap-offset-telemetry');
    if (noteEl) {
      if (data.score_degraded || data.environmental_warning) {
        const pct = data.new_scores?.overall_score ? Math.round(data.new_scores.overall_score * 100) : 0;
        const warnText = data.environmental_warning || (data.topology?.evidence?.[0]) || `Score at ${pct}%. Inconclusive alignment.`;
        noteEl.innerHTML = `
          <span style="color: var(--status-inconclusive); font-weight: 700;">LOCAL TOPOLOGY CHECK (${pct}%)</span>: ${warnText}
          <button class="btn" style="padding: 2px 8px; font-size: 0.62rem; margin-left: 8px; background: #2a3548; color: #EDF0F5; border: 1px solid var(--border-subtle); cursor: pointer;" onclick="triggerRevertPin()">↺ Revert Pin</button>
        `;
      } else {
        const topEv = data.topology?.evidence?.[0] || 'Physical corridor checked';
        noteEl.innerHTML = `<span style="color: var(--status-consistent); font-weight: 700;">PIN RE-ALIGNED (+${data.offset_km} KM)</span>: ${topEv.toUpperCase()}`;
      }
    }

    const specSnap = document.getElementById('spec-snap');
    if (specSnap) {
      if (data.score_degraded) {
        specSnap.innerHTML = `<span style="color: var(--status-inconclusive);">FALLBACK PENDING</span>`;
      } else if (data.adaptive_learning) {
        specSnap.textContent = `CALIBRATED (+${data.adaptive_learning.offset_km} KM)`;
      }
    }
  } catch (err) {
    console.error("Repin error:", err);
  }
}

// Rollback / Revert Pin Action
async function triggerRevertPin() {
  if (!currentTender) return;
  try {
    const res = await fetch(`/api/tenders/${currentTender.id}/revert-pin`, { method: 'POST' });
    const data = await res.json();
    if (data.status === 'reverted') {
      const tRes = await fetch(`/api/tenders/${currentTender.id}`);
      currentTender = await tRes.json();
      const idx = tenders.findIndex(t => t.id === currentTender.id);
      if (idx !== -1) tenders[idx] = currentTender;

      if (markerLayer && data.coords) {
        markerLayer.setLatLng(data.coords);
        map.flyTo(data.coords, 15, { duration: 0.8 });
      }

      refreshSatelliteImages(currentTender.id);
      await fetchVerification(currentTender.id);

      const noteEl = document.getElementById('snap-offset-telemetry');
      if (noteEl) {
        noteEl.innerHTML = `<span style="color: var(--status-consistent); font-weight: 700;">REVERTED</span>: ${data.message}`;
      }
    }
  } catch (err) {
    console.error("Revert pin error:", err);
  }
}

// Switch Right Panel Tabs
function switchPanelTab(tabName) {
  currentPanelTab = tabName;
  ['scores', 'vision', 'dossier'].forEach(t => {
    const btn = document.getElementById(`tab-btn-${t}`);
    const pane = document.getElementById(`tab-pane-${t}`);
    if (btn) btn.classList.toggle('active', t === tabName);
    if (pane) pane.classList.toggle('active', t === tabName);
  });

  if (tabName === 'vision') {
    setTimeout(() => updateCurtainPosition(50), 50);
  }
}

// Satellite Overlay on Map
let currentOverlayOpacity = 0.88;

function toggleMapSatelliteOverlay() {
  if (!currentTender || !bufferLayer) return;
  const btn = document.getElementById('btn-toggle-overlay');
  const opacityWrap = document.getElementById('overlay-opacity-wrap');

  if (satelliteOverlayLayer) {
    map.removeLayer(satelliteOverlayLayer);
    satelliteOverlayLayer = null;
    btn.classList.remove('active');
    btn.innerHTML = `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><path d="m4.93 4.93 4.24 4.24"></path><path d="m14.83 9.17 4.24-4.24"></path></svg> Map Overlay`;
    if (opacityWrap) opacityWrap.style.display = 'none';
    return;
  }

  const bounds = bufferLayer.getBounds();
  const overlayUrl = `/api/tenders/${currentTender.id}/imagery/render/diff_overlay?t=${Date.now()}`;
  satelliteOverlayLayer = L.imageOverlay(overlayUrl, bounds, {
    opacity: currentOverlayOpacity,
    interactive: true
  }).addTo(map);

  btn.classList.add('active');
  btn.innerHTML = `Overlay Active`;
  if (opacityWrap) opacityWrap.style.display = 'flex';
}

function setOverlayOpacity(val) {
  currentOverlayOpacity = parseFloat(val);
  const valLabel = document.getElementById('overlay-opacity-val');
  if (valLabel) valLabel.textContent = `${Math.round(currentOverlayOpacity * 100)}%`;
  if (satelliteOverlayLayer) {
    satelliteOverlayLayer.setOpacity(currentOverlayOpacity);
  }
}

// Execute Verification
async function triggerVerification() {
  if (!currentTender) return;
  const btn = document.getElementById('btn-run-verify');
  const originalHtml = btn.innerHTML;
  btn.innerHTML = `RUNNING FORENSIC AI...`;
  btn.disabled = true;

  try {
    const res = await fetch(`/api/tenders/${currentTender.id}/verification-runs`, { method: 'POST' });
    const runData = await res.json();
    displayVerificationResult(runData);
    refreshSatelliteImages(currentTender.id);
  } catch (err) {
    console.error("Verification failed:", err);
  } finally {
    btn.innerHTML = originalHtml;
    btn.disabled = false;
  }
}

async function fetchVerification(tenderId) {
  try {
    const res = await fetch(`/api/tenders/${tenderId}/verification-runs/latest`);
    if (res.ok) {
      const runData = await res.json();
      if (runData && runData.scores) {
        displayVerificationResult(runData);
      }
    }
  } catch (err) {
    console.error("Error fetching latest verification:", err);
  }
}

function displayVerificationResult(run) {
  if (!run.scores) return;

  const scores = run.scores;
  const verdict = scores.verdict;

  // Verdict Banner
  const banner = document.getElementById('verdict-banner');
  banner.className = `verdict-card verdict-${verdict.replace(/ /g, '_')}`;
  document.getElementById('verdict-text').textContent = verdict;
  document.getElementById('verdict-score').textContent = `Confidence: ${(scores.overall_score * 100).toFixed(1)}%`;

  // Factor Bars
  setScoreBar('spatial', scores.spatial_score);
  setScoreBar('temporal', scores.temporal_score);
  setScoreBar('object', scores.object_score);
  setScoreBar('size', scores.size_score);
  setScoreBar('persistence', scores.persistence_score);

  // Specs Table
  const specMatch = document.getElementById('spec-match');
  if (specMatch) specMatch.textContent = `${(scores.object_score * 100).toFixed(0)}% MATCH`;

  // Contextual Candidate Discrimination Display
  const candidateEv = (run.evidence || []).find(e => e.metadata && (e.metadata.contextual_match || e.metadata.subtype));
  const candidateRow = document.getElementById('spec-candidate-row');
  const reasonRow = document.getElementById('spec-reason-row');
  const candidateSubtypeEl = document.getElementById('spec-candidate-subtype');
  const candidateReasonEl = document.getElementById('spec-candidate-reason');

  if (candidateEv && candidateEv.metadata?.subtype) {
    if (candidateRow) candidateRow.style.display = 'table-row';
    if (reasonRow) reasonRow.style.display = 'table-row';
    if (candidateSubtypeEl) candidateSubtypeEl.textContent = candidateEv.metadata.subtype.toUpperCase();
    if (candidateReasonEl) candidateReasonEl.textContent = candidateEv.metadata.reasoning || candidateEv.description;
  } else {
    if (candidateRow) candidateRow.style.display = 'none';
    if (reasonRow) reasonRow.style.display = 'none';
  }

  // Populate Validation HUD Card (Physical Evidence, Error Bars & Streetview)
  fetchValidationHudCard(currentTender ? currentTender.id : 1);

  // Evidence Dossier Cards with Embedded Satellite Images
  const cardsContainer = document.getElementById('evidence-cards');
  cardsContainer.innerHTML = '';

  const t = Date.now();
  const tenderId = currentTender ? currentTender.id : 1;

  (run.evidence || []).forEach(ev => {
    const card = document.createElement('div');
    card.className = 'chain-card';

    let mediaHtml = '';

    if (ev.type === 'OBSERVATION') {
      mediaHtml = `
        <div class="evidence-imagery-strip">
          <div class="evidence-img-box" onclick="switchPanelTab('vision')" title="View T0 Baseline in Compare Studio">
            <img src="/api/tenders/${tenderId}/imagery/render/before?t=${t}" alt="T0 Baseline Satellite">
            <span>T0 Baseline Capture</span>
          </div>
          <div class="evidence-img-box" onclick="switchPanelTab('vision')" title="View T2 Detection in Compare Studio">
            <img src="/api/tenders/${tenderId}/imagery/render/diff_overlay?t=${t}" alt="T2 Detection Satellite">
            <span>T2 Post-Award Observed</span>
          </div>
        </div>
      `;
    } else if (ev.type === 'INFERENCE') {
      mediaHtml = `
        <div class="evidence-imagery-strip" style="grid-template-columns: 1fr;">
          <div class="evidence-img-box" onclick="switchPanelTab('vision')" title="View Gemini Target Detection Overlay" style="height: 110px;">
            <img src="/api/tenders/${tenderId}/imagery/render/diff_overlay?t=${t}" alt="Gemini Target Detection">
            <span>Gemini AI Target Verification &amp; Difference Overlay</span>
          </div>
        </div>
      `;
    } else if (ev.type === 'CLAIM') {
      const meta = ev.metadata || {};
      const valText = meta.value ? `₹${(meta.value / 10000000).toFixed(0)} Cr` : (currentTender?.estimated_value ? `₹${(currentTender.estimated_value / 10000000).toFixed(0)} Cr` : 'Undisclosed');
      const startText = meta.work_start || currentTender?.work_start || 'T0';
      const endText = meta.work_end || currentTender?.work_end || 'T2';
      mediaHtml = `
        <div class="evidence-meta-box">
          <div class="evidence-meta-item">
            <span class="evidence-meta-k">Contract Value</span>
            <span class="evidence-meta-v">${valText}</span>
          </div>
          <div class="evidence-meta-item">
            <span class="evidence-meta-k">Execution Window</span>
            <span class="evidence-meta-v">${startText} &rarr; ${endText}</span>
          </div>
        </div>
      `;
    }

    card.innerHTML = `
      <div class="chain-card-header">
        <span class="chain-type-badge badge-${ev.type}">${ev.type}</span>
        <strong style="color: #f8fafc; font-size: 0.72rem;">${ev.title}</strong>
      </div>
      <div class="chain-desc">${ev.description}</div>
      ${mediaHtml}
    `;
    cardsContainer.appendChild(card);
  });
}

async function fetchValidationHudCard(tenderId) {
  try {
    const res = await fetch(`/api/tenders/${tenderId}/validation-hud`);
    if (!res.ok) return;
    const hud = await res.json();
    const cardEl = document.getElementById('validation-hud-card');
    if (!cardEl) return;

    cardEl.style.display = 'block';

    // Ground check badge
    const badgeEl = document.getElementById('hud-ground-badge');
    if (badgeEl && hud.street_level_corroboration) {
      const sl = hud.street_level_corroboration;
      if (sl.status === 'GROUND_LEVEL_CORROBORATED') {
        badgeEl.textContent = `STREETVIEW: CORROBORATED (${sl.nearest_frame_m || '15'}m)`;
        badgeEl.style.background = 'rgba(74, 140, 111, 0.2)';
        badgeEl.style.color = 'var(--status-consistent)';
      } else {
        badgeEl.textContent = 'STREETVIEW: NO SEQUENCES';
        badgeEl.style.background = 'rgba(83, 94, 114, 0.2)';
        badgeEl.style.color = 'var(--text-tertiary)';
      }
    }

    // Physical dimensions list
    const dimsEl = document.getElementById('hud-dimensions-list');
    if (dimsEl && hud.physical_dimensions) {
      dimsEl.innerHTML = hud.physical_dimensions.map(d => `
        <div style="display: flex; justify-content: space-between;">
          <span style="color: var(--text-secondary);">${d.metric}:</span>
          <span style="color: var(--accent-blue-lt); font-weight: 700;">${d.value_with_error}</span>
        </div>
      `).join('');
    }

    // Status statement
    const statEl = document.getElementById('hud-status-statement');
    if (statEl) {
      const cStat = hud.contractual_status || {};
      statEl.innerHTML = `
        <strong style="color: var(--text-primary);">${hud.defensible_summary}</strong><br>
        <span style="color: var(--text-tertiary);">Status: ${cStat.status_code || 'IN_PROGRESS'} (Target: ${cStat.effective_target_date || 'N/A'}, EOTs: ${cStat.eot_count || 0})</span>
      `;
    }

    // Shadow ML Pipeline evaluation readout
    const shadowRow = document.getElementById('hud-shadow-ml-row');
    if (shadowRow) {
      try {
        const shadowRes = await fetch(`/api/tenders/${tenderId}/shadow-audit`);
        if (shadowRes.ok) {
          const shadowData = await shadowRes.json();
          if (shadowData.logs && shadowData.logs.length > 0) {
            const latestLog = shadowData.logs[0];
            shadowRow.style.display = 'block';
            if (latestLog.ml_probability !== null) {
              const delta = latestLog.divergence_delta !== null ? latestLog.divergence_delta.toFixed(2) : '0.00';
              const alertBadge = latestLog.requires_auditor_review
                ? `<span style="color: var(--status-mismatch); font-weight: 700;">⚠ AUDITOR REVIEW FLAG (Δ=${delta} ≥ 0.35)</span>`
                : `<span style="color: var(--status-consistent);">CONGRUENT (Δ=${delta})</span>`;
              shadowRow.innerHTML = `
                <div style="display: flex; justify-content: space-between;">
                  <span>SHADOW ML (LightGBM): <strong>${(latestLog.ml_probability * 100).toFixed(1)}%</strong></span>
                  <span>${alertBadge}</span>
                </div>
              `;
            } else {
              shadowRow.innerHTML = `
                <span style="color: var(--text-tertiary);">SHADOW ML: Cold-Start Data Curation Active (12-D Payload Logged)</span>
              `;
            }
          } else {
            shadowRow.style.display = 'none';
          }
        }
      } catch (se) {
        shadowRow.style.display = 'none';
      }
    }
  } catch (err) {
    console.debug("Validation HUD fetch error:", err);
  }
}

function setScoreBar(id, val) {
  const pct = Math.round(val * 100);
  const textEl = document.getElementById(`score-${id}`);
  const barEl = document.getElementById(`bar-${id}`);
  if (textEl) textEl.textContent = `${pct}%`;
  if (barEl) barEl.style.width = `${pct}%`;
}

// Modal & Submission Logic
let currentUploadTab = 'text';

function openUploadModal() {
  document.getElementById('upload-modal').style.display = 'flex';
}

function closeUploadModal() {
  document.getElementById('upload-modal').style.display = 'none';
}

function setUploadTab(tab) {
  currentUploadTab = tab;
  document.getElementById('upload-tab-text').style.display = tab === 'text' ? 'block' : 'none';
  document.getElementById('upload-tab-file').style.display = tab === 'file' ? 'block' : 'none';
  document.getElementById('tab-upload-text').className = tab === 'text' ? 'btn btn-primary' : 'btn';
  document.getElementById('tab-upload-file').className = tab === 'file' ? 'btn btn-primary' : 'btn';
}

const SAMPLE_NOTICES = {
  chenab: `NOTICE INVITING TENDER\nNorthern Railway Construction Organization\nTender No: NR-USBRL-BR-2018-04\nWork: Construction of Major Steel Arch Railway Bridge across Chenab River gorge at Kauri-Bakkal, Reasi, Jammu and Kashmir.\nEstimated Value: Rs 1450,00,00,000\nStart Date: 2018-05-10\nCompletion Date: 2022-12-31\nCoordinates: Reasi, Jammu & Kashmir`,
  bhadla: `RAJASTHAN RENEWABLE ENERGY CORPORATION LIMITED\nNIT No: RRECL/SOLAR/BHADLA-IV/2019/88\nName of Work: Development of 500 MW Solar Park Phase-IV at Bhadla Village, Phalodi, Rajasthan.\nEstimated Cost: Rs 2100,00,00,000\nScheduled Commencement: 2019-03-01\nScheduled Completion: 2021-06-30\nLocation: Bhadla, Phalodi, Jodhpur, Rajasthan`,
  mumbai: `MUMBAI METROPOLITAN REGION DEVELOPMENT AUTHORITY (MMRDA)\nTender Notice: MMRDA/ENG/MTHL/PKG-1/2017/02\nProject: Construction of Mumbai Trans Harbour Link (Atal Setu) - 21.8 km 6-lane sea bridge connecting Sewri, Mumbai to Chirle, Navi Mumbai across Thane Creek.\nEstimated Budget: Rs 7637,00,00,000\nStart: 2018-03-23\nCompletion: 2023-12-15\nLocation: Sewri, Mumbai to Chirle, Navi Mumbai`
};

function loadSampleNotice(key) {
  const text = SAMPLE_NOTICES[key];
  if (text) {
    document.getElementById('tender-raw-text').value = text;
    setUploadTab('text');
  }
}

async function submitTextTender() {
  const text = document.getElementById('tender-raw-text').value.trim();
  if (!text) return alert("Notice text required.");

  closeUploadModal();
  try {
    const res = await fetch(`/api/pipeline/ingest-text?tender_text=${encodeURIComponent(text)}`, { method: 'POST' });
    const data = await res.json();
    alert(`Notice Processed: ${data.tender_number} [${data.project_type.toUpperCase()}]`);
    await loadTenders();
  } catch (e) {
    alert("Extraction error: " + e);
  }
}

async function submitFileTender() {
  const fileInput = document.getElementById('tender-file-input');
  if (!fileInput.files.length) return alert("Select a PDF document notice.");

  const formData = new FormData();
  formData.append('file', fileInput.files[0]);

  closeUploadModal();
  try {
    const res = await fetch('/api/pipeline/ingest-pdf', { method: 'POST', body: formData });
    const data = await res.json();
    alert(`PDF Notice Ingested: ${data.tender_number} [${data.project_type.toUpperCase()}]`);
    await loadTenders();
  } catch (e) {
    alert("Ingestion error: " + e);
  }
}

// =========================================================================
// Full Pinned Descent Hero & Parallax System
// =========================================================================
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const lerp = (a, b, t) => a + (b - a) * t;
const smooth = (a, b, v) => { const t = clamp((v - a) / (b - a)); return t * t * (3 - 2 * t); };
const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

function rng(seed) {
  let s = (seed || 11) >>> 0;
  return () => (s = (s * 1664525 + 1013904223) >>> 0) / 4294967296;
}

// Procedural farmland, river, road, bridge, villages
function terrainSVG(o) {
  const p = o.prefix || 'h', built = !!o.built, R = rng(o.seed || 11), vb = o.vb || '0 0 1600 1000';
  const G = ['#6f9a5e', '#7da566', '#5f8b57', '#8ab26c', '#6a9560'],
        O = ['#c8a850', '#d6bb68', '#bf9b48', '#cdb36a'],
        S = ['#a9774f', '#b98a5f', '#9d6c48', '#c29a6e'],
        T = ['#cfc08a', '#c7b97f', '#d8cc9a'];
  const groups = [G, G, G, O, O, S, T], rects = [];

  (function split(x, y, w, h, d) {
    const m = 80, cv = w >= m * 2, ch = h >= m * 2;
    if ((!cv && !ch) || d > 7 || (d > 2 && R() < .16)) { rects.push([x, y, w, h]); return; }
    const vertical = cv && (!ch || w > h * 1.1 || (w >= h * .9 && R() < .5)), t = .35 + R() * .3;
    if (vertical) { split(x, y, w * t, h, d + 1); split(x + w * t, y, w * (1 - t), h, d + 1); }
    else { split(x, y, w, h * t, d + 1); split(x, y + h * t, w, h * (1 - t), d + 1); }
  })(-120, -120, 1840, 1240, 0);

  let f = '';
  rects.forEach(([x, y, w, h]) => {
    const g = groups[Math.floor(R() * groups.length)],
          c = g[Math.floor(R() * g.length)],
          a = `x="${(x + 1.5).toFixed(1)}" y="${(y + 1.5).toFixed(1)}" width="${(w - 3).toFixed(1)}" height="${(h - 3).toFixed(1)}"`;
    f += `<rect ${a} fill="${c}"/>`;
    const q = R();
    if (q < .55) f += `<rect ${a} fill="url(#${p}sv)" opacity=".5"/>`;
    else if (q < .8) f += `<rect ${a} fill="url(#${p}sh)" opacity=".5"/>`;
  });

  const village = (cx, cy, n) => {
    let s = `<ellipse cx="${cx}" cy="${cy}" rx="64" ry="46" fill="#c9b894" opacity=".75"/>`;
    for (let i = 0; i < n; i++) {
      const x = cx + (R() - .5) * 92, y = cy + (R() - .5) * 62, w = 9 + R() * 8, h = 7 + R() * 6;
      s += `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" fill="${R() < .5 ? '#b9a79a' : '#a8695a'}"/>`;
      if (R() < .6) s += `<circle cx="${(x + w + 6).toFixed(1)}" cy="${(y + 4).toFixed(1)}" r="${(4 + R() * 4).toFixed(1)}" fill="#3f6a3b" opacity=".85"/>`;
    }
    return s;
  };
  f += village(300, 720, 16) + village(1250, 290, 14);

  const river = 'M -160 610 C 200 650 420 440 640 500 L 960 500 C 1180 560 1400 420 1760 480';
  f += `<path d="${river}" fill="none" stroke="#b6a377" stroke-width="50" opacity=".9"/><path d="${river}" fill="none" stroke="#2c7d88" stroke-width="34"/><path d="${river}" fill="none" stroke="#5fb0b4" stroke-width="10" opacity=".35"/>`;

  const track = 'M -160 740 C 400 780 900 700 1760 760';
  f += `<path d="${track}" fill="none" stroke="#8a7f66" stroke-width="9" opacity=".55"/><path d="${track}" fill="none" stroke="#d9d1bd" stroke-width="6"/>`;

  const roads = built ? ['M 760 -120 C 790 150 800 300 800 480 L 800 520 C 800 700 830 850 860 1120']
                      : ['M 760 -120 C 790 150 800 300 800 478', 'M 800 522 C 800 700 830 850 860 1120'];
  roads.forEach((d) => { f += `<path d="${d}" fill="none" stroke="#8a7f66" stroke-width="13" opacity=".6"/><path d="${d}" fill="none" stroke="#d9d1bd" stroke-width="9"/>`; });

  if (built) {
    f += `<ellipse cx="800" cy="452" rx="34" ry="15" fill="#b9966b" opacity=".85"/><ellipse cx="800" cy="548" rx="34" ry="15" fill="#b9966b" opacity=".85"/>`;
    f += `<rect x="830" y="548" width="64" height="40" rx="3" fill="#c9a27a" stroke="#9c7a56" stroke-width="1.2"/><rect x="840" y="558" width="14" height="9" fill="#e0a82e"/><rect x="862" y="566" width="18" height="10" fill="#e0a82e"/>`;
    f += `<rect x="-9" y="-33" width="18" height="66" transform="translate(804 504)" fill="#1f5e68" opacity=".55"/>`;
    f += `<g transform="translate(800 500)"><rect x="-9.5" y="-31" width="19" height="62" fill="#ebe8e0" stroke="#6b6a66" stroke-width="1.5"/><line x1="-6" y1="-31" x2="-6" y2="31" stroke="#a7a49b" stroke-width="1"/><line x1="6" y1="-31" x2="6" y2="31" stroke="#a7a49b" stroke-width="1"/></g>`;
  }

  let note = '';
  if (o.note) {
    const n = o.note, w = n.text.length * 7.4 + 22;
    note = `<line x1="${n.x + w / 2}" y1="${n.y + 12}" x2="${n.px}" y2="${n.py}" stroke="#fff" stroke-width="1.6"/><circle cx="${n.px}" cy="${n.py}" r="4" fill="#fff"/>` +
           `<rect x="${n.x}" y="${n.y}" width="${w}" height="24" rx="12" fill="#0a1022" opacity=".9"/><text x="${n.x + w / 2}" y="${n.y + 16}" text-anchor="middle" font-size="12.5" font-weight="500" fill="#eef1ec" font-family="'Schibsted Grotesk', system-ui, sans-serif">${n.text}</text>`;
  }

  return `<svg viewBox="${vb}" preserveAspectRatio="xMidYMid slice" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="${o.label || 'Simulated satellite view of farmland'}"><defs>` +
    `<pattern id="${p}sv" width="7" height="7" patternUnits="userSpaceOnUse"><rect width="2.4" height="7" fill="#000" opacity=".2"/></pattern>` +
    `<pattern id="${p}sh" width="7" height="7" patternUnits="userSpaceOnUse"><rect width="7" height="2.4" fill="#000" opacity=".2"/></pattern></defs>` +
    `<rect x="-120" y="-120" width="1840" height="1240" fill="#4f7348"/>${f}${note}</svg>`;
}

// Hero State & Cloud Setup
let heroCloudEls = [];
let vw = window.innerWidth, vh = window.innerHeight, heroW = 0, heroDx = 0, heroDy = 0, heroRange = 1;
const NICE_SCALES = [10, 20, 50, 100, 200, 500, 1000, 2000, 5000];
let landingParallaxActive = false;

function initHeroCamera() {
  const terr = document.getElementById('terrain');
  if (terr && !terr.innerHTML.trim()) {
    terr.innerHTML = terrainSVG({ prefix: 'h', built: false, label: 'Simulated aerial view of farmland with a river and a road that stops at its banks' });
  }

  const cloudsContainer = document.getElementById('clouds');
  if (cloudsContainer && heroCloudEls.length === 0) {
    const cloudDefs = [
      [8, 14, 46, 26, .5, -60, -30, .85], [58, 6, 52, 30, 1.1, 90, -50, .9],
      [74, 52, 44, 24, .7, 70, 60, .8], [14, 62, 56, 30, 1.4, -110, 80, .9],
      [40, 38, 38, 20, 1.8, 20, -20, .8], [88, 20, 34, 20, 1.0, 120, -40, .75],
      [30, 84, 48, 24, 1.6, -40, 120, .85], [52, 70, 32, 18, .9, 30, 60, .7],
      [92, 78, 40, 22, 1.25, 80, 90, .8]
    ];
    heroCloudEls = cloudDefs.map(([x, y, w, h, d, cx, cy, o]) => {
      const e = document.createElement('div');
      e.className = 'cloud';
      e.style.cssText = `left:${x}%;top:${y}%;width:${w}vmax;height:${h}vmax;margin:-${h / 2}vmax 0 0 -${w / 2}vmax`;
      cloudsContainer.appendChild(e);
      return { e, d, cx, cy, o };
    });
  }

  // Drifting clouds in limits section
  const limitClouds = document.getElementById('limitClouds');
  if (limitClouds && limitClouds.children.length === 0) {
    [[12, 30, 50, 24, .05], [60, 60, 56, 26, -.09], [88, 20, 40, 20, .12], [30, 85, 46, 20, -.04]].forEach(([x, y, w, h, sp]) => {
      const e = document.createElement('div');
      e.className = 'cloud';
      e.dataset.speed = sp;
      e.style.cssText = `left:${x}%;top:${y}%;width:${w}vmax;height:${h}vmax;margin:-${h / 2}vmax 0 0 -${w / 2}vmax;opacity:.28`;
      limitClouds.appendChild(e);
    });
  }

  // Topographic contour lines in idea section
  const svgContours = document.getElementById('contours');
  if (svgContours && !svgContours.innerHTML.trim()) {
    const R = rng(5);
    let out = '';
    for (let i = 0; i < 15; i++) {
      const r0 = 40 + i * 24, ph = [R() * 6, R() * 6, R() * 6], pts = [];
      for (let a = 0; a < 360; a += 15) {
        const t = a * Math.PI / 180,
              r = r0 * (1 + .14 * Math.sin(2 * t + ph[0] + i * .2) + .08 * Math.sin(3 * t + ph[1]) + .05 * Math.sin(5 * t + ph[2]));
        pts.push([400 + r * Math.cos(t) * 1.1, 400 + r * Math.sin(t)]);
      }
      let d = `M ${((pts[0][0] + pts[pts.length - 1][0]) / 2).toFixed(1)} ${((pts[0][1] + pts[pts.length - 1][1]) / 2).toFixed(1)}`;
      for (let k = 0; k < pts.length; k++) {
        const a = pts[k], b = pts[(k + 1) % pts.length];
        d += ` Q ${a[0].toFixed(1)} ${a[1].toFixed(1)} ${((a[0] + b[0]) / 2).toFixed(1)} ${((a[1] + b[1]) / 2).toFixed(1)}`;
      }
      out += `<path d="${d} Z" fill="none" stroke="#121a1f" stroke-opacity="${(.1 - i * .004).toFixed(3)}" stroke-width="1.4"/>`;
    }
    svgContours.innerHTML = out;
  }

  layoutHero();
  drawHero();
  drawParallax();
}

function layoutHero() {
  vw = window.innerWidth;
  const vl = document.getElementById('view-landing');
  vh = vl ? vl.clientHeight : window.innerHeight;
  const mobile = vw <= 760;
  heroDx = mobile ? 0 : vw * 0.2;
  heroDy = mobile ? vh * 0.14 : 0;
  heroW = Math.max((vw + 2 * Math.abs(heroDx)) * 1.06, (vh + 2 * Math.abs(heroDy)) * 1.6 * 1.06);

  const terr = document.getElementById('terrain');
  if (terr) {
    terr.style.width = heroW + 'px';
    terr.style.height = (heroW / 1.6) + 'px';
    terr.style.margin = `${-heroW / 3.2}px 0 0 ${-heroW / 2}px`;
  }

  const reticle = document.getElementById('reticle');
  if (reticle) {
    reticle.style.left = (vw / 2 + heroDx) + 'px';
    reticle.style.top = (vh / 2 + heroDy) + 'px';
  }

  const hero = document.getElementById('top');
  heroRange = Math.max(1, (hero ? hero.offsetHeight : 3 * vh) - vh);

  const card = document.getElementById('card');
  if (card) {
    const cw = card.offsetWidth || 308;
    if (mobile) {
      card.style.left = '16px';
      card.style.width = (vw - 32) + 'px';
      card.style.top = '';
      card.style.bottom = 'calc(9vh + 18px)';
    } else {
      card.style.width = '';
      card.style.bottom = '';
      card.style.left = clamp(vw / 2 + heroDx - cw / 2, 16, vw - cw - 16) + 'px';
      card.style.top = (vh / 2 + heroDy + 128) + 'px';
    }
  }
}

function getLandingScrollY() {
  const vl = document.getElementById('view-landing');
  if (vl && vl.scrollTop > 0) return vl.scrollTop;
  return window.scrollY || document.documentElement.scrollTop || 0;
}

function drawHero() {
  const y = getLandingScrollY();
  const hp = reduceMotion ? 0 : clamp(y / heroRange);
  const z = smooth(0.03, 0.9, hp), s = 1 + 2.9 * z;

  const terr = document.getElementById('terrain');
  if (terr) {
    terr.style.transform = `translate3d(${heroDx}px,${heroDy}px,0) scale(${s})`;
  }

  const A = document.getElementById('copyA');
  const B = document.getElementById('copyB');
  const mobile = vw <= 760;
  const aOp = 1 - smooth(.1, .34, hp);
  if (A) {
    A.style.opacity = aOp;
    A.style.transform = `translateY(${mobile ? 0 : -50}${mobile ? 'px' : '%'}) translateY(${-hp * 90}px)`;
    A.style.visibility = aOp < .01 ? 'hidden' : '';
  }

  const bOp = smooth(.42, .6, hp) * (1 - smooth(.97, 1.2, hp));
  if (B) {
    B.style.opacity = bOp;
    B.style.transform = `translateY(${mobile ? 0 : -50}${mobile ? 'px' : '%'}) translateY(${(1 - smooth(.42, .6, hp)) * 40}px)`;
  }

  const scrim = document.getElementById('scrim');
  if (scrim) scrim.style.opacity = Math.max(aOp, bOp);

  const cue = document.getElementById('cue');
  if (cue) cue.style.opacity = 1 - smooth(0, .05, hp);

  const sp = smooth(.03, .44, hp);
  const scan = document.getElementById('scan');
  if (scan) {
    scan.style.transform = `translate3d(${lerp(-0.3, 1.15, sp) * vw}px,0,0) rotate(14deg)`;
    scan.style.opacity = hp < .03 ? 0 : 1 - smooth(.4, .46, hp);
  }

  const cl = 1 - smooth(.18, .62, hp);
  heroCloudEls.forEach(({ e, d, cx, cy, o }) => {
    e.style.transform = `translate3d(${hp * cx * d}px,${hp * cy * d}px,0) scale(${1 + hp * d * 1.5})`;
    e.style.opacity = o * clamp(cl * (1.25 - d * .12));
  });

  const haze = document.getElementById('haze');
  if (haze) haze.style.opacity = 1 - .72 * smooth(0, .7, hp);

  const rp = smooth(.56, .86, hp);
  const rs = lerp(2.9, 1, rp);
  const reticle = document.getElementById('reticle');
  if (reticle) {
    reticle.style.opacity = rp;
    reticle.style.transform = `scale(${rs})`;
  }

  const cp = smooth(.82, .96, hp);
  const card = document.getElementById('card');
  if (card) {
    card.style.opacity = cp;
    card.style.transform = `translateY(${(1 - cp) * 18}px)`;
  }

  const sbBar = document.getElementById('sbBar');
  const sbLabel = document.getElementById('sbLabel');
  if (sbBar && sbLabel) {
    const mpp = 4000 / (heroW * s);
    let d = NICE_SCALES[0];
    for (const n of NICE_SCALES) { d = n; if (n / mpp >= 70) break; }
    sbBar.style.width = (d / mpp) + 'px';
    sbLabel.textContent = d >= 1000 ? (d / 1000) + ' km' : d + ' m';
  }
}

function drawParallax() {
  if (reduceMotion) return;
  const vl = document.getElementById('view-landing');
  const viewH = vl ? vl.clientHeight : window.innerHeight;
  const viewTop = vl ? vl.getBoundingClientRect().top : 0;
  const mid = viewH / 2;

  const px = document.querySelectorAll('[data-speed]');
  px.forEach((el) => {
    const r = el.getBoundingClientRect();
    const relTop = r.top - viewTop;
    if (relTop + r.height < -400 || relTop > viewH + 400) return;
    const c = (relTop - (parseFloat(el.dataset.y) || 0)) + r.height / 2;
    const off = -(c - mid) * parseFloat(el.dataset.speed);
    el.dataset.y = off;
    el.style.transform = `translate3d(0,${off.toFixed(1)}px,0)`;
  });
}

// How-it-works figures & interactive panels
function heatSVG() {
  const R = rng(3), cols = 26, rows = 16, c = 14;
  let s = '';
  for (let y = 0; y < rows; y++) {
    for (let x = 0; x < cols; x++) {
      const hot = x >= 9 && x <= 16 && y >= 5 && y <= 10,
            v = hot ? 4.5 + R() * 2 : Math.abs((R() + R() + R() - 1.5) * 1.1);
      const t = clamp(v / 6),
            col = `rgb(${Math.round(lerp(38, 170, t))},${Math.round(lerp(40, 182, t))},${Math.round(lerp(46, 255, t))})`;
      s += `<rect x="${x * c}" y="${y * c}" width="${c - 1}" height="${c - 1}" fill="${col}"/>`;
    }
  }
  return `<svg viewBox="0 0 ${cols * c} ${rows * c}" style="width:100%;border-radius:8px" role="img" aria-label="Change map: cluster of squares changed strongly">${s}<rect x="${8.6 * c}" y="${4.6 * c}" width="${8.8 * c}" height="${6.8 * c}" rx="6" fill="none" stroke="#43c29d" stroke-width="2.5" stroke-dasharray="6 5"/><circle cx="${cols * c / 2}" cy="${rows * c / 2}" r="5" fill="none" stroke="#eef1ec" stroke-width="2"/></svg>`;
}

function chartSVG() {
  const W = 440, H = 250, x0 = 14, x1 = 318, t0 = 2022.2, t1 = 2026.8,
        X = (t) => x0 + (t - t0) / (t1 - t0) * (x1 - x0),
        Y = (v) => 190 - v * 120;
  const season = (t) => .55 + .35 * Math.sin(2 * Math.PI * (t - .45)), award = 2024.2, built = 2024.75;
  let field = '', site = '';
  for (let t = t0; t <= t1 + .001; t += .02) {
    const f = season(t);
    field += `${t === t0 ? 'M' : 'L'}${X(t).toFixed(1)} ${Y(f).toFixed(1)}`;
    const v = t < built ? f : .17 + .015 * Math.sin(t * 40);
    site += `${t === t0 ? 'M' : 'L'}${X(t).toFixed(1)} ${Y(v).toFixed(1)}`;
  }
  const band = (a, b, o) => `<rect x="${X(a)}" y="26" width="${X(b) - X(a)}" height="170" fill="#eef1ec" opacity="${o}"/>`;
  const seasonA = [.28, .85];
  const before = [2022, 2023].map((y) => band(y + seasonA[0], y + seasonA[1], .12)).join('');
  const after = band(2026 + seasonA[0], 2026 + seasonA[1], .12);
  return `<svg viewBox="0 0 ${W} ${H}" style="width:100%" role="img">` +
    `<line x1="${x0}" x2="${x1}" y1="196" y2="196" stroke="#eef1ec" stroke-opacity=".3"/>${before}${after}` +
    `<line x1="${X(award)}" x2="${X(award)}" y1="22" y2="196" stroke="#eef1ec" stroke-opacity=".7" stroke-dasharray="4 4"/>` +
    `<text x="${X(award) + 5}" y="20" font-size="12" fill="#eef1ec">Contract awarded</text>` +
    `<path d="${field}" fill="none" stroke="#8d95a1" stroke-width="2" stroke-linejoin="round"/><path d="${site}" fill="none" stroke="#3987e5" stroke-width="2.6" stroke-linejoin="round"/>` +
    `<text x="${x1 + 8}" y="${Y(season(t1)) + 4}" font-size="12.5" fill="#c3c9d1">Nearby field</text>` +
    `<text x="${x1 + 8}" y="${Y(.17) + 4}" font-size="12.5" fill="#6aa6f2">Bridge site</text>` +
    `<text x="${x0}" y="216" font-size="11.5" fill="#aebbcb">Same months in earlier years</text>` +
    `<text x="${X(2026.57)}" y="216" text-anchor="middle" font-size="11.5" fill="#aebbcb">After</text></svg>`;
}

function initHowSection() {
  const panel = document.getElementById('panel');
  if (!panel || panel.children.length > 0) return;

  const FIGS = [
    () => `<div class="fg"><div class="doc"><div class="id">Tender DEMO-001</div><div class="tt">Construction of 2-lane <mark>bridge</mark> over Demo River, <mark>Demopur</mark></div><div class="mm">Awarded <mark class="d">12 Mar 2024</mark>. Completion due 30 Jun 2025.</div></div>
      <div class="row"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#43c29d" stroke-width="2.5"><polyline points="20 6 9 17 4 12"/></svg><div><b>Checked.</b> New civil construction of large structure.</div></div>
      <div class="row"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#e06c75" stroke-width="2.5"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg><div><b>Set aside.</b> <s>Annual maintenance</s> and <s>Furniture supplies</s>. Not new construction.</div></div></div>`,
    () => `<div class="fg"><svg viewBox="0 0 400 300" style="width:100%" role="img">
        <defs><pattern id="gp" width="28" height="28" patternUnits="userSpaceOnUse"><path d="M28 0H0V28" fill="none" stroke="#eef1ec" stroke-opacity=".08"/></pattern></defs>
        <rect width="400" height="300" rx="10" fill="url(#gp)"/>
        <circle cx="200" cy="150" r="124" fill="none" stroke="#f2a94e" stroke-width="2" stroke-dasharray="3 6" opacity=".9"/>
        <circle cx="200" cy="150" r="92" fill="#bfe3ff" fill-opacity=".05" stroke="#bfe3ff" stroke-width="2" stroke-dasharray="7 6" opacity=".75"/>
        <circle cx="200" cy="150" r="58" fill="#bfe3ff" fill-opacity=".08" stroke="#bfe3ff" stroke-width="2" stroke-dasharray="7 6"/>
        <circle cx="200" cy="150" r="22" fill="#bfe3ff" fill-opacity=".16" stroke="#bfe3ff" stroke-width="2.2"/>
        <circle cx="200" cy="150" r="6.5" fill="#eef1ec"/></svg>
      <div class="legend"><div style="color:#bfe3ff"><i></i><span style="color:#eef1ec">Coordinates in tender (~100 m)</span></div>
        <div style="color:#bfe3ff"><i></i><span style="color:#eef1ec">Village match (~1.5 km buffer)</span></div>
        <div style="color:#bfe3ff"><i></i><span style="color:#eef1ec">Block match (~8 km buffer)</span></div>
        <div style="color:#f2a94e"><i></i><span style="color:#eef1ec">&gt;2 km: Insufficient data</span></div></div></div>`,
    () => `<div class="fg">${chartSVG()}<div class="cap">A field rises and falls with the seasons. A bridge site follows the seasons until construction, then stays flat.</div></div>`,
    () => `<div class="fg"><div class="vd"><div class="lab"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#43c29d" stroke-width="2.5"><polyline points="20 6 9 17 4 12"/></svg>Evidence found</div><p>A new structure of roughly 3,000 m² appeared at the tender point around Sep 2024.</p><div class="cf">High confidence, Sentinel radar and optical agree (0.94)</div></div>
      <div style="margin-top:14px">${heatSVG()}</div><div class="cap">Each square is 20 m. Dashed ring marks the cluster that changed.</div></div>`
  ];

  FIGS.forEach((f, i) => {
    const d = document.createElement('div');
    d.className = 'fig' + (i === 0 ? ' on' : '');
    d.innerHTML = f();
    panel.appendChild(d);
  });

  document.querySelectorAll('.fig-inline').forEach((el) => {
    const figIdx = +el.dataset.fig;
    if (FIGS[figIdx]) el.innerHTML = FIGS[figIdx]();
  });

  const steps = [...document.querySelectorAll('.step')], figs = [...panel.children];
  const io = new IntersectionObserver((es) => es.forEach((e) => {
    if (!e.isIntersecting) return;
    const i = +e.target.dataset.i;
    steps.forEach((s, k) => s.classList.toggle('on', k === i));
    figs.forEach((f, k) => f.classList.toggle('on', k === i));
  }), { rootMargin: '-30% 0px -30% 0px' });
  steps.forEach((s) => io.observe(s));
}

// Compare Slider
let compareSwept = false;
function initCompareSlider() {
  const cmp = document.getElementById('cmp');
  const rangeEl = document.getElementById('cmpRange');
  if (!cmp || !rangeEl) return;

  const cmpBefore = document.getElementById('cmpBefore');
  if (cmpBefore && !cmpBefore.innerHTML.trim()) {
    cmpBefore.innerHTML = terrainSVG({
      prefix: 'b', built: false, vb: '480 300 640 400',
      label: 'Simulated view before the contract',
      note: { text: 'Road stops at the river', x: 594, y: 392, px: 800, py: 478 }
    });
  }

  const cmpAfter = document.getElementById('cmpAfter');
  if (cmpAfter && !cmpAfter.innerHTML.trim()) {
    cmpAfter.innerHTML = terrainSVG({
      prefix: 'a', built: true, vb: '480 300 640 400',
      label: 'Simulated view after completion',
      note: { text: 'New bridge over the river', x: 814, y: 392, px: 800, py: 488 }
    });
  }

  let userTouched = false;
  const setX = (v) => { cmp.style.setProperty('--x', v + '%'); };
  rangeEl.addEventListener('input', () => { userTouched = true; setX(rangeEl.value); });

  new IntersectionObserver((es, ob) => es.forEach((e) => {
    if (!e.isIntersecting || compareSwept || reduceMotion) return;
    compareSwept = true;
    ob.disconnect();
    const t0 = performance.now(), dur = 2600;
    (function tick(n) {
      if (userTouched) return;
      const t = clamp((n - t0) / dur), v = 50 + Math.sin(t * Math.PI * 2) * 34 * (1 - t * .3);
      rangeEl.value = v; setX(v);
      if (t < 1) requestAnimationFrame(tick); else { rangeEl.value = 50; setX(50); }
    })(t0);
  }), { threshold: .4 }).observe(cmp);
}

function copyCliCommand() {
  const code = `git clone https://github.com/tenderwatch/tenderwatch.git\npip install -r requirements.txt\npython -m pytest -q\npython -m packages.cv.tender_contextual_matcher --tender-id "USBRL-CHENAB-2024-001" --mode "resnet18-physics" --export-dossier ./dossier.json`;
  navigator.clipboard.writeText(code).then(() => {
    const btn = document.getElementById('copy') || document.querySelector('.code button');
    if (btn) {
      const orig = btn.textContent;
      btn.textContent = 'Copied!';
      setTimeout(() => { btn.textContent = orig; }, 2000);
    }
  }).catch(() => {
    alert("Copied to clipboard!");
  });
}

// Master Landing Initialization & Scroll Handlers
let scrollTicking = false;
function onScrollLanding() {
  if (!scrollTicking) {
    scrollTicking = true;
    requestAnimationFrame(() => {
      drawHero();
      drawParallax();
      scrollTicking = false;
    });
  }
}

function initLandingPageGraphics() {
  initHeroCamera();
  initHowSection();
  initCompareSlider();

  if (!landingParallaxActive) {
    landingParallaxActive = true;
    const vl = document.getElementById('view-landing');
    if (vl) {
      vl.addEventListener('scroll', onScrollLanding, { passive: true });
    }
    window.addEventListener('scroll', onScrollLanding, { passive: true });
    window.addEventListener('resize', () => {
      layoutHero();
      drawHero();
      drawParallax();
    });
  }

  // Force initial frame render
  layoutHero();
  drawHero();
  drawParallax();
}

window.addEventListener('DOMContentLoaded', () => {
  initMap();
  loadTenders();
  fetchCrawlerStatus();
  initLandingPageGraphics();

  // Support URL hash navigation (#landing, #discovery, #registry, #auth)
  const hash = window.location.hash.replace('#', '');
  if (['landing', 'discovery', 'registry', 'auth'].includes(hash)) {
    switchAppView(hash);
  } else {
    switchAppView('landing');
  }
});

