// Telemetry and strategy tabs on driver pages, and the strategies of a race.

import { api, driver, full, html, lineChart, mine, pct, state } from "./core.js";

const TIRES = ["SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET", "UNKNOWN"];
const tireName = (t) => t[0] + t.slice(1).toLowerCase();
const empty = (text) => html`<div class="panel empty"><p>${text}</p></div>`;
const seconds = (t, digits = 3) => t >= 60 ? `${Math.floor(t / 60)}:${(t % 60).toFixed(digits).padStart(digits + 3, "0")}` : `${t.toFixed(digits)} s`;
const signed = (v, digits, unit = "") => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(digits)}${unit}`;
const stat = (label, value, note) => html`<div><span class="muted small">${label}</span><b>${value}</b>${note && html`<span class="muted small">${note}</span>`}</div>`;

export const stintStrip = (stints, laps) => html`<div class="strip" title="${stints.map((s) => `${tireName(s.tire)}, laps ${s.from} to ${s.to}`).join("; ")}">${stints.map((s) => html`<i class="${s.tire}" style="flex:${s.to - s.from + 1}"></i>`)}${laps && stints.length && stints.at(-1).to < laps ? html`<span style="flex:${laps - stints.at(-1).to}"></span>` : ""}</div>
  <span class="muted small num">${stints.map((s, i) => `${i ? ` ${s.from - 1} ` : ""}${s.tire[0]}`).join("")}</span>`;

// Round numbers for a chart's axis, covering every value.
function axis(values, step) {
  const seen = values.filter((v) => v != null);
  const min = Math.floor(Math.min(...seen) / step) * step, max = Math.ceil(Math.max(...seen) / step) * step || step;
  const ticks = [];
  for (let v = min; v <= max + step / 2; v += step) ticks.push(Number(v.toFixed(3)));
  return { min, max, ticks };
}
const niceStep = (values, steps) => {
  const seen = values.filter((v) => v != null), range = Math.max(...seen) - Math.min(...seen, 0);
  return steps.find((s) => range / s <= 5) || steps.at(-1);
};
const legend = (items, flush) => html`<div class="legend ${flush && "flush"}">${items.map(([color, name]) => html`<span><i style="background:${color}"></i>${name}</span>`)}</div>`;

// ---------------------------------------------------------------- telemetry
export async function telemetryTab(p, query) {
  const ask = new URLSearchParams();
  for (const key of ["round", "vs"]) if (query.get(key)) ask.set(key, query.get(key));
  const d = await api(`driver/${encodeURIComponent(p.id)}/telemetry?${ask}`);
  if (!d.lap) return empty("No telemetry for this driver yet. We keep the best qualifying laps of the newest season, and the first download takes about an hour.");
  const length = state.tracks[d.circuit_id]?.length, n = d.lap.speed.length;
  const labels = d.lap.speed.map((_, i) => length ? `${(length * i / (n - 1) / 1000).toFixed(1)}` : `${Math.round(100 * i / (n - 1))}%`);
  const titles = labels.map((l) => length ? `${l} km into the lap` : `${l} of the lap`);
  const me = "var(--s1)", them = "var(--s2)", other = d.other, rival = d.against;
  const pair = (key) => [{ name: full(p), short: p.code, color: me, values: d.lap[key] },
    other && { name: full(rival), short: rival.code, color: them, values: other[key] }].filter(Boolean);
  const gap = other && d.lap.time.map((t, i) => Number((t - other.time[i]).toFixed(3)));
  const gapStep = gap && niceStep([Math.max(...gap.map(Math.abs))], [0.1, 0.2, 0.5, 1, 2, 5]);
  // Who gained time in each of 20 equal parts of the lap?
  const parts = other && Array.from({ length: 20 }, (_, i) => {
    const a = Math.round(i * (n - 1) / 20), b = Math.round((i + 1) * (n - 1) / 20);
    return gap[b] - gap[a];
  });
  const trend = d.trend, rounds = { labels: trend.map((r) => r.round), titles: trend.map((r) => r.name) };
  const gaps = trend.map((r) => r.gap), pace = trend.map((r) => r.pace), tops = trend.map((r) => r.top - r.top_field);
  const line = (values, name, step, format, invert) => html`<div class="panel">${lineChart({
    half: true, series: [{ name, color: me, values }], ...rounds, ...axis([...values, 0], step), invert, format: (v) => v == null ? "no data" : format(v), label: `${name} by round for ${full(p)}`,
  })}</div>`;
  return html`<div class="stack"><section class="section"><div class="title"><h2>Best qualifying lap, ${d.name} ${d.season}</h2></div>
    <div class="actions"><label class="inline">Race <select data-query="round">${[...trend].reverse().map((r) => html`<option value="${r.round}" ${r.round === d.round ? "selected" : ""}>${r.name}</option>`)}</select></label>
      <label class="inline">Compare with <select data-query="vs">${d.drivers.filter((x) => x.id !== p.id).map((x) => html`<option value="${x.id}" ${x.id === rival?.id ? "selected" : ""}>${full(x)}</option>`)}</select></label></div>
    <div class="panel stats">${stat("Lap time", seconds(d.lap.lap), other && `${signed(d.lap.lap - other.lap, 3, " s")} to ${rival.last}`)}
      ${stat("Top speed", `${d.lap.top} km/h`, other && `${rival.last}: ${other.top}`)}
      ${stat("Full throttle", pct(d.lap.full_throttle), other && `${rival.last}: ${pct(other.full_throttle)}`)}
      ${stat("On the brakes", pct(d.lap.braking), other && `${rival.last}: ${pct(other.braking)}`)}</div>
    ${other && html`<h3>Who was faster where</h3><div class="duel" role="img" aria-label="${full(p)} was faster in ${parts.filter((v) => v < 0).length} of 20 parts of the lap">${parts.map((v) => html`<i style="background:${v < 0 ? me : them};opacity:${Math.min(1, 0.35 + Math.abs(v) * 8).toFixed(2)}"></i>`)}</div>
      ${legend([[me, `${p.last} gains`], [them, `${rival.last} gains`]], true)}<p class="muted small">The lap runs left to right in 20 equal parts. Stronger color means more time gained.</p>`}
    <h3>Speed in km/h</h3><div class="panel">${other && legend([[me, full(p)], [them, full(rival)]])}${lineChart({
      series: pair("speed"), labels, titles, min: 50, max: 350, ticks: [50, 100, 150, 200, 250, 300, 350], dots: false, format: (v) => `${v} km/h`,
      label: `Speed around the lap for ${pair("speed").map((s) => s.name).join(" and ")}`,
    })}</div>
    ${other && html`<h3>Time gap to ${rival.last} in seconds</h3><div class="panel">${lineChart({
      series: [{ name: "Gap", color: me, values: gap }], labels, titles, ...axis([...gap, 0], gapStep), dots: false, format: (v) => signed(v, 2, " s"),
      label: `Time gap between ${full(p)} and ${full(rival)} around the lap`,
    })}</div><p class="muted small">Below zero, ${p.last} is ahead. Falling means gaining time.</p>`}
    <h3>Throttle in percent</h3><div class="panel">${other && legend([[me, full(p)], [them, full(rival)]])}${lineChart({
      series: pair("throttle"), labels, titles, min: 0, max: 100, ticks: [0, 50, 100], dots: false, format: (v) => `${v}%`,
      label: "Throttle around the lap",
    })}</div>
    <p class="muted small">The cars report about four times a second, so gaps are accurate to roughly 0.05 s.</p></section>
  ${trend.length > 1 && html`<section class="section"><h2>${d.season} trends</h2><div class="cols">
    <div class="section"><h3>Qualifying gap to the fastest lap, in percent</h3>${line(gaps, "Gap", niceStep(gaps, [0.2, 0.5, 1, 2, 5]), (v) => `${v.toFixed(2)}%`, true)}<p class="muted small">Higher is better.</p></div>
    ${pace.some((v) => v != null) && html`<div class="section"><h3>Race pace against the field, in percent</h3>${line(pace, "Pace", 1, (v) => `${signed(v, 2, "%")} per lap`, true)}<p class="muted small">Higher is better. Zero is the middle of the field.</p></div>`}
    <div class="section"><h3>Top speed against the field, in km/h</h3>${line(tops, "Difference", niceStep(tops.map(Math.abs), [5, 10, 20, 50]), (v) => signed(v, 0, " km/h"))}</div></div></section>`}</div>`;
}

// ----------------------------------------------------------------- strategy
export async function strategyTab(p, season) {
  const d = await api(`driver/${encodeURIComponent(p.id)}/strategy/${season}`);
  if (!d.races.length) return empty(season < d.first_season ? `Tire data starts in ${d.first_season}. Choose a newer season.` : "No tire data for this season yet. New races appear within a few hours, and the first download takes about an hour.");
  const share = (v) => Math.round(100 * v), top = Object.entries(d.starts).sort((a, b) => b[1] - a[1])[0];
  const total = Object.values(d.tires).reduce((a, b) => a + b, 0), used = TIRES.filter((t) => d.tires[t]);
  const early = d.first_stop != null && Math.round(100 * (d.first_stop - d.field_first_stop));
  return html`<div class="stack"><section class="section"><h2>${season} strategy trends</h2>
    <div class="panel stats">${d.stops != null && stat("Stops per race", d.stops.toFixed(1), `Field: ${d.field_stops.toFixed(1)}`)}
      ${d.first_stop != null && stat("First stop", `${share(d.first_stop)}%`, `of race distance. Field: ${share(d.field_first_stop)}%`)}
      ${stat("Usual starting tire", tireName(top[0]), `${top[1]} of ${d.races.length} races`)}
      ${d.still != null && stat("Usual pit stop", `${d.still.toFixed(1)} s`, `Field: ${d.field_still.toFixed(1)} s`)}</div>
    ${early !== false && html`<p>${Math.abs(early) < 3 ? `${p.last} usually makes the first stop at about the same time as everyone else.` : `${p.last} usually makes the first stop ${early < 0 ? "earlier" : "later"} than the field, which suits ${early < 0 ? "undercutting rivals" : "long first stints"}.`}</p>`}</section>
  <section class="section"><h2>Laps on each tire</h2><div class="strip big">${used.map((t) => html`<i class="${t}" style="flex:${d.tires[t]}"></i>`)}</div>
    <div class="legend flush">${used.map((t) => html`<span><i class="${t} swatch"></i>${tireName(t)} ${pct(d.tires[t] / total)}</span>`)}</div></section>
  <section class="section"><h2>Every race</h2><div class="panel scroll"><table><thead><tr><th>Race</th><th>Tires and pit laps</th><th class="r">Grid</th><th class="r">Finish</th><th class="r wide">Stops</th><th class="r wide">Pace against field</th></tr></thead>
    <tbody>${[...d.races].reverse().map((r) => html`<tr><td><a href="/race/${season}/${r.round}?tab=strategies">${r.name}</a>${r.wet && html`<br><span class="muted small">Wet race</span>`}</td><td>${stintStrip(r.stints, r.laps)}</td>
      <td class="r">${r.grid || "Pit"}</td><td class="r">${/^\d+$/.test(r.position_text) ? `P${r.position}` : "DNF"}</td><td class="r wide">${r.stops}</td><td class="r wide">${r.pace == null ? "–" : signed(r.pace, 2, "%")}</td></tr>`)}</tbody></table></div>
    <p class="muted small">Pace is the usual lap time against the middle of the field. Below zero is faster.</p></section></div>`;
}

export const raceStrategies = (rows, laps) => html`<p class="muted">What every team really did. Numbers are the laps of the pit stops.</p><div class="panel scroll"><table><thead><tr><th>Place</th><th>Driver</th><th>Tires and pit laps</th><th class="r wide">Stops</th></tr></thead>
  <tbody>${rows.map((r) => html`<tr class="${mine(r.driver.id)}"><td class="place">${r.place}</td><td>${driver(r.driver)}</td><td>${stintStrip(r.stints, laps)}</td><td class="r wide">${r.stops}</td></tr>`)}</tbody></table></div>`;

// ------------------------------------------------------ how the model learns
export const missList = (misses) => misses.length ? html`<section class="section"><h2>What we got wrong, and why</h2><div class="panel misses">${misses.map((m) => html`<div>${driver(m.driver, false)}
  <span class="num">Predicted P${m.predicted}, finished P${m.finished}</span><span class="muted">${m.reasons.map((r) => r.text).join(". ")}.</span></div>`)}</div></section>` : "";

export const expertTable = (learning) => html`<div class="panel scroll"><table class="chances"><thead><tr><th>What it looks at</th><th class="r">Trust now</th></tr></thead>
  <tbody>${learning.experts.map((e) => html`<tr><td><strong>${e.name}</strong><br><span class="muted small">${e.about}</span></td><td><div class="chance"><span><i style="width:${(e.weight * 100).toFixed(1)}%"></i></span><span>${pct(e.weight)}</span></div></td></tr>`)}</tbody></table></div>`;
