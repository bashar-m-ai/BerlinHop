// Berlin Hop — the screen. All routing and decisions happen in the Python backend.

const $ = (id) => document.getElementById(id);
// ---------- Icons (drawn as SVG, so they look sharp on the iPhone) ----------
const svg = (body, extra = "") => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" ${extra}>${body}</svg>`;
const IC = {
  bike: svg('<circle cx="5.5" cy="16.5" r="3.5"/><circle cx="18.5" cy="16.5" r="3.5"/><path d="M5.5 16.5 9.5 9h6.5l2.5 7.5"/><path d="M9.5 9l3.5 7.5h-7.5"/><path d="M14.5 5.5h2.5l-1 3.5"/>'),
  tram: svg('<path d="M9 2h6M12 2v3"/><rect x="5" y="5" width="14" height="13" rx="3.5"/><path d="M5 11.5h14"/><path d="M9 21.5l1.5-3.5M15 21.5 13.5 18"/><circle cx="9" cy="14.8" r=".9" fill="currentColor" stroke="none"/><circle cx="15" cy="14.8" r=".9" fill="currentColor" stroke="none"/>'),
  train: svg('<rect x="5" y="3" width="14" height="15" rx="4"/><path d="M5 11h14M9 21.5l1.5-3.5M15 21.5 13.5 18"/><circle cx="9" cy="14.5" r=".9" fill="currentColor" stroke="none"/><circle cx="15" cy="14.5" r=".9" fill="currentColor" stroke="none"/>'),
  bus: svg('<rect x="4" y="3" width="16" height="15" rx="3"/><path d="M4 10h16M7 21v-3M17 21v-3"/><circle cx="8" cy="14" r=".9" fill="currentColor" stroke="none"/><circle cx="16" cy="14" r=".9" fill="currentColor" stroke="none"/>'),
  walk: svg('<circle cx="13" cy="4" r="2"/><path d="M10 21l2-6 3 3v3M9 12l2-4 4 3 3 1M11 8l-3 2-1 3"/>'),
  wait: svg('<path d="M6 3h12M12 3v18M9 21h6"/>'),
  clock: svg('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'),
  plus: svg('<path d="M12 7v10M7 12h10"/>', 'stroke-width="3"'),
};
const PAIR = `<span class="pair">${IC.bike}<i>+</i>${IC.tram}</span>`;
const ICON = { bike_tram: PAIR, cycle: IC.bike, transit: IC.tram };
const LEG_ICON = { bike: IC.bike, push: IC.bike, walk: IC.walk, wait: IC.wait, tram: IC.tram, subway: IC.train, suburban: IC.train, regional: IC.train, express: IC.train, bus: IC.bus, ferry: IC.bus };
const ANSWER = { faster: "Faster", easier: "Easier", cycle: "Just cycle", transit: "Take public transport" };

const state = { from: null, to: null, plan: null, selected: null };

// ---------- Start screen ----------
setTimeout(() => $("start").classList.add("fade"), 1400);

// ---------- Map ----------
const map = new maplibregl.Map({
  container: "map",
  style: "https://tiles.openfreemap.org/styles/liberty",
  center: [13.43, 52.51],
  zoom: 11.6,
  attributionControl: { compact: true },
});
let markers = [];
let mapReady = new Promise((resolve) => map.on("load", resolve));

// ---------- Search with suggestions ----------
function setupSearch(which) {
  const input = $(which);
  const list = $(`${which}-list`);
  let timer;

  input.addEventListener("input", () => {
    state[which] = null;
    updateButton();
    clearTimeout(timer);
    const q = input.value.trim();
    if (q.length < 2) { list.classList.add("hidden"); return; }
    timer = setTimeout(async () => {
      try {
        const res = await fetch(`/api/search?q=${encodeURIComponent(q)}`);
        const places = res.ok ? await res.json() : [];
        showSuggestions(which, places);
      } catch { showSuggestions(which, []); }
    }, 300);
  });
}

function showSuggestions(which, places) {
  const list = $(`${which}-list`);
  if (!places.length) {
    list.innerHTML = `<li><small>No match. Try a street name or a stop.</small></li>`;
  } else {
    const kind = { stop: "Stop", address: "Address", poi: "Place" };
    list.innerHTML = places.map((p, i) =>
      `<li data-i="${i}">${p.name}<small>${kind[p.kind] || ""}</small></li>`).join("");
    list.querySelectorAll("li[data-i]").forEach((li) =>
      li.addEventListener("click", () => choose(which, places[li.dataset.i])));
  }
  list.classList.remove("hidden");
}

function choose(which, place) {
  state[which] = place;
  $(which).value = place.name;
  $(`${which}-list`).classList.add("hidden");
  $(which).blur();
  updateButton();
}

function updateButton() { $("find").disabled = !(state.from && state.to); }

setupSearch("from");
setupSearch("to");

$("example").addEventListener("click", () => {
  choose("from", { name: "Storkower Str., Lichtenberg", lat: 52.5262, lon: 13.4856 });
  choose("to", { name: "Graefestraße 10, Kreuzberg", lat: 52.494064, lon: 13.418567 });
});

// ---------- Find my route ----------
$("find").addEventListener("click", async () => {
  const button = $("find");
  button.disabled = true;
  button.classList.add("loading");
  button.textContent = "Checking bikes, trams and timetables…";
  $("plan-error").classList.add("hidden");

  const { from, to } = state;
  const params = new URLSearchParams({
    from_lat: from.lat, from_lon: from.lon, from_name: from.name,
    to_lat: to.lat, to_lon: to.lon, to_name: to.name,
  });
  try {
    const res = await fetch(`/api/plan?${params}`);
    if (!res.ok) throw new Error("plan failed");
    showPlan(await res.json());
  } catch {
    const box = $("plan-error");
    box.innerHTML = `Couldn't calculate a route right now. <button id="demo-btn">Show the demo trip</button>`;
    box.classList.remove("hidden");
    $("demo-btn").addEventListener("click", showDemo);
  } finally {
    button.classList.remove("loading");
    button.textContent = "Find my route";
    updateButton();
  }
});

async function showDemo() {
  const res = await fetch("/api/demo");
  showPlan(await res.json());
}

// ---------- Show the result ----------
function showPlan(plan) {
  state.plan = plan;
  $("plan").classList.add("hidden");
  $("result").classList.remove("hidden");
  $("mode-label").textContent = plan.demo ? "Demo route" : "Real routes";

  const answer = $("answer");
  answer.textContent = ANSWER[plan.recommendation];
  answer.className = `answer ${plan.recommendation}`;
  $("r-note").textContent = plan.demo
    ? "Demo trip with example times. Not real routing."
    : "Real routes: cycling by BRouter (OpenStreetMap), public transport by VBB. Bike + train is experimental: only trams, U-Bahn and S-Bahn that take bikes are used." + (plan.seconds ? ` Calculated in ${plan.seconds} s.` : "");

  const why = plan.problems && plan.problems.bike_tram;
  $("r-missing").innerHTML = !why ? ""
    : why.kind === "none"
      ? `<b>No bike + train option for this trip.</b> ${why.message}.`
      : `<b>The bike + train check failed this time.</b> A service didn't answer. Try again in a moment.`;
  $("r-missing").classList.toggle("hidden", !why);
  selectOption(plan.recommended);
}

function selectOption(type) {
  const plan = state.plan;
  const option = plan.options.find((o) => o.type === type);
  state.selected = type;

  $("r-icon").innerHTML = ICON[type];
  $("r-icon").className = `mode ${type}`;
  $("r-title").textContent = option.title;
  $("r-total").textContent = `${option.minutes} min`;
  $("r-arrive").textContent = option.arrival ? `arrive ${clock(option.arrival)}` : "";

  // Labels: is it live, timetable or experimental?
  const chips = [];
  if (plan.demo) chips.push(`<span class="chip demo">Demo</span>`);
  else if (type !== "cycle") chips.push(option.live ? `<span class="chip live">Live</span>` : `<span class="chip">Timetable</span>`);
  if (option.experimental && !plan.demo) chips.push(`<span class="chip exp">Experimental</span>`);
  $("chips").innerHTML = chips.join("");

  $("r-compare").innerHTML = compareLines(option, plan.options);
  $("r-legs").innerHTML = option.legs.map(legRow).join("");
  $("r-ticket").classList.toggle("hidden", type !== "bike_tram");

  $("options").innerHTML = plan.options.map((o) => `
    <button class="opt ${o.type === type ? "selected" : ""}" data-type="${o.type}">
      ${o.type === plan.recommended ? `<span class="best">Best</span>` : ""}
      <span class="o-icon">${ICON[o.type]}</span>
      <span class="o-min">${o.minutes} min</span>
      <small>${o.cycling_minutes ? `${o.cycling_minutes} min cycling` : "no cycling"}</small>
    </button>`).join("");
  document.querySelectorAll(".opt").forEach((b) =>
    b.addEventListener("click", () => selectOption(b.dataset.type)));

  drawRoute(option);
}

function compareLines(option, options) {
  const lines = [];
  for (const other of options) {
    if (other.type === option.type) continue;
    const diff = other.minutes - option.minutes;
    const name = other.type === "cycle" ? "cycling" : other.type === "transit" ? "transit" : other.title.toLowerCase();
    const timeText = diff > 0 ? `<b>${diff} min faster</b> than ${name}`
      : diff < 0 ? `<b>${-diff} min slower</b> than ${name}` : `<b>Same time</b> as ${name}`;
    lines.push(`<p class="compare"><span class="ico green">${IC.clock}</span><span>${timeText} (${other.minutes} min)</span></p>`);
  }
  const cycle = options.find((o) => o.type === "cycle");
  if (cycle && option.type !== "cycle") {
    const less = cycle.cycling_minutes - option.cycling_minutes;
    if (less > 0) lines.push(`<p class="compare"><span class="ico red">${IC.bike}</span><span><b>${less} min less pedalling</b><br>than cycling (${cycle.cycling_minutes} min)</span></p>`);
  }
  return lines.join("");
}

function legRow(leg) {
  let title, sub = "";
  if (leg.mode === "bike") { title = `Cycle to ${leg.to}`; sub = leg.metres ? `${(leg.metres / 1000).toFixed(1)} km` : ""; }
  else if (leg.mode === "walk") { title = `Walk to ${leg.to}`; }
  else if (leg.mode === "push") { title = `Push your bike to ${leg.to}`; }
  else if (leg.mode === "wait") { title = `Wait for ${leg.line}`; sub = `at ${leg.from}`; }
  else {
    title = leg.bike_on_board ? `Ride ${leg.line} with your bike` : `Take ${leg.line}`;
    sub = `${clock(leg.departure)} → get off at ${leg.to}`;
    if (leg.delay_min) sub += ` · <span class="delay">+${leg.delay_min} min late</span>`;
  }
  return `<li><span class="li-icon ${leg.mode}">${LEG_ICON[leg.mode] || ""}</span>
    <span class="li-text"><b>${title}</b>${sub ? `<small>${sub}</small>` : ""}</span>
    <span class="li-min">${leg.minutes} min</span></li>`;
}

$("toggle").addEventListener("click", () => {
  $("r-legs").classList.toggle("hidden");
  $("r-compare").classList.toggle("hidden");
  $("arrow").classList.toggle("up");
});

$("back").addEventListener("click", () => {
  $("result").classList.add("hidden");
  $("plan").classList.remove("hidden");
  $("mode-label").textContent = "Prototype";
  clearRoute();
});

// ---------- Drawing on the map ----------
const LEG_STYLE = {
  subway: { color: "#115d91", width: 6 },
  suburban: { color: "#008d4f", width: 6 },
  push: { color: "#8a8a8a", width: 3, dash: [0.4, 1.4] },
  bike: { color: "#212121", width: 4, dash: [0.6, 1.6] },
  walk: { color: "#8a8a8a", width: 3, dash: [0.4, 1.4] },
  tram: { color: "#cd090d", width: 6 },
};

function clearRoute() {
  markers.forEach((m) => m.remove());
  markers = [];
  const style = map.getStyle();
  if (!style) return;
  for (const layer of style.layers.filter((l) => l.id.startsWith("leg-"))) map.removeLayer(layer.id);
  for (const id of Object.keys(style.sources).filter((s) => s.startsWith("leg-"))) map.removeSource(id);
}

function label(html, lngLat, anchor = "left") {
  const el = document.createElement("div");
  el.innerHTML = html;
  const m = new maplibregl.Marker({ element: el, anchor }).setLngLat(lngLat).addTo(map);
  markers.push(m);
}

async function drawRoute(option) {
  await mapReady;
  clearRoute();
  const all = [];

  option.legs.forEach((leg, i) => {
    if (!leg.coords || leg.coords.length < 2) return;
    all.push(...leg.coords);
    const style = LEG_STYLE[leg.mode] || { color: "#5b6472", width: 5 };
    const id = `leg-${i}`;
    map.addSource(id, { type: "geojson", data: { type: "Feature", geometry: { type: "LineString", coordinates: leg.coords } } });
    const paint = { "line-color": style.color, "line-width": style.width };
    if (style.dash) paint["line-dasharray"] = style.dash;
    map.addLayer({ id, type: "line", source: id, paint, layout: { "line-cap": "round", "line-join": "round" } });

    if (leg.line && leg.mode !== "wait") {
      const first = leg.coords[0];
      const mid = leg.coords[Math.floor(leg.coords.length / 2)];
      label(`<div class="stop"><i></i>${leg.from}</div>`, first);
      label(`<div class="tag-line ${leg.mode}">${LEG_ICON[leg.mode] || ""}${leg.line}</div>`, mid, "right");
      if (leg.bike_on_board) label(`<div class="tag-bike">Bike on board</div>`, mid, "top-left");
      label(`<div class="stop"><i></i>${leg.to}</div>`, leg.coords[leg.coords.length - 1]);
    }
  });

  const { from, to } = state.plan;
  label(`<div class="start-dot"></div>`, [from.lon, from.lat], "center");
  label(`<div class="stop"><span class="dest-pin">📍</span>${shortName(to.name)}</div>`, [to.lon, to.lat], "bottom-left");
  all.push([from.lon, from.lat], [to.lon, to.lat]);

  const lons = all.map((c) => c[0]), lats = all.map((c) => c[1]);
  const sheetHeight = $("result").offsetHeight;
  map.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], {
    padding: { top: 90, bottom: Math.min(sheetHeight + 30, window.innerHeight * 0.6), left: 40, right: 120 },
    maxZoom: 15, duration: 800,
  });
}

// ---------- Small helpers ----------
function clock(iso) {
  return iso ? new Date(iso).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Berlin" }) : "";
}
function shortName(name) { return name.split(",")[0]; }
