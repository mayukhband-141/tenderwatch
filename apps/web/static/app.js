// TenderWatch Dashboard Application Logic (v0.7.0)

let map;
let markerLayer = null;
let bufferLayer = null;
let snapVectorLayer = null;
let satelliteOverlayLayer = null;
let tenders = [];
let currentTender = null;
let activeFilter = 'all';
let currentPanelTab = 'scores';

// Initialize Map with Multi-Provider Basemap Switcher
function initMap() {
  map = L.map('map-container', {
    zoomControl: false
  }).setView([20.5937, 78.9629], 5);

  L.control.zoom({ position: 'bottomright' }).addTo(map);

  // 1. Esri World Imagery (High-Resolution Satellite Basemap)
  const esriSatellite = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
    attribution: 'Tiles &copy; Esri, Maxar, Earthstar Geographics',
    maxZoom: 19
  });

  // 2. CartoDB Voyager Modern Dark
  const cartoLayer = L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', {
    attribution: '&copy; OpenStreetMap &copy; CARTO',
    subdomains: 'abcd',
    maxZoom: 19
  });

  // 3. OpenStreetMap Standard
  const osmLayer = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; OpenStreetMap contributors',
    maxZoom: 19
  });

  const baseMaps = {
    "🛰️ High-Res Satellite (Esri)": esriSatellite,
    "🌆 Modern Clean (CARTO)": cartoLayer,
    "🗺️ OpenStreetMap": osmLayer
  };

  L.control.layers(baseMaps, null, { position: 'topright' }).addTo(map);
  esriSatellite.addTo(map);

  // Allow clicking on map to re-pin
  map.on('click', (e) => {
    if (e.originalEvent.ctrlKey && currentTender) {
      repinTender(e.latlng.lat, e.latlng.lng);
    }
  });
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
  const kpiEl = document.getElementById('kpi-capital');
  if (kpiEl) kpiEl.textContent = `₹${Number(cr).toLocaleString('en-IN')} Cr`;

  const countEl = document.getElementById('tenders-count');
  if (countEl) countEl.textContent = `${tenders.length} Active`;
}

// Render Left Sidebar List
function renderTenderList() {
  const container = document.getElementById('tender-list');
  container.innerHTML = '';

  const filtered = activeFilter === 'all' 
    ? tenders 
    : tenders.filter(t => (t.projects?.[0]?.project_type || '').toLowerCase() === activeFilter.toLowerCase());

  filtered.forEach(t => {
    const projType = t.projects?.[0]?.project_type || 'bridge';
    const card = document.createElement('div');
    card.className = `tender-card ${currentTender?.id === t.id ? 'active' : ''}`;
    card.onclick = () => selectTender(t.id);

    const formattedVal = t.estimated_value 
      ? `₹${(t.estimated_value / 10000000).toFixed(0)} Cr`
      : 'Undisclosed';

    card.innerHTML = `
      <div class="tender-card-top">
        <span class="tender-tag tag-${projType}">${projType.replace('_', ' ')}</span>
        <strong style="color: #38bdf8; font-family: 'JetBrains Mono', monospace; font-size: 0.72rem;">${formattedVal}</strong>
      </div>
      <div class="tender-title">${t.title}</div>
      <div class="tender-meta">
        <span>${t.tender_number}</span>
      </div>
    `;
    container.appendChild(card);
  });
}

function filterTenders(type) {
  activeFilter = type;
  document.querySelectorAll('.filter-pills .pill').forEach(p => {
    const text = p.textContent.toLowerCase();
    p.classList.toggle('active', text.includes(type) || (type === 'all' && text === 'all'));
  });
  renderTenderList();
}

// Select and Display Tender
async function selectTender(id) {
  currentTender = tenders.find(t => t.id === id);
  if (!currentTender) return;

  renderTenderList();

  // Overlay metadata
  document.getElementById('ov-title').textContent = currentTender.title;
  const loc = currentTender.locations?.[0];
  const locText = loc?.location_text || 'GPS Coordinates';
  document.getElementById('ov-desc').textContent = `${currentTender.department || 'Govt Authority'} • ${locText}`;

  // Independent verification link
  const gmapsLink = document.getElementById('ov-gmaps-link');
  if (gmapsLink && loc) {
    gmapsLink.href = `https://www.google.com/maps/@${loc.lat},${loc.lon},16z/data=!3m1!1e3`;
    gmapsLink.innerHTML = `↗ Google Maps (${loc.lat.toFixed(4)}°N, ${loc.lon.toFixed(4)}°E)`;
    gmapsLink.style.display = 'inline-flex';
  } else if (gmapsLink) {
    gmapsLink.style.display = 'none';
  }

  // Update telemetry note
  const noteEl = document.getElementById('snap-offset-telemetry');
  if (noteEl && loc?.resolution_method) {
    noteEl.textContent = `📍 ${loc.resolution_method}`;
  }

  // Timeline
  document.getElementById('time-before').textContent = currentTender.published_at || '2016';
  document.getElementById('time-during').textContent = `${currentTender.work_start || '2017'} → ${currentTender.work_end || '2019'}`;
  document.getElementById('time-after').textContent = currentTender.work_end ? `${currentTender.work_end} + 90d` : 'Post-2021';

  // Contract value spec
  const specVal = document.getElementById('spec-value');
  if (specVal) {
    specVal.textContent = currentTender.estimated_value ? `₹${(currentTender.estimated_value / 10000000).toFixed(0)} Cr` : '--';
  }

  // Load Satellite Images
  refreshSatelliteImages(id);

  // Remove existing satellite raster overlay if active
  if (satelliteOverlayLayer) {
    map.removeLayer(satelliteOverlayLayer);
    satelliteOverlayLayer = null;
    const btn = document.getElementById('btn-toggle-overlay');
    if (btn) btn.classList.remove('active');
  }

  // Map representation with draggable pin
  await updateMapGeospatial(currentTender);

  // Trigger verification scores
  await fetchVerification(currentTender.id);
}

function refreshSatelliteImages(id) {
  const t = Date.now();
  const imgBefore = document.getElementById('img-preview-before');
  const imgAfter = document.getElementById('img-preview-after');
  const imgQuick = document.getElementById('img-quick-preview');

  if (imgBefore) {
    imgBefore.src = `/api/tenders/${id}/imagery/render/before?t=${t}`;
    imgBefore.style.display = 'block';
  }
  if (imgAfter) {
    imgAfter.src = `/api/tenders/${id}/imagery/render/diff_overlay?t=${t}`;
    imgAfter.style.display = 'block';
  }
  if (imgQuick) {
    imgQuick.src = `/api/tenders/${id}/imagery/render/diff_overlay?t=${t}`;
    imgQuick.style.display = 'block';
  }
}

// Update Map with Draggable Pin and Corridor Visuals
async function updateMapGeospatial(tender) {
  if (markerLayer) map.removeLayer(markerLayer);
  if (bufferLayer) map.removeLayer(bufferLayer);
  if (snapVectorLayer) map.removeLayer(snapVectorLayer);

  const loc = tender.locations?.[0];
  if (!loc) return;

  const lat = loc.lat;
  const lon = loc.lon;

  // Custom pulse icon
  const customIcon = L.divIcon({
    className: 'custom-pin',
    html: `<div style="background: #0284c7; width: 18px; height: 18px; border-radius: 50%; border: 3px solid #ffffff; box-shadow: 0 0 14px rgba(2, 132, 199, 0.8); cursor: grab;"></div>`,
    iconSize: [18, 18],
    iconAnchor: [9, 9]
  });

  markerLayer = L.marker([lat, lon], {
    draggable: true,
    icon: customIcon
  }).addTo(map);

  markerLayer.bindPopup(`
    <div style="font-size: 0.78rem;">
      <strong>${tender.tender_number}</strong><br>
      ${tender.title}<br>
      <i>${loc.location_text || ''}</i><br>
      <small style="color: #0284c7;">💡 Drag pin anywhere on map to re-evaluate</small>
    </div>
  `);

  // Handle pin drag and drop
  markerLayer.on('dragend', async (e) => {
    const pos = e.target.getLatLng();
    await repinTender(pos.lat, pos.lng);
  });

  // Fetch search area geometry
  try {
    const res = await fetch(`/api/tenders/${tender.id}/search-area`);
    if (res.ok) {
      const areaData = await res.json();
      bufferLayer = L.geoJSON(areaData.geometry_geojson, {
        style: {
          color: '#38bdf8',
          weight: 2,
          dashArray: '5, 5',
          fillColor: '#0284c7',
          fillOpacity: 0.12
        }
      }).addTo(map);

      map.flyToBounds(bufferLayer.getBounds(), { padding: [50, 50], maxZoom: 15, duration: 1.0 });
    } else {
      map.flyTo([lat, lon], 14, { duration: 1.0 });
    }
  } catch (e) {
    map.flyTo([lat, lon], 14, { duration: 1.0 });
  }
}

// Intelligent Topological Snapping
async function triggerSmartSnap() {
  if (!currentTender) return;

  const btnHeader = document.getElementById('btn-smart-snap');
  const btnCard = document.getElementById('card-btn-snap');
  const originalHeaderHtml = btnHeader.innerHTML;

  btnHeader.innerHTML = `<span class="badge-dot"></span> Snapping to River Corridor...`;
  btnHeader.disabled = true;
  if (btnCard) btnCard.disabled = true;

  try {
    const res = await fetch(`/api/tenders/${currentTender.id}/smart-snap`, { method: 'POST' });
    const data = await res.json();

    if (data.status === 'snapped') {
      const orig = data.original_coords;
      const snap = data.snapped_coords;

      // Draw dashed vector line on map showing topological snap
      if (snapVectorLayer) map.removeLayer(snapVectorLayer);
      snapVectorLayer = L.polyline([orig, snap], {
        color: '#f59e0b',
        weight: 3,
        dashArray: '6, 6'
      }).addTo(map);

      // Re-fetch tender data to reflect new coordinates in memory
      const tRes = await fetch(`/api/tenders/${currentTender.id}`);
      currentTender = await tRes.json();
      const idx = tenders.findIndex(t => t.id === currentTender.id);
      if (idx !== -1) tenders[idx] = currentTender;

      // Animate map to snapped location
      map.flyTo(snap, 15, { duration: 1.2 });
      await updateMapGeospatial(currentTender);
      refreshSatelliteImages(currentTender.id);

      // Update telemetry note
      const noteEl = document.getElementById('snap-offset-telemetry');
      if (noteEl) {
        noteEl.innerHTML = `<span style="color: #f59e0b; font-weight: 700;">⚡ Snapped ${data.offset_km} km to Waterway</span>: ${data.reason}`;
      }

      // Re-fetch verification
      await fetchVerification(currentTender.id);

      // Switch to satellite vision tab to inspect snapped structure
      switchPanelTab('vision');
    } else {
      alert(`Corridor check complete: ${data.reason}`);
    }
  } catch (err) {
    console.error("Smart snap error:", err);
  } finally {
    btnHeader.innerHTML = originalHeaderHtml;
    btnHeader.disabled = false;
    if (btnCard) btnCard.disabled = false;
  }
}

// User Dragged Re-pinning
async function repinTender(lat, lon) {
  if (!currentTender) return;

  try {
    const res = await fetch(`/api/tenders/${currentTender.id}/repin?lat=${lat}&lon=${lon}`, { method: 'POST' });
    const data = await res.json();

    const tRes = await fetch(`/api/tenders/${currentTender.id}`);
    currentTender = await tRes.json();
    const idx = tenders.findIndex(t => t.id === currentTender.id);
    if (idx !== -1) tenders[idx] = currentTender;

    // Refresh visuals
    refreshSatelliteImages(currentTender.id);
    await fetchVerification(currentTender.id);

    const noteEl = document.getElementById('snap-offset-telemetry');
    if (noteEl) {
      const a = data.adaptive_learning;
      if (a) {
        const feats = (a.emergent_features || []).slice(0, 2).join(', ');
        noteEl.innerHTML = `<span style="color: #10b981; font-weight: 700;">🧠 Recalibrated (+${a.offset_km}km)</span>: ${a.environmental_shift} • Features: ${feats || 'Riverbed corridor'}`;
      } else {
        noteEl.innerHTML = `📍 Re-pinned to (${lat.toFixed(4)}°N, ${lon.toFixed(4)}°E) — AI Re-evaluated!`;
      }
    }

    const specSnap = document.getElementById('spec-snap');
    if (specSnap && data.adaptive_learning) {
      specSnap.textContent = `🧠 Recalibrated (+${data.adaptive_learning.offset_km}km)`;
    }
  } catch (err) {
    console.error("Repin error:", err);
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
}

// Satellite Preview Mode Switcher
function switchSatelliteView(mode) {
  if (!currentTender) return;
  const id = currentTender.id;
  const leftHalf = document.getElementById('preview-half-before');
  const rightHalf = document.getElementById('preview-half-after');
  const imgLeft = document.getElementById('img-preview-before');
  const imgRight = document.getElementById('img-preview-after');
  const tagLeft = document.getElementById('tag-preview-left');
  const tagRight = document.getElementById('tag-preview-right');

  ['split', 'before', 'during', 'after', 'diff'].forEach(m => {
    const btn = document.getElementById(`tab-sat-${m}`);
    if (btn) btn.classList.toggle('active', m === mode);
  });

  if (mode === 'split') {
    leftHalf.style.display = 'flex';
    rightHalf.style.display = 'flex';
    leftHalf.style.flex = '1';
    rightHalf.style.flex = '1';
    imgLeft.src = `/api/tenders/${id}/imagery/render/before?t=${Date.now()}`;
    imgRight.src = `/api/tenders/${id}/imagery/render/diff_overlay?t=${Date.now()}`;
    tagLeft.textContent = 'T0 Baseline (Pre-start)';
    tagRight.textContent = 'Gemini Structure HUD';
  } else if (mode === 'before') {
    leftHalf.style.display = 'flex';
    rightHalf.style.display = 'none';
    leftHalf.style.flex = '1';
    imgLeft.src = `/api/tenders/${id}/imagery/render/before?t=${Date.now()}`;
    tagLeft.textContent = 'T0 Baseline (Pre-Award Satellite)';
  } else if (mode === 'during') {
    leftHalf.style.display = 'flex';
    rightHalf.style.display = 'none';
    leftHalf.style.flex = '1';
    imgLeft.src = `/api/tenders/${id}/imagery/render/during?t=${Date.now()}`;
    tagLeft.textContent = 'T1 Mid-Construction Satellite';
  } else if (mode === 'after') {
    leftHalf.style.display = 'flex';
    rightHalf.style.display = 'none';
    leftHalf.style.flex = '1';
    imgLeft.src = `/api/tenders/${id}/imagery/render/after?t=${Date.now()}`;
    tagLeft.textContent = 'T2 Post-Completion Satellite';
  } else if (mode === 'diff') {
    leftHalf.style.display = 'none';
    rightHalf.style.display = 'flex';
    rightHalf.style.flex = '1';
    rightHalf.style.borderLeft = 'none';
    imgRight.src = `/api/tenders/${id}/imagery/render/diff_overlay?t=${Date.now()}`;
    tagRight.textContent = 'Gemini AI Vision Structural Target HUD';
  }
}

// Map Satellite Overlay Toggle
let currentOverlayOpacity = 0.88;

function toggleMapSatelliteOverlay() {
  if (!currentTender || !bufferLayer) return;
  const btn = document.getElementById('btn-toggle-overlay');
  const opacityWrap = document.getElementById('overlay-opacity-wrap');

  if (satelliteOverlayLayer) {
    map.removeLayer(satelliteOverlayLayer);
    satelliteOverlayLayer = null;
    btn.classList.remove('active');
    btn.innerHTML = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><path d="m4.93 4.93 4.24 4.24"></path><path d="m14.83 9.17 4.24-4.24"></path></svg> Overlay AI Detection`;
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
  btn.innerHTML = `✓ AI Overlay Active`;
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

// Trigger Verification Run
async function triggerVerification() {
  if (!currentTender) return;
  const btn = document.getElementById('btn-run-verify');
  const originalHtml = btn.innerHTML;
  btn.innerHTML = `<span class="badge-dot"></span> Running Multimodal AI...`;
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

  // Banner
  const banner = document.getElementById('verdict-banner');
  banner.className = `verdict-banner verdict-${verdict.replace(/ /g, '_')}`;
  document.getElementById('verdict-text').textContent = verdict;
  document.getElementById('verdict-score').textContent = `Confidence Score: ${(scores.overall_score * 100).toFixed(1)}%`;

  // Score Bars
  setScoreBar('spatial', scores.spatial_score);
  setScoreBar('temporal', scores.temporal_score);
  setScoreBar('object', scores.object_score);
  setScoreBar('size', scores.size_score);
  setScoreBar('persistence', scores.persistence_score);

  // Specs Grid
  const specMatch = document.getElementById('spec-match');
  if (specMatch) specMatch.textContent = `${(scores.object_score * 100).toFixed(0)}% Match`;

  // Evidence Cards in Dossier Tab
  const cardsContainer = document.getElementById('evidence-cards');
  cardsContainer.innerHTML = '';

  (run.evidence || []).forEach(ev => {
    const card = document.createElement('div');
    card.className = 'audit-card';
    
    let typeIcon = '🛰️';
    if (ev.type === 'CLAIM') typeIcon = '📜';
    else if (ev.type === 'INFERENCE') typeIcon = '⚖️';

    card.innerHTML = `
      <div class="audit-header">
        <span class="type-badge type-${ev.type}">${typeIcon} ${ev.type}</span>
        <strong style="color: #f8fafc;">${ev.title}</strong>
      </div>
      <div class="audit-desc">${ev.description}</div>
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

// Modal and Upload Functions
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
  if (!text) return alert("Please enter tender text");

  closeUploadModal();
  try {
    const res = await fetch(`/api/pipeline/ingest-text?tender_text=${encodeURIComponent(text)}`, { method: 'POST' });
    const data = await res.json();
    alert(`Tender successfully processed!\nTender: ${data.tender_number}\nIdentified Project: ${data.project_type}`);
    await loadTenders();
  } catch (e) {
    alert("Pipeline extraction failed: " + e);
  }
}

async function submitFileTender() {
  const fileInput = document.getElementById('tender-file-input');
  if (!fileInput.files.length) return alert("Please select a PDF notice");

  const formData = new FormData();
  formData.append('file', fileInput.files[0]);

  closeUploadModal();
  try {
    const res = await fetch('/api/pipeline/ingest-pdf', { method: 'POST', body: formData });
    const data = await res.json();
    alert(`Tender PDF successfully processed!\nTender: ${data.tender_number}\nProject: ${data.project_type}`);
    await loadTenders();
  } catch (e) {
    alert("PDF pipeline failed: " + e);
  }
}

// Window Onload Initialization
window.addEventListener('DOMContentLoaded', () => {
  initMap();
  loadTenders();
});
