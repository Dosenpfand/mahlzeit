'use strict';

const BUCKETS = [
  { label: '≥ 4.5 ★', min: 4.5, color: '#1a9850' },
  { label: '≥ 4.0 ★', min: 4.0, color: '#91cf60' },
  { label: '≥ 3.5 ★', min: 3.5, color: '#fc8d59' },
  { label: '< 3.5 ★', min: 0.1, color: '#d73027' },
  { label: 'keine Bewertung', min: -Infinity, color: '#999' },
];
const bucketOf = (rating) => BUCKETS.find((b) => (rating ?? -1) >= b.min);

const map = L.map('map', { preferCanvas: true }).setView([48.2082, 16.3738], 13);
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
  maxZoom: 19,
  attribution:
    '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> | ' +
    'Ratings: Google Maps | Acceptance: <a href="https://www.edenred.at">Edenred</a> | ' +
    '<a href="https://github.com/Dosenpfand/mahlzeit">Source</a>',
}).addTo(map);
const layer = L.layerGroup().addTo(map);

// Build popups with DOM nodes, never HTML strings: the data comes from third parties.
const el = (tag, props = {}, ...children) => {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...children.filter((c) => c != null));
  return e;
};
const safeUrl = (url) => {
  try {
    const u = new URL(url);
    return ['http:', 'https:'].includes(u.protocol) ? u.href : null;
  } catch { return null; }
};
const link = (url, text) => safeUrl(url) && el('a', { href: safeUrl(url), target: '_blank', rel: 'noopener noreferrer', textContent: text });

function popup({ name, address, category, website, rating, ratingCount, mapsUrl }) {
  const stars = rating ? `${rating.toFixed(1)} ★ (${ratingCount ?? 0})` : 'keine Bewertung';
  return el('div', { className: 'popup' },
    el('b', { textContent: name }), el('br'),
    el('small', { textContent: category ?? '' }), el('br'),
    address, el('br'),
    link(mapsUrl, stars) ?? stars,
    website && safeUrl(website) ? el('span', {}, ' · ', link(website, 'Website')) : null,
  );
}

// UI: name search, minimum rating slider, colour legend, locate button
const search = el('input', { type: 'search', placeholder: 'Name suchen…' });
const minRating = el('input', { type: 'range', min: 0, max: 5, step: 0.1, value: 0 });
const minLabel = el('span');
const locate = el('button', { type: 'button', textContent: '📍 Mein Standort' });
const panel = L.control({ position: 'topright' });
panel.onAdd = () => {
  const div = el('div', { className: 'panel' }, search,
    el('label', {}, minLabel, minRating),
    el('div', { className: 'legend' },
      ...BUCKETS.map((b) => el('span', {}, el('span', { className: 'dot', style: `background:${b.color}` }), b.label))),
    locate);
  L.DomEvent.disableClickPropagation(div);
  L.DomEvent.disableScrollPropagation(div);
  return div;
};
panel.addTo(map);
locate.onclick = () => map.locate({ setView: true, maxZoom: 16 });
map.on('locationfound', (e) => L.circle(e.latlng, { radius: e.accuracy }).addTo(map));
map.on('locationerror', (e) => alert(e.message));

let markers = [];
function render() {
  const query = search.value.trim().toLocaleLowerCase();
  const min = minRating.valueAsNumber; // 0 also shows unrated places
  minLabel.textContent = min > 0 ? `Mindestens ${min.toFixed(1)} ★` : 'Alle Bewertungen';
  layer.clearLayers();
  markers
    .filter((m) => (min === 0 || m.rating >= min) && m.name.includes(query))
    .forEach((m) => layer.addLayer(m.marker));
}
search.oninput = minRating.oninput = render;
render();

fetch('restaurants.geojson')
  .then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.statusText))))
  .then(({ features }) => {
    // Best-rated last, so they are drawn on top.
    features.sort((a, b) => (a.properties.rating ?? 0) - (b.properties.rating ?? 0));
    markers = features.map(({ geometry: { coordinates: [lng, lat] }, properties: p }) => {
      const marker = L.circleMarker([lat, lng], {
        radius: 7, weight: 1, color: '#333', fillColor: bucketOf(p.rating).color, fillOpacity: 0.9,
      }).bindPopup(() => popup(p));
      return { marker, rating: p.rating ?? 0, name: p.name.toLocaleLowerCase() };
    });
    render();
  })
  .catch((err) => alert(`Daten konnten nicht geladen werden: ${err.message}`));
