// Shared helpers: safe templates, API calls, formatting and small components.

// html`` escapes every value; nested html`` results are inserted as they are.
class Safe { constructor(s) { this.s = s; } }
const esc = (v) => String(v).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
export const put = (v) => Array.isArray(v) ? v.map(put).join("")
  : v instanceof Safe ? v.s : v == null || v === false ? "" : esc(v);
export const html = (parts, ...values) =>
  new Safe(parts.reduce((out, part, i) => out + put(values[i - 1]) + part));

export const $ = (selector) => document.querySelector(selector);
export const state = { me: null, tracks: {}, status: { seasons: [], latest: [], hidden: null, updated: null, problems: 0, media: { drivers: {}, circuits: {}, scenes: {}, credits: "" } } };

// The spoiler shield ("seen", the last race the fan knows about) and the time machine
// ("asOf") live in this browser. The server then leaves out everything later.
export function remember(name, value) {
  if (value) localStorage.setItem(name, value); else localStorage.removeItem(name);
}
export const asOf = () => localStorage.getItem("asOf");
export const hiddenFrom = (season, round) => {
  const h = state.status.hidden;
  return Boolean(h) && (season > h.season || (season === h.season && round >= h.round));
};
const hiding = () => Object.fromEntries([["X-As-Of", asOf()], ["X-Seen", localStorage.getItem("seen")]].filter((h) => h[1]));

export async function api(path, method = "GET", body) {
  let response;
  try {
    response = await fetch(`/api/${path}`, {
      method, headers: body ? { "Content-Type": "application/json" } : method === "GET" ? hiding() : {},
      body: body && JSON.stringify(body),
    });
  } catch {
    throw new Error("Could not reach the server. Check your connection and try again.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(data.error || "Something went wrong. Try again.");
    error.status = response.status;
    throw error;
  }
  return data;
}

// --------------------------------------------------------------- formatting
export const TEAM = {
  mercedes: "#00c2ab", ferrari: "#e2002b", mclaren: "#ff8000", red_bull: "#3266c4",
  rb: "#6d92ff", alphatauri: "#4a6b8f", alpine: "#ff6fb5", aston_martin: "#1f8a6d",
  williams: "#3f8efc", haas: "#a3a8ad", audi: "#c0392b", sauber: "#38c942",
  alfa: "#a5313f", cadillac: "#b59a57",
};
export const teamStyle = (id) => `--team:${TEAM[id] || "var(--muted)"}`;
export const full = (d) => `${d.first} ${d.last}`.trim();
export const pct = (p) => p < 0.005 ? "<1%" : p >= 0.995 ? ">99%" : `${Math.round(p * 100)}%`;
const share = (p) => `${Math.round(p * 100)}%`;
export const points = (n) => Number(n).toLocaleString();
export const plural = (n, word) => `${points(n)} ${word}${n === 1 ? "" : "s"}`;
export const day = (iso, options) => new Date(iso).toLocaleDateString(undefined,
  options || { day: "numeric", month: "short", year: "numeric" });
export const raceIso = (race) => race.time ? race.start : `${race.date}T12:00:00`;
export const when = (race) => race.time
  ? new Date(race.start).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short" })
  : day(raceIso(race));
export const OUTCOME = { R: "Retired", D: "Disqualified", W: "Did not start", N: "Not classified", E: "Excluded", F: "Did not qualify" };
export const SHORT = { R: "DNF", D: "DSQ", W: "DNS", N: "NC", E: "EX", F: "DNQ" };
export const finish = (r) => SHORT[r.position_text] || `P${r.position}`;

export function until(iso) {
  const minutes = Math.round((new Date(iso) - Date.now()) / 60000);
  if (minutes <= 0) return "Race started";
  const days = Math.floor(minutes / 1440), hours = Math.floor(minutes / 60) % 24;
  return days ? `Starts in ${plural(days, "day")}, ${plural(hours, "hour")}`
    : hours ? `Starts in ${plural(hours, "hour")}, ${minutes % 60} min` : `Starts in ${minutes} min`;
}

// --------------------------------------------------------------- components
export const arrow = html`<svg class="go" viewBox="0 0 18 12" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M0 6h16M11 1l5 5-5 5"/></svg>`;
export const joinActions = html`<div class="actions"><a class="btn primary" href="/signup">Sign up${arrow}</a><a class="btn" href="/login">Log in</a></div>`;

// The driver's photo from the media folder, or their race number.
export const face = (d, digits = true) => {
  const photo = state.status.media.drivers[d.id];
  return photo ? html`<img class="face" src="${photo}" alt="" loading="lazy" draggable="false">`
    : digits && d.number ? html`<span class="digits" aria-hidden="true">${d.number}</span>` : "";
};
// The same photo as a small round portrait, for lists and for the cars in a replay.
export const avatar = (d) => {
  const photo = state.status.media.drivers[d.id];
  return html`<span class="avatar" aria-hidden="true">${photo ? html`<img src="${photo}" alt="" loading="lazy" draggable="false">` : d.number || d.code || ""}</span>`;
};
export const media = (src, cls = "") => /\.(mp4|webm)$/i.test(src)
  ? html`<video class="${cls}" src="${src}" autoplay muted loop playsinline></video>`
  : html`<img class="${cls}" src="${src}" alt="">`;

// Track outline. kind: "draw" traces it once, "loop" sends a light around it.
export const trackMap = (id, kind = "", extra = "") => {
  const t = state.tracks[id];
  return t ? html`<svg class="map ${kind}" viewBox="-5 -5 ${t.w + 10} ${t.h + 10}" aria-hidden="true"><path class="road" d="${t.d}"/>${kind !== "" && html`<path class="lap" d="${t.d}" pathLength="1"/>`}${extra}</svg>` : "";
};
export const driver = (d, sub = true) => html`<div class="driver" style="${teamStyle(d.team_id)}">${avatar(d)}<span>
  <a href="/driver/${d.id}"><span class="first">${d.first} </span>${d.last}</a>${sub && d.team ? html`<small>${d.team}</small>` : ""}</span></div>`;
const team = (t) => html`<div class="driver" style="${teamStyle(t.team_id)}"><span><strong>${t.team}</strong></span></div>`;
const bar = (p) => html`<div class="chance"><span><i style="width:${Math.max(p * 100, 0.5).toFixed(1)}%"></i></span><span>${pct(p)}</span></div>`;
export const mine = (id) => state.me?.follows.includes(id) ? "mine" : "";
export const tag = (hit, yes, no) => html`<span class="tag ${hit ? "good" : ""}">${hit ? yes : no}</span>`;
export const current = (on) => on ? html`aria-current="page"` : "";

export const followButton = (id) => {
  const on = Boolean(state.me?.follows.includes(id));
  return html`<button class="btn slim" data-act="follow" data-id="${id}" aria-pressed="${on}">${on ? "Following" : "Follow"}</button>`;
};

export const seasonPicker = (base, season, list = state.status.seasons) => html`<label class="inline">Season
  <select data-nav="${base}">${list.map((s) => html`<option ${s === season ? "selected" : ""}>${s}</option>`)}</select></label>`;

export const head = (title, text, side) => html`<div class="head"><div><h1>${title}</h1>${text ? html`<p class="muted">${text}</p>` : ""}</div>${side || ""}</div>`;

export const podium = (rows) => html`<ol class="podium">${rows.map(([d, note], i) => html`<li><strong class="num">${i + 1}</strong>
  <div class="driver" style="${teamStyle(d.team_id)}"><span><a href="/driver/${d.id}">${full(d)}</a><small>${note}</small></span></div></li>`)}</ol>`;

export function predictionTable(list, { results, limit, compact } = {}) {
  const done = results?.length ? Object.fromEntries(results.map((r) => [r.driver_id, r])) : null;
  const showGrid = list.some((d) => d.grid != null);
  return html`<div class="panel scroll ${compact ? "compact" : ""}"><table class="chances">
    <thead><tr><th>Place</th><th>Driver</th>${showGrid && html`<th class="r ${done && "wide"}">Grid</th>`}
      <th class="r">Win</th><th class="r">Podium</th>${done && html`<th class="r">Finished</th>`}</tr></thead>
    <tbody>${list.slice(0, limit).map((d) => html`<tr class="${mine(d.driver.id)}">
      <td class="place">${d.predicted}</td><td>${driver(d.driver, !compact)}</td>
      ${showGrid && html`<td class="r ${done && "wide"}">${d.grid || "Pit"}</td>`}
      <td>${bar(d.win)}</td><td>${bar(d.podium)}</td>
      ${done && html`<td class="r">${finish(done[d.driver.id])}</td>`}</tr>`)}</tbody></table></div>`;
}

export function comparison(summary) {
  if (!summary) return "";
  const { model, grid } = summary;
  return html`<div class="panel scroll"><table>
    <thead><tr><th>Measure</th><th class="r">Our model</th><th class="r">Starting order</th></tr></thead><tbody>
    <tr><td>Winner picked correctly</td><td class="r">${share(model.winner)}</td><td class="r">${share(grid.winner)}</td></tr>
    <tr><td>Podium drivers found</td><td class="r">${share(model.podium)}</td><td class="r">${share(grid.podium)}</td></tr>
    <tr><td>Average miss per driver, in places</td><td class="r">${model.error.toFixed(2)}</td><td class="r">${grid.error.toFixed(2)}</td></tr>
    </tbody></table></div>`;
}

export function standingsTable(rows, kind, compact) {
  const lead = rows[0]?.points;
  return html`<div class="panel scroll"><table><thead><tr><th>Place</th><th>${kind === "driver" ? "Driver" : "Team"}</th><th class="r">Wins</th><th class="r">Points</th>${!compact && html`<th class="r">Behind</th>`}</tr></thead>
    <tbody>${rows.map((r, i) => html`<tr class="${mine(r.entity_id)}"><td class="place">${r.position ?? "–"}</td><td>${kind === "driver" ? driver(r.driver) : team(r)}</td><td class="r">${r.wins}</td><td class="r"><strong>${points(r.points)}</strong></td>${!compact && html`<td class="r muted">${i ? points(lead - r.points) : "–"}</td>`}</tr>`)}</tbody></table></div>`;
}

export const resultTable = (rows) => html`<div class="panel scroll"><table><thead><tr><th>Place</th><th>Driver</th><th class="r wide">Grid</th><th class="r wide">Laps</th><th class="r">Time or status</th><th class="r">Points</th></tr></thead>
  <tbody>${rows.map((r) => html`<tr class="${mine(r.driver_id)}"><td class="place">${SHORT[r.position_text] || r.position}</td><td>${driver(r.driver)}</td><td class="r wide">${r.grid || "Pit"}</td><td class="r wide">${r.laps}</td><td class="r">${OUTCOME[r.position_text] || r.time || r.status}${r.fastest_lap === 1 ? html`<br><span class="muted small">Fastest lap</span>` : ""}</td><td class="r"><strong>${points(r.points)}</strong></td></tr>`)}</tbody></table></div>`;

// ------------------------------------------------------------------- charts
// Phones get a narrower drawing, so that text and lines keep a readable size.
const chartWidth = () => innerWidth <= 560 ? 360 : 760;

// series: [{name, short, color, values}]; a null value leaves a gap.
export function lineChart({ series, labels, titles, min, max, invert, format, label, ticks, dots = true, still = false, half = false }) {
  const W = half ? Math.min(460, chartWidth()) : chartWidth(), H = W < 500 ? 230 : 280, L = 44, R = series.length > 1 ? 64 : 16, T = 12, B = 28;
  const x = (i) => L + (labels.length < 2 ? 0 : i * (W - L - R) / (labels.length - 1));
  const y = (v) => { const t = (v - min) / (max - min || 1); return T + (invert ? t : 1 - t) * (H - T - B); };
  const step = Math.ceil(labels.length / (W < 500 ? 6 : 12));
  const paths = series.map((s) => {
    let d = "", pen = false;
    s.values.forEach((v, i) => {
      if (v != null) d += `${pen ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`;
      pen = v != null;
    });
    return html`<path class="${still ? "" : "line"}" pathLength="1" d="${d}" fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
      ${series.length === 1 && dots && s.values.map((v, i) => v != null && html`<circle cx="${x(i)}" cy="${y(v)}" r="4.5" fill="${s.color}" stroke="var(--surface)" stroke-width="2"/>`)}`;
  });
  // Push end labels apart so that they never overlap.
  const ends = series.length > 1 ? series.map((s) => ({ s, y: y(s.values.at(-1)) })).sort((a, b) => a.y - b.y) : [];
  ends.forEach((e, i) => { if (i && e.y < ends[i - 1].y + 20) e.y = ends[i - 1].y + 20; });
  const tips = labels.map((_, i) => [titles[i], ...series.map((s) => `${s.name}: ${format(s.values[i], i)}`)].join("\n"));
  return html`<div class="chart" data-chart data-w="${W}" data-left="${L / W}" data-right="${(W - R) / W}" data-tips="${JSON.stringify(tips)}" tabindex="0" role="img" aria-label="${label}">
    <svg viewBox="0 0 ${W} ${H}" aria-hidden="true">
    ${ticks.map((t) => html`<line x1="${L}" x2="${W - R}" y1="${y(t)}" y2="${y(t)}" stroke="var(--line)"/><text x="${L - 8}" y="${y(t) + 4}" text-anchor="end">${t}</text>`)}
    ${labels.map((l, i) => i % step === 0 && html`<text x="${x(i)}" y="${H - 6}" text-anchor="middle">${l}</text>`)}
    <line class="cross" y1="${T}" y2="${H - B}" stroke="var(--muted)" visibility="hidden"/>
    ${paths}${ends.map((e) => html`<text class="name" x="${W - R + 8}" y="${e.y + 4}">${e.s.short}</text>`)}</svg></div>`;
}

// Chart readout, by pointer or arrow keys.
const tip = $("#tip");
function readout(chart, index, px, py) {
  const tips = JSON.parse(chart.dataset.tips);
  const i = Math.max(0, Math.min(tips.length - 1, index));
  chart.dataset.at = i;
  const left = Number(chart.dataset.left), right = Number(chart.dataset.right);
  const box = chart.querySelector("svg").getBoundingClientRect();
  const at = left + (tips.length < 2 ? 0 : (right - left) * i / (tips.length - 1));
  const cross = chart.querySelector(".cross");
  cross.setAttribute("x1", at * chart.dataset.w);
  cross.setAttribute("x2", at * chart.dataset.w);
  cross.setAttribute("visibility", "visible");
  tip.innerText = tips[i];
  tip.hidden = false;
  const x = px ?? box.left + at * box.width, y = py ?? box.top + 30;
  tip.style.left = `${x + 16 + tip.offsetWidth > innerWidth ? Math.max(4, x - tip.offsetWidth - 16) : x + 16}px`;
  tip.style.top = `${Math.max(4, y - tip.offsetHeight / 2)}px`;
}
export function hideReadout() {
  tip.hidden = true;
  document.querySelectorAll(".cross").forEach((c) => c.setAttribute("visibility", "hidden"));
}
document.addEventListener("pointermove", (e) => {
  const chart = e.target.closest?.("[data-chart]");
  if (!chart) { if (!tip.hidden) hideReadout(); return; }
  const box = chart.querySelector("svg").getBoundingClientRect();
  const left = Number(chart.dataset.left), right = Number(chart.dataset.right);
  const last = JSON.parse(chart.dataset.tips).length - 1;
  readout(chart, Math.round(((e.clientX - box.left) / box.width - left) / (right - left) * last), e.clientX, e.clientY);
});
document.addEventListener("focusin", (e) => { if (e.target.matches("[data-chart]:focus-visible")) readout(e.target, Number(e.target.dataset.at || 0)); });
document.addEventListener("focusout", (e) => { if (e.target.matches("[data-chart]")) hideReadout(); });
document.addEventListener("keydown", (e) => {
  if (!e.target.matches("[data-chart]") || !["ArrowLeft", "ArrowRight"].includes(e.key)) return;
  e.preventDefault();
  readout(e.target, Number(e.target.dataset.at || 0) + (e.key === "ArrowRight" ? 1 : -1));
});
