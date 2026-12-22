// Relive: spoiler shield, time machine, race replays and the what-if machine.

import {
  $, api, arrow, asOf, avatar, day, driver, face, full, hiddenFrom, head, html, lineChart, pct,
  plural, put, remember, seasonPicker, state, teamStyle, trackMap,
} from "./core.js";
import { still } from "./motion.js";
import { editor, loadEditor, plan as currentPlan, strip } from "./play.js";

const key = (r) => `${r.season}-${r.round}`;
const empty = (text) => html`<div class="panel empty"><p>${text}</p></div>`;
const rating = (r) => r.action != null && html`<span class="tag" title="How eventful the race was, compared with every race since 2023">Action ${r.action.toFixed(1)} / 10</span>`;

// ------------------------------------------------------------ banner and shield
export function banner() {
  const { hidden } = state.status, travel = asOf();
  if (travel && hidden) {
    return html`<div class="wrap"><p><strong>Time machine:</strong> it is the morning of the ${hidden.season} ${hidden.name}. Nothing later has happened yet.</p>
      <div class="actions"><a class="btn slim primary" href="/replay/${hidden.season}/${hidden.round}">Race day</a><button class="btn slim" data-act="return">Return to today</button></div></div>`;
  }
  if (hidden) {
    return html`<div class="wrap"><p><strong>Spoiler shield:</strong> the ${hidden.name} result is hidden everywhere, including the standings.</p>
      <div class="actions"><a class="btn slim primary" href="/replay/${hidden.season}/${hidden.round}">Watch the replay</a><button class="btn slim" data-act="seen" data-race="${key(hidden)}">I know the result</button></div></div>`;
  }
  return "";
}
export function shieldOn() { remember("seen", key(state.status.latest[1] || state.status.latest[0])); }
export function shieldOff() { remember("seen", null); }
export function seen({ race }) { if (localStorage.getItem("seen")) remember("seen", race); }
export const travelTo = ({ race }) => remember("asOf", race);
export const goBack = () => remember("asOf", null);

// ------------------------------------------------------------------------- hub
export async function relive([value]) {
  const { seasons, latest, hidden } = state.status;
  const season = Number(value) || latest[0].season, d = await api(`relive/${season}`);
  const on = Boolean(localStorage.getItem("seen"));
  const list = seasons.filter((s) => s >= d.first_season && s <= latest[0].season);
  return html`${head("Relive", "Watch any race unfold without knowing how it ends, go back to any race morning, or change what the teams did.")}
    <div class="stack"><section class="cols">
      <div class="panel feature"><h2>Spoiler shield</h2><p class="muted">Missed a race? Turn this on and we hide its result, points and standings on every page until you have watched the replay. Later races are hidden as they happen.</p>
        <div class="actions"><button class="btn ${on ? "" : "primary"}" data-act="${on ? "shield-off" : "shield-on"}" aria-pressed="${on}">${on ? "Shield is on. Turn it off" : "Turn the shield on"}</button></div>
        <p class="muted small">Your choice is kept in this browser only.</p></div>
      <div class="panel feature"><h2>Time machine</h2><p class="muted">Pick a race and the whole site goes back to that morning: the standings, the form and our prediction, with everything later gone. Then watch the race and move on to the next one.</p>
        <form data-form="travel"><label>Race morning<select name="race">${d.races.map((r) => html`<option value="${key(r)}">${r.season} ${r.name}</option>`)}</select></label><p class="error" role="alert"></p><button class="btn primary">Go back in time${arrow}</button></form></div></section>
    <section class="section"><div class="title"><h2>Replays</h2>${seasonPicker("/relive", season, list)}</div>
      <p class="muted">The action rating counts passes in the top ten, fights for the lead and how close the finish was. It never says who won.</p>
      ${d.races.length ? html`<div class="races">${[...d.races].reverse().map((r, i) => html`<article class="panel race-card rise" style="--i:${i}">${trackMap(r.circuit_id, "hover")}<span class="round">${r.round}</span>
        <h3>${r.name}</h3><span class="muted small">${day(`${r.date}T12:00:00`, { day: "numeric", month: "short" })}, ${r.locality}</span><div>${rating(r)}</div>
        ${r.replay ? html`<div class="actions"><a class="btn slim primary" href="/replay/${r.season}/${r.round}" aria-label="Watch the ${r.name}">Watch</a>${!hiddenFrom(r.season, r.round) && html`<a class="btn slim" href="/whatif/${r.season}/${r.round}" aria-label="What if, ${r.name}">What if?</a>`}</div>` : html`<span class="muted small">The replay is being prepared.</span>`}</article>`)}</div>`
        : empty(`Replays start with the ${d.first_season} season.`)}</section></div>`;
}

// ---------------------------------------------------------------------- replay
const KIND = { lead: "Lead", move: "Pass", pit: "Pits", flag: "Flag", out: "Out", penalty: "Penalty", finish: "Finish" };
const SLOW = { SC: "Safety car", VSC: "Virtual safety car", RED: "Red flag" };
const PACE = [["Slow", 16], ["Normal", 8], ["Fast", 4], ["Very fast", 1.6]];    // seconds per lap
const ROW = 34, SLOT = 0.008, LIGHTS = 3600, CLOSE = 34;
const show = { data: null, at: 0, pace: PACE[1][1], playing: false, lap: -1, run: 0, follow: null, close: false, open: false };
const minutes = (laps) => { const m = laps * show.pace / 60; return m < 1.5 ? "about a minute" : `about ${Math.round(m)} minutes`; };
const lapTime = (t) => { const n = Math.round(t * 10); return `${Math.floor(n / 600)}:${(n % 600 / 10).toFixed(1).padStart(4, "0")}`; };

export async function replay([season, round]) {
  const d = await api(`replay/${Number(season)}/${Number(round)}`), r = d.race;
  document.title = `Replay: ${r.name} ${season}`;
  // All cars share one clock. Each lap of the leader takes equally long on screen.
  const line = Array.from({ length: d.laps + 1 }, (_, n) => n ? Math.min(...d.drivers.map((c) => c.clock[n - 1] ?? Infinity)) : 0);
  // List cars by grid slot, because the data arrives in finishing order.
  d.drivers.sort((a, b) => (a.grid || 99) - (b.grid || 99));
  const saved = Number(localStorage.getItem("pace")), here = (id) => d.drivers.some((c) => c.id === id);
  if (PACE.some(([, x]) => x === saved)) show.pace = saved;
  if (!here(show.follow)) show.follow = here(state.me?.favorite) ? state.me.favorite : d.drivers[0].id;
  Object.assign(show, { data: { ...d, line }, at: 0, playing: false, lap: -1, open: false, run: show.run + 1 });
  const slot = (c) => html`<li><button data-act="follow-car" data-id="${c.id}" style="${teamStyle(c.driver.team_id)}"><b class="num">${c.grid || "Pit"}</b>${avatar(c.driver)}<span>${c.driver.last}<small>${c.driver.team}</small></span></button></li>`;
  return html`${head(`${r.name} ${season}`, "The real race, lap by lap. No spoilers until you press play.", rating(d))}
    <div class="stack"><section class="section">
      <div class="controls"><button class="btn primary" data-act="play-race" id="playrace">Play</button>
        <label class="scrub"><span class="sr">Lap</span><input type="range" id="scrub" min="0" max="${d.laps}" step="${still.matches ? 1 : 0.02}" value="0" aria-valuetext="Starting grid"></label>
        <button class="btn" data-act="zoom" id="zoom">${show.close ? "Whole track" : "Zoom in"}</button></div>
      <div class="controls"><div class="tabs speeds" role="group" aria-label="Speed">${PACE.map(([name, x]) => html`<button data-act="speed" data-x="${x}" aria-pressed="${x === show.pace}">${name}</button>`)}</div><span class="muted small" id="length">The whole race takes ${minutes(d.laps)}.</span></div>
      <div class="panel replay real"><div class="stage" id="stage">
        ${trackMap(r.circuit_id)}<div id="pins" aria-hidden="true">${d.drivers.map((c) => html`<div class="pin" style="${teamStyle(c.driver.team_id)}">${avatar(c.driver)}<small>${c.driver.code}</small></div>`)}</div>
        <div class="lights" id="lights" hidden>${[1, 2, 3, 4, 5].map(() => html`<i></i>`)}</div>
        <div class="lapno" id="lapno">Grid</div><div class="flag" id="flag" hidden></div><p class="caption" id="caption" hidden></p>
        <div class="lineup" id="lineup"><p class="muted">Choose who to follow, then press play.</p><ol>${d.drivers.map(slot)}</ol></div></div>
      <div class="tower" id="tower" style="height:${d.drivers.length * ROW + 24}px">${d.drivers.map((c, i) => html`<button class="row" data-act="follow-car" data-id="${c.id}" style="${teamStyle(c.driver.team_id)};transform:translateY(${12 + i * ROW}px)"><b></b>${avatar(c.driver)}<span>${c.driver.last}</span><em></em><i></i></button>`)}</div></div>
      <div id="focus"></div></section>
    <section class="section"><h2>Race commentary</h2><ol class="feed" id="feed"><li class="muted">The story appears here as the race runs.</li></ol></section>
    <p class="muted small">Places come from official timing at the end of each lap. Between those moments each car moves at its real average speed for that lap, not by GPS. Time penalties added after the flag are only in the official result.</p></div>`;
}

const progress = (car, clock) => {
  let lap = 0;
  while (lap < car.clock.length && car.clock[lap] <= clock) lap++;
  if (lap >= car.clock.length) return lap;
  const from = lap ? car.clock[lap - 1] : 0;
  return lap + (clock - from) / (car.clock[lap] - from);
};

// Where each car is on the map, in map units.
function places(road, length, clock) {
  return show.data.drivers.map((c, i) => {
    const at = Number.isFinite(clock) ? progress(c, clock) : c.clock.length;
    // Cars line up behind the line in two columns, and the grid stretches out on lap one.
    const wait = Math.max(0, 1 - at), along = ((at - (i + 1) * SLOT * wait) % 1 + 1) % 1 * length;
    const p = road.getPointAtLength(along), q = road.getPointAtLength((along + 0.5) % length);
    const off = (i % 2 ? 1 : -1) * 0.9 * Math.max(0, 1 - 8 * at), size = Math.hypot(q.x - p.x, q.y - p.y) || 1;
    return { x: p.x - (q.y - p.y) / size * off, y: p.y + (q.x - p.x) / size * off, out: at >= c.clock.length && !c.finished };
  });
}

function drawCars(clock) {
  const map = $("#stage .map"), road = map?.querySelector(".road"), pins = $("#pins");
  if (!road) return;
  map.dataset.full ||= map.getAttribute("viewBox");
  const spots = places(road, road.getTotalLength(), clock), me = show.data.drivers.findIndex((c) => c.id === show.follow);
  const close = show.close && !spots[me].out;
  map.setAttribute("viewBox", close ? `${spots[me].x - CLOSE / 2} ${spots[me].y - CLOSE / 2} ${CLOSE} ${CLOSE}` : map.dataset.full);
  pins.classList.toggle("close", close);
  const m = map.getScreenCTM(), box = pins.getBoundingClientRect();
  if (!m) return;
  spots.forEach((p, i) => {
    const pin = pins.children[i];
    pin.hidden = p.out;
    pin.classList.toggle("on", i === me);
    pin.style.transform = `translate(${(p.x * m.a + m.e - box.left).toFixed(1)}px, ${(p.y * m.d + m.f - box.top).toFixed(1)}px)`;
  });
}

function draw() {
  const d = show.data, tower = $("#tower");
  if (!tower) return;
  const lap = Math.floor(show.at + 1e-6), clock = lap >= d.laps ? Infinity : d.line[lap] + (show.at - lap) * (d.line[lap + 1] - d.line[lap]);
  $("#lineup").hidden = show.open || show.at > 0;
  $("#stage").classList.toggle("waiting", !$("#lineup").hidden);
  drawCars(clock);
  $("#scrub").value = show.at;
  if (lap === show.lap) return;
  show.lap = lap;
  const place = (c) => !lap ? (c.grid || 99) : c.places[lap - 1] ?? 100 + (d.laps - c.clock.length) + (c.finished ? 0 : 50);
  const order = d.drivers.map((c, i) => i).sort((a, b) => place(d.drivers[a]) - place(d.drivers[b]) || a - b);
  const lead = lap ? d.line[lap] : 0;
  const now = order.map((i, n) => {
    const c = d.drivers[i], row = tower.children[i], running = !lap || c.clock.length >= lap, gone = !running && !c.finished;
    const tires = c.stints.find((s) => Math.max(1, lap) >= s.from && Math.max(1, lap) <= s.to) || c.stints.at(-1);
    row.style.transform = `translateY(${12 + n * ROW}px)`;
    row.classList.toggle("gone", gone);
    row.classList.toggle("you", c.id === show.follow);
    row.setAttribute("aria-pressed", c.id === show.follow);
    row.children[0].textContent = gone ? "" : n + 1;
    const gap = running && lap ? c.clock[lap - 1] - lead : 0;
    row.children[3].textContent = gone ? "Out" : !running ? "Lapped" : n && lap ? `+${gap.toFixed(1)}` : "";
    row.children[4].className = tires ? `tire ${tires.tire}` : "";
    row.children[4].textContent = tires ? tires.tire[0] : "";
    return { c, n, gap, running, gone, tires };
  });
  drawFocus(now, lap);
  document.querySelectorAll("#lineup button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.id === show.follow));
  const name = lap >= d.laps ? "Finish" : lap ? `Lap ${lap} of ${d.laps}` : "Grid";
  $("#lapno").textContent = name;
  $("#scrub").setAttribute("aria-valuetext", lap ? name : "Starting grid");
  const slow = d.slow.find(([, a, b]) => lap >= a && lap <= b);
  $("#flag").hidden = !slow;
  if (slow) { $("#flag").textContent = SLOW[slow[0]]; $("#flag").className = `flag ${slow[0]}`; }
  const told = d.moments.filter((m) => m.lap <= lap).reverse();
  // The newest story also shows on the picture for two laps.
  const news = told[0] && lap - told[0].lap < 2 ? told[0].text : "";
  $("#caption").hidden = !news;
  $("#caption").textContent = news;
  $("#feed").innerHTML = put([lap >= d.laps && ending(), told.length ? told.map((m) => html`<li class="${m.kind}"><span class="num">Lap ${m.lap}</span><span class="tag">${KIND[m.kind]}</span><span>${m.text}</span></li>`)
    : html`<li class="muted">The story appears here as the race runs.</li>`]);
}

// The driver being followed: place, neighbors, tires and last lap.
function drawFocus(now, lap) {
  const at = now.findIndex((x) => x.c.id === show.follow), { c, n, gap, running, gone, tires } = now[at], d = c.driver;
  const near = (x, word) => x && x.running && running && lap ? html`<div><dt>${word}</dt><dd>${x.c.driver.last}, ${Math.abs(x.gap - gap).toFixed(1)} s</dd></div>` : "";
  const moved = (c.grid || now.length) - (n + 1);
  $("#focus").innerHTML = put(html`<div class="panel focus" style="${teamStyle(d.team_id)}">${face(d)}<div><h2>${full(d)}</h2><p class="muted">${d.team}</p></div>
    <strong class="big num">${gone ? "Out" : `P${n + 1}`}</strong>
    <dl class="facts">${lap && !gone ? html`<div><dt>Since the start</dt><dd>${moved > 0 ? `Up ${moved}` : moved < 0 ? `Down ${-moved}` : "Same place"}</dd></div>` : ""}
      ${near(now[at - 1], "Car ahead")}${near(now[at + 1], "Car behind")}
      ${tires && !gone && html`<div><dt>Tires</dt><dd>${tires.tire[0] + tires.tire.slice(1).toLowerCase()}${lap ? `, ${plural(Math.max(1, lap - tires.from + 1 + tires.age), "lap")} old` : ""}</dd></div>`}
      ${lap > 1 && running ? html`<div><dt>Last lap</dt><dd>${lapTime(c.clock[lap - 1] - c.clock[lap - 2])}</dd></div>` : ""}</dl></div>`);
}

function ending() {
  const { race: r, next } = show.data, travel = asOf() === key(r);
  return html`<li class="ending"><div class="actions">${travel && next ? html`<button class="btn primary" data-act="travel" data-race="${key(next)}">On to the ${next.name}${arrow}</button>` : ""}
    ${hiddenFrom(r.season, r.round) && !travel ? html`<button class="btn primary" data-act="seen" data-race="${key(r)}" data-go="/race/${r.season}/${r.round}">Show the result everywhere${arrow}</button>`
    : !travel && html`<a class="btn" href="/race/${r.season}/${r.round}">Official result</a><a class="btn" href="/whatif/${r.season}/${r.round}">Change the strategy</a>`}</div></li>`;
}

function label() { const b = $("#playrace"); if (b) b.textContent = show.playing ? "Pause" : show.at >= show.data.laps ? "Watch again" : show.at ? "Resume" : "Play"; }
export function playRace() {
  if (show.at >= show.data.laps) { show.at = 0; show.open = false; }
  show.playing = !show.playing;
  label();
  const lights = $("#lights");
  lights.hidden = true;
  if (!show.playing) { if (!show.at) { show.open = false; draw(); } return; }
  const id = ++show.run;
  let last = performance.now(), part = show.at, wait = show.at || still.matches ? 0 : LIGHTS;
  show.open = true;
  show.moved = false;
  requestAnimationFrame(function frame(now) {
    if (id !== show.run || !show.playing || !$("#tower")) return;
    const step = Math.max(0, Math.min(now - last, 250));
    last = now;
    if (show.moved) { part = show.at; show.moved = false; wait = 0; lights.hidden = true; }
    if (wait > 0) {                       // five red lights, then go
      wait -= step;
      lights.hidden = wait <= 0;
      [...lights.children].forEach((x, i) => x.classList.toggle("on", (LIGHTS - wait) / 600 > i));
    } else part = Math.min(show.data.laps, part + step / 1000 / show.pace);
    show.at = still.matches ? Math.floor(part) : part;      // no gliding with reduced motion
    draw();
    if (show.at >= show.data.laps) { show.playing = false; label(); return; }
    requestAnimationFrame(frame);
  });
}
export function setSpeed({ x }) {
  show.pace = Number(x);
  localStorage.setItem("pace", x);
  document.querySelectorAll("[data-act=speed]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.x === x));
  $("#length").textContent = `The whole race takes ${minutes(show.data.laps)}.`;
}
export function followCar({ id }) { show.follow = id; show.lap = -1; draw(); }
export function zoom() {
  show.close = !show.close;
  $("#zoom").textContent = show.close ? "Whole track" : "Zoom in";
  if (!show.at) show.open = true;         // show the cars on the grid instead of the list
  draw();
}
addEventListener("resize", () => { if ($("#pins") && show.data) draw(); });
document.addEventListener("input", ({ target }) => {
  if (target.id !== "scrub") return;
  show.at = Number(target.value);
  show.open = false;
  show.moved = true;
  draw();
  label();
});
// Draw the grid as soon as the page is in place.
export const ready = () => { if ($("#tower") && $("#scrub")) { show.lap = -1; draw(); } };

// --------------------------------------------------------------------- what if
const lab = { data: null, who: null, rival: null, tried: null, duel: null };
const tireWord = (t) => t === "WET" ? "full wet" : t.toLowerCase();
const planText = (p) => `${tireWord(p.start)}${p.stops.map((s) => `, lap ${s.lap} ${tireWord(s.tire)}`).join("")}`;

// In a wet race: how much faster intermediates were than slicks on each lap.
function rainChart(gained) {
  const high = Math.max(2, ...gained), low = Math.min(-2, ...gained);
  const step = [2, 5, 10, 20].find((x) => (high - low) / x <= 5) || 50, min = Math.floor(low / step) * step, max = Math.ceil(high / step) * step;
  const say = (v) => Math.abs(v) < 0.5 ? "about even" : v > 0 ? `intermediates ${v.toFixed(1)} s faster` : `slicks ${(-v).toFixed(1)} s faster`;
  return html`<section class="section"><h2>How wet it was</h2><p>It rained in this race, so you can choose intermediates and full wets too. Above zero, intermediates were the faster tire on that lap. Once a car uses rain tires, the rule that it must use two different dry tires no longer applies.</p>
    <div class="panel">${lineChart({ still: true, dots: false, series: [{ name: "Intermediates against slicks", short: "Inters", color: "var(--s1)", values: gained }], labels: gained.map((_, i) => i + 1), titles: gained.map((_, i) => `Lap ${i + 1}`), min, max, ticks: Array.from({ length: Math.round((max - min) / step) + 1 }, (_, i) => min + i * step), format: say, label: "Seconds per lap that intermediates gained on slick tires, lap by lap. Above zero, intermediates were faster." })}</div>
    <p class="muted small">Measured from this race's own lap times wherever cars on both kinds of tire were running, allowing for each driver's usual pace. Where everyone was on the same kind, the other is assumed to have been clearly slower. Rain races are less predictable, so the ranges below are wider.</p></section>`;
}
const spread = (o) => o.from === o.to ? `P${o.place}` : `P${o.from} to P${o.to}`;
const seconds = (s) => Math.abs(s) < 0.05 ? "about the same time" : `about ${Math.abs(s).toFixed(1)} s ${s < 0 ? "faster" : "slower"}`;

export async function whatIf([s, r], query) {
  if (!r) { [s, r] = [state.status.latest[0].season, state.status.latest[0].round]; }
  if (hiddenFrom(Number(s), Number(r))) {
    return html`<div class="narrow">${head("No spoilers", "This page would give away a result you have not seen yet.")}<a class="btn primary" href="/replay/${Number(s)}/${Number(r)}">Watch the replay first${arrow}</a></div>`;
  }
  const d = await api(`whatif/${Number(s)}/${Number(r)}`), { race } = d;
  document.title = `What if: ${race.name} ${race.season}`;
  const top = head(`What if? ${race.name} ${race.season}`, "Change one driver's tires and pit stops, see who they would have beaten, and find out what went wrong.", html`<a class="btn" href="/relive/${race.season}">Other races</a>`);
  if (d.problem) return html`${top}${empty(`${d.problem} Try another race.`)}`;
  lab.data = d;
  lab.who = d.drivers.find((x) => x.id === query.get("driver")) || d.drivers.find((x) => x.id === state.me?.favorite) || d.drivers.find((x) => x.place === 2) || d.drivers[0];
  // Compare with the car that finished just ahead, or with second place for the winner.
  const at = d.drivers.indexOf(lab.who);
  lab.rival = d.drivers[at ? at - 1 : 1]?.id;
  lab.tried = lab.who.plan;
  if (lab.rival) await loadDuel();
  loadEditor({ laps: d.laps, tires: d.tires, pit: d.pit, choices: d.choices }, lab.who.plan, () => $("#lab") && ($("#lab").innerHTML = put(workbench())));
  return html`${top}<div class="stack"><div class="setup"><aside class="section">${trackMap(race.circuit_id, "loop")}
      <label>Driver<select data-query="driver">${d.drivers.map((x) => html`<option value="${x.id}" ${x === lab.who ? "selected" : ""}>P${x.place} ${x.driver.first} ${x.driver.last}</option>`)}</select></label>
      <div>${driver(lab.who.driver)}</div><dl class="facts"><div><dt>Really finished</dt><dd>P${lab.who.place}</dd></div><div><dt>Started</dt><dd>${lab.who.grid ? `P${lab.who.grid}` : "Pit lane"}</dd></div></dl>
      <p class="muted small">Real strategy: ${planText(lab.who.plan)}.${d.slow.length ? ` The field was slowed on ${d.slow.length === 1 ? "lap" : "laps"} ${d.slow.join(", ")}, when a stop costs about a third less.` : " There was no safety car."}</p></aside>
      <div class="section" style="gap:22px" id="lab">${workbench()}</div></div>
    ${d.rain && rainChart(d.rain)}
    <div id="answer" aria-live="polite"></div>
    ${lab.rival && html`<section class="section" id="duel">${duelView()}</section>`}
    <section class="section"><h2>How far to trust this</h2><p>The other cars keep their real race times. Your change is priced with tire wear and pit times fitted to real laps, then scaled to what strategy has really been worth between teammates, which is about two thirds of the paper value. Traffic, team orders and rivals reacting are not simulated, so we show a likely range.</p>
      <p class="muted">We checked it on 96 pairs of teammates whose strategies differed a lot. In 71% of them, the driver with the better strategy on paper really did gain time, after allowing for pace and grid position. So it is a good guide, and it is wrong more than one time in four.</p></section></div>`;
}
const workbench = () => {
  const same = JSON.stringify(currentPlan()) === JSON.stringify(lab.who.plan);
  return html`${editor()}<div class="actions"><button class="btn primary" data-act="try" ${same ? "disabled" : ""}>See what happens${arrow}</button>${!same && html`<button class="btn" data-act="real-plan">Back to the real strategy</button>`}</div>`;
};
export function realPlan() {
  loadEditor(null, lab.who.plan);
  $("#answer").innerHTML = "";
  lab.tried = lab.who.plan;
  return lab.rival && showDuel();
}
export function tryLesson({ i }) {
  loadEditor(null, lab.duel.lessons.driver[i].plan);
  return tryPlan();
}
export function bestPlan() { loadEditor(null, lab.best); return tryPlan(); }
export async function tryPlan() {
  const { race } = lab.data, who = lab.who;
  const a = await api(`whatif/${race.season}/${race.round}`, "POST", { driver: who.id, plan: currentPlan() });
  if (lab.who !== who) return;
  lab.tried = a.plan;
  if (lab.rival) await showDuel();
  if (!$("#answer")) return;
  lab.best = a.best.plan;
  const d = lab.who.driver, gain = a.actual - a.place, isBest = JSON.stringify(a.best.plan) === JSON.stringify(a.plan);
  $("#answer").innerHTML = put(html`<section class="panel feature answer" style="${teamStyle(d.team_id)}"><p class="muted">${d.last} on ${planText(a.plan)}</p>
    <div class="swap"><div><span class="muted small">Really</span><b>P${a.actual}</b></div>${arrow}<div><span class="muted small">Most likely</span><b>P${a.place}</b></div></div>
    <p>${gain > 0 ? `${plural(gain, "place")} better` : gain < 0 ? `${plural(-gain, "place")} worse` : "No change in place"}, ${seconds(a.seconds)}. Likely range: ${spread(a)}. ${a.actual !== 1 && a.win >= 0.05 ? `It wins the race in ${Math.round(a.win * 100)}% of our runs.` : ""}</p>
    ${isBest ? html`<p class="muted">This is the best call with hindsight, knowing when the safety cars${a.wet ? " and the rain" : ""} came.</p>` : a.best.seconds < -0.05 && html`<p class="muted">Best call with hindsight: ${planText(a.best.plan)}, ${seconds(a.best.seconds)} than the real strategy, ${spread(a.best)}.</p><div class="actions"><button class="btn slim" data-act="best-plan">Try the best call</button></div>`}</section>
    ${rivalTable(a)}`);
  $("#answer").scrollIntoView({ block: "start", behavior: still.matches ? "auto" : "smooth" });
}

const names = (list) => list.length < 2 ? list.join("") : `${list.slice(0, -1).join(", ")} and ${list.at(-1)}`;
function rivalTable(a) {
  const beaten = a.rivals.filter((r) => !r.was_ahead && r.ahead >= 0.5), lost = a.rivals.filter((r) => r.was_ahead && r.ahead < 0.5);
  const who = (list) => names(list.map((r) => r.driver.last)), me = lab.who.driver.last;
  return html`<section class="section"><h2>Against every other driver</h2>
    <p>${beaten.length ? `${me} would probably have beaten ${who(beaten)}, who really finished ahead.` : a.actual === 1 ? `${me} already beat everyone.` : `${me} would probably not have beaten anyone who really finished ahead.`}${lost.length ? ` ${who(lost)} would probably have got past.` : ""}</p>
    <div class="panel scroll"><table class="chances"><thead><tr><th>Place</th><th>Driver</th><th class="wide">Their real strategy</th><th class="r">Chance to beat them</th><th class="wide"></th></tr></thead>
    <tbody>${a.rivals.map((r) => html`<tr><td class="place">${r.place}</td><td>${driver(r.driver, false)}${beaten.includes(r) ? html`<span class="tag good">Now beaten</span>` : lost.includes(r) ? html`<span class="tag">Now ahead</span>` : ""}</td>
      <td class="wide">${r.plan ? strip(r.plan, lab.data.laps) : html`<span class="muted small">Incomplete data</span>`}</td>
      <td><div class="chance"><span><i style="width:${Math.max(r.ahead * 100, 0.5).toFixed(1)}%"></i></span><span>${pct(r.ahead)}</span></div></td>
      <td class="r wide">${r.plan ? html`<button class="btn slim" data-act="rival" data-id="${r.id}" aria-label="Compare with ${full(r.driver)}">Compare</button>` : ""}</td></tr>`)}</tbody></table></div></section>`;
}

// ---------------------------------------------------------------- head to head
async function loadDuel() {
  const { race } = lab.data, { who, rival } = lab;
  const found = await api(`duel/${race.season}/${race.round}`, "POST", { driver: who.id, rival, plan: lab.tried });
  if (lab.who === who && lab.rival === rival) lab.duel = found;
}
async function showDuel() { await loadDuel(); if ($("#duel")) $("#duel").innerHTML = put(duelView()); }
export async function compareWith({ id }) {
  lab.rival = id;
  await showDuel();
  $("#duel")?.scrollIntoView({ block: "start", behavior: still.matches ? "auto" : "smooth" });
  $("#rival")?.focus({ preventScroll: true });
}

const PARTS = { strategy: "Tires and pit timing", pits: "Time in the pit lane", rest: "Pace, traffic and everything else" };
function duelView() {
  const d = lab.duel, a = lab.who, b = lab.data.drivers.find((x) => x.id === d.rival), A = a.driver.last, B = b.driver.last;
  const size = Math.abs(d.gap).toFixed(1), changed = Boolean(d.laps.plan), way = Math.sign(d.gap) || 1;
  const parts = Object.entries(d.parts).filter(([, v]) => v != null), top = Math.max(1, ...parts.map(([, v]) => Math.abs(v)));
  const worst = parts.reduce((x, y) => y[1] * way > x[1] * way ? y : x);
  const side = (x) => html`<div class="side" style="${teamStyle(x.driver.team_id)}">${face(x.driver)}<div><strong>${full(x.driver)}</strong><span class="muted small">P${x.place}, started ${x.grid ? `P${x.grid}` : "from the pit lane"}</span>${strip(x.plan, lab.data.laps)}</div></div>`;
  const odds = (value, text) => value == null ? "" : html`<div><b class="num">${pct(value)}</b><span class="muted small">${text}</span></div>`;
  const lessons = (list, x, mine) => html`<div class="panel feature"><h3>What ${x.driver.last} could have done better</h3>${list.length ? html`<ul class="lessons">${list.map((l, i) => html`<li><p>${l.text} <span class="muted">Worth about ${l.seconds.toFixed(1)} s.</span></p>${mine && html`<button class="btn slim" data-act="try-lesson" data-i="${i}" aria-label="Try it: ${l.text}">Try it</button>`}</li>`)}</ul>`
    : html`<p class="muted">No single change to the strategy was worth more than a second. The time was won or lost on track.</p>`}</div>`;
  const values = [...d.laps.real, ...(d.laps.plan || [])], high = Math.max(1, ...values), low = Math.min(-1, ...values);
  const step = [1, 2, 5, 10, 20, 50, 100].find((x) => (high - low) / x <= 5) || 200, min = Math.floor(low / step) * step, max = Math.ceil(high / step) * step;
  const series = [{ name: "Really", short: "Real", color: "var(--s1)", values: d.laps.real }];
  if (changed) series.push({ name: "Your strategy", short: "Yours", color: "var(--s2)", values: d.laps.plan });
  const gapText = (v) => Math.abs(v) < 0.05 ? "level" : `${v > 0 ? A : B} ahead by ${Math.abs(v).toFixed(1)} s`;
  return html`<div class="title"><h2>Head to head</h2><label class="inline">Compare ${A} with<select id="rival">${lab.data.drivers.filter((x) => x !== a).map((x) => html`<option value="${x.id}" ${x === b ? "selected" : ""}>P${x.place} ${full(x.driver)}</option>`)}</select></label></div>
    <div class="panel versus">${side(a)}<strong class="num">${size} s</strong>${side(b)}</div>
    ${changed && html`<div class="panel feature answer" style="${teamStyle(a.driver.team_id)}"><h3>With your strategy, how often does ${A} beat ${B}?</h3><div class="odds">${odds(d.ahead.real, `if ${B} changes nothing`)}${odds(d.ahead.best, `if ${B} also makes the best call`)}${odds(d.ahead.same, `if ${B} copies your strategy`)}</div></div>`}
    <div class="cols"><div class="panel feature"><h3>Where the time really went</h3><p>${A} finished ${size} s ${d.gap > 0 ? "behind" : "ahead of"} ${B}. The biggest reason: ${PARTS[worst[0]].toLowerCase()}.</p>
      <dl class="split">${parts.map(([k, v]) => html`<div><dt>${PARTS[k]}</dt><dd>${Math.abs(v) < 0.05 ? "Even" : `${v > 0 ? "Lost" : "Gained"} ${Math.abs(v).toFixed(1)} s`}</dd><span class="${v > 0 ? "lost" : "won"}" aria-hidden="true"><i style="width:${(Math.abs(v) / top * 50).toFixed(1)}%"></i></span></div>`)}</dl>
      <p class="muted small">Seen from ${A}'s side. ${d.parts.pits == null ? "Pit lane times are missing for this race." : "Pit lane times are measured, against the usual stop."} The tire figure is our estimate, and the last line is whatever is left.</p></div>
      ${lessons(d.lessons.driver, a, true)}</div>
    <div class="section"><h3>The gap, lap by lap</h3><p class="muted small">Above zero, ${A} is ahead. ${changed ? "The orange line estimates your strategy, before luck and traffic." : "Try another strategy to add it to the chart."}</p><div class="panel">${lineChart({ still: true, dots: false, series, labels: d.laps.real.map((_, i) => i + 1), titles: d.laps.real.map((_, i) => `Lap ${i + 1}`), min, max, ticks: Array.from({ length: Math.round((max - min) / step) + 1 }, (_, i) => min + i * step), format: gapText, label: `Gap in seconds between ${A} and ${B} after each lap. Above zero, ${A} is ahead.` })}</div></div>
    ${lessons(d.lessons.rival, b, false)}
    <p class="muted small">These are estimates made with hindsight. Teams did not know when a safety car would come or how long tires would last. The chart leaves out time penalties added after the flag.</p>`;
}
document.addEventListener("change", ({ target }) => { if (target.id === "rival") compareWith({ id: target.value }); });

// -------------------------------------------------------------------- pit wall
export function pitWallTable(d) {
  if (!d.teams.length) return empty(d.season < d.first_season ? `Pit stop data starts in ${d.first_season}.` : "Pit stop figures appear after the first race of the season.");
  const signed = (v) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(2)} s`;
  return html`<div class="section"><p class="muted">Real pit stops in ${plural(d.races, "race")}, compared with the usual stop at the same race. Red flags are left out.</p>
    <div class="panel scroll"><table><thead><tr><th>Rank</th><th>Team</th><th class="r">Pit lane vs usual</th><th class="r wide">Stationary</th><th class="r">Slow stops</th><th class="r wide">Stops</th></tr></thead>
    <tbody>${d.teams.map((t, i) => html`<tr><td class="place">${i + 1}</td><td><div class="driver" style="${teamStyle(t.team_id)}"><span><strong>${t.team}</strong></span></div></td><td class="r">${signed(t.lane)}</td><td class="r wide">${t.still ? `${t.still.toFixed(1)} s` : "–"}</td><td class="r">${Math.round(t.slow * 100)}%</td><td class="r wide">${t.stops}</td></tr>`)}</tbody></table></div>
    <p class="muted small">Typical (median) values. A slow stop costs over four seconds more than usual, which includes repairs and penalties served in the pits.</p></div>`;
}
