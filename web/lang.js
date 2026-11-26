// Berlin Hop language layer. Separate file so it still works if anything in app.js fails.
const $L = (id) => document.getElementById(id);


// ---------- German / English ----------
// The app is written in English; in German mode every visible text is translated as it appears.
let LANG = (() => { try { return localStorage.getItem("bh-lang"); } catch { return null; } })()
  || ((navigator.language || "").startsWith("de") ? "de" : "en");

const DE = [
  [/^From$/, "Von"], [/^To$/, "Nach"], [/^Now$/, "Jetzt"],
  [/^Try an example: Lichtenberg → Kreuzberg$/, "Beispiel: Lichtenberg → Kreuzberg"],
  [/^Leaving now$/, "Abfahrt jetzt"], [/^Leaving at (.+)$/, "Abfahrt um $1"], [/ ?· with your own bike$/, " · mit deinem eigenen Rad"],
  [/^Find my route$/, "Route finden"], [/^Finding routes…$/, "Suche Routen…"], [/^Try again$/, "Nochmal versuchen"],
  [/^Still checking routes\. This can take a few more seconds\.$/, "Prüfe noch Routen. Das kann ein paar Sekunden dauern."],
  [/^We couldn’t load routes\. Please try again\. ?$/, "Routen konnten nicht geladen werden. Bitte nochmal versuchen. "],
  [/^Show the demo trip$/, "Demo-Fahrt zeigen"],
  [/^No matches\. Try a street name, landmark or station\.$/, "Keine Treffer. Versuch eine Straße, einen Ort oder eine Station."],
  [/^Search is unavailable\. Try again\.$/, "Suche nicht verfügbar. Bitte nochmal."],
  [/^Stop$/, "Haltestelle"], [/^Address$/, "Adresse"], [/^Place$/, "Ort"],
  [/^Finding stations you can reach by bike from the start$/, "Suche Stationen, die du vom Start mit dem Rad erreichst"],
  [/^Finding stations you can reach by bike near the destination$/, "Suche Stationen, die du am Ziel mit dem Rad erreichst"],
  [/^Looking for lines that stop near both ends$/, "Suche Linien, die an beiden Enden halten"],
  [/^Checking which trains and trams take bikes$/, "Prüfe, welche Bahnen Fahrräder mitnehmen"],
  [/^Building real trips with live departures$/, "Baue echte Fahrten mit Live-Abfahrten"],
  [/^Comparing with cycling and public transport$/, "Vergleiche mit Rad und ÖPNV"],
  [/^Smart shortcuts$/, "Smarte Abkürzungen"], [/^Your options$/, "Deine Optionen"],
  [/^Fastest shortcut$/, "Schnellste Abkürzung"], [/^Fastest$/, "Am schnellsten"],
  [/^Easier · less cycling$/, "Entspannter · weniger Rad"], [/^More active$/, "Aktiver"], [/^Show all options \((\d+) more\)$/, "Alle Optionen zeigen ($1 weitere)"], [/^Show fewer options$/, "Weniger Optionen zeigen"], [/^Easiest with a bike · tram$/, "Am einfachsten mit Rad · Tram"], [/^Least cycling$/, "Am wenigsten Rad"], [/^No changes · longer ride$/, "Kein Umstieg · längere Fahrt"], [/^Fewer changes$/, "Weniger Umstiege"], [/^More cycling$/, "Mehr Rad"], [/^Another way$/, "Andere Möglichkeit"], [/^Most relaxed · one long ride$/, "Am entspanntesten · eine lange Fahrt"],
  [/^Cycle only$/, "Nur Rad"], [/^Transit$/, "ÖPNV"], [/^Public transport$/, "ÖPNV"], [/^Public transport · (.+)$/, "ÖPNV · $1"],
  [/^★ Recommended$/, "★ Empfohlen"], [/^Cycle all the way$/, "Komplett mit dem Rad"],
  [/^(Your bike|Bike) \+ (.+)$/, "Rad + $2"], [/^Arrive (.+)$/, "Ankunft $1"],
  [/(\d+) min less cycling/g, "$1 Min. weniger Rad"], [/(\d+) min more cycling/g, "$1 Min. mehr Rad"],
  [/(\d+) min longer than cycling all the way/g, "$1 Min. länger als nur Rad"],
  [/(\d+) min faster than cycling all the way/g, "$1 Min. schneller als nur Rad"],
  [/(\d+) min faster than public transport/g, "$1 Min. schneller als ÖPNV"],
  [/(\d+) min slower than public transport/g, "$1 Min. langsamer als ÖPNV"],
  [/(\d+) min longer than public transport/g, "$1 Min. länger als ÖPNV"],
  [/[Ss]ame time as cycling all the way/g, "Gleich schnell wie nur Rad"], [/[Ss]ame time as public transport/g, "Gleich schnell wie ÖPNV"],
  [/[Ss]ame cycling/g, "Gleich viel Rad"], [/^Your bike, door to door$/, "Dein Rad, Tür zu Tür"],
  [/^No cycling$/, "Kein Rad"], [/No cycling · /g, "Kein Rad · "], [/^No changes$/, "Kein Umstieg"], [/^1 change$/, "1 Umstieg"],
  [/^(\d+) changes$/, "$1 Umstiege"], [/^Timetable$/, "Fahrplan"], [/^Experimental$/, "Experimentell"],
  [/^Compare$/, "Vergleich"], [/^Show steps$/, "Schritte zeigen"], [/^Steps$/, "Schritte"], [/^🕒 Leave (\d\d:\d\d)/, "🕒 Los um $1"], [/ · (\S+) at (\d\d:\d\d)/, " · $1 um $2"], [/\(in (\d+) min\)/, "(in $1 Min.)"], [/^Arrive$/, "Ankunft"], [/^Hide steps$/, "Schritte ausblenden"],
  [/^Cycle to (.+)$/, "Mit dem Rad zu $1"], [/^Wait for (.+)$/, "Warten auf $1"], [/^Leaves (.+)$/, "Abfahrt $1"],
  [/^Ride (.+) with your bike$/, "Mit Rad in der $1"], [/^Take (.+)$/, "$1 nehmen"], [/^Get off at (.+)$/, "Aussteigen: $1"],
  [/^Change at (.+)$/, "Umsteigen: $1"], [/^To (.+) · leaves (.+)$/, "In die $1 · Abfahrt $2"],
  [/^Push your bike to (.+)$/, "Rad schieben zu $1"], [/^Walk to (.+)$/, "Zu Fuß zu $1"],
  [/(\d+) min late/g, "$1 Min. verspätet"], [/ min total waiting/g, " Min. Wartezeit insgesamt"],
  [/^Compared with the fastest bike \+ transit: $/, "Verglichen mit der schnellsten Abkürzung: "],
  [/(\d+) min later/g, "$1 Min. später"], [/(\d+) min earlier/g, "$1 Min. früher"], [/same arrival/g, "gleiche Ankunft"],
  [/fewer changes/g, "weniger Umstiege"], [/(\d+) min less waiting/g, "$1 Min. weniger warten"],
  [/^ than public transport \((\d+) min\)$/, " als ÖPNV ($1 Min.)"], [/^(\d+) min faster$/, "$1 Min. schneller"], [/^(\d+) min slower$/, "$1 Min. langsamer"],
  [/^Some routes couldn’t be loaded\.$/, "Einige Routen konnten nicht geladen werden."],
  [/^No bike \+ transit shortcut found for this trip\.$/, "Keine Rad + ÖPNV-Abkürzung für diese Fahrt gefunden."],
  [/^All routes leave (now|at (.+)) and count everything until arrival\. Cycling: BRouter \(OpenStreetMap\)\. Public transport: VBB\.$/,
    (m, a, t) => `Alle Routen starten ${t ? "um " + t : "jetzt"} und zählen alles bis zur Ankunft. Rad: BRouter (OpenStreetMap). ÖPNV: VBB.`],
  [/^Bike on board$/, "Rad an Bord"], [/^No waiting$/, "Keine Wartezeit"], [/(\d+) min faster than transit/g, "$1 Min. schneller als ÖPNV"],
  [/^You need: Bike short-trip ticket \(Kurzstrecke Fahrrad\)$/, "Du brauchst: Fahrrad-Kurzstrecke"],
  [/^You need: Bike single ticket Berlin AB \(2 hours\)$/, "Du brauchst: Einzelfahrausweis Fahrrad Berlin AB (2 Std.)"],
  [/^Short trip: (\d+) stops, so the cheaper bike ticket is enough\.$/, "Kurzstrecke: $1 Stationen, das günstige Fahrradticket reicht."],
  [/^This ride is longer than a short trip, so you need the normal bike ticket\.$/, "Länger als eine Kurzstrecke, du brauchst das normale Fahrradticket."],
  [/^Unless your pass already includes your bike\. Board only if there’s space\.$/, "Außer dein Abo schließt das Rad schon ein. Einsteigen nur, wenn Platz ist."],
  [/^Buy in BVG app$/, "In der BVG-App kaufen"], [/^Demo route$/, "Demo-Route"],
  [/^Demo trip with example times\. Not real routing\.$/, "Demo-Fahrt mit Beispielzeiten. Keine echte Routenberechnung."],
];

function translateText(text) {
  let out = text;
  for (const [pattern, replacement] of DE) out = out.replace(pattern, replacement);
  return out;
}

function translateTree(root) {
  if (LANG !== "de") return;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  for (const node of nodes) {
    const raw = node.nodeValue;
    const trimmed = raw.trim();
    if (!trimmed) continue;
    const translated = translateText(trimmed);
    if (translated !== trimmed) node.nodeValue = raw.replace(trimmed, translated);
  }
  root.querySelectorAll?.("input[placeholder]").forEach((i) => {
    if (i.placeholder === "Address or stop") i.placeholder = "Adresse oder Haltestelle";
  });
}

function setLang(lang) {
  try { localStorage.setItem("bh-lang", lang); } catch {}
  location.reload();
}
document.querySelectorAll(".lang-pick button").forEach((b) => b.addEventListener("click", () => {
  if (b.dataset.lang !== LANG) setLang(b.dataset.lang);
  $L("start").classList.add("fade");
}));
$L("lang-toggle").textContent = LANG === "de" ? "EN" : "DE";
$L("lang-toggle").addEventListener("click", () => setLang(LANG === "de" ? "en" : "de"));
document.documentElement.lang = LANG;
document.querySelectorAll(".lang-pick button").forEach((b) => b.classList.toggle("on", b.dataset.lang === LANG));

if (LANG === "de") {
  translateTree(document.body);
  new MutationObserver((changes) => {
    for (const c of changes) {
      if (c.type === "characterData") translateTree(c.target.parentNode || document.body);
      c.addedNodes.forEach((n) => n.nodeType === 1 ? translateTree(n) : n.nodeType === 3 && translateTree(n.parentNode));
    }
  }).observe(document.body, { childList: true, subtree: true, characterData: true });
}
