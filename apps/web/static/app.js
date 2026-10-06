// TenderWatch Dashboard Application Logic

let map;
let markerLayer = null;
let bufferLayer = null;
let tenders = [];
let currentTender = null;
let activeFilter = 'all';

// Initialize Map
function initMap() {
  map = L.map('map-container', {
    zoomControl: false
  }).setView([20.5937, 78.9629], 5); // India center

  L.control.zoom({ position: 'bottomright' }).addTo(map);

  // Modern Dark CartoDB Tiles with high contrast for satellite overlay
  L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', {
    attribution: '&copy; OpenStreetMap contributors &copy; CARTO',
    subdomains: 'abcd',
    maxZoom: 19
  }).addTo(map);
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
  const locText = currentTender.locations?.[0]?.location_text || 'GPS Coordinates';
  document.getElementById('ov-desc').textContent = `${currentTender.department || 'Govt Authority'} • Location: ${locText}`;

  // Timeline
  document.getElementById('time-before').textContent = currentTender.published_at || 'Pre-Award';
  document.getElementById('time-during').textContent = `${currentTender.work_start || '2021'} → ${currentTender.work_end || '2024'}`;
  document.getElementById('time-after').textContent = currentTender.work_end ? `${currentTender.work_end} + 90d` : 'Post-Completion';

  // Map representation
  updateMapGeospatial(currentTender);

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

  markerLayer.bindPopup(`<b>${tender.tender_number}</b><br>${tender.title}`);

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

      map.fitBounds(bufferLayer.getBounds(), { padding: [50, 50] });
    } else {
      map.setView([lat, lon], 13);
    }
  } catch (e) {
    map.setView([lat, lon], 13);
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
  // Trigger verification run for tender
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
    card.innerHTML = `
      <div class="audit-header">
        <span class="type-badge type-${ev.type}">${ev.type}</span>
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

// On Load
window.addEventListener('DOMContentLoaded', () => {
  initMap();
  loadTenders();
});
