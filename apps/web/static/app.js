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

  const baseMaps = {
    "High-Res Satellite (Esri)": esriSatellite,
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
  if (gmapsLink && loc) {
    gmapsLink.href = `https://www.google.com/maps/@${loc.lat},${loc.lon},16z/data=!3m1!1e3`;
    gmapsLink.innerHTML = `Verify Ground Truth [${loc.lat.toFixed(4)}°N, ${loc.lon.toFixed(4)}°E]`;
    gmapsLink.style.display = 'inline-flex';
  } else if (gmapsLink) {
    gmapsLink.style.display = 'none';
  }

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

    refreshSatelliteImages(currentTender.id);
    await fetchVerification(currentTender.id);

    const noteEl = document.getElementById('snap-offset-telemetry');
    if (noteEl) {
      if (data.score_degraded || data.environmental_warning) {
        const pct = data.new_scores?.overall_score ? Math.round(data.new_scores.overall_score * 100) : 0;
        const warnText = data.environmental_warning || `Score dropped to ${pct}%. Inconclusive structure.`;
        noteEl.innerHTML = `
          <span style="color: var(--status-inconclusive); font-weight: 700;">LOW COMPATIBILITY (${pct}%)</span>: ${warnText}
          <button class="btn" style="padding: 2px 8px; font-size: 0.62rem; margin-left: 8px; background: #2a3548; color: #EDF0F5; border: 1px solid var(--border-subtle); cursor: pointer;" onclick="triggerRevertPin()">↺ Revert Pin</button>
        `;
      } else {
        const a = data.adaptive_learning;
        if (a) {
          const feats = (a.emergent_features || []).slice(0, 2).join(', ').toUpperCase();
          noteEl.innerHTML = `<span style="color: var(--status-consistent); font-weight: 700;">ADAPTIVE CALIBRATION (+${a.offset_km} KM)</span>: ${a.environmental_shift.toUpperCase()} | FEATURES: ${feats}`;
        } else {
          noteEl.innerHTML = `RE-PINNED TO [${lat.toFixed(4)}°N, ${lon.toFixed(4)}°E]`;
        }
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
    const res = await fetch(`/api/tenders/${tenderId}/verification-runs`, { method: 'POST' });
    if (res.ok) {
      const runData = await res.json();
      displayVerificationResult(runData);
    }
  } catch (err) {
    console.error("Error fetching verification:", err);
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

// Procedural Terrain & Interactive Comparison for Landing Page
function generateValleyTerrainSVG(hasBridge) {
  const bridgeElement = hasBridge ? `
    <!-- Chenab Rail Arch Bridge Structure -->
    <g class="bridge-structure" filter="drop-shadow(0 6px 12px rgba(0,0,0,0.5))">
      <!-- Shadow on river canyon below -->
      <path d="M 520 280 Q 600 320 680 340" stroke="rgba(10,20,30,0.4)" stroke-width="8" fill="none" stroke-linecap="round"/>
      <!-- Main Steel Arch Ribs -->
      <path d="M 500 240 Q 600 370 700 390" stroke="#b0c8dc" stroke-width="4.5" fill="none"/>
      <path d="M 505 245 Q 600 365 695 385" stroke="#486581" stroke-width="2" fill="none"/>
      <!-- Vertical Spandrel Columns -->
      <line x1="530" y1="262" x2="530" y2="295" stroke="#9fb3c8" stroke-width="2"/>
      <line x1="560" y1="285" x2="560" y2="335" stroke="#9fb3c8" stroke-width="2"/>
      <line x1="600" y1="305" x2="600" y2="368" stroke="#9fb3c8" stroke-width="2.5"/>
      <line x1="640" y1="322" x2="640" y2="378" stroke="#9fb3c8" stroke-width="2"/>
      <line x1="670" y1="337" x2="670" y2="385" stroke="#9fb3c8" stroke-width="2"/>
      <!-- Continuous Concrete Deck & Track Line -->
      <path d="M 440 220 L 760 380" stroke="#f0f4f8" stroke-width="7" stroke-linecap="round"/>
      <path d="M 440 220 L 760 380" stroke="#627d98" stroke-width="2" stroke-linecap="round"/>
      <!-- Pylon Abutments on Mountain Faces -->
      <rect x="430" y="210" width="16" height="26" fill="#829ab1" rx="2" transform="rotate(26 438 223)"/>
      <rect x="752" y="370" width="16" height="26" fill="#829ab1" rx="2" transform="rotate(26 760 383)"/>
      <!-- Radar / Optical Detection Reticle Rings -->
      <circle cx="600" cy="300" r="18" stroke="#00e699" stroke-width="1.5" stroke-dasharray="3,3" fill="none"/>
      <circle cx="600" cy="300" r="4" fill="#00e699"/>
      <text x="625" y="305" fill="#00e699" font-family="'JetBrains Mono', monospace" font-size="11" font-weight="bold">CONFIRMED (0.94)</text>
    </g>
  ` : `
    <!-- Pre-Construction Gorge Annotation -->
    <g class="pre-construction-annot">
      <circle cx="600" cy="300" r="22" stroke="#e06c75" stroke-width="1.5" stroke-dasharray="4,3" fill="none"/>
      <line x1="585" y1="285" x2="615" y2="315" stroke="#e06c75" stroke-width="1.5"/>
      <line x1="615" y1="285" x2="585" y2="315" stroke="#e06c75" stroke-width="1.5"/>
      <text x="630" y="305" fill="#e06c75" font-family="'JetBrains Mono', monospace" font-size="11" font-weight="bold">NO STRUCTURE</text>
    </g>
  `;

  return `
    <svg viewBox="0 0 1200 675" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg" preserveAspectRatio="xMidYMid slice">
      <defs>
        <linearGradient id="skyGrad_${hasBridge ? '1' : '0'}" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#192a3e"/>
          <stop offset="100%" stop-color="#243b53"/>
        </linearGradient>
        <linearGradient id="riverGrad_${hasBridge ? '1' : '0'}" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#103a4c"/>
          <stop offset="50%" stop-color="#1b536b"/>
          <stop offset="100%" stop-color="#0d2b38"/>
        </linearGradient>
        <linearGradient id="slopeLeft_${hasBridge ? '1' : '0'}" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#2d4a3e"/>
          <stop offset="50%" stop-color="#203a30"/>
          <stop offset="100%" stop-color="#14261f"/>
        </linearGradient>
        <linearGradient id="slopeRight_${hasBridge ? '1' : '0'}" x1="1" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#3b5e4f"/>
          <stop offset="60%" stop-color="#284438"/>
          <stop offset="100%" stop-color="#182c24"/>
        </linearGradient>
      </defs>
      <!-- Deep Valley Background -->
      <rect width="1200" height="675" fill="url(#skyGrad_${hasBridge ? '1' : '0'})"/>
      
      <!-- Distant Ridge Contours -->
      <path d="M 0 220 Q 250 140 500 180 T 1000 150 L 1200 190 L 1200 675 L 0 675 Z" fill="#1b2e3b" opacity="0.6"/>
      <path d="M 0 290 Q 350 200 700 270 T 1200 240 L 1200 675 L 0 675 Z" fill="#1f3b33" opacity="0.7"/>

      <!-- Chenab Gorge Meandering River (NDWI active water body) -->
      <path d="M 320 0 Q 420 180 520 280 T 720 460 Q 840 560 980 675 L 850 675 Q 730 540 620 440 T 430 260 Q 340 160 240 0 Z" fill="url(#riverGrad_${hasBridge ? '1' : '0'})"/>
      <path d="M 280 0 Q 380 170 475 270 T 670 450 Q 785 550 915 675" stroke="#337799" stroke-width="3" fill="none" opacity="0.4"/>

      <!-- West Canyon Mountain Slopes -->
      <path d="M 0 180 Q 200 260 380 340 T 520 675 L 0 675 Z" fill="url(#slopeLeft_${hasBridge ? '1' : '0'})"/>
      <path d="M 0 260 Q 180 330 320 420 L 380 675 L 0 675 Z" fill="#1b3027"/>

      <!-- East Canyon Mountain Slopes -->
      <path d="M 1200 200 Q 1000 290 820 400 T 660 675 L 1200 675 Z" fill="url(#slopeRight_${hasBridge ? '1' : '0'})"/>
      <path d="M 1200 310 Q 1020 410 880 500 L 780 675 L 1200 675 Z" fill="#172e23"/>

      <!-- Forest Canopy & Rock Texture Grid -->
      <circle cx="150" cy="380" r="18" fill="#193326" opacity="0.5"/>
      <circle cx="210" cy="440" r="26" fill="#152b20" opacity="0.6"/>
      <circle cx="980" cy="420" r="22" fill="#1f382a" opacity="0.5"/>
      <circle cx="910" cy="510" r="30" fill="#162c21" opacity="0.6"/>

      <!-- Elevation Contours (Topological Lines) -->
      <path d="M 40 240 Q 220 310 390 380" stroke="rgba(191,227,255,0.12)" stroke-width="1.2" fill="none" stroke-dasharray="4,4"/>
      <path d="M 20 320 Q 200 390 350 470" stroke="rgba(191,227,255,0.12)" stroke-width="1.2" fill="none" stroke-dasharray="4,4"/>
      <path d="M 1160 270 Q 980 350 810 440" stroke="rgba(191,227,255,0.12)" stroke-width="1.2" fill="none" stroke-dasharray="4,4"/>

      <!-- Bridge Or No Bridge Component -->
      ${bridgeElement}

      <!-- Grid Coordinate Overlay -->
      <g stroke="rgba(255,255,255,0.06)" stroke-width="1">
        <line x1="300" y1="0" x2="300" y2="675"/>
        <line x1="600" y1="0" x2="600" y2="675"/>
        <line x1="900" y1="0" x2="900" y2="675"/>
        <line x1="0" y1="225" x2="1200" y2="225"/>
        <line x1="0" y1="450" x2="1200" y2="450"/>
      </g>
    </svg>
  `;
}

function updateLandingCompare(val) {
  const box = document.getElementById('landing-cmp-box');
  if (box) {
    box.style.setProperty('--x', `${val}%`);
  }
}

function initLandingPageGraphics() {
  const heroTerrain = document.getElementById('landing-terrain');
  if (heroTerrain && !heroTerrain.innerHTML.trim()) {
    heroTerrain.innerHTML = generateValleyTerrainSVG(true);
  }

  const cmpBefore = document.getElementById('cmpBefore');
  if (cmpBefore && !cmpBefore.innerHTML.trim()) {
    cmpBefore.innerHTML = generateValleyTerrainSVG(false);
  }

  const cmpAfter = document.getElementById('cmpAfter');
  if (cmpAfter && !cmpAfter.innerHTML.trim()) {
    cmpAfter.innerHTML = generateValleyTerrainSVG(true);
  }

  const cmpRange = document.getElementById('landing-cmp-range');
  if (cmpRange) {
    cmpRange.addEventListener('input', (e) => {
      updateLandingCompare(e.target.value);
    });
  }
}

function copyCliCommand() {
  const code = `git clone https://github.com/tenderwatch/tenderwatch.git\ncd tenderwatch\npip install -r requirements.txt\npython -m packages.cv.tender_contextual_matcher --tender-id "USBRL-CHENAB-2024-001" --mode "resnet18-physics" --export-dossier ./dossier.json`;
  navigator.clipboard.writeText(code).then(() => {
    const btn = document.querySelector('.code-terminal button');
    if (btn) {
      const orig = btn.textContent;
      btn.textContent = 'Copied!';
      setTimeout(() => { btn.textContent = orig; }, 2000);
    }
  }).catch(() => {
    alert("Copied to clipboard!");
  });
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

