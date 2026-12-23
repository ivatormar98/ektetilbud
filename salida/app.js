// Page logic for index.html and eksempel.html; data comes from the JSON block the pipeline fills in
const D = JSON.parse(document.getElementById("data").textContent);
const ICON = {"Mobil og nettbrett": "smartphone", "Rengjøring": "spray-can", "Sport og trening": "dumbbell", "Lyd": "headphones", "TV": "tv",
  "Data": "monitor", "Gaming og leker": "gamepad-2", "Kjøkken": "chef-hat", "Hvitevarer": "washing-machine", "Klær og sko": "shirt",
  "Helse og skjønnhet": "droplets", "Jul": "gift", "Annet": "package"};
const kr = n => Math.round(n).toLocaleString("nb-NO") + " kr";
// The page is rebuilt once a day (GitHub may run that hours late), so decide "ended" here with today's Oslo date
const today = new Date().toLocaleDateString("sv-SE", {timeZone: "Europe/Oslo"});  // YYYY-MM-DD
// one card per product: `more` holds its other colours and sizes, each a full deal. A colour whose offer has ended leaves the card.
D.deals = D.deals.map(d => {
  const all = [d, ...(d.more || [])];
  all.forEach(v => { if (v.until && v.until < today) v.expired = true; });
  const on = all.filter(v => !v.expired), group = on.length ? on : all;
  group.forEach(v => { v.group = group; v.model = d.model || v.name; });
  return group[0];
});
const live = D.deals.filter(d => !d.expired);
const endDate = (d, month = "long") => new Date(d.until).toLocaleDateString("nb-NO", {day: "numeric", month});
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
// the Lucide icons we use (ISC licence, lucide.dev), inlined: the whole library was a quarter of the page's weight
const ICONS = {
  "arrow-up-right": '<path d="M7 7h10v10"/><path d="M7 17 17 7"/>',
  "check": '<path d="M20 6 9 17l-5-5"/>',
  "chevron-left": '<path d="m15 18-6-6 6-6"/>',
  "chevron-right": '<path d="m9 18 6-6-6-6"/>',
  "star": '<path d="M11.525 2.295a.53.53 0 0 1 .95 0l2.31 4.679a2.123 2.123 0 0 0 1.595 1.16l5.166.756a.53.53 0 0 1 .294.904l-3.736 3.638a2.123 2.123 0 0 0-.611 1.878l.882 5.14a.53.53 0 0 1-.771.56l-4.618-2.428a2.122 2.122 0 0 0-1.973 0L6.396 21.01a.53.53 0 0 1-.77-.56l.881-5.139a2.122 2.122 0 0 0-.611-1.879L2.16 9.795a.53.53 0 0 1 .294-.906l5.165-.755a2.122 2.122 0 0 0 1.597-1.16z"/>',
  "x": '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
  "smartphone": '<rect width="14" height="20" x="5" y="2" rx="2" ry="2"/><path d="M12 18h.01"/>',
  "spray-can": '<path d="M3 3h.01"/><path d="M7 5h.01"/><path d="M11 7h.01"/><path d="M3 7h.01"/><path d="M7 9h.01"/><path d="M3 11h.01"/><rect width="4" height="4" x="15" y="5"/><path d="m19 9 2 2v10c0 .6-.4 1-1 1h-6c-.6 0-1-.4-1-1V11l2-2"/><path d="m13 14 8-2"/><path d="m13 19 8-2"/>',
  "dumbbell": '<path d="M14.4 14.4 9.6 9.6"/><path d="M18.657 21.485a2 2 0 1 1-2.829-2.828l-1.767 1.768a2 2 0 1 1-2.829-2.829l6.364-6.364a2 2 0 1 1 2.829 2.829l-1.768 1.767a2 2 0 1 1 2.828 2.829z"/><path d="m21.5 21.5-1.4-1.4"/><path d="M3.9 3.9 2.5 2.5"/><path d="M6.404 12.768a2 2 0 1 1-2.829-2.829l1.768-1.767a2 2 0 1 1-2.828-2.829l2.828-2.828a2 2 0 1 1 2.829 2.828l1.767-1.768a2 2 0 1 1 2.829 2.829z"/>',
  "headphones": '<path d="M3 14h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-7a9 9 0 0 1 18 0v7a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3"/>',
  "tv": '<rect width="20" height="15" x="2" y="7" rx="2" ry="2"/><polyline points="17 2 12 7 7 2"/>',
  "monitor": '<rect width="20" height="14" x="2" y="3" rx="2"/><line x1="8" x2="16" y1="21" y2="21"/><line x1="12" x2="12" y1="17" y2="21"/>',
  "gamepad-2": '<line x1="6" x2="10" y1="11" y2="11"/><line x1="8" x2="8" y1="9" y2="13"/><line x1="15" x2="15.01" y1="12" y2="12"/><line x1="18" x2="18.01" y1="10" y2="10"/><path d="M17.32 5H6.68a4 4 0 0 0-3.978 3.59c-.006.052-.01.101-.017.152C2.604 9.416 2 14.456 2 16a3 3 0 0 0 3 3c1 0 1.5-.5 2-1l1.414-1.414A2 2 0 0 1 9.828 16h4.344a2 2 0 0 1 1.414.586L17 18c.5.5 1 1 2 1a3 3 0 0 0 3-3c0-1.545-.604-6.584-.685-7.258-.007-.05-.011-.1-.017-.151A4 4 0 0 0 17.32 5z"/>',
  "chef-hat": '<path d="M17 21a1 1 0 0 0 1-1v-5.35c0-.457.316-.844.727-1.041a4 4 0 0 0-2.134-7.589 5 5 0 0 0-9.186 0 4 4 0 0 0-2.134 7.588c.411.198.727.585.727 1.041V20a1 1 0 0 0 1 1Z"/><path d="M6 17h12"/>',
  "washing-machine": '<path d="M3 6h3"/><path d="M17 6h.01"/><rect width="18" height="20" x="3" y="2" rx="2"/><circle cx="12" cy="13" r="5"/><path d="M12 18a2.5 2.5 0 0 0 0-5 2.5 2.5 0 0 1 0-5"/>',
  "shirt": '<path d="M20.38 3.46 16 2a4 4 0 0 1-8 0L3.62 3.46a2 2 0 0 0-1.34 2.23l.58 3.47a1 1 0 0 0 .99.84H6v10c0 1.1.9 2 2 2h8a2 2 0 0 0 2-2V10h2.15a1 1 0 0 0 .99-.84l.58-3.47a2 2 0 0 0-1.34-2.23z"/>',
  "droplets": '<path d="M7 16.3c2.2 0 4-1.83 4-4.05 0-1.16-.57-2.26-1.71-3.19S7.29 6.75 7 5.3c-.29 1.45-1.14 2.84-2.29 3.76S3 11.1 3 12.25c0 2.22 1.8 4.05 4 4.05z"/><path d="M12.56 6.6A10.97 10.97 0 0 0 14 3.02c.5 2.5 2 4.9 4 6.5s3 3.5 3 5.5a6.98 6.98 0 0 1-11.91 4.97"/>',
  "gift": '<rect x="3" y="8" width="18" height="4" rx="1"/><path d="M12 8v13"/><path d="M19 12v7a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-7"/><path d="M7.5 8a2.5 2.5 0 0 1 0-5A4.8 8 0 0 1 12 8a4.8 8 0 0 1 4.5-5 2.5 2.5 0 0 1 0 5"/>',
  "package": '<path d="M11 21.73a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73z"/><path d="M12 22V12"/><path d="m3.3 7 7.703 4.734a2 2 0 0 0 1.994 0L20.7 7"/><path d="m7.5 4.27 9 5.15"/>'};
const icon = name => {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  for (const [k, v] of Object.entries({viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true"})) s.setAttribute(k, v);
  s.innerHTML = ICONS[name] || ICONS.package; return s;
};
// "sjekket i dag": the last day we saw the price (hand-picked deals: seguimiento.py / precio.py; the rest: the day's prices)
const dayText = (iso, month = "short") => new Date(iso).toLocaleDateString("nb-NO", {day: "numeric", month});
const checkedText = d => {
  const c = d.checked || D.day, ago = Math.round((new Date(today) - new Date(c)) / 864e5);
  return ago <= 0 ? "sjekket i dag" : ago === 1 ? "sjekket i går" : `sjekket ${dayText(c)}`;
};
// labelled, never struck through: a struck price reads as the store's previous price, which this reference is not
const refText = d => `${d.editor ? "Vanlig pris" : d.forpris ? "Førpris" : "Median 90 d."} ${kr(d.ref)}`;
let cat = "Alle", sort = "t";
document.getElementById("demo").hidden = !D.demo;

document.getElementById("sub").textContent =
  new Date(D.day).toLocaleDateString("nb-NO", {day: "numeric", month: "long", year: "numeric"}) + (D.products
    ? ` · vi følger ${D.products} priser i ${D.stores.length} butikker · ${live.length} ekte tilbud` + (D.fakes.length ? ` · ${D.fakes.length} falske rabatter` : "")
    : live.length ? ` · ${live.length} ekte tilbud` : "");

// our own photos have a small copy (n.t.webp, made by fotos.py in CI); fall back to the big one where it doesn't exist (local preview)
function small(im, src) {
  if (!src.startsWith("/img/")) { im.src = src; return; }
  im.onerror = () => { im.onerror = null; im.src = src; };
  im.src = src.replace(/\.(\w+)$/, ".t.$1");
}

function media(img, category) {
  const m = el("div", "media");
  if (img) { const i = el("img"); small(i, img); i.alt = ""; i.loading = "lazy"; m.append(i); }
  else { m.classList.add("noimg"); m.append(icon(ICON[category] || "package")); }
  return m;
}

function spark(h) {
  const NS = "http://www.w3.org/2000/svg", svg = document.createElementNS(NS, "svg");
  svg.setAttribute("class", "spark"); svg.setAttribute("viewBox", "0 0 100 36"); svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("role", "img"); svg.setAttribute("aria-label", "Laveste pris de siste dagene");
  const lo = Math.min(...h), hi = Math.max(...h), y = v => 32 - (hi === lo ? 14 : (v - lo) / (hi - lo) * 28);
  const pts = h.map((v, i) => [(i / (h.length - 1) * 98 + 1).toFixed(1), y(v).toFixed(1)]);
  const area = document.createElementNS(NS, "path"); area.setAttribute("class", "area");
  area.setAttribute("d", `M${pts[0][0]} 36 L${pts.map(p => p.join(" ")).join(" L")} L${pts.at(-1)[0]} 36Z`);
  const line = document.createElementNS(NS, "polyline"); line.setAttribute("points", pts.map(p => p.join(",")).join(" "));
  const dot = document.createElementNS(NS, "circle"); dot.setAttribute("cx", pts.at(-1)[0]); dot.setAttribute("cy", pts.at(-1)[1]); dot.setAttribute("r", 2.5);
  svg.append(area, line, dot); return svg;
}

const sinceDate = d => new Date(d.since).toLocaleDateString("nb-NO", {day: "numeric", month: "short", year: "numeric"});

// Colours (photo buttons) and sizes of a product. pick(deal, selector) shows another variant; max: how many fit before "+n"
function variants(d, pick, max = Infinity) {
  const box = el("div", "vars"), colours = d.group.filter((v, i, g) => v.color && g.findIndex(w => w.color === v.color) === i);
  const row = (label, items) => {
    const r = el("div", "var-row"); r.setAttribute("role", "group"); r.setAttribute("aria-label", label);
    const at = items.findIndex(x => x.getAttribute("aria-pressed") === "true");
    if (at >= max) items.splice(max - 1, 0, ...items.splice(at, 1));  // the chosen one is never behind "+n"
    r.append(...items.slice(0, max)); if (items.length > max) r.append(el("span", "var-more", `+${items.length - max}`));
    box.append(el("div", "var-label", label), r);
  };
  if (colours.length > 1) row(`${colours.length} farger · ${d.color}`, colours.map(v => {
    const b = el("button", "sw", v.img ? null : v.color); b.type = "button"; b.title = v.color;
    b.setAttribute("aria-label", v.color); b.setAttribute("aria-pressed", v.color === d.color);
    if (v.img) { const i = el("img"); small(i, v.img); i.alt = ""; i.loading = "lazy"; b.append(i); }
    b.onclick = () => pick(v, ".sw"); return b;
  }));
  // sizes on the same product page are plain text; sizes the shop sells as separate products switch the deal
  const sizes = d.group.filter(v => v.color === d.color).flatMap(v => (v.sizes || []).map(s => [s, v]))
    .filter(([s, v], i, all) => v === d || !all.some(([t, w], j) => t === s && (w === d || j < i))), split = sizes.some(([, v]) => v !== d);
  if (split) sizes.sort((a, b) => a[0].localeCompare(b[0], "nb", {numeric: true}));
  if (split || (sizes.length && !d.name.endsWith(sizes[0][0]))) row(split ? "Størrelser" : "Størrelser til denne prisen", sizes.map(([s, v]) => {
    const n = el(split ? "button" : "span", "sz", s.replace(/(\S)\(/, "$1 ("));
    if (split) { n.type = "button"; n.setAttribute("aria-pressed", v === d); n.onclick = () => pick(v, ".sz"); }
    return n;
  }));
  return box.children.length ? [box] : [];
}

function card(d) {
  const c = el("article", d.expired ? "card expired" : "card"), m = media(d.img, d.cat);
  // ended: one pill in the tag's place; the grey look alone would carry the state by colour only
  m.append(d.expired ? el("span", "ended", `Utløpt ${endDate(d, "short")}`) : el("span", "tag", `−${d.real} %`));
  const b = el("div", "body"), pr = el("div", "prices");
  pr.append(el("span", "price", d.expired ? `Var ${kr(d.price)}` : kr(d.price)), el("span", "was", refText(d)));
  b.append(el("span", "cat", d.cat), el("div", "name", !d.color || d.group.some(v => v.color !== d.color) ? d.model : d.name), pr, el("div", "where", (d.editor
    ? `Hos ${d.store}`
    : `Billigst hos ${d.store} · ${d.stores.length} ${d.stores.length === 1 ? "butikk" : "butikker"}`) + (d.expired ? "" : ` · ${checkedText(d)}`)));
  if (!d.expired) b.append(...variants(d, (v, sel) => { const n = card(v); c.replaceWith(n); n.querySelector(`${sel}[aria-pressed=true]`)?.focus(); }, 5));
  const r = d.rating;  // level A: our score out of 10; level B: the buyers' stars out of 5
  if (r?.score != null) b.append(el("div", "rate", `Ektetilbud-score ${n1(r.score)}/10`));
  else if (r?.buyers) { const s = el("div", "rate"); s.append(icon("star"), `${n1(r.buyers.stars)}/5 · ${r.buyers.n.toLocaleString("nb-NO")} omtaler`); b.append(s); }
  // the deal rule guarantees today's price is the store's 30-day low, so say it as a check instead of repeating the price
  if (d.expired) {}  // the pill already says when it ended, and "lowest in 30 days" no longer holds
  else {
    // "since": today's price is the lowest in our whole log (≥ 30 days of it), a stronger claim than the 30-day rule
    const p = el("div", "proof"); p.append(icon("check"), d.since ? `Laveste pris siden ${sinceDate(d)}` : "Laveste pris på 30 dager");
    if (d.editor) b.append(p);
    else b.append(...(d.since ? [p] : []), spark(d.hist), el("div", "stores", d.stores.map(([s, p]) => `${s} ${kr(p)}`).join(" · ")));
  }
  // red means "fake"; hand-picked deals carry no førpris proof, so their store claim stays neutral
  if (!d.expired && d.claimed != null && Math.abs(d.claimed - d.real) >= 5) b.append(el("div", d.editor ? "stores" : "warn", `Butikken sier −${d.claimed} %, vi regner −${d.real} %`));
  // a real link to /tilbud/<slug> so search engines find the deal pages; a plain click still opens the sheet
  const o = el(D.demo ? "button" : "a", "go open", "Se prissjekk");
  if (D.demo) o.type = "button"; else o.href = `/tilbud/${slug(d)}`;
  o.setAttribute("aria-label", `Se prissjekk: ${d.name}`);
  o.onclick = e => { if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return; e.preventDefault(); openDeal(d); };
  o.append(icon("chevron-right")); b.append(o);
  c.append(m, b); return c;
}

// Deal sheet: native modal <dialog>; the browser handles focus, Esc and returning focus to the card.
const sheet = document.getElementById("ficha");
const slug = d => `${d.name}-${d.store}`.toLowerCase().replace(/æ/g, "ae").replace(/ø/g, "o").replace(/å/g, "a")
  .normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 90);

// Photo carousel: native scroll snap; the buttons and dots only steer the track (finite: a product has a handful of photos)
function gallery(d) {
  const imgs = d.imgs?.length ? d.imgs : d.img ? [d.img] : [];
  const g = el("section", "gal");
  if (!imgs.length) { const m = media("", d.cat); m.classList.add("big"); g.append(m); return g; }
  g.setAttribute("aria-roledescription", "karusell"); g.setAttribute("aria-label", `Bilder av ${d.name}`);
  const track = el("div", "gal-track"); track.tabIndex = 0; track.setAttribute("role", "group"); track.setAttribute("aria-label", "Bilder");
  imgs.forEach((src, i) => {
    const sl = el("div", "gal-slide"), im = el("img");
    sl.setAttribute("role", "group"); sl.setAttribute("aria-roledescription", "bilde"); sl.setAttribute("aria-label", `${i + 1} av ${imgs.length}`);
    // no lazy: in a horizontal scroller the later slides only start loading when reached, so they flash empty
    im.src = src; im.alt = i ? "" : d.name; im.decoding = "async"; if (i) im.fetchPriority = "low";
    sl.append(im); track.append(sl);
  });
  const stage = el("div", "gal-stage"); stage.append(track);
  if (imgs.length < 2) { g.append(stage); return g; }
  const prev = el("button", "gal-btn prev"), next = el("button", "gal-btn next"), count = el("span", "gal-count"), thumbs = el("div", "gal-thumbs"), status = el("p", "vh");
  prev.type = next.type = "button"; prev.setAttribute("aria-label", "Forrige bilde"); next.setAttribute("aria-label", "Neste bilde");
  prev.append(icon("chevron-left")); next.append(icon("chevron-right")); count.setAttribute("aria-hidden", "true");
  thumbs.setAttribute("role", "group"); thumbs.setAttribute("aria-label", "Velg bilde"); status.setAttribute("role", "status"); status.setAttribute("aria-live", "polite");
  const marks = imgs.map((src, i) => {
    const m = el("button"), t = el("img"); m.type = "button"; m.setAttribute("aria-label", `Bilde ${i + 1} av ${imgs.length}`); m.onclick = () => go(i);
    small(t, src); t.alt = ""; t.loading = "lazy"; t.decoding = "async"; m.append(t); return m;
  });
  thumbs.append(...marks);
  let pending = null, settled = 0, frame = 0;
  const at = () => Math.round(track.scrollLeft / track.clientWidth);
  const mark = i => { marks.forEach((m, j) => m.setAttribute("aria-current", String(i === j))); count.textContent = `${i + 1} / ${imgs.length}`; };
  const go = i => { pending = Math.max(0, Math.min(imgs.length - 1, i)); mark(pending); track.scrollTo({left: pending * track.clientWidth}); };
  prev.onclick = () => go((pending ?? at()) - 1); next.onclick = () => go((pending ?? at()) + 1);
  const settle = () => {
    pending = null; const i = at(); mark(i);
    const focused = document.activeElement;
    prev.disabled = i === 0; next.disabled = i === imgs.length - 1;
    if (focused === prev && prev.disabled) next.focus(); else if (focused === next && next.disabled) prev.focus();  // don't drop focus
    if (i !== settled) { settled = i; status.textContent = `Bilde ${i + 1} av ${imgs.length}`; }
  };
  track.addEventListener("scroll", () => {
    if (pending !== null || frame) return;
    frame = requestAnimationFrame(() => { frame = 0; mark(at()); });
  }, {passive: true});
  if ("onscrollend" in window) track.addEventListener("scrollend", settle);
  else { let t; track.addEventListener("scroll", () => { clearTimeout(t); t = setTimeout(settle, 120); }, {passive: true}); }
  g.addEventListener("keydown", e => {  // arrow keys anywhere in the carousel, Home/End jump to the ends
    const to = {ArrowLeft: (pending ?? at()) - 1, ArrowRight: (pending ?? at()) + 1, Home: 0, End: imgs.length - 1}[e.key];
    if (to === undefined) return;
    e.preventDefault(); go(to);
    if (e.target.closest(".gal-thumbs")) marks[pending].focus();  // roving focus follows the selected thumbnail
  });
  mark(0); prev.disabled = true;
  stage.append(prev, next, count); g.append(stage, thumbs, status); return g;
}

// Price chart: step line of the daily lowest price (feeds: precios.db; hand-picked: our own precios_vistos.csv log), up to a year
const RANGES = [["1 mnd", 30], ["3 mnd", 91], ["6 mnd", 182], ["1 år", 365]], DAY = 864e5;
const shortDate = t => new Date(t).toLocaleDateString("nb-NO", {day: "numeric", month: "short"});
function priceChart(d, low) {
  const pts = (d.series || []).map(([day, v]) => [Date.parse(day), v]);
  const end = pts.length ? pts.at(-1)[0] : Date.now(), span = pts.length ? (end - pts[0][0]) / DAY : 0;
  const refs = d.editor ? [["Vanlig pris", d.ref], ["Laveste 30 dager", low]] : d.forpris ? [["Førpris (laveste 30 dager)", d.ref]] : [["Median 90 dager", d.ref]];
  const box = el("section", "f-sec"), head = el("div", "ch-head"), tabs = el("div", "ch-tabs");
  tabs.setAttribute("role", "group"); tabs.setAttribute("aria-label", "Periode");
  head.append(el("h2", null, "Prisutvikling"), tabs);
  const NS = "http://www.w3.org/2000/svg", W = 360, H = 160, L = 50, R = 6, T = 14, B = 20;  // small viewBox so text stays legible when scaled
  const svg = document.createElementNS(NS, "svg"), wrap = el("div", "ch-wrap"), tip = el("div", "ch-tip");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("class", "ch"); svg.setAttribute("role", "img"); tip.hidden = true;
  const mk = (tag, attrs) => { const n = document.createElementNS(NS, tag); for (const k in attrs) n.setAttribute(k, attrs[k]); return n; };
  let view = [], x, y, from;
  const draw = days => {
    tabs.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(+b.value === days)));
    from = end - days * DAY; const before = pts.filter(p => p[0] < from).at(-1);
    view = [...(before ? [[from, before[1]]] : []), ...pts.filter(p => p[0] >= from)];  // carry the last earlier price to the left edge
    const vals = [...view.map(p => p[1]), ...refs.map(r => r[1])], pad = (Math.max(...vals) - Math.min(...vals) || Math.max(...vals) * .1) * .15;
    const lo = Math.min(...vals) - pad, hi = Math.max(...vals) + pad;
    x = t => L + (t - from) / (end - from) * (W - L - R); y = v => T + (hi - v) / (hi - lo) * (H - T - B);
    svg.replaceChildren();
    [hi - pad, (hi + lo) / 2, lo + pad].forEach(v => {
      svg.append(mk("line", {class: "grid", x1: L, x2: W - R, y1: y(v), y2: y(v)}));
      const t = mk("text", {x: L - 6, y: y(v) + 4, "text-anchor": "end"}); t.textContent = kr(v); svg.append(t);
    });
    refs.forEach(([, v], i) => svg.append(mk("line", {class: `ref r${i}`, x1: L, x2: W - R, y1: y(v), y2: y(v)})));  // named in the key below the chart: labels on the lines collide with the price
    if (view.length > 1) {
      const line = view.map((p, i) => i ? `H${x(p[0]).toFixed(1)}V${y(p[1]).toFixed(1)}` : `M${x(p[0]).toFixed(1)} ${y(p[1]).toFixed(1)}`).join("");
      svg.append(mk("path", {class: "ar", d: `${line}H${x(end)}V${H - B}H${x(view[0][0])}Z`}), mk("path", {class: "ln", d: `${line}H${x(end)}`}));
    }
    const last = view.at(-1);
    if (last) svg.append(mk("circle", {class: "now", cx: x(end), cy: y(last[1]), r: 5}));
    [[L, "start", shortDate(from)], [W - R, "end", "I dag"]].forEach(([tx, an, s]) => {
      const t = mk("text", {x: tx, y: H - 5, "text-anchor": an}); t.textContent = s; svg.append(t);
    });
    const vs = view.map(p => p[1]);
    svg.setAttribute("aria-label", vs.length ? `Laveste pris siden ${shortDate(from)}: ${kr(Math.min(...vs))} til ${kr(Math.max(...vs))}. Nå ${kr(last[1])}.` : "Ingen priser ennå");
  };
  RANGES.forEach(([label, days], i) => {
    const b = el("button", null, label); b.type = "button"; b.value = days;
    b.disabled = i > 0 && span <= RANGES[i - 1][1];  // only offer a range that shows more than the shorter one
    b.onclick = () => draw(days); tabs.append(b);
  });
  svg.addEventListener("pointermove", e => {  // crosshair + price of that day
    if (view.length < 1) return;
    const r = svg.getBoundingClientRect(), sx = (e.clientX - r.left) / r.width * W;
    const t = from + (sx - L) / (W - L - R) * (end - from);  // same mapping as x(): the axis starts at `from`, not at the first price
    if (sx < L || sx > W - R || t < view[0][0]) { tip.hidden = true; svg.querySelector(".xh")?.remove(); return; }  // no price logged yet there
    const p = view.filter(q => q[0] <= t).at(-1);
    let xh = svg.querySelector(".xh"); if (!xh) { xh = mk("line", {class: "xh", y1: T, y2: H - B}); svg.append(xh); }
    xh.setAttribute("x1", sx); xh.setAttribute("x2", sx);
    tip.hidden = false; tip.textContent = `${shortDate(t)}: ${kr(p[1])}`; tip.style.left = `${sx / W * 100}%`;
  });
  svg.addEventListener("pointerleave", () => { tip.hidden = true; svg.querySelector(".xh")?.remove(); });
  const key = el("p", "ch-key");
  refs.forEach(([k, v], i) => { const it = el("span"); it.append(el("i", `r${i}`), `${k} ${kr(v)}`); key.append(it); });
  wrap.append(svg, tip); box.append(head, wrap, key);
  if (pts.length < 2) box.append(el("p", "ch-note", `Vi har logget prisen siden ${shortDate(end)} – linjen fylles ut for hver ny sjekk.`));
  draw((RANGES.find(([, days]) => days >= span) || RANGES.at(-1))[1]);
  return box;
}

const n1 = x => x.toLocaleString("nb-NO", {minimumFractionDigits: 1, maximumFractionDigits: 1});

// Round dial under the photos: level A shows the Ektetilbud-score out of 10, level B the buyers' stars out of 5
function scoreDial(r) {
  const full = r.score != null, val = full ? r.score : r.buyers.stars, max = full ? 10 : 5;
  const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg"), C = 2 * Math.PI * 34;
  svg.setAttribute("viewBox", "0 0 80 80"); svg.setAttribute("aria-hidden", "true");
  for (const [cls, len] of [["track", C], ["arc", C * val / max]]) {
    const c = document.createElementNS(ns, "circle");
    Object.entries({cx: 40, cy: 40, r: 34, class: cls, "stroke-dasharray": `${len} ${C}`}).forEach(([k, v]) => c.setAttribute(k, v));
    svg.append(c);
  }
  const ring = el("div", "dial"), num = el("span", "dial-num", n1(val));
  num.append(el("small", null, `/${max}`)); ring.append(svg, num);
  const logo = el("span", "logo"); logo.append(el("span", "mini"), "Ektetilbud");
  ring.setAttribute("role", "img");
  ring.setAttribute("aria-label", full ? `Ektetilbud-score ${n1(val)} av 10` : `Kjøpernes vurdering ${n1(val)} av 5`);
  const side = el("div", "dial-side"), label = el("p", null, full ? "Ektetilbud-score" : "Kjøpernes vurdering · ");
  if (!full) label.append(link(`${r.buyers.n.toLocaleString("nb-NO")} omtaler hos ${r.buyers.src}`, r.buyers.url));
  side.append(logo, label);
  const box = el("div", "f-dial"); box.append(ring, side);
  return box;
}

const link = (text, url) => { if (!url) return text; const a = el("a", null, text); a.href = url; a.target = "_blank"; a.rel = "noopener"; return a; };

// Sources behind the dial: level A lists the tests and buyers; level B only needs the § 8 notice, the dial already shows the stars
function ratingBox(r) {
  const box = el("div", "f-score"), parts = el("p", "sc-parts"), top = el("p", "sc-top");
  const how = el("a", "sc-how", "Slik regner vi"); how.href = "/om#score";
  if (r.score == null) {
    const p = el("p", "f-how", "Omtalene er fra butikken. Vi kontrollerer ikke om de er ekte. ");  // markedsføringsloven § 8
    p.append(how); box.append(p);
    return box;
  }
  box.append(top);
  top.append("Hva testerne og kjøperne mener");
  parts.append(`Tester ${n1(r.expert)} (`);
  r.tests.forEach(([src, s, url], i) => parts.append(i ? ", " : "", link(`${src} ${s.replace(".", ",")}`, url)));
  parts.append(")");
  if (r.buyers) {
    const b = r.buyers;
    parts.append(" · ", `Kjøpere ${n1(b.stars)}/5 (`, link(`${b.n.toLocaleString("nb-NO")} omtaler hos ${b.src}`, b.url), ")");
  }
  top.append(how); box.append(parts);
  // markedsføringsloven § 8: say whether we check that reviews come from real buyers
  if (r.buyers) box.append(el("p", "f-how", "Omtalene er fra butikken. Vi kontrollerer ikke om de er ekte."));
  return box;
}

function openDeal(d) {
  const info = el("div", "f-info");
  const h = el("h2", null, d.name); h.id = "f-name";
  const head = el("div"); head.append(h, el("p", "f-meta", `${d.cat} · ${d.editor ? `Hos ${d.store}` : `Billigst hos ${d.store}`}`));
  const pr = el("div", "f-price"); pr.append(el("span", "price", kr(d.price)), el("span", "was", refText(d)), el("span", "tag inline", `−${d.real} %`));
  const low = d.editor ? d.low : Math.min(...d.hist.slice(-31));
  let desc = d.expired
    ? `Tilbudet gikk ut ${endDate(d)}. Da kostet det ${kr(d.price)}, ${d.real} % under vanlig pris på ${kr(d.ref)}. Prisen kan ha endret seg siden.`
    : d.editor
    ? `Vanligvis ${kr(d.ref)}. Nå ${d.real} % billigere${d.price <= low ? ", og den laveste prisen i butikken de siste 30 dagene" : ""}.`
    : d.forpris
    ? `Butikkens førpris er ${kr(d.ref)}: den laveste prisen de siste 30 dagene før kampanjen, som butikken må oppgi etter loven. Nå ${d.real} % lavere.`
    : `Medianprisen de siste 90 dagene er ${kr(d.ref)}. Nå ${d.real} % lavere, og den laveste prisen den siste måneden.`;
  const off = d.claimed != null && Math.abs(d.claimed - d.real) >= 5;
  if (off && !d.expired) desc += ` Butikken oppgir −${d.claimed} %, men regnet mot vanlig pris er rabatten ${d.real} %.`;
  const swap = sheet.open;  // another colour picked inside the open sheet
  info.append(head, pr, ...(d.expired ? [] : variants(d, (v, sel) => { openDeal(v); sheet.querySelector(`${sel}[aria-pressed=true]`)?.focus(); })), el("p", "f-desc", desc));
  // a deal kept alive past its planned end: the editor's note (often "gjelder t.o.m. ...") no longer holds
  const outlived = d.editor && !d.expired && d.planned && d.planned < today;
  const note = outlived ? `Tilbudet skulle vare til ${dayText(d.planned, "long")}, men prisen holder fortsatt. Vi sjekker den hver dag.` : d.note;
  if (note) { const n = el("p", "f-note"); n.append(el("b", null, "Redaksjonen: "), note); info.append(n); }
  if (d.rating) info.append(ratingBox(d.rating));
  const hs = priceChart(d, low);
  if (d.since && !d.expired) { const p = el("p", "proof"); p.append(icon("check"), `Laveste pris vi har sett siden ${sinceDate(d)}`); hs.append(p); }
  if (!d.editor && d.stores.length > 1) {
    const st = el("dl", "f-stores"); d.stores.forEach(([s, p]) => st.append(el("dt", null, s), el("dd", null, kr(p)))); hs.append(st);
  }
  info.append(hs, el("p", "f-how", d.editor
    ? `Valgt for hånd: minst 10 % under vanlig pris og ikke over butikkens laveste pris de siste 30 dagene. Vi sjekker prisen hver dag og fjerner tilbudet når den går opp eller varen blir utsolgt. Sist ${checkedText(d)}.`
    : d.forpris
    ? "Sjekket mot butikkens førpris (prisopplysningsforskriften § 9a): minst 10 % under, og ingen lavere pris hos oss før kampanjen. Vi sjekker prisen hver dag og fjerner tilbudet når det er over."
    : "Beregnet fra daglige priser: minst 10 % under medianen de siste 90 dagene og den laveste prisen den siste måneden."));
  const act = el("div", "f-act"), ad = d.editor ? d.aff : d.aff !== false;  // affiliate-feed links are ads; links straight to the shop (prisvakt) aren't
  if (D.demo) act.append(el("span", "go", "Eksempel – ingen lenke"));
  else {
    const a = el("a", "go primary", `Gå til ${d.store}`); a.href = d.url; a.target = "_blank"; a.rel = ad ? "sponsored noopener" : "noopener";
    // one GoatCounter event per click to the shop (left or middle button): "klikk/<deal>" in the dashboard
    a.onclick = a.onauxclick = e => { if (e.button < 2) window.goatcounter?.count?.({path: `klikk/${slug(d)}`, title: `${d.store}: ${d.name}`, event: true}); };
    a.append(icon("arrow-up-right")); act.append(a);
  }
  const url = D.demo ? `${location.origin}${location.pathname}#${slug(d)}` : `${location.origin}/tilbud/${slug(d)}`, sh = el("button", "go share", "Del"); sh.type = "button";
  sh.onclick = async () => {
    try { if (navigator.share) await navigator.share({title: d.name, url}); else { await navigator.clipboard.writeText(url); sh.textContent = "Lenke kopiert"; } }
    catch { /* the user closed the share sheet */ }
  };
  act.append(sh); info.append(act);
  if (ad && !D.demo) info.append(el("p", "ad", "Reklamelenke"));
  const left = el("div", "f-left"); left.append(gallery(d));
  if (d.rating) left.append(scoreDial(d.rating));
  document.getElementById("f-body").replaceChildren(left, info);
  if (swap) { history.replaceState(history.state, "", `#${slug(d)}`); return; }  // same history entry: back still closes the sheet
  sheet.showModal();
  // focus the main action without scrolling to it (on a phone it sits at the bottom, below the photos)
  (act.querySelector("a") || sheet.querySelector(".x")).focus({preventScroll: true}); sheet.scrollTop = 0;
  // shareable link that opens this sheet; its own history entry so the phone's back gesture closes the sheet instead of leaving the site
  if (location.hash === `#${slug(d)}`) history.replaceState(null, "", location.hash);  // arrived by a shared link: back may leave
  else history.pushState({sheet: 1}, "", `#${slug(d)}`);
}
sheet.addEventListener("close", () => {
  if (history.state?.sheet) history.back();  // closed by ×, Esc or tapping outside: drop the entry we added
  else history.replaceState(null, "", location.pathname + location.search);
});
addEventListener("popstate", () => { if (sheet.open) sheet.close(); });  // back pressed while the sheet is open
if (!("closedBy" in HTMLDialogElement.prototype)) {  // Safari: light dismiss without closedby
  const outside = e => { const r = sheet.getBoundingClientRect(); return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom; };
  let down = false;
  sheet.addEventListener("pointerdown", e => { down = outside(e); });
  sheet.addEventListener("pointerup", e => { if (down && outside(e)) sheet.close(); });
}

function render() {
  const g = document.getElementById("grid"), ge = document.getElementById("grid-ended"); g.replaceChildren(); ge.replaceChildren();
  const list = D.deals.filter(d => cat === "Alle" || d.cat === cat)
    .sort((a, b) => sort === "price" ? a.price - b.price : b[sort] - a[sort]);
  list.forEach(d => (d.expired ? ge : g).append(card(d)));  // ended deals get their own block below the live ones
  document.getElementById("ended").hidden = !ge.children.length;
  const none = !g.children.length;
  if (none && (D.products || live.length)) g.append(el("p", null, "Ingen ekte tilbud i denne kategorien i dag."));
  else if (none) {
    const p = el("p", null, "Vi har nettopp startet og samler priser fra nettbutikkene hver dag. De første ekte tilbudene dukker opp her så snart vi har nok prishistorikk. ");
    const a = el("a", null, "Se et eksempel på hvordan siden vil se ut"); a.href = "/eksempel";
    p.append(a, "."); g.append(p);
  }
}

const bar = document.getElementById("bar");
["Alle", ...new Set(D.deals.map(d => d.cat))].forEach(c => {
  const b = el("button", "chip", c); b.setAttribute("aria-pressed", c === cat);
  b.onclick = () => { cat = c; bar.querySelectorAll(".chip").forEach(x => x.setAttribute("aria-pressed", x === b)); render(); };
  bar.append(b);
});
const s = el("select"); s.setAttribute("aria-label", "Sorter");
[["t", "Anbefalt"], ["real", "Størst ekte rabatt"], ["price", "Lavest pris"]].forEach(([v, t]) => { const o = el("option", null, t); o.value = v; s.append(o); });
s.onchange = () => { sort = s.value; render(); };
bar.append(s);
bar.hidden = !D.deals.length;  // no filters to show before the first deals

const fb = document.getElementById("fakes");
D.fakes.forEach(f => {
  const tr = el("tr"), ti = el("td"), tp = el("td"), real = el("td");
  ti.append(media(f.img, f.cat));
  tp.append(el("div", null, f.name), el("div", "mute", `Nå ${kr(f.price)}`));
  real.append(el("div", "num", f.real > 0 ? `−${f.real} %` : f.real === 0 ? "0 %" : `+${-f.real} %, dyrere`),
              el("div", "mute", `Laveste pris var ${kr(f.low)}`));
  const claim = el("td"); claim.append(el("div", "claim", `−${f.claimed} %`), el("div", "mute", `Før ${kr(f.old)}`));
  tr.append(ti, tp, el("td", null, f.store), claim, real);
  fb.append(tr);
});
if (!D.fakes.length) {  // an empty table reads as broken; say why it is empty and show what one looks like
  const p = el("p", "fk-none", "Ingen falske rabatter blant prisene vi følger i dag. For å avsløre en må vi ha sett prisen de 30 dagene før salget, så listen fylles etter hvert som historikken vokser. ");
  const a = el("a", null, "Se et eksempel"); a.href = "/eksempel"; p.append(a, ".");
  fb.closest(".tbl").replaceWith(p);
}
render();
const linked = D.deals.flatMap(d => d.group).find(d => slug(d) === decodeURIComponent(location.hash.slice(1)));
if (linked) openDeal(linked);
