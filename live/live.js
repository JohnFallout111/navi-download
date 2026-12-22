// The page behind an ARAH "Share live trip" link. The link looks like …/live/#<32-character id><32-character key>.
// Browsers never send the part after # to a server. The id finds the trip in Firebase; the key unlocks it, here only.
'use strict';
const TRIPS = 'https://firestore.googleapis.com/v1/projects/arah-f588e/databases/(default)/documents/liveTrips/';
const EVERY_MS = 20000;   // the phone sends a new position about every 30 seconds
const OLD_MS = 150000;    // no news for this long: say so instead of showing "Live"

const $ = (id) => document.getElementById(id);
const m = /^#([0-9a-f]{32})([0-9a-f]{32})$/.exec(location.hash);
let key, map, car, flag, trip, route = [], routeText, seenAt = 0, following = true, ended = false, timer, shown = false, opening = false;

const clock = (ms) => new Date(ms).toLocaleTimeString('en-MY', { hour: 'numeric', minute: '2-digit', hour12: true, timeZone: 'Asia/Kuala_Lumpur' }).toUpperCase();
const distance = (x) => x < 1000 ? Math.round(x / 10) * 10 + ' m' : (x / 1000).toFixed(1) + ' km';

function note(emoji, title, text) {
  $('noteEmoji').textContent = emoji; $('noteTitle').textContent = title; $('noteText').textContent = text;
  $('note').hidden = false;
}

function end(title, text) {
  ended = true;
  clearTimeout(timer);
  $('panel').hidden = true;
  note('🏁', title, text);
}

async function unlock(text) {
  const all = Uint8Array.from(atob(text), (c) => c.charCodeAt(0));
  const plain = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: all.slice(0, 12) }, key, all.slice(12));
  return new TextDecoder().decode(plain);
}

function decode(s) {
  const out = []; let i = 0, lat = 0, lng = 0;
  const next = () => { let r = 0, sh = 0, b; do { b = s.charCodeAt(i++) - 63; r |= (b & 31) << sh; sh += 5; } while (b >= 32); return r & 1 ? ~(r >> 1) : r >> 1; };
  while (i < s.length) { lat += next(); lng += next(); out.push([lng / 1e5, lat / 1e5]); }
  return out;
}

/** Splits the route where the car is: the part already driven, and the part still to come. */
function split(line, p) {
  if (line.length < 2) return [[], line];
  const k = Math.cos(p[1] * Math.PI / 180);
  let best = Infinity, at = 0, joint = line[0];
  for (let i = 0; i < line.length - 1; i++) {
    const ax = (line[i][0] - p[0]) * k, ay = line[i][1] - p[1];
    const dx = (line[i + 1][0] - line[i][0]) * k, dy = line[i + 1][1] - line[i][1];
    const len = dx * dx + dy * dy;
    const t = len ? Math.max(0, Math.min(1, -(ax * dx + ay * dy) / len)) : 0;
    const d = (ax + t * dx) ** 2 + (ay + t * dy) ** 2;
    if (d < best) { best = d; at = i; joint = [line[i][0] + t * (line[i + 1][0] - line[i][0]), line[i][1] + t * dy]; }
  }
  return [[...line.slice(0, at + 1), joint], [joint, ...line.slice(at + 1)]];
}

const line = (c) => ({ type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: c } });

function draw() {
  if (!map || !map.getSource('ahead') || !trip) return;
  const [behind, ahead] = split(route, trip.p);
  map.getSource('behind').setData(line(behind));
  map.getSource('ahead').setData(line(ahead));
  car.setLngLat(trip.p);
  const last = route[route.length - 1];
  if (last) flag.setLngLat(last).addTo(map); else flag.remove();
  if (following) show(ahead.length > 1 ? ahead : [trip.p]);
}

function show(points) {
  const b = new maplibregl.LngLatBounds();
  points.concat([trip.p]).forEach((c) => b.extend(c));
  map.fitBounds(b, { padding: { top: 60, left: 50, right: 50, bottom: 60 }, maxZoom: 15, animate: shown, duration: 800 });
  shown = true;
}

function badge(text) {
  const box = document.createElement('div'), e = document.createElement('div');
  e.className = text === '🚗' ? 'car' : 'flag'; e.textContent = text; box.append(e);
  return new maplibregl.Marker({ element: box });
}

/** ARAH's own quiet daytime colours (the same as MapStyles.kt), so the route stands out. */
function paint(style) {
  for (const l of style.layers) {
    const p = l.paint = l.paint || {}, src = l['source-layer'] || '', id = l.id;
    if (l.type === 'background') p['background-color'] = '#F4F5F7';
    else if (l.type === 'fill') {
      delete p['fill-pattern'];
      if (src === 'building') delete p['fill-outline-color'];
      p['fill-color'] = src === 'water' ? '#D6E6F2' : src === 'park' || /^landcover-(wood|grass)/.test(id) ? '#DCEBDD'
        : src === 'building' ? '#E9EBEF' : src === 'landuse' || src === 'landcover' ? '#F4F5F7' : '#FFFFFF';
    } else if (l.type === 'line') {
      if (src === 'waterway') p['line-color'] = '#D6E6F2';
      else if (src === 'boundary') p['line-color'] = '#2B6CB0';
      else if (/railway|cablecar/.test(id) || id === 'ferry') p['line-color'] = '#C5CAD3';
      else if (src === 'transportation' || src === 'aeroway') p['line-color'] = id.includes('casing') ? '#C9CED6' : /motorway|trunk|primary/.test(id) ? '#E4E8EE' : '#FFFFFF';
    } else if (l.type === 'symbol' && l.layout && l.layout['text-field']) {
      p['text-color'] = '#1E293B';
      p['text-halo-color'] = id.includes('shield') ? 'rgba(255,255,255,0)' : '#FFFFFF';
    }
  }
  return style;
}

async function openMap() {
  if (opening) return;
  opening = true;
  const url = 'https://tiles.openfreemap.org/styles/bright';
  let style = url;
  try { style = paint(await (await fetch(url)).json()); } catch (e) { /* the plain colours still work */ }
  if (ended) return;
  map = new maplibregl.Map({ container: 'map', style, center: trip.p, zoom: 13, attributionControl: false });
  map.addControl(new maplibregl.AttributionControl({ compact: true }), 'top-left');
  car = badge('🚗').setLngLat(trip.p).addTo(map);
  flag = badge('🏁');
  map.on('load', () => {
    for (const [id, color, width] of [['behind', '#94A3B8', 5], ['ahead', '#2563EB', 6]]) {
      map.addSource(id, { type: 'geojson', data: line([]) });
      map.addLayer({ id, type: 'line', source: id, layout: { 'line-join': 'round', 'line-cap': 'round' }, paint: { 'line-color': color, 'line-width': width } });
    }
    draw();
  });
  // Moving the map by hand stops it jumping back to the car; the button turns that on again.
  map.on('dragstart', () => { following = false; $('follow').hidden = false; });
  $('follow').onclick = () => { following = true; $('follow').hidden = true; draw(); };
}

function words() {
  if (!trip || ended) return;
  const who = trip.n || 'Your friend';
  $('who').textContent = who + ' is on the way to';
  $('dest').textContent = trip.d;
  $('arrive').textContent = clock(trip.a);
  $('left').textContent = distance(trip.m);
  const age = Date.now() - seenAt, old = age > OLD_MS;
  $('fresh').className = old ? 'old' : '';
  $('fresh').textContent = old ? 'Last seen ' + clock(seenAt) : 'Live';
  $('foot').textContent = old
    ? `No news from ${who}'s phone since ${clock(seenAt)}. It may have no signal.`
    : (trip.s ? `${trip.s} ${trip.s === 1 ? 'stop' : 'stops'} on the way. ` : '') + `This link stops working when the trip ends. ${who} can stop it any time.`;
}

async function look() {
  clearTimeout(timer);
  if (ended) return;
  try {
    const r = await fetch(TRIPS + m[1], { cache: 'no-store', credentials: 'omit' });
    // Gone (404) or past its 8 hours (403).
    if (r.status === 404 || r.status === 403) return end('This trip has ended', 'The driver is no longer sharing. Nobody can see their location with this link any more.');
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const doc = await r.json();
    if (doc.fields.route.stringValue !== routeText) { route = decode(await unlock(doc.fields.route.stringValue)); routeText = doc.fields.route.stringValue; }
    trip = JSON.parse(await unlock(doc.fields.pos.stringValue));
    seenAt = Date.parse(doc.updateTime);
    $('panel').hidden = false; $('note').hidden = true;
    words();
    if (map) draw(); else openMap();
  } catch (e) {
    // A wrong key can't be fixed by waiting; anything else (no internet, busy server) can.
    if (e && e.name === 'OperationError') return end("This link doesn't work", 'Part of it may be missing. Ask for the link again.');
    if (!trip) note('📶', "Can't open the trip yet", 'Check your internet. Trying again…');
    words();
  }
  if (!document.hidden) timer = setTimeout(look, EVERY_MS);
}

async function start() {
  if (!m) return end("This link doesn't work", 'Part of it may be missing. Ask for the link again.');
  key = await crypto.subtle.importKey('raw', Uint8Array.from(m[2].match(/../g), (h) => parseInt(h, 16)), 'AES-GCM', false, ['decrypt']);
  // Don't use data while nobody is looking at the page.
  document.addEventListener('visibilitychange', () => { if (document.hidden) clearTimeout(timer); else look(); });
  // A different trip link opened in the same tab only changes the part after #.
  addEventListener('hashchange', () => location.reload());
  setInterval(words, 5000);
  look();
}
start();
