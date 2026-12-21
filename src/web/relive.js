// Relive: spoiler shield, time machine, race replays and the what-if machine.

import {
  $, api, arrow, asOf, current, day, driver, hiddenFrom, head, html, plural, put, remember,
  seasonPicker, state, teamStyle, trackMap,
} from "./core.js";
import { still } from "./motion.js";
import { editor, loadEditor, plan as currentPlan } from "./play.js";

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
const show = { data: null, at: 0, speed: 1, playing: false, lap: -1, run: 0 };
const SECONDS_PER_LAP = 1.6, ROW = 30;

export async function replay([season, round]) {
  const d = await api(`replay/${Number(season)}/${Number(round)}`), r = d.race;
  document.title = `Replay: ${r.name} ${season}`;
  // All cars share one clock. Each lap of the leader takes equally long on screen.
  const line = Array.from({ length: d.laps + 1 }, (_, n) => n ? Math.min(...d.drivers.map((c) => c.clock[n - 1] ?? Infinity)) : 0);
  // List cars by grid slot, because the data arrives in finishing order.
  d.drivers.sort((a, b) => (a.grid || 99) - (b.grid || 99));
  Object.assign(show, { data: { ...d, line }, at: 0, playing: false, lap: -1, run: show.run + 1 });
  return html`${head(`${r.name} ${season}`, "The real race, lap by lap. No spoilers until you press play.", rating(d))}
    <div class="stack"><section class="section"><div class="panel replay real"><div class="stage">${trackMap(r.circuit_id, "", html`<g id="cars"></g>`)}<div class="lapno" id="lapno">Grid</div><div class="flag" id="flag" hidden></div></div>
      <div class="tower" id="tower" style="height:${d.drivers.length * ROW + 24}px">${d.drivers.map((c, i) => html`<div style="${teamStyle(c.driver.team_id)};transform:translateY(${12 + i * ROW}px)" class="${state.me?.favorite === c.driver.id ? "you" : ""}"><b></b><span>${c.driver.last}</span><em></em><i></i></div>`)}</div></div>
      <div class="controls"><button class="btn primary" data-act="play-race" id="playrace">Play</button>
        <label class="scrub"><span class="sr">Lap</span><input type="range" id="scrub" min="0" max="${d.laps}" step="${still.matches ? 1 : 0.05}" value="0" aria-valuetext="Starting grid"></label>
        <div class="tabs speeds" role="group" aria-label="Speed">${[1, 2, 4].map((s) => html`<button data-act="speed" data-x="${s}" aria-pressed="${s === show.speed}">${s}×</button>`)}</div></div></section>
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

function draw() {
  const d = show.data, tower = $("#tower"), road = $(".real .road");
  if (!tower) return;
  const lap = Math.floor(show.at + 1e-6), clock = lap >= d.laps ? Infinity : d.line[lap] + (show.at - lap) * (d.line[lap + 1] - d.line[lap]);
  const group = $("#cars");
  if (road && group) {
    if (!group.children.length) {
      show.length = road.getTotalLength();
      group.innerHTML = put(d.drivers.map((c) => html`<circle r="${state.me?.favorite === c.driver.id ? 3.4 : 2.4}" class="car" style="${teamStyle(c.driver.team_id)}"/>`));
    }
    d.drivers.forEach((c, i) => {
      const at = Number.isFinite(clock) ? progress(c, clock) : c.clock.length, dot = group.children[i];
      // Before the start, cars line up behind the line in grid order.
      const place = at ? at % 1 : 0, p = road.getPointAtLength(((place - (show.at === 0 ? (i + 1) * 0.006 : 0) + 1) % 1) * show.length);
      dot.setAttribute("cx", p.x);
      dot.setAttribute("cy", p.y);
      dot.toggleAttribute("hidden", at >= c.clock.length && !c.finished);
    });
  }
  $("#scrub").value = show.at;
  if (lap === show.lap) return;
  show.lap = lap;
  const place = (c) => !lap ? (c.grid || 99) : c.places[lap - 1] ?? 100 + (d.laps - c.clock.length) + (c.finished ? 0 : 50);
  const order = d.drivers.map((c, i) => i).sort((a, b) => place(d.drivers[a]) - place(d.drivers[b]) || a - b);
  const lead = lap ? d.line[lap] : 0;
  order.forEach((i, n) => {
    const c = d.drivers[i], row = tower.children[i], running = !lap || c.clock.length >= lap, gone = !running && !c.finished;
    const tires = c.stints.find((s) => Math.max(1, lap) >= s.from && Math.max(1, lap) <= s.to) || c.stints.at(-1);
    row.style.transform = `translateY(${12 + n * ROW}px)`;
    row.classList.toggle("gone", gone);
    row.children[0].textContent = gone ? "" : n + 1;
    const gap = running && lap ? c.clock[lap - 1] - lead : 0;
    row.children[2].textContent = gone ? "Out" : !running ? "Lapped" : n && lap ? `+${gap.toFixed(1)}` : "";
    row.children[3].className = tires ? `tire ${tires.tire}` : "";
    row.children[3].textContent = tires ? tires.tire[0] : "";
  });
  const name = lap >= d.laps ? "Finish" : lap ? `Lap ${lap} of ${d.laps}` : "Grid";
  $("#lapno").textContent = name;
  $("#scrub").setAttribute("aria-valuetext", lap ? name : "Starting grid");
  const slow = d.slow.find(([, a, b]) => lap >= a && lap <= b);
  $("#flag").hidden = !slow;
  if (slow) { $("#flag").textContent = SLOW[slow[0]]; $("#flag").className = `flag ${slow[0]}`; }
  const told = d.moments.filter((m) => m.lap <= lap).reverse();
  $("#feed").innerHTML = put([lap >= d.laps && ending(), told.length ? told.map((m) => html`<li class="${m.kind}"><span class="num">Lap ${m.lap}</span><span class="tag">${KIND[m.kind]}</span><span>${m.text}</span></li>`)
    : html`<li class="muted">The story appears here as the race runs.</li>`]);
}

function ending() {
  const { race: r, next } = show.data, travel = asOf() === key(r);
  return html`<li class="ending"><div class="actions">${travel && next ? html`<button class="btn primary" data-act="travel" data-race="${key(next)}">On to the ${next.name}${arrow}</button>` : ""}
    ${hiddenFrom(r.season, r.round) && !travel ? html`<button class="btn primary" data-act="seen" data-race="${key(r)}" data-go="/race/${r.season}/${r.round}">Show the result everywhere${arrow}</button>`
    : !travel && html`<a class="btn" href="/race/${r.season}/${r.round}">Official result</a><a class="btn" href="/whatif/${r.season}/${r.round}">Change the strategy</a>`}</div></li>`;
}

function label() { const b = $("#playrace"); if (b) b.textContent = show.playing ? "Pause" : show.at >= show.data.laps ? "Watch again" : show.at ? "Resume" : "Play"; }
export function playRace() {
  if (show.at >= show.data.laps) show.at = 0;
  show.playing = !show.playing;
  label();
  if (!show.playing) return;
  const id = ++show.run;
  let last = performance.now(), part = show.at;
  requestAnimationFrame(function frame(now) {
    if (id !== show.run || !show.playing || !$("#tower")) return;
    if (show.moved) { part = show.at; show.moved = false; }
    part = Math.min(show.data.laps, part + Math.min(now - last, 250) / 1000 / SECONDS_PER_LAP * show.speed);
    last = now;
    show.at = still.matches ? Math.floor(part) : part;      // no gliding with reduced motion
    draw();
    if (show.at >= show.data.laps) { show.playing = false; label(); return; }
    requestAnimationFrame(frame);
  });
}
export function setSpeed({ x }) {
  show.speed = Number(x);
  document.querySelectorAll("[data-act=speed]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.x === x));
}
document.addEventListener("input", ({ target }) => {
  if (target.id !== "scrub") return;
  show.at = Number(target.value);
  show.moved = true;
  draw();
  label();
});
// Draw the grid as soon as the page is in place.
export const ready = () => { if ($("#tower") && $("#scrub")) { show.lap = -1; draw(); } };

// --------------------------------------------------------------------- what if
const lab = { data: null, who: null };
const planText = (p) => `${p.start.toLowerCase()}${p.stops.map((s) => `, lap ${s.lap} ${s.tire.toLowerCase()}`).join("")}`;
const spread = (o) => o.from === o.to ? `P${o.place}` : `P${o.from} to P${o.to}`;
const seconds = (s) => Math.abs(s) < 0.05 ? "about the same time" : `about ${Math.abs(s).toFixed(1)} s ${s < 0 ? "faster" : "slower"}`;

export async function whatIf([s, r], query) {
  if (!r) { [s, r] = [state.status.latest[0].season, state.status.latest[0].round]; }
  if (hiddenFrom(Number(s), Number(r))) {
    return html`<div class="narrow">${head("No spoilers", "This page would give away a result you have not seen yet.")}<a class="btn primary" href="/replay/${Number(s)}/${Number(r)}">Watch the replay first${arrow}</a></div>`;
  }
  const d = await api(`whatif/${Number(s)}/${Number(r)}`), { race } = d;
  document.title = `What if: ${race.name} ${race.season}`;
  const top = head(`What if? ${race.name} ${race.season}`, "Change one driver's tires and pit stops and see where they would probably have finished.", html`<a class="btn" href="/relive/${race.season}">Other races</a>`);
  if (d.problem) return html`${top}${empty(`${d.problem} Try another race.`)}`;
  lab.data = d;
  lab.who = d.drivers.find((x) => x.id === query.get("driver")) || d.drivers.find((x) => x.id === state.me?.favorite) || d.drivers.find((x) => x.place === 2) || d.drivers[0];
  loadEditor({ laps: d.laps, tires: d.tires, pit: d.pit }, lab.who.plan, () => $("#lab") && ($("#lab").innerHTML = put(workbench())));
  return html`${top}<div class="stack"><div class="setup"><aside class="section">${trackMap(race.circuit_id, "loop")}
      <label>Driver<select data-query="driver">${d.drivers.map((x) => html`<option value="${x.id}" ${x === lab.who ? "selected" : ""}>P${x.place} ${x.driver.first} ${x.driver.last}</option>`)}</select></label>
      <div>${driver(lab.who.driver)}</div><dl class="facts"><div><dt>Really finished</dt><dd>P${lab.who.place}</dd></div><div><dt>Started</dt><dd>${lab.who.grid ? `P${lab.who.grid}` : "Pit lane"}</dd></div></dl>
      <p class="muted small">Real strategy: ${planText(lab.who.plan)}.${d.slow.length ? ` The field was slowed on ${d.slow.length === 1 ? "lap" : "laps"} ${d.slow.join(", ")}, when a stop costs about a third less.` : " There was no safety car."}</p></aside>
      <div class="section" style="gap:22px" id="lab">${workbench()}</div></div>
    <div id="answer" aria-live="polite"></div>
    <section class="section"><h2>How far to trust this</h2><p>The other cars keep their real race times. Your change is priced with tire wear and pit times fitted to real laps, then scaled to what strategy has really been worth between teammates, which is about two thirds of the paper value. Traffic, team orders and rivals reacting are not simulated, so we show a likely range.</p>
      <p class="muted">We checked it on 96 pairs of teammates whose strategies differed a lot. In 71% of them, the driver with the better strategy on paper really did gain time, after allowing for pace and grid position. So it is a good guide, and it is wrong more than one time in four.</p></section></div>`;
}
const workbench = () => {
  const same = JSON.stringify(currentPlan()) === JSON.stringify(lab.who.plan);
  return html`${editor()}<div class="actions"><button class="btn primary" data-act="try" ${same ? "disabled" : ""}>See what happens${arrow}</button>${!same && html`<button class="btn" data-act="real-plan">Back to the real strategy</button>`}</div>`;
};
export function realPlan() { loadEditor(null, lab.who.plan); $("#answer").innerHTML = ""; }
export function bestPlan() { loadEditor(null, lab.best); return tryPlan(); }
export async function tryPlan() {
  const { race } = lab.data, a = await api(`whatif/${race.season}/${race.round}`, "POST", { driver: lab.who.id, plan: currentPlan() });
  if (!$("#answer")) return;
  lab.best = a.best.plan;
  const d = lab.who.driver, gain = a.actual - a.place, isBest = JSON.stringify(a.best.plan) === JSON.stringify(a.plan);
  $("#answer").innerHTML = put(html`<section class="panel feature answer" style="${teamStyle(d.team_id)}"><p class="muted">${d.last} on ${planText(a.plan)}</p>
    <div class="swap"><div><span class="muted small">Really</span><b>P${a.actual}</b></div>${arrow}<div><span class="muted small">Most likely</span><b>P${a.place}</b></div></div>
    <p>${gain > 0 ? `${plural(gain, "place")} better` : gain < 0 ? `${plural(-gain, "place")} worse` : "No change in place"}, ${seconds(a.seconds)}. Likely range: ${spread(a)}. ${a.actual !== 1 && a.win >= 0.05 ? `It wins the race in ${Math.round(a.win * 100)}% of our runs.` : ""}</p>
    ${isBest ? html`<p class="muted">This is the best call with hindsight, knowing when the safety cars came.</p>` : a.best.seconds < -0.05 && html`<p class="muted">Best call with hindsight: ${planText(a.best.plan)}, ${seconds(a.best.seconds)} than the real strategy, ${spread(a.best)}.</p><div class="actions"><button class="btn slim" data-act="best-plan">Try the best call</button></div>`}</section>`);
  $("#answer").scrollIntoView({ block: "nearest", behavior: still.matches ? "auto" : "smooth" });
}

// -------------------------------------------------------------------- pit wall
export function pitWallTable(d) {
  if (!d.teams.length) return empty(d.season < d.first_season ? `Pit stop data starts in ${d.first_season}.` : "Pit stop figures appear after the first race of the season.");
  const signed = (v) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(2)} s`;
  return html`<div class="section"><p class="muted">Real pit stops in ${plural(d.races, "race")}, compared with the usual stop at the same race. Red flags are left out.</p>
    <div class="panel scroll"><table><thead><tr><th>Rank</th><th>Team</th><th class="r">Pit lane vs usual</th><th class="r wide">Stationary</th><th class="r">Slow stops</th><th class="r wide">Stops</th></tr></thead>
    <tbody>${d.teams.map((t, i) => html`<tr><td class="place">${i + 1}</td><td><div class="driver" style="${teamStyle(t.team_id)}"><span><strong>${t.team}</strong></span></div></td><td class="r">${signed(t.lane)}</td><td class="r wide">${t.still ? `${t.still.toFixed(1)} s` : "–"}</td><td class="r">${Math.round(t.slow * 100)}%</td><td class="r wide">${t.stops}</td></tr>`)}</tbody></table></div>
    <p class="muted small">Typical (median) values. A slow stop costs over four seconds more than usual, which includes repairs and penalties served in the pits.</p></div>`;
}
