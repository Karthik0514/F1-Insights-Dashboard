// The games: strategy races, podium picks, rewind and the leaderboards.

import {
  $, api, arrow, current, day, face, full, head, html, joinActions, lineChart, plural, points,
  put, state, teamStyle, trackMap, when,
} from "./core.js";
import { still } from "./motion.js";

const empty = (text) => html`<div class="panel empty"><p>${text}</p></div>`;
const monthName = (month) => new Date(`${month}-15T12:00:00`).toLocaleDateString(undefined, { month: "long" });

function board(rows, unit) {
  if (!rows.length) return empty("Nobody has scored yet. Play today and take the top spot.");
  return html`<div class="panel scroll"><table><thead><tr><th>Rank</th><th>Player</th><th class="r">${unit}</th><th class="r">Points</th></tr></thead>
    <tbody>${rows.map((r) => html`<tr class="${!r.ai && r.name === state.me?.name ? "mine" : ""}"><td class="place">${r.rank}</td>
    <td>${r.name}</td><td class="r">${r.played ?? r.races}</td><td class="r"><strong>${points(r.points)}</strong></td></tr>`)}</tbody></table></div>`;
}

// ---------------------------------------------------------------------- hub
export async function play() {
  const [s, boards] = await Promise.all([api("strategy"), api("leaderboards")]);
  const daily = s.daily, track = s.tracks.find((t) => t.id === daily.track);
  const game = (i, art, name, text, link, label) => html`<article class="panel game rise" style="--i:${i}"><div class="art" aria-hidden="true">${art}</div>
    <h2>${name}</h2><p class="muted">${text}</p><a class="btn ${i ? "" : "primary"}" href="${link}">${label}${arrow}</a></article>`;
  return html`${head("Play", "New challenges every day. Beat the AI, beat other fans, climb the monthly leaderboards.")}
    <div class="stack"><section class="games">
    ${game(0, html`${trackMap(daily.track, "loop")}`, "Strategy race", `Today: ${track.name}. Choose your tires and pit stops, then race every other fan.`, "/strategy", daily.plan ? "Change your strategy" : "Build a strategy")}
    ${game(1, html`<div class="mini-steps"><i>2</i><i>1</i><i>3</i></div>`, "Podium picks", "Call the top three of the next race, or rewind to a mystery race from the past.", "/picks", "Make your picks")}
    ${game(2, html`<div class="mini-grid"><i></i><i></i><i></i><i></i><i></i><i></i></div>`, "Grid simulator", "Drag drivers around the starting grid and watch their chances change.", "/simulator", "Set the grid")}</section>
    <section class="section"><div class="title"><h2>${monthName(boards.month)} leaderboards</h2><a href="/leaderboards">All leaderboards</a></div>
    <div class="cols"><div class="section"><h3>Strategy races</h3>${board(boards.strategy.slice(0, 5), "Races")}</div>
    <div class="section"><h3>Rewind</h3>${board(boards.rewind.slice(0, 5), "Days")}</div></div></section></div>`;
}

export async function leaderboards(_, query) {
  const [boards, picks] = await Promise.all([api("leaderboards"), api("picks")]);
  const month = monthName(boards.month), { model } = picks;
  const race = [...picks.leaderboard, ...(model.races ? [{ name: "AI model", ai: true, ...model }] : [])]
    .sort((a, b) => b.points - a.points);
  race.forEach((r) => { r.rank = 1 + race.filter((o) => o.points > r.points).length; });
  const tabs = {
    strategy: ["Strategy races", `Points from daily races in ${month}: 25 for a win, then 18, 15, 12, 10, 8, 6, 4, 2 and 1. Equal strategies share a place.`, () => board(boards.strategy, "Races")],
    rewind: ["Rewind", `Points from mystery races in ${month}. The AI joins once a day is over, and only counts days that somebody played.`, () => board(boards.rewind, "Days")],
    picks: ["Race picks", `Podium picks for the ${picks.season} season. The AI model has picked every race.`, () => board(race, "Races")],
  };
  const name = Object.hasOwn(tabs, query.get("game")) ? query.get("game") : "strategy", tab = tabs[name];
  return html`${head("Leaderboards")}<div class="section"><div class="tabs">${Object.entries(tabs).map(([id, t]) => html`<a href="/leaderboards?game=${id}" ${current(id === name)}>${t[0]}</a>`)}</div>
    <p class="muted">${tab[1]}</p>${tab[2]()}</div>`;
}

// ----------------------------------------------------------- podium building
const pod = { picks: [], pool: [], save: "", label: "" };
const PLACES = ["Winner", "Second", "Third"];

function builder() {
  return html`<ol class="steps">${PLACES.map((place, i) => {
    const d = pod.pool.find((x) => x.id === pod.picks[i]);
    return html`<li><button class="step ${d ? "filled" : "vacant"}" data-act="unpick" data-i="${i}" ${d ? html`style="${teamStyle(d.team_id)}"` : ""} aria-label="${place}: ${d ? `${full(d)}. Press to remove` : "empty"}">
      ${d && face(d, false)}<span class="place-no" aria-hidden="true">${i + 1}</span><span class="label">${d ? d.last : place}${d && html`<small>${place}</small>`}</span></button></li>`;
  })}</ol>
  <div class="pool">${pod.pool.map((d) => html`<button class="chip" draggable="true" data-act="pick" data-id="${d.id}" style="${teamStyle(d.team_id)}" ${pod.picks.includes(d.id) ? "disabled" : ""}>${d.grid != null && html`<span>${d.grid || "Pit"}</span>`}${d.last}</button>`)}</div>
  <div class="actions"><button class="btn primary" data-act="save-picks" ${pod.picks.filter(Boolean).length < 3 ? "disabled" : ""}>${pod.label}${arrow}</button></div>`;
}
function redrawPod(focus) {
  $("#pod").innerHTML = put(builder());
  if (focus) $(focus)?.focus();
}
export function pick({ id }, place = [0, 1, 2].find((i) => !pod.picks[i])) {
  if (place === undefined) return;
  pod.picks = pod.picks.map((p) => p === id ? null : p);
  pod.picks[place] = id;
  redrawPod(pod.picks.every(Boolean) ? "[data-act=save-picks]" : "#pod .chip:not(:disabled)");
}
export function unpick({ i }) {
  if (!pod.picks[i]) return;
  pod.picks[i] = null;
  redrawPod(`[data-act=unpick][data-i="${i}"]`);
}
export async function savePicks() {
  const [p1, p2, p3] = pod.picks;
  await api(pod.save, "PUT", { p1, p2, p3 });
  return pod.save === "rewind" ? "And the result is in" : "Picks saved";
}

const steps = (drivers, note) => html`<ol class="steps">${drivers.map((d, i) => html`<li><a class="step" href="/driver/${d.id}" style="${teamStyle(d.team_id)}">${face(d, false)}<span class="place-no" aria-hidden="true">${i + 1}</span><span class="label">${d.last}${note && note(d, i)}</span></a></li>`)}</ol>`;
export const podiumSteps = steps;

function rewindView(d) {
  if (d.played) {
    const p = d.played;
    const mark = (x, i) => p.podium[i].id === x.id ? html`<span class="hit">✓ exact, 10</span>` : p.podium.some((o) => o.id === x.id) ? html`<span class="hit">on podium, 5</span>` : html`<small>missed</small>`;
    const beat = p.points - p.model_points;
    return html`<div class="verdict"><h2>${p.race.name} ${p.race.season}</h2><p>You scored <strong data-count>${p.points}</strong> of 30. ${beat > 0 ? "You beat the AI model" : beat ? "The AI model beat you" : "You tied with the AI model"}, which scored ${p.model_points}.</p></div>
      <div class="cols"><div class="section"><h3>Your podium</h3>${steps(p.picks, mark)}</div><div class="section"><h3>What happened</h3>${steps(p.podium)}</div></div>
      <div class="actions"><a class="btn" href="/race/${p.race.season}/${p.race.round}">Full result${arrow}</a><a class="btn" href="/leaderboards?game=rewind">Leaderboard</a></div>
      <p class="muted">Next mystery race in <strong class="num" data-until="${d.closes}"></strong>.</p>`;
  }
  Object.assign(pod, { picks: [null, null, null], pool: d.grid, save: "rewind", label: "Reveal the result" });
  return html`<div class="setup"><div class="section">${trackMap(d.circuit_id, "draw")}<p class="muted">A real race since 2024. This is the track, and the drivers below are in starting order. Which three stood on the podium?</p></div>
    <div class="section" id="pod">${state.me ? builder() : html`${empty("Log in to play. You get one try each day.")}${joinActions}`}</div></div>`;
}

function nextView(d) {
  if (!d.next) return html`<div class="panel empty"><p>There is no race to pick yet. Picks open when the next calendar is published. Until then, try a mystery race.</p><a class="btn primary" href="/picks?game=rewind">Play Rewind${arrow}</a></div>`;
  const saved = d.mine.find((m) => m.round === d.next.round);
  Object.assign(pod, { pool: d.options, picks: saved ? saved.picks.map((p) => p.id) : [null, null, null], save: `picks/${d.next.season}/${d.next.round}`, label: saved ? "Update picks" : "Save picks" });
  return html`<div class="setup"><div class="section">${trackMap(d.next.circuit_id, "draw")}<h2>${d.next.name}</h2><p class="muted">${when(d.next)}</p>${!d.next.started && html`<p>Picks close in <strong class="num" data-until="${d.next.start}"></strong></p>`}</div>
    <div class="section" id="pod">${d.next.started ? empty("Picks are closed. Scores appear when the official result is in.") : state.me ? builder() : html`${empty("Log in to make your picks.")}${joinActions}`}</div></div>`;
}

export async function picks(_, query) {
  const d = await api("picks");
  const rewind = query.get("game") === "rewind" || (!d.next && query.get("game") !== "next");
  return html`${head("Podium picks", "10 points for a driver in the exact place, 5 for a podium driver in another place.")}
    <div class="section" style="gap:32px"><div class="tabs"><a href="/picks?game=next" ${current(!rewind)}>Next race</a><a href="/picks?game=rewind" ${current(rewind)}>Rewind: today's mystery race</a></div>
    ${rewind ? rewindView(await api("rewind")) : nextView(d)}
    ${!rewind && d.mine.length > 0 && html`<section class="section"><h2>Your ${d.season} picks</h2><div class="panel scroll"><table><thead><tr><th>Race</th><th>Picks</th><th class="r">Points</th></tr></thead>
      <tbody>${d.mine.map((m) => html`<tr><td><a href="/race/${d.season}/${m.round}">${m.race}</a></td><td>${m.picks.map((x) => x.code).join(", ")}</td><td class="r">${m.points ?? "Pending"}</td></tr>`)}</tbody></table></div></section>`}</div>`;
}

// ----------------------------------------------------------------- strategy
const TIRES = ["SOFT", "MEDIUM", "HARD"];
const name = (t) => t === "WET" ? "Full wet" : t[0] + t.slice(1).toLowerCase();
const RAIN = ["INTERMEDIATE", "WET"];
const tire = (t) => html`<span class="tire ${t}">${t[0]}</span>`;
const strat = { data: null, track: null, daily: true, plan: null, redraw: null };

// The what-if page uses the same editor with its own track and buttons.
export function loadEditor(track, plan, redraw) {
  strat.plan = structuredClone(plan);
  if (track) Object.assign(strat, { track, redraw, data: { max_stops: 5 } });
  else strat.redraw();
}
export const plan = () => strat.plan;

const stintsOf = (plan, laps) => {
  const ends = [...plan.stops.map((s) => s.lap), laps];
  return ends.map((end, i) => ({ tire: i ? plan.stops[i - 1].tire : plan.start, from: i ? ends[i - 1] + 1 : 1, to: end, laps: end - (i ? ends[i - 1] : 0) }));
};
const loss = (t, kind, age) => t.tires[kind].offset + t.tires[kind].wear * age + strat.data.cliff * Math.max(0, age + 1 - t.tires[kind].life) ** 2;
export const strip = (plan, laps) => html`<div class="strip" title="${stintsOf(plan, laps).map((s) => `${name(s.tire)}, ${s.laps} laps`).join("; ")}">${stintsOf(plan, laps).map((s) => html`<i class="${s.tire}" style="flex:${s.laps}"></i>`)}</div>
  <span class="muted small">${plan.start[0]}${plan.stops.map((s) => ` ${s.lap} ${s.tire[0]}`).join("")}</span>`;
const fresh = (t) => ({ start: "MEDIUM", stops: [{ lap: Math.round(t.laps / 2), tire: "HARD" }] });

export function editor() {
  const t = strat.track, stints = stintsOf(strat.plan, t.laps);
  return html`<div class="timeline" id="timeline">${stints.map((s) => html`<div class="stint ${s.tire}" style="flex:${s.laps}">${tire(s.tire)}<span class="muted">${s.laps}</span></div>`)}
    ${strat.plan.stops.map((s, i) => html`<button class="stop" role="slider" data-stop="${i}" style="left:${s.lap / t.laps * 100}%" aria-label="Pit stop ${i + 1}" aria-valuemin="1" aria-valuemax="${t.laps - 1}" aria-valuenow="${s.lap}" aria-valuetext="Lap ${s.lap}"></button>`)}</div>
  <p class="muted small">Drag the white handles to move your pit stops, or select one and use the arrow keys.</p>
  <div class="stints">${stints.map((s, i) => html`<div class="panel stint-card"><strong class="num">Laps ${s.from} to ${s.to}</strong>
    <div class="choice">${(t.choices || TIRES).map((k) => html`<button data-act="tire" data-i="${i}" data-tire="${k}" aria-pressed="${k === s.tire}" aria-label="${name(k)} for stint ${i + 1}">${tire(k)}</button>`)}</div>
    <span class="small ${s.laps > t.tires[s.tire].life ? "warn" : "muted"}">${RAIN.includes(s.tire) ? `${name(s.tire)}s only pay off while the track is wet` : s.laps > t.tires[s.tire].life ? `Too long: ${name(s.tire).toLowerCase()}s fade after ${t.tires[s.tire].life} laps` : `${name(s.tire)}s last about ${t.tires[s.tire].life} laps here`}</span></div>`)}</div>
  <div class="actions"><button class="btn slim" data-act="add-stop" ${strat.plan.stops.length >= strat.data.max_stops ? "disabled" : ""}>Add a stop</button><button class="btn slim" data-act="drop-stop" ${strat.plan.stops.length < 2 ? "disabled" : ""}>Remove a stop</button></div>`;
}

function bench() {
  const t = strat.track, stints = stintsOf(strat.plan, t.laps), legal = new Set(stints.map((s) => s.tire)).size > 1;
  const pace = stints.flatMap((s) => Array.from({ length: s.laps }, (_, age) => loss(t, s.tire, age)));
  const top = Math.max(1, Math.ceil(Math.max(...pace))), low = Math.min(0, Math.floor(Math.min(...pace) * 2) / 2);
  const step = [0.5, 1, 2, 5, 10, 25, 50].find((s) => top / s <= 4) || 100, max = Math.ceil(top / step) * step;
  return html`${editor()}
  <section class="section"><h3>Seconds lost to tires on each lap</h3><div class="panel">${lineChart({ still: true, series: [{ name: "Lost", color: "var(--s1)", values: pace }], dots: false, labels: pace.map((_, i) => i + 1), titles: pace.map((_, i) => `Lap ${i + 1}`), min: low, max, ticks: Array.from({ length: Math.round(max / step) + 1 }, (_, i) => i * step), format: (v) => `${v.toFixed(2)} s`, label: "Expected time lost to tire choice and wear on each lap, compared with a new medium tire." })}</div></section>
  <p class="error" role="alert">${legal ? "" : "Use at least two different tires. It is the rule in a dry race."}</p>
  <div class="actions">${strat.daily ? html`<button class="btn primary" data-act="enter" ${legal ? "" : "disabled"}>${strat.data.daily.plan ? "Update my entry" : "Enter today's race"}${arrow}</button><button class="btn" data-act="race" ${legal ? "" : "disabled"}>Test it first</button>`
    : html`<button class="btn primary" data-act="race" ${legal ? "" : "disabled"}>Start the race${arrow}</button>`}</div>`;
}
function redraw(focus) {
  strat.redraw();
  if (focus) $(focus)?.focus();
}

function lastRace(last) {
  if (!last) return "";
  const t = strat.data.tracks.find((x) => x.id === last.track);
  return html`<section class="section"><div class="title"><h2>Last result: ${t.name}, ${day(`${last.day}T12:00:00`, { day: "numeric", month: "short" })}</h2><a href="/leaderboards">Leaderboard</a></div>
    <p>${last.mine ? html`You finished <strong>P${last.mine.rank}</strong> of ${last.entries} and earned ${plural(last.mine.points, "point")}. ` : ""}${conditions(last.conditions)}</p>
    ${resultsTable(last.top, t)}<div class="actions"><button class="btn" data-act="replay" data-day="${last.day}">Watch the race${arrow}</button></div></section>`;
}

export async function strategy([trackId], query) {
  const data = await api("strategy"), { daily } = data;
  strat.data = data;
  strat.redraw = () => { $("#bench").innerHTML = put(bench()); };
  strat.daily = !trackId && query.get("mode") !== "quick";
  strat.track = data.tracks.find((t) => t.id === (strat.daily ? daily.track : trackId || daily.track));
  if (!strat.track) return html`${head("Strategy race", "That track is not available.")}<a class="btn" href="/strategy">Today's race</a>`;
  strat.plan = strat.daily && daily.plan ? structuredClone(daily.plan) : fresh(strat.track);
  const t = strat.track, book = data.playbook[t.id];
  return html`${head("Strategy race", "Every car is equally fast. Only your tires and pit stops decide.")}
    <div class="stack"><div class="section" style="gap:32px"><div class="tabs"><a href="/strategy" ${current(strat.daily)}>Today's race</a><a href="/strategy?mode=quick" ${current(!strat.daily)}>Quick race</a></div>
    <div class="setup"><aside class="section">${trackMap(t.id, "loop")}
      ${strat.daily ? html`<h2>${t.name}</h2><p>Closes in <strong class="num" data-until="${daily.closes}"></strong><br><span class="muted">${plural(daily.entries, "entry").replace("entrys", "entries")} so far. ${daily.plan ? "You are in, and you can still change your plan." : "Safety cars and tire wear stay secret until the race is run."}</span></p>`
        : html`<label>Track<select data-nav="/strategy">${data.tracks.map((x) => html`<option value="${x.id}" ${x === t ? "selected" : ""}>${x.name}</option>`)}</select></label><p class="muted">Race the AI and the latest plans of other fans. Conditions are random every time. Your plan joins other fans' races here${state.me ? ", under your display name" : " once you log in"}.</p>`}
      <dl class="facts"><div><dt>Laps</dt><dd>${t.laps}</dd></div><div><dt>Pit stop costs</dt><dd>${t.pit.toFixed(1)} s</dd></div></dl>
      <p class="muted small">Safety cars per race here: about ${t.safety_car.toFixed(1)}. A stop behind one costs roughly a third less.</p></aside>
      <div class="section" style="gap:22px" id="bench">${bench()}</div></div></div>
    <div id="replay"></div>${strat.daily && lastRace(daily.last)}
    ${book && html`<p>Best fan plan here: <strong>${name(book.plan.start)}${book.plan.stops.map((s) => `, lap ${s.lap} ${name(s.tire).toLowerCase()}`)}</strong>. ${book.proven ? "It was faster than the AI Strategist's own plan, so the AI now uses it." : `It beats the AI Strategist in ${Math.round(book.beats * 100)}% of simulated races, and now races as the Fan Playbook.`}</p>`}
    <p class="muted small">Tire wear, pit times and safety car rates come from ${points(data.based_on.laps)} real laps in ${data.based_on.races} dry races since 2023. The races are simulations: cars do not hold each other up, and rain never falls.</p></div>`;
}

const clampStop = (i, lap) => {
  const s = strat.plan.stops, low = i ? s[i - 1].lap + 1 : 1, high = i < s.length - 1 ? s[i + 1].lap - 1 : strat.track.laps - 1;
  return Math.max(low, Math.min(high, lap));
};
function moveStop(i, lap, focus = true) {
  const next = clampStop(i, lap);
  if (next === strat.plan.stops[i].lap) return;
  strat.plan.stops[i].lap = next;
  redraw(focus && `[data-stop="${i}"]`);
}
export function setTire({ i, tire: kind }) {
  if (i === "0") strat.plan.start = kind; else strat.plan.stops[i - 1].tire = kind;
  redraw(`[data-act=tire][data-i="${i}"][data-tire="${kind}"]`);
}
export function addStop() {
  // Split the longest stint in half.
  const stints = stintsOf(strat.plan, strat.track.laps), long = stints.reduce((a, b) => b.laps > a.laps ? b : a);
  if (long.laps < 2) return;
  strat.plan.stops.push({ lap: long.from - 1 + Math.floor(long.laps / 2), tire: "MEDIUM" });
  strat.plan.stops.sort((a, b) => a.lap - b.lap);
  redraw("[data-act=add-stop]");
}
export function dropStop() { strat.plan.stops.pop(); redraw("[data-act=drop-stop]"); }
export const enterDaily = () => api("strategy/daily", "PUT", strat.plan);
export async function startRace() { show(await api("strategy/race", "POST", { track: strat.track.id, plan: strat.plan })); }
export async function watchDaily({ day: d }) { show(await api(`strategy/daily/${d}`)); }

let grabbed = null;
document.addEventListener("pointerdown", (e) => {
  const handle = e.target.closest?.("[data-stop]");
  if (handle) grabbed = Number(handle.dataset.stop);
});
document.addEventListener("pointermove", (e) => {
  const line = grabbed !== null && $("#timeline");
  if (!line) return;
  const box = line.getBoundingClientRect();
  moveStop(grabbed, Math.round((e.clientX - box.left) / box.width * strat.track.laps));
});
for (const end of ["pointerup", "pointercancel"]) document.addEventListener(end, () => { grabbed = null; });
document.addEventListener("keydown", (e) => {
  const by = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageDown: -5, PageUp: 5 }[e.key];
  if (!by || !e.target.matches?.("[data-stop]")) return;
  e.preventDefault();
  const i = Number(e.target.dataset.stop);
  moveStop(i, strat.plan.stops[i].lap + by);
});

// ------------------------------------------------------------------- replay
function conditions(c) {
  const cars = c.safety_cars.map(([first, n]) => `laps ${first} to ${first + n - 1}`).join(" and ");
  const wear = c.wear > 1.08 ? "Tires wore faster than usual." : c.wear < 0.95 ? "Tires lasted longer than usual." : "Tire wear was normal.";
  return `${cars ? `Safety car on ${cars}.` : "No safety car."} ${wear}`;
}
const resultsTable = (cars, t) => html`<div class="panel scroll"><table><thead><tr><th>Place</th><th>Entry</th><th>Strategy</th><th class="r">Gap</th>${cars[0].points != null && html`<th class="r">Points</th>`}</tr></thead>
  <tbody>${cars.map((c) => html`<tr class="${c.you || (!c.ai && c.name === state.me?.name) ? "mine" : ""}"><td class="place">${c.rank}</td><td>${c.name}</td><td>${strip(c.plan, t.laps)}</td>
  <td class="r">${c.gap ? `+${c.gap.toFixed(1)} s` : "–"}</td>${c.points != null && html`<td class="r">${c.points}</td>`}</tr>`)}</tbody></table></div>`;

function verdict(race) {
  const you = race.cars.find((c) => c.you), ai = race.cars.find((c) => c.name === "AI Strategist");
  if (!you) return "";
  const margin = ai.laps.at(-1) - you.laps.at(-1);
  const text = Math.abs(margin) < 0.05 ? "You matched the AI Strategist to the tenth." : margin > 0 ? `You beat the AI Strategist by ${margin.toFixed(1)} seconds.` : `The AI Strategist beat you by ${(-margin).toFixed(1)} seconds.`;
  return html`<div class="verdict"><h2>P${you.rank} of ${race.cars.length}</h2><p>${text} ${conditions(race.conditions)}</p></div>`;
}

let running = 0;
function show(race) {
  const t = strat.data.tracks.find((x) => x.id === race.track), id = ++running, box = $("#replay");
  const cars = race.cars.map((c) => ({ ...c, you: c.you || (!c.ai && c.name === state.me?.name) }));
  const finish = () => {
    running++;
    if (!box.isConnected) return;
    box.innerHTML = put(html`<section class="section" id="outcome" tabindex="-1">${verdict(race)}${resultsTable(cars, t)}${cars[0].points == null && html`<div class="actions"><button class="btn" data-act="race">Race again${arrow}</button></div>`}</section>`);
    $("#outcome").focus({ preventScroll: true });
    box.scrollIntoView({ block: "center", behavior: still.matches ? "auto" : "smooth" });
  };
  if (still.matches) { finish(); return; }

  box.innerHTML = put(html`<div class="panel replay"><div class="stage">${trackMap(t.id, "", html`<g id="cars"></g>`)}<div class="lapno" id="lapno"></div><div class="flag" id="flag" hidden>Safety car</div></div>
    <div class="tower" id="tower" style="min-height:${cars.length * 34 + 70}px" aria-hidden="true">${cars.map((c) => html`<div class="${c.you ? "you" : ""}"><b></b><span>${c.name}</span><em></em><i></i></div>`)}<button class="btn slim" data-act="skip" style="position:absolute;right:18px;bottom:16px">Skip to result</button></div></div>`);
  box.scrollIntoView({ block: "center", behavior: "smooth" });
  skip = finish;

  const road = box.querySelector(".road"), length = road.getTotalLength(), group = $("#cars");
  const dots = [...cars].reverse().map((c) => {            // the leader and you are drawn last
    const dot = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    dot.setAttribute("r", c.you ? 3.4 : 2.4);
    dot.setAttribute("class", `car ${c.you ? "you" : c.ai ? "ai" : ""}`);
    group.append(dot);
    return { c, dot };
  }).map((x) => { if (x.c.you) group.append(x.dot); return x; });
  const rows = [...$("#tower").querySelectorAll("div")], plans = cars.map((c) => stintsOf(c.plan, t.laps));
  const total = Math.max(...cars.map((c) => c.laps.at(-1))), seconds = 20, start = performance.now();
  const progress = (c, clock) => {
    let lap = 0;
    while (lap < c.laps.length && c.laps[lap] <= clock) lap++;
    const from = lap ? c.laps[lap - 1] : 0;
    return lap >= c.laps.length ? c.laps.length : lap + (clock - from) / (c.laps[lap] - from);
  };
  let updated = -1000;
  requestAnimationFrame(function frame(now) {
    if (id !== running || !box.isConnected) return;
    const clock = Math.max(0, now - start) / 1000 / seconds * total;
    const at = new Map(cars.map((c) => [c, progress(c, clock)]));
    for (const { c, dot } of dots) {
      const p = road.getPointAtLength(at.get(c) % 1 * length);
      dot.setAttribute("cx", p.x);
      dot.setAttribute("cy", p.y);
    }
    if (now - updated > 250) {
      updated = now;
      const order = cars.map((c, i) => i).sort((a, b) => at.get(cars[b]) - at.get(cars[a]) || cars[a].laps.at(-1) - cars[b].laps.at(-1));
      const done = Math.min(...cars.map((c) => Math.floor(at.get(c)))), best = Math.min(...cars.map((c) => c.laps[done - 1] || 0));
      order.forEach((i, place) => {
        const row = rows[i], c = cars[i], lap = Math.min(t.laps, Math.floor(at.get(c)) + 1);
        const fitted = plans[i].find((s) => lap <= s.to).tire, gap = done ? c.laps[done - 1] - best : 0;
        row.style.transform = `translateY(${14 + place * 34}px)`;
        row.children[0].textContent = place + 1;
        row.children[2].textContent = gap > 0.05 ? `+${gap.toFixed(1)}` : "";
        row.children[3].className = `tire ${fitted}`;
        row.children[3].textContent = fitted[0];
      });
      const lap = Math.min(t.laps, Math.floor(Math.max(...at.values())) + 1);
      $("#lapno").textContent = `Lap ${lap} of ${t.laps}`;
      $("#flag").hidden = !race.conditions.safety_cars.some(([first, n]) => lap >= first && lap < first + n);
    }
    if (clock >= total) setTimeout(() => { if (id === running) finish(); }, 700);
    else requestAnimationFrame(frame);
  });
}
let skip = () => {};
export const skipReplay = () => skip();
