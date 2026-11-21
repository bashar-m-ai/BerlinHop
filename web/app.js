// ---------- Demo data (later this comes from the Python backend) ----------
const demo = {
  combined: { minutes: 33, cyclingMinutes: 15 },
  cycling: { minutes: 35 },
  transit: { minutes: 44 },
  label: "Easier",
  legs: [
    { icon: "🚲", text: "Cycle to the tram stop", sub: "🚋 Möllendorffstr./Storkower Str.", min: 3 },
    { icon: "⏱", text: "Wait for M13", sub: "", min: 3 },
    { icon: "🚋", text: "Ride M13 with your bike", sub: "Get off at Warschauer Straße", min: 15 },
    { icon: "🚲", text: "Cycle to Graefestraße", sub: "", min: 12 },
  ],
  // Map points [longitude, latitude]. Drawn by hand for the demo.
  start: [13.4868, 52.5240],
  tramStop: [13.4856, 52.5262],
  warschauer: [13.4497, 52.5058],
  destination: [13.4195, 52.4925],
  tramLine: [[13.4856, 52.5262], [13.4878, 52.5140], [13.4705, 52.5122], [13.4572, 52.5104], [13.4497, 52.5058]],
  bikeLine: [[13.4497, 52.5058], [13.4455, 52.5021], [13.4322, 52.4996], [13.4195, 52.4925]],
};

// ---------- Screen 1: start screen fades out ----------
setTimeout(() => document.getElementById("start").classList.add("fade"), 1500);

// ---------- The map ----------
const map = new maplibregl.Map({
  container: "map",
  style: "https://tiles.openfreemap.org/styles/liberty",
  center: [13.455, 52.512],
  zoom: 12.3,
  attributionControl: { compact: true },
});

function label(html, lngLat, anchor = "left") {
  const el = document.createElement("div");
  el.innerHTML = html;
  return new maplibregl.Marker({ element: el, anchor }).setLngLat(lngLat);
}

let routeShown = false;
function showRoute() {
  if (routeShown) return;
  routeShown = true;

  map.addSource("tram", { type: "geojson", data: { type: "LineString", coordinates: demo.tramLine } });
  map.addLayer({ id: "tram", type: "line", source: "tram",
    paint: { "line-color": "#cd090d", "line-width": 6 }, layout: { "line-cap": "round" } });

  map.addSource("bike", { type: "geojson", data: { type: "LineString", coordinates: demo.bikeLine } });
  map.addLayer({ id: "bike", type: "line", source: "bike",
    paint: { "line-color": "#212121", "line-width": 4, "line-dasharray": [0.5, 1.5] }, layout: { "line-cap": "round" } });

  label('<div class="stop"><i></i>Möllendorffstraße</div>', demo.tramStop).addTo(map);
  label('<div class="tag-line">🚋 M13</div>', [13.4872, 52.5212], "right").addTo(map);
  label('<div class="tag-bike">Bike on board</div>', [13.4640, 52.5110], "top").addTo(map);
  label('<div class="stop"><i></i>Warschauer Straße</div>', demo.warschauer).addTo(map);
  label('<div class="stop"><span class="dest">📍</span>Graefestraße</div>', demo.destination).addTo(map);

  map.fitBounds([[13.4150, 52.4900], [13.4950, 52.5290]], { padding: { top: 100, bottom: 360, left: 40, right: 170 } });
}

// ---------- Screen 3: "Find my route" ----------
document.getElementById("find").addEventListener("click", () => {
  const fasterThanTransit = demo.transit.minutes - demo.combined.minutes;
  const lessPedalling = demo.cycling.minutes - demo.combined.cyclingMinutes;

  document.getElementById("total").textContent = `${demo.combined.minutes} min`;
  document.getElementById("label").textContent = demo.label;
  document.getElementById("vs-transit").innerHTML =
    `<span><b>${fasterThanTransit} min faster</b> than transit (${demo.transit.minutes} min)</span>`;
  document.getElementById("vs-cycling").innerHTML =
    `<span><b>${lessPedalling} min less pedalling</b><br>than cycling (${demo.cycling.minutes} min)</span>`;

  document.getElementById("legs").innerHTML = demo.legs.map((leg) => `
    <li>
      <span class="li-icon">${leg.icon}</span>
      <span class="li-text"><b>${leg.text}</b>${leg.sub ? `<small>${leg.sub}</small>` : ""}</span>
      <span class="li-min">${leg.min} min</span>
    </li>`).join("");

  document.getElementById("plan").classList.add("hidden");
  document.getElementById("result").classList.remove("hidden");

  if (map.isStyleLoaded()) showRoute();
  else map.once("load", showRoute);
});

// ---------- Screen 4: open / close the step list ----------
document.getElementById("toggle").addEventListener("click", () => {
  document.getElementById("legs").classList.toggle("hidden");
  document.getElementById("summary").classList.toggle("hidden");
  document.getElementById("arrow").classList.toggle("up");
});
