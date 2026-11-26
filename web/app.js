// Berlin Hop: the screen. All routing and decisions happen in the Python backend.
const $ = (id) => document.getElementById(id);

// ---------- Icons ----------
const svg = (body, extra = "") => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" ${extra}>${body}</svg>`;
const IC = {
  bike: svg('<circle cx="5.5" cy="16.5" r="3.5"/><circle cx="18.5" cy="16.5" r="3.5"/><path d="M5.5 16.5 9.5 9h6.5l2.5 7.5"/><path d="M9.5 9l3.5 7.5h-7.5"/><path d="M14.5 5.5h2.5l-1 3.5"/>'),
  tram: svg('<path d="M9 2h6M12 2v3"/><rect x="5" y="5" width="14" height="13" rx="3.5"/><path d="M5 11.5h14"/><path d="M9 21.5l1.5-3.5M15 21.5 13.5 18"/><circle cx="9" cy="14.8" r=".9" fill="currentColor" stroke="none"/><circle cx="15" cy="14.8" r=".9" fill="currentColor" stroke="none"/>'),
  train: svg('<rect x="5" y="3" width="14" height="15" rx="4"/><path d="M5 11h14M9 21.5l1.5-3.5M15 21.5 13.5 18"/><circle cx="9" cy="14.5" r=".9" fill="currentColor" stroke="none"/><circle cx="15" cy="14.5" r=".9" fill="currentColor" stroke="none"/>'),
  bus: svg('<rect x="4" y="3" width="16" height="15" rx="3"/><path d="M4 10h16M7 21v-3M17 21v-3"/>'),
  walk: svg('<circle cx="13" cy="4" r="2"/><path d="M10 21l2-6 3 3v3M9 12l2-4 4 3 3 1M11 8l-3 2-1 3"/>'),
  wait: svg('<path d="M6 3h12M12 3v18M9 21h6"/>'),
  clock: svg('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'),
  change: svg('<path d="M7 7h11l-3-3M17 17H6l3 3"/>'),
  pin: svg('<path d="M12 21s-7-6.2-7-11.5A7 7 0 0 1 19 9.5C19 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>'),
  flag: svg('<path d="M5 21V4M5 4h11l-2 4 2 4H5"/>'),
};
const PAIR = `<span class="pair">${IC.bike}<i>+</i>${IC.tram}</span>`;
const MODE_ICON = { bike_tram: PAIR, cycle: IC.bike, transit: IC.tram };
const LEG_ICON = { bike: IC.bike, push: IC.bike, walk: IC.walk, wait: IC.wait, change: IC.change, tram: IC.tram,
  subway: IC.train, suburban: IC.train, regional: IC.train, express: IC.train, bus: IC.bus, ferry: IC.bus };

const state = { from: null, to: null, focused: "from", plan: null, selected: null, at: null };

// ---------- Departure time ----------
function hhmm(date) { return date.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Berlin" }); }
document.querySelectorAll(".when-btn[data-in]").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll(".when-btn").forEach((x) => x.classList.remove("on"));
  b.classList.add("on");
  const mins = Number(b.dataset.in);
  state.at = mins ? hhmm(new Date(Date.now() + mins * 60000)) : null;
  $("leave-text").textContent = mins ? `Leaving at ${state.at}` : "Leaving now";
}));
$("when-time").addEventListener("change", (e) => {
  if (!e.target.value) return;
  document.querySelectorAll(".when-btn").forEach((x) => x.classList.remove("on"));
  e.target.closest(".when-btn").classList.add("on");
  state.at = e.target.value;
  $("leave-text").textContent = `Leaving at ${state.at}`;
});

// ---------- Start ----------
setTimeout(() => $("start").classList.add("fade"), 2600);

// ---------- Map ----------
const map = new maplibregl.Map({
  container: "map", style: "https://tiles.openfreemap.org/styles/positron",
  center: [13.43, 52.51], zoom: 11.6, attributionControl: { compact: true },
});
const mapReady = new Promise((resolve) => map.on("load", resolve));
let markers = [];

// ---------- Search ----------
let searchTimer;
for (const which of ["from", "to"]) {
  const input = $(which);
  input.addEventListener("focus", () => {
    state.focused = which;
    $("plan").classList.add("searching");          // calm search mode: only the fields and the results
    $("plan").scrollTop = 0;
    if (input.value.trim().length >= 2) runSearch(which);
  });
  input.addEventListener("blur", () => setTimeout(() => {
    if (!["from", "to"].includes(document.activeElement?.id)) $("plan").classList.remove("searching");
  }, 250));
  input.addEventListener("input", () => {
    state[which] = null;
    updateButton();
    clearTimeout(searchTimer);
    if (input.value.trim().length < 2) { searchSeq++; $("suggest").classList.add("hidden"); return; }
    searchTimer = setTimeout(() => runSearch(which), 250);
  });
}

// Smooth search: remember answers, ignore late (out-of-order) answers, keep the old list while typing.
const searchCache = new Map();
let searchSeq = 0;
async function runSearch(which) {
  const q = $(which).value.trim();
  const key = q.toLowerCase();
  if (searchCache.has(key)) { showSuggestions(which, searchCache.get(key)); return; }
  const mine = ++searchSeq;
  $("suggest").classList.add("loading");
  try {
    const res = await fetch(`/api/search?q=${encodeURIComponent(q)}`);
    if (!res.ok) throw new Error();
    const places = await res.json();
    searchCache.set(key, places);
    if (mine === searchSeq) showSuggestions(which, places);
  } catch {
    if (mine === searchSeq) showSuggestions(which, null);
  }
}

function showSuggestions(which, places) {
  if (state.focused !== which) return;
  const list = $("suggest");
  const kind = { stop: "Stop", address: "Address", poi: "Place" };
  if (places === null) list.innerHTML = `<li class="info">Search is unavailable. Try again.</li>`;
  else if (!places.length) list.innerHTML = `<li class="info">No matches. Try a street name, landmark or station.</li>`;
  else {
    list.innerHTML = places.map((p, i) =>
      `<li role="option" data-i="${i}"><span class="s-ico ${p.kind}">${p.kind === "stop" ? IC.tram : IC.pin}</span>
        <span><b>${esc(p.name)}</b><small>${kind[p.kind] || ""}</small></span></li>`).join("");
    list.querySelectorAll("li[data-i]").forEach((li) =>
      li.addEventListener("click", () => choose(which, places[li.dataset.i])));
  }
  list.classList.remove("hidden", "loading");
}

function choose(which, place) {
  state[which] = place;
  $(which).value = place.name;
  $("suggest").classList.add("hidden");
  $(which).blur();
  if (which === "to" || state.to) $("plan").classList.remove("searching");
  if (which === "from" && !state.to) $("to").focus();
  updateButton();
}

function updateButton() { $("find").disabled = !(state.from && state.to); }

$("example").addEventListener("click", () => {
  choose("from", { name: "Storkower Str., Lichtenberg", lat: 52.5262, lon: 13.4856 });
  choose("to", { name: "Graefestraße 10, Kreuzberg", lat: 52.494064, lon: 13.418567 });
  $("to").blur();
});

// ---------- Find my route ----------
$("find").addEventListener("click", findRoute);

async function findRoute() {
  const button = $("find"), status = $("plan-status");
  button.disabled = true;
  button.classList.add("busy");
  button.textContent = "Finding routes…";
  setStatus("");
  const slow = setTimeout(() => setStatus("Still checking routes. This can take a few more seconds."), 5000);

  const { from, to } = state;
  const params = new URLSearchParams({ from_lat: from.lat, from_lon: from.lon, from_name: from.name,
    to_lat: to.lat, to_lon: to.lon, to_name: to.name });
  if (state.at) params.set("at", state.at);
  const stopThinking = startThinking(from, to);
  try {
    const res = await fetch(`/api/plan?${params}`);
    if (!res.ok) throw new Error("plan failed");
    const plan = await res.json();
    clearTimeout(slow);
    stopThinking();
    setStatus("");
    button.textContent = "Find my route";
    showPlan(plan);
  } catch {
    clearTimeout(slow);
    stopThinking();
    button.textContent = "Try again";
    setStatus(`We couldn’t load routes. Please try again. <button id="demo-btn" type="button">Show the demo trip</button>`, true);
    $("demo-btn").addEventListener("click", showDemo);
  } finally {
    button.classList.remove("busy");
    updateButton();
  }

  function setStatus(html, error = false) {
    status.innerHTML = html;
    status.classList.toggle("hidden", !html);
    status.classList.toggle("error", error);
  }
}

// ---------- Thinking: show the two-way search while it runs ----------
const THINK_STEPS = [
  "Finding stations you can reach by bike from the start",
  "Finding stations you can reach by bike near the destination",
  "Looking for lines that stop near both ends",
  "Checking which trains and trams take bikes",
  "Building real trips with live departures",
  "Comparing with cycling and public transport",
];

function circle(lon, lat, metres) {
  const pts = [];
  for (let i = 0; i <= 64; i++) {
    const a = (i / 64) * 2 * Math.PI;
    pts.push([lon + (metres / (111320 * Math.cos(lat * Math.PI / 180))) * Math.cos(a), lat + (metres / 110540) * Math.sin(a)]);
  }
  return { type: "Feature", geometry: { type: "Polygon", coordinates: [pts] } };
}

function startThinking(from, to) {
  const box = $("thinking"), list = $("think-steps");
  list.innerHTML = THINK_STEPS.map((t) => `<li>${t}</li>`).join("");
  box.classList.remove("hidden");
  let step = 0;
  const items = list.querySelectorAll("li");
  items[0].classList.add("now");
  const timer = setInterval(() => {
    if (step < items.length - 1) {
      items[step].classList.replace("now", "done");
      step += 1;
      items[step].classList.add("now");
    }
  }, 1600);

  // On the map: pulsing cycling-reach circles around start and destination (about 4 km each)
  let frame, t = 0;
  mapReady.then(() => {
    clearRoute();
    for (const [id, p] of [["think-a", from], ["think-b", to]]) {
      if (map.getSource(id)) continue;
      map.addSource(id, { type: "geojson", data: circle(p.lon, p.lat, 4100) });
      map.addLayer({ id: `${id}-fill`, type: "fill", source: id, paint: { "fill-color": "#cd090d", "fill-opacity": 0.08 } });
      map.addLayer({ id: `${id}-line`, type: "line", source: id, paint: { "line-color": "#cd090d", "line-width": 2, "line-dasharray": [2, 2] } });
    }
    map.fitBounds([[Math.min(from.lon, to.lon) - 0.06, Math.min(from.lat, to.lat) - 0.04],
                   [Math.max(from.lon, to.lon) + 0.06, Math.max(from.lat, to.lat) + 0.04]],
                  { padding: { top: 70, bottom: $("plan").offsetHeight + 20, left: 20, right: 20 }, duration: 600 });
    const pulse = () => {
      t += 0.05;
      const o = 0.06 + 0.06 * (1 + Math.sin(t)) / 2;
      for (const id of ["think-a", "think-b"]) if (map.getLayer(`${id}-fill`)) map.setPaintProperty(`${id}-fill`, "fill-opacity", o);
      frame = requestAnimationFrame(pulse);
    };
    if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) pulse();
  });

  return function stop() {
    clearInterval(timer);
    cancelAnimationFrame(frame);
    box.classList.add("hidden");
    for (const id of ["think-a", "think-b"]) {
      if (map.getLayer(`${id}-fill`)) map.removeLayer(`${id}-fill`);
      if (map.getLayer(`${id}-line`)) map.removeLayer(`${id}-line`);
      if (map.getSource(id)) map.removeSource(id);
    }
  };
}

async function showDemo() {
  const res = await fetch("/api/demo");
  showPlan(await res.json());
}

// ---------- Result ----------
function idOf(o) { return o.id || o.type; }

function labelOf(o, options) {
  if (o.label === "fastest") {
    const quickest = Math.min(...options.map((x) => x.minutes));
    return o.minutes <= quickest ? "Fastest" : "Fastest shortcut";
  }
  return { less_cycling: "Easier · less cycling", more_active: "More active", relaxed: "Most relaxed · one long ride", tram: "Easiest with a bike · tram", extra: o.advantage || "Another way", bike_only: "Cycle only", transit_only: "Public transport" }[o.label] || "";
}

function showPlan(plan) {
  state.plan = plan;
  $("plan").classList.add("hidden");
  $("result").classList.remove("hidden");
  $("mode-label").textContent = plan.demo ? "Demo route" : "";
  if (plan.seconds) console.info(`Berlin Hop: calculated in ${plan.seconds} s`, plan.requests || "", "version", document.body.dataset.version);

  const from = state.from || plan.from, to = state.to || plan.to;
  $("r-trip").textContent = `${placeName(from.name)} → ${placeName(to.name)}`;

  const problems = plan.problems || {};
  const combined = problems.combined || problems.bike_tram;
  const failedOthers = ["cycle", "transit"].some((k) => problems[k] && problems[k].kind === "failed");
  let missing = "";
  if (combined && combined.kind === "none") missing = "No bike + transit shortcut found for this trip.";
  else if ((combined && combined.kind === "failed") || failedOthers) missing = "Some routes couldn’t be loaded.";
  $("r-missing").textContent = missing;
  $("r-missing").classList.toggle("hidden", !missing);
  const hasShortcuts = plan.options.some((o) => o.type === "bike_tram");
  $("r-kicker").textContent = hasShortcuts ? "Smart shortcuts" : "Your options";

  $("r-note").textContent = plan.demo
    ? "Demo trip with example times. Not real routing."
    : `All routes leave ${state.at ? "at " + state.at : "now"} and count everything until arrival. Cycling: BRouter (OpenStreetMap). Public transport: VBB.`;

  closeSteps();
  state.showAll = false;
  selectOption(plan.recommended);
}

function selectOption(id) {
  const plan = state.plan;
  const options = plan.options;
  const option = options.find((o) => idOf(o) === id) || options[0];
  state.selected = idOf(option);
  const cycle = options.find((o) => o.type === "cycle");
  const transit = options.find((o) => o.type === "transit");
  const shortcuts = options.filter((o) => o.type === "bike_tram");
  // Big cards: the recommended option first (even when it's "Bike only"), then the smart shortcuts.
  const recommended = options.find((o) => idOf(o) === plan.recommended);
  let big = shortcuts.length ? [...shortcuts] : [...options];
  if (recommended && !big.includes(recommended)) big.unshift(recommended);
  big.sort((a, b) => (idOf(b) === plan.recommended) - (idOf(a) === plan.recommended));
  big.sort((a, b) => (a.tram_first ? a.tram_rank ?? 0 : 99) - (b.tram_first ? b.tram_rank ?? 0 : 99));   // trams first, always
  const small = options.filter((o) => !big.includes(o));

  // Best options first; the extra ones wait behind "Show all options" (unless one is selected).
  const extras = big.filter((o) => o.label === "extra");
  const showAll = state.showAll || extras.includes(option);
  const visible = showAll ? big : big.filter((o) => o.label !== "extra");
  $("shortcuts").innerHTML = visible.map((o) => bigCard(o, options, cycle, transit)).join("")
    + (extras.length ? `<button id="show-all" class="show-all" type="button">${showAll ? "Show fewer options" : `Show all options (${extras.length} more)`}</button>` : "");
  $("show-all")?.addEventListener("click", () => { state.showAll = !showAll; selectOption(state.selected); });
  $("baseline").innerHTML = small.length ? `<span class="b-title">Compare</span>` + small.map((o) => `
    <button class="pill" type="button" data-id="${idOf(o)}" aria-pressed="${idOf(o) === state.selected}">
      <span class="pill-ico ${o.type}">${MODE_ICON[o.type]}</span>
      <span>${o.type === "cycle" ? "Cycle only" : o.type === "transit" ? "Transit" : labelOf(o, options)}</span><b>${o.minutes} min</b>
    </button>`).join("") : "";
  document.querySelectorAll(".card, .pill").forEach((b) => b.addEventListener("click", () => {
    if (b.dataset.id !== state.selected) { selectOption(b.dataset.id); }
  }));

  $("r-strip").innerHTML = strip(option);
  $("r-more").innerHTML = moreLines(option, options);
  $("r-legs").after($("r-more"));
  $("r-ticket").classList.toggle("hidden", option.type !== "bike_tram");
  if (option.type === "bike_tram") {
    const t = option.bike_ticket || { kind: "single", name: "Bike single ticket Berlin AB (2 hours)", price: "2.70" };
    $("t-name").textContent = `You need: ${t.name}`;
    $("t-price").textContent = `€${t.price}`;
    $("t-why").textContent = t.kind === "short"
      ? `Short trip: ${t.stops} stops, so the cheaper bike ticket is enough.`
      : "This ride is longer than a short trip, so you need the normal bike ticket.";
    const android = /Android/i.test(navigator.userAgent);
    $("t-buy").href = android ? "https://play.google.com/store/apps/details?id=de.eos.uptrade.android.fahrinfo.berlin"
      : "https://apps.apple.com/app/id284971745";
  }
  const starts = legStarts(option);
  $("r-legs").innerHTML = option.legs.map((l, i) => legRow(l, starts[i])).join("")
    + `<li class="arrive"><span class="li-icon arrive"><span>${IC.flag || "🏁"}</span></span><span class="li-text"><b>Arrive</b></span><span class="li-min"><b class="tclock">${clock(option.arrival) || hhmm(new Date(starts[0].getTime() + option.minutes * 60000))}</b></span></li>`;
  drawRoute(option);
}

function bigCard(o, options, cycle, transit) {
  const selected = idOf(o) === state.selected;
  const rec = idOf(o) === state.plan.recommended;
  const status = [];
  if (state.plan.demo) status.push("Demo");
  else if (o.type !== "cycle") status.push(o.live ? `<span class="live">Live</span>` : "Timetable");
  if (o.experimental && !state.plan.demo) status.push("Experimental");
  const title = o.type === "bike_tram" ? o.title.replace("Your bike", "Bike") : o.type === "transit" ? "Public transport" : o.title;
  return `
    <button class="card ${o.type} ${selected ? "selected" : ""}" type="button" data-id="${idOf(o)}" aria-pressed="${selected}">
      <span class="c-top">
        <span class="c-label ${o.label}">${labelOf(o, options)}</span>
        ${rec ? `<span class="c-rec">★ Recommended</span>` : ""}
      </span>
      <span class="c-main">
        ${o.type === "bike_tram" && routeLogos(o)
          ? `<span class="c-logos" aria-label="${esc(title)}">${routeLogos(o)}</span>`
          : `<span class="c-ico ${o.type}">${MODE_ICON[o.type]}</span><span class="c-title">${esc(title)}</span>`}
        <span class="c-time"><span class="c-min">${o.minutes}<small> min</small></span><span class="c-arr">Arrive ${clock(o.arrival)}</span></span>
      </span>
      <span class="c-reason">${reasonFor(o, cycle, transit)}</span>
      ${o.type !== "cycle" && timeLine(o) ? `<span class="c-when">🕒 ${timeLine(o)}</span>` : ""}
      <span class="c-facts">
        <span>${IC.bike}${o.cycling_minutes ? `${o.cycling_minutes} min · ${(o.cycling_metres / 1000).toFixed(1)} km` : "No cycling"}</span>
        ${o.type === "cycle" ? "" : `<span>${IC.change}${o.transfers === 0 ? "No changes" : o.transfers === 1 ? "1 change" : `${o.transfers} changes`}</span>`}
      </span>
      <span class="c-bottom">${status.length ? `<span class="c-status">${status.join(" · ")}</span>` : "<span></span>"}
        <span class="c-steps" role="button" tabindex="0" data-steps="${idOf(o)}">${state.stepsFor === idOf(o) ? "Hide steps" : "Steps"} <i>${state.stepsFor === idOf(o) ? "▴" : "▾"}</i></span></span>
    </button>`;
}

// The journey as one bar: each piece sized by its minutes, so the trip is readable at a glance
function strip(o) {
  const parts = o.legs.filter((l) => l.minutes > 0 && l.mode !== "push");
  const total = parts.reduce((t, l) => t + l.minutes, 0) || 1;
  return `<span class="strip">${parts.map((l) => {
    const width = Math.max(14, (l.minutes / total) * 100);
    const kind = ["tram", "subway", "suburban", "bus", "regional"].includes(l.mode) ? l.mode : l.mode === "change" ? "wait" : l.mode;
    const name = kind === "bike" ? IC.bike : kind === "wait" ? IC.wait : kind === "walk" ? IC.walk : esc(l.line || "");
    const colour = l.line && ["tram", "subway", "suburban"].includes(l.mode)
      ? `;background:${lineColor(l.line, l.mode)};color:${DARK_TEXT.has(l.line) ? "#212121" : "#fff"}` : "";
    return `<span class="seg ${kind}" style="flex:${width}${colour}"><span class="seg-ico">${name}</span><b>${l.minutes}</b></span>`;
  }).join("")}</span>`;
}

// One plain sentence: faster or slower than the honest alternative
function compareLine(o, cycle, transit) {
  const other = o.type === "cycle" ? transit : cycle;
  if (!other) return "";
  const name = other.type === "cycle" ? "cycling all the way" : "public transport";
  const d = other.minutes - o.minutes;
  if (d > 0) return `<span class="c-compare good">${d} min faster than ${name}</span>`;
  if (d < 0) return `<span class="c-compare cost">${-d} min slower than ${name}</span>`;
  return `<span class="c-compare">Same time as ${name}</span>`;
}

// Plain facts, no maths
function facts(o) {
  const chip = (icon, text) => `<span class="chip">${IC[icon] || ""}${text}</span>`;
  const out = [];
  out.push(chip("bike", o.cycling_minutes ? `${o.cycling_minutes} min cycling` : "No cycling"));
  if (o.type !== "cycle") out.push(chip("change", o.transfers === 0 ? "No changes" : o.transfers === 1 ? "1 change" : `${o.transfers} changes`));
  if (o.type === "cycle") out.push(chip("wait", "No waiting"));
  return out;
}

// One reason, next to the total: the honest trade-off against cycling all the way (or transit)
function reasonFor(option, cycle, transit) {
  const vs = (other, name) => {
    const d = option.minutes - other.minutes;
    return d > 0 ? `${d} min longer than ${name}` : d < 0 ? `${-d} min faster than ${name}` : `same time as ${name}`;
  };
  if (option.type === "cycle") {
    return transit ? `${cap(vs(transit, "public transport"))}` : "Your bike, door to door";
  }
  if (option.type === "transit") {
    return cycle ? `No cycling · ${vs(cycle, "cycling all the way")}` : "No cycling";
  }
  if (!cycle) return transit ? cap(vs(transit, "public transport")) : "";
  const less = cycle.cycling_minutes - option.cycling_minutes;
  const effort = less > 0 ? `${less} min less cycling` : less < 0 ? `${-less} min more cycling` : "same cycling";
  return `${cap(effort)} · ${vs(cycle, "cycling all the way")}`;
}

// Secondary comparisons, below the cards
// Short, colourful summary chips at the end of the steps
function moreLines(option, options) {
  const chips = [];
  const chip = (cls, txt) => chips.push(`<span class="mc ${cls}">${txt}</span>`);
  const transit = options.find((o) => o.type === "transit");
  if (transit && option.type !== "transit") {
    const d = transit.minutes - option.minutes;
    if (d > 0) chip("good", `⚡ ${d} min faster than transit`);
    else if (d < 0) chip("meh", `${-d} min slower than transit`);
  }
  if (option.type !== "cycle") {
    chip(option.transfers === 0 ? "good" : "info", option.transfers === 0 ? "✓ No changes"
      : option.transfers === 1 ? "↔ 1 change" : `↔ ${option.transfers} changes`);
    if (option.wait_minutes) chip("info", `⏱ ${option.wait_minutes} min waiting`);
  }
  const fastest = options.find((o) => o.label === "fastest");
  if (option.type === "bike_tram" && fastest && idOf(fastest) !== idOf(option)) {
    const later = option.minutes - fastest.minutes;
    const cyc = fastest.cycling_minutes - option.cycling_minutes;
    if (later > 0) chip("meh", `${later} min later than fastest`);
    if (cyc > 0) chip("good", `🚲 ${cyc} min less cycling`);
    if (cyc < 0) chip("active", `💪 ${-cyc} min more cycling`);
  }
  return chips.join("");
}

function legRow(leg, start) {
  let title, sub = "";
  if (leg.mode === "bike") { title = `Cycle to ${esc(leg.to)}`; sub = leg.metres ? `${(leg.metres / 1000).toFixed(1)} km` : ""; }
  else if (leg.mode === "push") title = `Push your bike to ${esc(leg.to)}`;
  else if (leg.mode === "walk") title = `Walk to ${esc(leg.to)}`;
  else if (leg.mode === "wait") { title = `Wait for ${esc(leg.line)}`; sub = `Leaves ${clock(leg.arrival) || (start ? hhmm(new Date(start.getTime() + leg.minutes * 60000)) : "")}`; }
  else if (leg.mode === "change") { title = `Change at ${esc(leg.from)}`; sub = `To ${esc(leg.line)} · leaves ${clock(leg.arrival)}`; }
  else {
    title = leg.bike_on_board ? `Ride ${esc(leg.line)} with your bike` : `Take ${esc(leg.line)}`;
    sub = `Get off at ${esc(leg.to)}`;
    if (leg.delay_min) sub += ` · ${leg.delay_min} min late`;
  }
  return `<li class="${leg.mode}"><span class="li-icon ${leg.mode}"><span>${LEG_ICON[leg.mode] || ""}</span></span>
    <span class="li-text"><b>${title}</b>${sub ? `<small>${sub}</small>` : ""}</span>
    <span class="li-min">${start ? `<b class="tclock">${hhmm(start)}</b>` : ""}<small>${leg.minutes} min</small></span></li>`;
}

// ---------- Steps toggle ----------
$("toggle").addEventListener("click", () => {
  const open = $("details").classList.toggle("hidden") === false;
  $("toggle").textContent = open ? "Hide steps" : "Show steps";
  $("toggle").setAttribute("aria-expanded", String(open));
  if (open) $("details").scrollIntoView({ behavior: "smooth", block: "nearest" });
});
// Steps right under each card: tap "Steps" on a card to open its steps there.
const detailsHome = document.createComment("details-home");
$("details").before(detailsHome);
const selectOptionBase = selectOption;
selectOption = function (id) {
  if (state.stepsFor && state.stepsFor !== id) state.stepsFor = null;          // tapping another card closes the steps
  if ($("shortcuts").contains($("details"))) detailsHome.after($("details"));   // keep it safe before re-render
  selectOptionBase(id);
  document.querySelectorAll(".c-steps").forEach((b) => b.addEventListener("click", (e) => {
    e.stopPropagation();
    state.stepsFor = state.stepsFor === b.dataset.steps ? null : b.dataset.steps;
    selectOption(b.dataset.steps);
  }));
  const card = state.stepsFor === state.selected && document.querySelector(`.card[data-id="${state.selected}"]`);
  if (card) {
    card.after($("details"));
    $("details").classList.remove("hidden");
    $("details").classList.add("inline-steps");
    $("details").scrollIntoView({ behavior: "smooth", block: "nearest" });
  } else {
    $("details").classList.remove("inline-steps");
    // a "Compare" pill (no big card): show its steps right away; otherwise keep the steps closed
    const hasCard = document.querySelector(`.card[data-id="${state.selected}"]`);
    $("details").classList.toggle("hidden", !!hasCard);
  }
};

function closeSteps() {
  state.stepsFor = null;
  $("details").classList.add("hidden");
  $("toggle").textContent = "Show steps";
  $("toggle").setAttribute("aria-expanded", "false");
}

$("back").addEventListener("click", () => {
  $("result").classList.add("hidden");
  $("plan").classList.remove("hidden");
  $("mode-label").textContent = "";
  clearRoute();
});

// ---------- Official Berlin line colours (BVG / S-Bahn Berlin) ----------
const LINE_COLORS = {
  U1: "#7DAD4C", U2: "#DA421E", U3: "#16683D", U4: "#F0D722", U5: "#7E5330", U6: "#8C6DAB",
  U7: "#528DBA", U8: "#224F86", U9: "#F3791D",
  S1: "#DE4DA4", S2: "#005F27", S25: "#005F27", S26: "#005F27", S3: "#0A4C99", S41: "#A23B1E", S42: "#C26A36",
  S45: "#C38737", S46: "#C38737", S47: "#C38737", S5: "#FF5900", S7: "#6F4E9C", S75: "#6F4E9C",
  S8: "#55A822", S85: "#55A822", S9: "#8A0E30",
};
const DARK_TEXT = new Set(["U4"]);
function lineColor(name, mode) {
  return LINE_COLORS[(name || "").replace(/\s/g, "")] || (mode === "tram" ? "#BE1414" : mode === "subway" ? "#224F86" : mode === "suburban" ? "#008D4F" : "#5b6472");
}
function lineBadge(name, mode, big = false) {
  const c = lineColor(name, mode);
  const shape = mode === "suburban" ? "s" : mode === "subway" ? "u" : "t";
  return `<span class="lb lb-${shape}${big ? " big" : ""}" style="background:${c};color:${DARK_TEXT.has(name) ? "#212121" : "#fff"}">${esc(name)}</span>`;
}
// Bike › M13 › bike: the trip as logos instead of words
function routeLogos(o) {
  const parts = [];
  for (const l of o.legs || []) {
    if (l.mode === "bike" && l.minutes > 0) parts.push(`<span class="lb-bike">${IC.bike}</span>`);
    else if (l.line && ["tram", "subway", "suburban"].includes(l.mode)) parts.push(lineBadge(l.line, l.mode, true));
  }
  return parts.filter((x, i) => x !== parts[i - 1]).join(`<span class="lb-sep">›</span>`);
}

// ---------- Map drawing ----------
const LEG_STYLE = {
  bike: { color: "#212121", width: 5, dash: [0.1, 1.9], casing: true },
  push: { color: "#8a8a8a", width: 3, dash: [0.4, 1.4] },
  walk: { color: "#8a8a8a", width: 3, dash: [0.4, 1.4] },
  tram: { color: "#cd090d", width: 4 },
  subway: { color: "#1956a3", width: 4 },
  suburban: { color: "#187444", width: 4 },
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
  markers.push(new maplibregl.Marker({ element: el, anchor }).setLngLat(lngLat).addTo(map));
}

async function drawRoute(option) {
  await mapReady;
  clearRoute();
  const all = [];
  option.legs.forEach((leg, i) => {
    if (!leg.coords || leg.coords.length < 2) return;
    all.push(...leg.coords);
    const style = { ...(LEG_STYLE[leg.mode] || { color: "#5b6472", width: 4 }) };
    if (leg.line && ["tram", "subway", "suburban"].includes(leg.mode)) style.color = lineColor(leg.line, leg.mode);
    const id = `leg-${i}`;
    map.addSource(id, { type: "geojson", data: { type: "Feature", geometry: { type: "LineString", coordinates: leg.coords } } });
    if (!style.dash || style.casing) {
      map.addLayer({ id: `${id}-case`, type: "line", source: id, paint: { "line-color": "#ffffff", "line-width": style.width + 3 },
        layout: { "line-cap": "round", "line-join": "round" } });
    }
    const paint = { "line-color": style.color, "line-width": style.width };
    if (style.dash) paint["line-dasharray"] = style.dash;
    map.addLayer({ id, type: "line", source: id, paint, layout: { "line-cap": "round", "line-join": "round" } });

    if (leg.mode === "bike" && leg.minutes > 0) {
      const mid = leg.coords[Math.floor(leg.coords.length / 2)];
      label(`<div class="bike-bubble">${IC.bike}<span>${leg.minutes} min</span></div>`, mid, "bottom");
    }
    if (leg.line && !["wait", "change"].includes(leg.mode)) {
      const mid = leg.coords[Math.floor(leg.coords.length / 2)];
      label(`<div class="stop"><i></i>${esc(leg.from)}</div>`, leg.coords[0]);
      label(`<div class="tag-line ${leg.mode}" style="background:${lineColor(leg.line, leg.mode)};color:${DARK_TEXT.has(leg.line) ? "#212121" : "#fff"}">${LEG_ICON[leg.mode] || ""}${esc(leg.line)}</div>`, mid, "right");
      if (leg.bike_on_board) label(`<div class="tag-bike">Bike on board</div>`, mid, "top-left");
      label(`<div class="stop"><i></i>${esc(leg.to)}</div>`, leg.coords[leg.coords.length - 1]);
    }
  });

  const from = state.from || state.plan.from, to = state.to || state.plan.to;
  label(`<div class="start-dot"><span></span></div>`, [from.lon, from.lat], "center");
  label(`<div class="dest"><span class="dest-pin">${IC.flag}</span><span class="dest-name">${esc(placeName(to.name))}</span></div>`, [to.lon, to.lat], "bottom-left");
  all.push([from.lon, from.lat], [to.lon, to.lat]);

  const lons = all.map((c) => c[0]), lats = all.map((c) => c[1]);
  const sheet = $("result").getBoundingClientRect();
  const top = $("map").getBoundingClientRect().top + 48 + 24;
  map.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], {
    padding: { top, bottom: Math.max(60, window.innerHeight - sheet.top + 16), left: 36, right: 110 },
    maxZoom: 15, duration: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 700,
  });
}

// ---------- Helpers ----------
function legStarts(o) {
  let t = o.departure ? new Date(o.departure)
    : o.arrival ? new Date(new Date(o.arrival) - o.minutes * 60000) : new Date();
  return (o.legs || []).map((l) => {
    const start = l.departure ? new Date(l.departure) : t;
    t = l.arrival ? new Date(l.arrival) : new Date(start.getTime() + (l.minutes || 0) * 60000);
    return start;
  });
}
function hhmm(d) { return clock(d.toISOString()); }
// The light time line on a card: when to leave, and when the train/tram goes
function timeLine(o) {
  if (!o.legs?.length) return "";
  const starts = legStarts(o);
  const i = o.legs.findIndex((l) => l.line && ["tram", "subway", "suburban"].includes(l.mode));
  let txt = `Leave ${hhmm(starts[0])}`;
  if (i >= 0) {
    const mins = Math.round((starts[i] - Date.now()) / 60000);
    txt += ` · ${esc(o.legs[i].line)} at ${hhmm(starts[i])}` + (mins >= 0 && mins <= 60 ? ` (in ${mins} min)` : "");
  }
  return txt;
}

function clock(iso) {
  return iso ? new Date(iso).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Berlin" }) : "";
}
function placeName(name) {
  // "Genslerstraße 66, 13055 Berlin-Hohenschönhausen" -> "Genslerstraße 66"; never just "Berlin"
  const parts = name.split(",").map((p) => p.trim()).filter(Boolean);
  const first = parts.find((p) => !/^berlin$/i.test(p) && !/^\d{5}/.test(p)) || name;
  return first.length > 30 ? first.slice(0, 29) + "…" : first;
}
function cap(s) { return s ? s[0].toUpperCase() + s.slice(1) : s; }
function esc(s) { return String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]); }

