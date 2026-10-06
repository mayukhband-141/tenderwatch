// TenderWatch Dashboard Application Logic

let map;
let markerLayer = null;
let bufferLayer = null;
let satelliteOverlayLayer = null;
let tenders = [];
let currentTender = null;
let activeFilter = 'all';

// Initialize Map with Multi-Provider Basemap Switcher
function initMap() {
  map = L.map('map-container', {
    zoomControl: false
  }).setView([20.5937, 78.9629], 5); // Center of India

  L.control.zoom({ position: 'bottomright' }).addTo(map);

  // 1. CartoDB Dark/Voyager (Default clean modern basemap)
  const cartoLayer = L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', {
    attribution: '&copy; OpenStreetMap &copy; CARTO',
    subdomains: 'abcd',
    maxZoom: 19
  });

  // 2. OpenStreetMap Standard (Free, open-source world map)
  const osmLayer = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; OpenStreetMap contributors',
    maxZoom: 19
  });

  // 3. Esri World Imagery (High-Resolution Satellite Basemap)
  const esriSatellite = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
    attribution: 'Tiles &copy; Esri, Maxar, Earthstar Geographics',
    maxZoom: 19
  });

  // 4. NASA GIBS Real-Time Satellite Browse (Daily MODIS TrueColor)
  const nasaGibs = L.tileLayer('https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/MODIS_Terra_CorrectedReflectance_TrueColor/default/2023-05-15/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg', {
    attribution: 'Imagery &copy; NASA EOSDIS GIBS',
    maxZoom: 9
  });

  // Basemap Control
  const baseMaps = {
    "🛰️ High-Res Satellite (Esri)": esriSatellite,
    "🌆 Modern Dark (CARTO)": cartoLayer,
    "🗺️ OpenStreetMap": osmLayer,
    "🌍 NASA GIBS Browse": nasaGibs
  };

  L.control.layers(baseMaps, null, { position: 'topright' }).addTo(map);
  esriSatellite.addTo(map);
}

// Load and Seed Tenders
async function loadTenders() {
  try {
    let res = await fetch('/api/tenders');
    tenders = await res.json();

    // If empty, auto-seed benchmark dataset
    if (tenders.length === 0) {
      await fetch('/api/seed', { method: 'POST' });
      res = await fetch('/api/tenders');
      tenders = await res.json();
    }

    renderTenderList();
    if (tenders.length > 0) {
      selectTender(tenders[0].id);
    }
  } catch (err) {
    console.error("Failed to load tenders:", err);
  }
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
      : 'Price undisclosed';

    card.innerHTML = `
      <span class="tender-tag tag-${projType}">${projType.replace('_', ' ')}</span>
      <div class="tender-title">${t.title}</div>
      <div class="tender-meta">
        <span>${t.tender_number}</span>
        <strong style="color: #38bdf8;">${formattedVal}</strong>
      </div>
    `;
    container.appendChild(card);
  });
}

function filterTenders(type) {
  activeFilter = type;
  document.querySelectorAll('.filter-pills .pill').forEach(p => {
    p.classList.toggle('active', p.textContent.toLowerCase().includes(type) || (type === 'all' && p.textContent === 'All'));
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
  document.getElementById('ov-desc').textContent = `${currentTender.department || 'Govt Authority'} • Location: ${locText}`;

  // Independent verification link
  const gmapsLink = document.getElementById('ov-gmaps-link');
  if (gmapsLink && loc) {
    gmapsLink.href = `https://www.google.com/maps/@${loc.lat},${loc.lon},16z/data=!3m1!1e3`;
    gmapsLink.innerHTML = `↗ Verify GPS (${loc.lat.toFixed(4)}°N, ${loc.lon.toFixed(4)}°E) in Google Maps Satellite`;
    gmapsLink.style.display = 'inline-flex';
  } else if (gmapsLink) {
    gmapsLink.style.display = 'none';
  }

  // Timeline
  document.getElementById('time-before').textContent = currentTender.published_at || 'Pre-Award';
  document.getElementById('time-during').textContent = `${currentTender.work_start || '2021'} → ${currentTender.work_end || '2024'}`;
  document.getElementById('time-after').textContent = currentTender.work_end ? `${currentTender.work_end} + 90d` : 'Post-Completion';

  // Load Actual Multi-temporal Images in Preview Box
  const imgBefore = document.getElementById('img-preview-before');
  const imgAfter = document.getElementById('img-preview-after');
  if (imgBefore && imgAfter) {
    imgBefore.src = `/api/tenders/${id}/imagery/render/before?t=${Date.now()}`;
    imgBefore.style.display = 'block';
    imgAfter.src = `/api/tenders/${id}/imagery/render/diff_overlay?t=${Date.now()}`;
    imgAfter.style.display = 'block';
  }

  // Remove existing satellite raster overlay if active
  if (satelliteOverlayLayer) {
    map.removeLayer(satelliteOverlayLayer);
    satelliteOverlayLayer = null;
    const btn = document.getElementById('btn-toggle-overlay');
    if (btn) btn.classList.remove('active');
  }

  // Map representation
  await updateMapGeospatial(currentTender);

  // Trigger verification scores
  await fetchVerification(currentTender.id);
}

async function updateMapGeospatial(tender) {
  if (markerLayer) map.removeLayer(markerLayer);
  if (bufferLayer) map.removeLayer(bufferLayer);

  const loc = tender.locations?.[0];
  if (!loc) return;

  const lat = loc.lat;
  const lon = loc.lon;

  // Custom marker
  markerLayer = L.circleMarker([lat, lon], {
    radius: 9,
    fillColor: '#06b6d4',
    color: '#ffffff',
    weight: 2,
    fillOpacity: 0.9
  }).addTo(map);

  markerLayer.bindPopup(`<b>${tender.tender_number}</b><br>${tender.title}<br><i>Location: ${loc.location_text || ''}</i>`);

  // Fetch search area geometry
  try {
    const res = await fetch(`/api/tenders/${tender.id}/search-area`);
    if (res.ok) {
      const areaData = await res.json();
      bufferLayer = L.geoJSON(areaData.geometry_geojson, {
        style: {
          color: '#38bdf8',
          weight: 2,
          dashArray: '4, 4',
          fillColor: '#0284c7',
          fillOpacity: 0.15
        }
      }).addTo(map);

      // Smooth aerial flight across coordinates
      map.flyToBounds(bufferLayer.getBounds(), { padding: [50, 50], maxZoom: 15, duration: 1.2 });
    } else {
      map.flyTo([lat, lon], 14, { duration: 1.0 });
    }
  } catch (e) {
    map.flyTo([lat, lon], 14, { duration: 1.0 });
  }
}

// Toggle Satellite Detection Image Directly on Map
let currentOverlayOpacity = 0.88;

function toggleMapSatelliteOverlay() {
  if (!currentTender || !bufferLayer) return;
  const btn = document.getElementById('btn-toggle-overlay');
  const opacityWrap = document.getElementById('overlay-opacity-wrap');

  if (satelliteOverlayLayer) {
    map.removeLayer(satelliteOverlayLayer);
    satelliteOverlayLayer = null;
    btn.classList.remove('active');
    btn.innerHTML = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><path d="m4.93 4.93 4.24 4.24"></path><path d="m14.83 9.17 4.24-4.24"></path><path d="m14.83 14.83 4.24 4.24"></path><path d="m9.17 14.83-4.24 4.24"></path></svg> Overlay Satellite Detection on Map`;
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
  btn.innerHTML = `✓ Satellite Detection Active on Map (Click to Hide)`;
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

// Satellite Preview Mode Switcher (Split, T0, T1, T2, CV Diff)
function switchSatelliteView(mode) {
  if (!currentTender) return;
  const id = currentTender.id;
  const leftHalf = document.getElementById('preview-half-before');
  const rightHalf = document.getElementById('preview-half-after');
  const imgLeft = document.getElementById('img-preview-before');
  const imgRight = document.getElementById('img-preview-after');
  const tagLeft = document.getElementById('tag-preview-left');
  const tagRight = document.getElementById('tag-preview-right');

  // Update button tabs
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
    tagRight.textContent = 'Detected Structural Change';
  } else if (mode === 'before') {
    leftHalf.style.display = 'flex';
    rightHalf.style.display = 'none';
    leftHalf.style.flex = '1';
    imgLeft.src = `/api/tenders/${id}/imagery/render/before?t=${Date.now()}`;
    tagLeft.textContent = 'T0 Baseline (Pre-Award Satellite Scene)';
  } else if (mode === 'during') {
    leftHalf.style.display = 'flex';
    rightHalf.style.display = 'none';
    leftHalf.style.flex = '1';
    imgLeft.src = `/api/tenders/${id}/imagery/render/during?t=${Date.now()}`;
    tagLeft.textContent = 'T1 Mid-Construction Satellite Scene';
  } else if (mode === 'after') {
    leftHalf.style.display = 'flex';
    rightHalf.style.display = 'none';
    leftHalf.style.flex = '1';
    imgLeft.src = `/api/tenders/${id}/imagery/render/after?t=${Date.now()}`;
    tagLeft.textContent = 'T2 Post-Completion Satellite Scene';
  } else if (mode === 'diff') {
    leftHalf.style.display = 'none';
    rightHalf.style.display = 'flex';
    rightHalf.style.flex = '1';
    rightHalf.style.borderLeft = 'none';
    imgRight.src = `/api/tenders/${id}/imagery/render/diff_overlay?t=${Date.now()}`;
    tagRight.textContent = 'Computer Vision Difference Overlay (Amber Bounding Boxes)';
  }
}

// Trigger Verification
async function triggerVerification() {
  if (!currentTender) return;
  const btn = document.getElementById('btn-run-verify');
  btn.innerHTML = `<span class="badge-dot"></span> Processing Satellite Run...`;
  btn.disabled = true;

  try {
    const res = await fetch(`/api/tenders/${currentTender.id}/verification-runs`, { method: 'POST' });
    const runData = await res.json();
    displayVerificationResult(runData);

    // Refresh images
    const imgAfter = document.getElementById('img-preview-after');
    if (imgAfter) {
      imgAfter.src = `/api/tenders/${currentTender.id}/imagery/render/diff_overlay?t=${Date.now()}`;
    }
  } catch (err) {
    console.error("Verification failed:", err);
  } finally {
    btn.innerHTML = `
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polygon points="5 3 19 12 5 21 5 3"></polygon></svg>
      Run Satellite Verification
    `;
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
  banner.className = `verdict-banner verdict-${verdict.replace(' ', '_')}`;
  document.getElementById('verdict-text').textContent = verdict;
  document.getElementById('verdict-score').textContent = `Confidence Score: ${(scores.overall_score * 100).toFixed(1)}%`;

  // Progress Bars
  setScoreBar('spatial', scores.spatial_score);
  setScoreBar('temporal', scores.temporal_score);
  setScoreBar('object', scores.object_score);
  setScoreBar('size', scores.size_score);
  setScoreBar('persistence', scores.persistence_score);

  // Evidence Cards (Section 17: Claim, Observation, Inference)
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
  document.getElementById(`score-${id}`).textContent = `${pct}%`;
  document.getElementById(`bar-${id}`).style.width = `${pct}%`;
}

// Modal and Upload Functions
let currentUploadTab = 'text';

function openUploadModal() {
  document.getElementById('upload-modal').style.display = 'flex';
  document.getElementById('upload-status-box').style.display = 'none';
}

function closeUploadModal() {
  document.getElementById('upload-modal').style.display = 'none';
}

function switchUploadTab(tab) {
  currentUploadTab = tab;
  document.getElementById('tab-btn-text').classList.toggle('active', tab === 'text');
  document.getElementById('tab-btn-pdf').classList.toggle('active', tab === 'pdf');
  document.getElementById('tab-content-text').style.display = tab === 'text' ? 'block' : 'none';
  document.getElementById('tab-content-pdf').style.display = tab === 'pdf' ? 'block' : 'none';
}

// 1-Click Sample Notices for instant testing
const sampleNotices = {
  chenab: `NORTHERN RAILWAY NOTICE INVITING TENDER
NIT No: NR-USBRL-BR-07-2018
Name of Work: Construction of Mega Steel Arch Bridge over River Chenab between Bakkal and Kauri, Reasi District, Jammu and Kashmir.
Estimated Value: Rs. 1486,00,00,000 (INR 1486 Cr)
Start of Work: 2017-03-01
Target Completion Date: 2022-08-30
Department: Northern Railway (USBRL Project)
Location: Reasi, Jammu and Kashmir, India`,

  bhadla: `RAJASTHAN RENEWABLE ENERGY CORPORATION LIMITED (RRECL)
NIT No: RRECL-SP-BHADLA-PH4-2019
Name of Work: Engineering, Procurement and Construction (EPC) of 500 MW Solar Photovoltaic Grid-Connected Park at Bhadla Phase-IV, Phalodi, Jodhpur, Rajasthan.
Estimated Cost: Rs. 2175,00,00,000 (INR 2175 Crores)
Scheduled Start Date: 2019-01-15
Scheduled Commissioning Date: 2021-08-31
Department: Rajasthan Renewable Energy Corporation
Location: Bhadla, Phalodi, Rajasthan, India`,

  mumbai: `MUMBAI METROPOLITAN REGION DEVELOPMENT AUTHORITY (MMRDA)
NIT No: MMRDA-MTHL-PKG-01-2018
Name of Work: Construction of Mumbai Trans Harbour Link (MTHL / Atal Setu) 6-lane sea bridge from Sewri in Mumbai to Chirle in Navi Mumbai across Thane Creek.
Estimated Cost: Rs. 17843,00,00,000 (INR 17843 Cr)
Commencement of Work: 2018-04-01
Completion Date: 2024-01-12
Department: Mumbai Metropolitan Region Development Authority
Location: Sewri, Mumbai, Maharashtra, India`
};

function loadSampleNotice(key) {
  switchUploadTab('text');
  const txtArea = document.getElementById('input-tender-text');
  if (txtArea && sampleNotices[key]) {
    txtArea.value = sampleNotices[key];
  }
}

async function submitTenderNotice() {
  const statusBox = document.getElementById('upload-status-box');
  const statusText = document.getElementById('upload-status-text');
  const submitBtn = document.getElementById('btn-submit-notice');

  statusBox.style.display = 'block';
  submitBtn.disabled = true;

  try {
    statusText.textContent = "1/3 Parsing text & extracting metadata via Ollama (gemma3:4b)...";

    let res;
    if (currentUploadTab === 'text') {
      const text = document.getElementById('input-tender-text').value;
      if (!text.trim()) {
        alert("Please enter or paste notice text.");
        submitBtn.disabled = false;
        return;
      }
      res = await fetch(`/api/pipeline/ingest-text?tender_text=${encodeURIComponent(text)}`, {
        method: 'POST'
      });
    } else {
      const fileInput = document.getElementById('input-tender-file');
      if (!fileInput.files || fileInput.files.length === 0) {
        alert("Please select a PDF file.");
        submitBtn.disabled = false;
        return;
      }
      const formData = new FormData();
      formData.append('file', fileInput.files[0]);
      res = await fetch('/api/pipeline/ingest-pdf', {
        method: 'POST',
        body: formData
      });
    }

    statusText.textContent = "2/3 Geocoding location via Nominatim & calculating buffer...";
    const data = await res.json();

    if (data.status === 'success') {
      statusText.textContent = "3/3 Fetched Sentinel-2 scenes & saved to database!";
      setTimeout(async () => {
        closeUploadModal();
        await loadTenders();
        selectTender(data.tender_id);
      }, 1000);
    } else {
      statusText.textContent = "Extraction completed with notice.";
    }
  } catch (err) {
    statusText.textContent = `Error: ${err.message}`;
  } finally {
    submitBtn.disabled = false;
  }
}

// On Load
window.addEventListener('DOMContentLoaded', () => {
  initMap();
  loadTenders();
});
