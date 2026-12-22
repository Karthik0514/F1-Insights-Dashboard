// One function per page. Each returns the page's markup.

import {
  $, OUTCOME, api, arrow, asOf, avatar, comparison, current, day, driver, face, finish, followButton, full, head,
  hiddenFrom, html, joinActions, lineChart, media, mine, pct, plural, podium, points, predictionTable, put,
  raceIso, resultTable, seasonPicker, standingsTable, state, tag, teamStyle, trackMap, when,
} from "./core.js";
import { expertTable, missList, raceStrategies, strategyTab, telemetryTab } from "./insights.js";
import { podiumSteps, strip } from "./play.js";
import { pitWallTable } from "./relive.js";

const BASIS = {
  grid: "Uses the official starting grid and only races held before this one.",
  qualifying: "Uses the qualifying order. Grid penalties are not included.",
  form: "Uses recent form only. It will update after practice and qualifying.",
  practice: "Uses recent form and race pace in practice. It will update after qualifying.",
};
const SESSIONS = {
  FirstPractice: "Practice 1", SecondPractice: "Practice 2", ThirdPractice: "Practice 3",
  SprintQualifying: "Sprint qualifying", SprintShootout: "Sprint qualifying",
  Sprint: "Sprint", Qualifying: "Qualifying",
};
const seasonOr = async (value) => Number(value) || (await api("home")).season;
const empty = (text) => html`<div class="panel empty"><p>${text}</p></div>`;

// --------------------------------------------------------------------- home
const opening = (circuit, driverId, copy) => {
  const { scenes, drivers } = state.status.media, scene = scenes.hero, photo = drivers[driverId];
  const video = scene && /\.(mp4|webm)$/i.test(scene);
  return html`<section class="opening">${scene ? media(scene, "scene") : !photo && trackMap(circuit, "draw")}
    ${!scene && photo && html`<img class="portrait" src="${photo}" alt="">`}<div class="shade"></div>
    <div class="wrap"><div class="copy">${copy}</div>${video && html`<button class="btn slim pause" data-act="pause">Pause video</button>`}</div></section>`;
};

// In the time machine the page opens on the race of that morning.
function morning({ race, prediction }) {
  const link = `/race/${race.season}/${race.round}`;
  return opening(race.circuit_id, prediction?.drivers[0].driver.id, html`<p>Round ${race.round}, ${race.locality}, ${race.country}</p><h1>${race.name}</h1>
    <p class="muted">${when(race)}</p>
    <dl class="facts"><div><dt>It is</dt><dd>Race morning</dd></div>${prediction && html`<div><dt>Our favorite</dt><dd>${prediction.drivers[0].driver.last}, ${pct(prediction.drivers[0].win)}</dd></div>`}</dl>
    <div class="actions"><a class="btn primary" href="/replay/${race.season}/${race.round}">Watch the race${arrow}</a><a class="btn" href="${link}">Race details</a></div>`);
}

function welcome(d) {
  const newest = state.status.latest[0];
  return opening(d.last?.race.circuit_id, d.champion?.entity_id, html`<h1>Relive every race. Rewrite the strategy.</h1>
    <p class="lead">Watch real Formula 1 races lap by lap without spoilers, then change the pit stops and see who you would have beaten. Free, made for fans.</p>
    <div class="actions">${newest && html`<a class="btn primary" href="/replay/${newest.season}/${newest.round}">Watch the ${newest.name}${arrow}</a>`}<a class="btn" href="/play">Play today's games</a></div>`);
}

// A large panel about one driver, in the team's color.
const spotlight = (d, label, body, link) => html`<article class="spot" style="${teamStyle(d.team_id)}">${face(d)}<div class="copy"><p>${label}</p><h3><a href="/driver/${d.id}">${full(d)}</a></h3>${body}${link}</div></article>`;

function latest(d) {
  const { champion, last } = d, leader = d.drivers[0], over = champion?.season === d.season;
  const top = over ? champion : leader, second = d.drivers[1];
  const behind = over ? champion.second : second && { last: second.driver.last, behind: leader.points - second.points };
  const [winner, ...others] = last?.podium || [], race = last?.race;
  const start = winner && (winner.grid === 1 ? "Won from pole position" : winner.grid ? `Won from P${winner.grid} on the grid` : "Won from the pit lane");
  return html`<section class="section"><div class="title"><h2>${over ? `The ${d.season} season` : `${d.season}: ${d.races_done} of ${d.races_total} races done`}</h2><a href="/races/${d.season}">All races</a></div>
    <div class="spots">${top && spotlight(top.driver, over ? `${d.season} world champion` : "Championship leader", html`<dl class="facts"><div><dt>Points</dt><dd>${points(top.points)}</dd></div><div><dt>Wins</dt><dd>${top.wins}</dd></div>${behind && html`<div><dt>Ahead of ${behind.last} by</dt><dd>${points(behind.behind)}</dd></div>`}</dl>
        ${!over && champion && html`<p class="muted">Reigning champion: ${full(champion.driver)}, ${champion.season}</p>`}`, html`<div class="actions"><a class="btn" href="/standings/${d.season}">${over ? "Final standings" : "Standings"}${arrow}</a></div>`)}
      ${winner && spotlight(winner.driver, `${race.name} winner`, html`<p class="muted">${day(raceIso(race))}. ${start}.</p>
        <ol class="others">${others.map((r) => html`<li><b class="num">${r.position}</b>${driver(r.driver, false)}<span class="num muted">${r.time}</span></li>`)}</ol>`, html`<div class="actions"><a class="btn" href="/race/${race.season}/${race.round}">Full result${arrow}</a></div>`)}</div></section>`;
}

// The next race: our podium, the forecast and the strategy we would race.
const TIRE = { SOFT: "soft", MEDIUM: "medium", HARD: "hard" };
export function planText(plan, laps) {
  const ends = [...plan.stops.map((s) => s.lap), laps], tires = [plan.start, ...plan.stops.map((s) => s.tire)];
  return tires.map((t, i) => `${i ? "then " : "Start on "}${TIRE[t]}${i < ends.length - 1 ? ` to lap ${ends[i]}` : " to the flag"}`).join(", ");
}
const stopWord = (n) => n === 1 ? "One stop" : n === 2 ? "Two stops" : `${n} stops`;

function forecastPanel(sky, race) {
  if (!sky) return html`<article class="panel card"><p class="eyebrow">Weather at the start</p><h3>No forecast yet</h3>
    <p class="muted">${race.started ? "The race has started." : "Forecasts appear about two weeks before the race. Until then our AI assumes a dry race."}</p></article>`;
  const wet = sky.wet >= 0.2;
  return html`<article class="panel card ${wet ? "wet" : ""}"><p class="eyebrow">Weather at the start</p><h3>${sky.summary}</h3>
    <dl class="facts small-facts"><div><dt>Chance of rain</dt><dd>${sky.rain}%</dd></div><div><dt>Air</dt><dd>${sky.air}°C</dd></div><div><dt>Wind</dt><dd>${sky.wind} km/h</dd></div></dl>
    <p class="muted">${wet ? `Our AI expects about ${Math.round(sky.wet * 100)}% of the race on rain tires, so it weighs rain records and spreads its chances wider.` : "Our AI treats it as a dry race."} Forecast by Open-Meteo, updated every few hours.</p></article>`;
}

function strategyPanel(plan) {
  if (!plan) return html`<article class="panel card"><p class="eyebrow">Strategy we would race</p><h3>New track</h3><p class="muted">We have no tire figures for this circuit yet. They are learned from real laps after the first race here.</p></article>`;
  const next = plan.others[0];
  return html`<article class="panel card"><p class="eyebrow">Strategy we would race</p><h3>${stopWord(plan.stops)}</h3>${strip(plan.plan, plan.laps)}
    <p>${planText(plan.plan, plan.laps)}.</p>
    <p class="muted">Fastest in ${pct(plan.fastest)} of ${plan.races} simulated races with random safety cars and tire wear.${next ? ` ${stopWord(next.stops)} is ${next.behind} s slower on average.` : ""} A stop costs ${plan.pit} s here.</p>
    ${plan.rain && html`<p class="note">${plan.rain}</p>`}</article>`;
}

function podiumPanel(prediction, race) {
  if (!prediction) return html`<article class="panel card"><p class="eyebrow">Our podium</p><h3>Coming soon</h3><p class="muted">The prediction appears once the line-up for the season is confirmed, and sharpens after practice and qualifying.</p></article>`;
  return html`<article class="panel card podium-card"><p class="eyebrow">Our podium</p>
    <ol class="calls">${prediction.drivers.slice(0, 3).map((p, i) => html`<li style="${teamStyle(p.driver.team_id)}"><b class="num">P${i + 1}</b>${avatar(p.driver)}<span><a href="/driver/${p.driver.id}">${full(p.driver)}</a><small class="muted">${p.driver.team || ""}</small></span><span class="num r"><strong>${pct(p.win)}</strong><small class="muted">to win</small></span><span class="num r"><strong>${pct(p.podium)}</strong><small class="muted">podium</small></span></li>`)}</ol>
    <p class="muted">${BASIS[prediction.basis]}</p>
    <div class="actions"><a class="btn slim" href="/race/${race.season}/${race.round}?tab=prediction">Full order${arrow}</a></div></article>`;
}

function weekend({ race, prediction, weather, strategy }) {
  const hidden = hiddenFrom(race.season, race.round), link = `/race/${race.season}/${race.round}`;
  return html`<section class="section weekend"><div class="panel upnext">${trackMap(race.circuit_id, "loop")}<div class="section"><p class="muted">Race weekend: round ${race.round}, ${race.locality}, ${race.country}</p><h2>${race.name}</h2><p>${when(race)}</p>
    <dl class="facts">${race.started ? html`<div><dt>Status</dt><dd>${hidden ? "Result hidden" : "Awaiting result"}</dd></div>` : html`<div><dt>Lights out in</dt><dd data-until="${race.start}"></dd></div>`}</dl>
    <div class="actions">${!race.started && html`<a class="btn primary" href="/picks">Pick your podium${arrow}</a>`}<a class="btn" href="${link}">Race details</a><a class="btn" href="/ai">How our AI decides</a></div></div></div>
    <div class="cards">${podiumPanel(prediction, race)}${forecastPanel(weather, race)}${strategyPanel(strategy)}</div></section>`;
}

// A short account of the AI, with a link to the full page.
function aiBand(d) {
  const r = d.record;
  return html`<section class="panel ai-band"><div class="copy"><p class="eyebrow">Our AI</p><h2>It predicts, plans and owns up to its mistakes.</h2>
    <p class="muted">Before every race it works out each driver's chances from qualifying, practice pace, form and the weather forecast, and picks the pit strategy it would race. Afterwards it is scored on what really happened, and it adjusts by itself.</p>
    <div class="actions"><a class="btn primary" href="/ai">What our AI does${arrow}</a><a class="btn" href="/predictions">Its record</a></div></div>
    ${r && html`<dl class="facts"><div><dt>Winners called in ${d.season}</dt><dd>${share(r.model.winner)}</dd></div><div><dt>Podium drivers found</dt><dd>${share(r.model.podium)}</dd></div><div><dt>Average miss per driver</dt><dd>${r.model.error.toFixed(1)} <small class="muted">places, against ${r.grid.error.toFixed(1)} for the starting order</small></dd></div></dl>`}</section>`;
}
const share = (p) => `${Math.round(p * 100)}%`;

function features(d) {
  const newest = state.status.latest[0], on = Boolean(state.status.hidden), top = d.drivers[0]?.driver;
  const called = d.record && Math.round(d.record.model.winner * d.races_done);
  const tile = (size, art, title, text, action) => html`<article class="panel tile ${size}">${art}<div class="copy"><h3>${title}</h3><p class="muted">${text}</p>${action}</div></article>`;
  const go = (href, text) => html`<a class="btn slim" href="${href}">${text}${arrow}</a>`;
  const bars = (name, parts) => html`<span>${name}</span><div class="strip big">${parts.map(([kind, laps]) => html`<i class="${kind}" style="flex:${laps}"></i>`)}</div>`;
  return html`<section class="section"><h2>Everything you can do here</h2><div class="tiles">
    ${tile("large", html`<div class="art track" aria-hidden="true">${trackMap(d.last?.race.circuit_id || "monza", "loop")}</div>`, "Race replays", "Start on the real grid, follow your driver and zoom in on their car. Every race since 2023, with commentary, tires and gaps on each lap.", go("/relive", "Choose a race"))}
    ${tile("", html`<div class="art plans" aria-hidden="true">${bars("Theirs", [["SOFT", 14], ["MEDIUM", 20], ["SOFT", 24]])}${bars("Yours", [["HARD", 36], ["SOFT", 22]])}</div>`, "What if?", "Move a real pit stop, change the tires and go head to head with any rival. See what went wrong, and who the better call would have beaten.", newest && go(`/whatif/${newest.season}/${newest.round}`, "Change a strategy"))}
    ${tile("", html`<div class="art shield" aria-hidden="true"><b>P1</b><i></i><b>P2</b><i></i><b>P3</b><i></i></div>`, "Spoiler shield", on ? "Results you have not seen are hidden on every page, standings included." : "Missed a race? Hide its result on every page, standings included, until you have watched the replay.", on ? go("/relive", "Shield settings") : html`<button class="btn slim" data-act="shield-on">Hide the latest result</button>`)}
    ${tile("third", html`<div class="art" aria-hidden="true"><div class="mini-steps"><i>2</i><i>1</i><i>3</i></div></div>`, "Daily games", "Race your strategy against other fans and the AI, call the podium, or name a mystery race.", go("/play", "Play today"))}
    ${tile("third", html`<div class="art figure" aria-hidden="true">${called != null ? html`<b>${called}<small> of ${d.races_done}</small></b>` : html`<b>?</b>`}</div>`, "Predictions", `${called != null ? `Winners our model called in ${d.season}. ` : ""}It learns after every race and shows its mistakes.`, go("/predictions", "See the record"))}
    ${tile("third", html`<div class="art faces" aria-hidden="true">${d.drivers.slice(0, 4).map((r) => avatar(r.driver))}</div>`, "Driver telemetry", "Speed, throttle and brakes on a qualifying lap, compared with any rival.", top && go(`/driver/${top.id}?tab=telemetry`, `See ${top.last}'s lap`))}</div></section>`;
}

const followCard = (f) => html`<article class="panel follow-card" style="${teamStyle(f.driver.team_id)}">
  <div class="title">${driver(f.driver)}${state.me.favorite === f.driver.id && html`<span class="tag">★ Favorite</span>`}</div>
  ${f.standing ? html`<dl><div><dt>Championship</dt><dd>${f.standing.position ? `P${f.standing.position}` : "–"}</dd></div><div><dt>Points</dt><dd>${points(f.standing.points)}</dd></div><div><dt>Wins</dt><dd>${f.standing.wins}</dd></div></dl>`
    : html`<p class="muted">Not racing this season.</p>`}
  ${f.recent.length > 0 && html`<div class="section" style="gap:6px"><span class="muted small">Last ${plural(f.recent.length, "race")}, newest first</span>
    <div class="form">${f.recent.map((r) => html`<a href="/race/${r.season}/${r.round}" title="${r.name} ${r.season}" aria-label="${r.name}: ${finish(r)}">${finish(r)}</a>`)}</div></div>`}</article>`;

export async function home() {
  const d = await api("home"), { me } = state, travel = asOf() && d.next;
  return html`<div class="stack">${travel ? morning(d.next) : welcome(d)}
    ${d.drivers.length > 0 && latest(d)}
    ${!travel && d.next && weekend(d.next)}
    ${!travel && aiBand(d)}
    ${me && html`<section class="section"><div class="title"><h2>Your drivers</h2><a href="/drivers/${d.season}">Find drivers</a></div>
      ${d.followed.length ? html`<div class="cols">${d.followed.map(followCard)}</div>` : html`<div class="panel empty"><p>You are not following anyone yet. Follow a driver to see their results here.</p><a class="btn primary" href="/drivers/${d.season}">Choose drivers</a></div>`}</section>`}
    ${features(d)}
    ${d.drivers.length > 0 && html`<div class="cols"><section class="section"><div class="title"><h2>Drivers' championship</h2><a href="/standings/${d.season}">Full table</a></div>${standingsTable(d.drivers, "driver", true)}</section>
    <section class="section"><div class="title"><h2>Constructors' championship</h2><a href="/standings/${d.season}?view=constructors">Full table</a></div>${standingsTable(d.constructors, "constructor", true)}</section></div>`}
    ${!me && html`<section class="join"><h2>Make it your team's site</h2><p>With a free account you can follow drivers, save your picks and climb the leaderboards. Choose a favorite and the site takes on their team's color.</p>${joinActions}</section>`}</div>`;
}

// -------------------------------------------------------------- predictions
export async function predictions([value]) {
  const season = await seasonOr(value), d = await api(`predictions/${season}`);
  document.title = `Predictions ${season}`;
  const seasons = state.status.seasons.filter((s) => s >= state.status.first_predicted);
  const next = d.next?.race;
  return html`${head("Race predictions", "Every past race is predicted using only the races before it, then compared with what happened.", seasonPicker("/predictions", season, seasons))}
    <div class="stack">${next && html`<section class="section"><div class="title"><h2>Next: ${next.name}</h2><a href="/race/${next.season}/${next.round}">Race details</a></div>
      ${d.next.prediction ? html`<p class="muted">${BASIS[d.next.prediction.basis]}</p>${predictionTable(d.next.prediction.drivers, { limit: 10 })}` : empty("The prediction appears once qualifying is over.")}</section>`}
    ${d.races.length ? html`<section class="section"><h2>${season} record</h2>
      <p class="muted">"Starting order" is the simplest guess: everyone finishes where they start. It is hard to beat, so it is the fair test.</p>${comparison(d.summary)}</section>
    ${d.learning && html`<section class="section"><h2>How the model learns</h2><p>Several versions of the model compete, each looking at different things. After every race they are scored on the chances they gave to what really happened. The better ones earn more trust, so mistakes change the next prediction. It last learned from the ${d.learning.through}.</p>${expertTable(d.learning)}</section>`}
    <section class="section"><h2>Race by race</h2><div class="panel scroll"><table><thead><tr><th>Race</th><th>We picked</th><th>Winner</th><th class="wide">Podium drivers found</th></tr></thead>
      <tbody>${[...d.races].reverse().map((r) => html`<tr><td><a href="/race/${r.season}/${r.round}?tab=prediction">${r.name}</a></td><td>${r.pick.last}</td>
      <td>${tag(r.hit, `✓ ${r.winner.last}`, r.winner.last)}</td><td class="wide">${r.podium_hits} of 3</td></tr>`)}</tbody></table></div></section>`
      : empty(`There are no completed predictions for ${season} yet.`)}</div>`;
}

// ---------------------------------------------------------------- simulator
const sim = { drivers: {}, order: [], start: [], turn: 0 };
const chevron = (up) => html`<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="${up ? "M3 10l5-5 5 5" : "M3 6l5 5 5-5"}"/></svg>`;
const gridSlots = () => sim.order.map((id, i) => {
  const d = sim.drivers[id], last = i === sim.order.length - 1;
  return html`<li class="slot" draggable="true" data-i="${i}"><span class="pos">${i + 1}</span><div class="driver" style="${teamStyle(d.team_id)}"><span>${d.last}</span></div>
    <div class="move"><button data-act="up" data-i="${i}" ${i === 0 ? "disabled" : ""} aria-label="Move ${d.last} up one place">${chevron(true)}</button><button data-act="down" data-i="${i}" ${last ? "disabled" : ""} aria-label="Move ${d.last} down one place">${chevron(false)}</button></div></li>`;
});

export async function simulator() {
  const d = await api("lineup");
  sim.drivers = Object.fromEntries(d.drivers.map((x) => [x.id, x]));
  sim.start = d.drivers.map((x) => x.id);
  sim.order = [...sim.start];
  const result = await api("simulate", "POST", { order: sim.order });
  return html`${head("Starting grid simulator", `Rearrange the grid and see how the predicted result changes. It uses the latest ${d.season} drivers, teams and form.`,
    html`<div class="actions"><button class="btn" data-act="shuffle">Shuffle</button><button class="btn" data-act="reset-grid">Championship order</button></div>`)}
    <div class="cols"><section class="section"><h2>Starting grid</h2><p class="muted small">Drag a driver, or use the arrows.</p><ol class="grid" id="grid">${gridSlots()}</ol></section>
    <section class="section"><h2>Predicted result</h2><p class="muted small">Chance of winning and of finishing in the top three.</p><div id="sim">${predictionTable(result.drivers, { compact: true })}</div></section></div>`;
}

async function rerun(act, index) {
  $("#grid").innerHTML = put(gridSlots());
  if (act) {
    const button = $(`[data-act=${act}][data-i="${index}"]`);
    (button.disabled ? button.parentElement.querySelector("button:not(:disabled)") : button).focus();
  }
  const turn = ++sim.turn;
  const d = await api("simulate", "POST", { order: sim.order });
  if (turn === sim.turn && $("#sim")) $("#sim").innerHTML = put(predictionTable(d.drivers, { compact: true }));
}
export function moveSlot(from, to, act) {
  if (to < 0 || to >= sim.order.length || from === to) return undefined;
  sim.order.splice(to, 0, sim.order.splice(from, 1)[0]);
  return rerun(act, to);
}
export function resetGrid() { sim.order = [...sim.start]; return rerun(); }
export function shuffleGrid() {
  for (let i = sim.order.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [sim.order[i], sim.order[j]] = [sim.order[j], sim.order[i]];
  }
  return rerun();
}

// -------------------------------------------------------------------- races
export async function races([value]) {
  const season = await seasonOr(value), d = await api(`races/${season}`);
  document.title = `Races ${season}`;
  return html`${head("Races", `${plural(d.races.length, "race")} in ${season}.`, seasonPicker("/races", season))}
    <div class="races">${d.races.map((r, i) => {
      const picture = state.status.media.circuits[r.circuit_id];
      return html`<a class="panel race-card rise" style="--i:${i}" href="/race/${r.season}/${r.round}">${picture && media(picture)}${trackMap(r.circuit_id, "hover")}<span class="round">${r.round}</span>
      <h3>${r.name}</h3><span class="muted small">${day(raceIso(r), { day: "numeric", month: "short" })}, ${r.locality}${r.sessions.Sprint && ", sprint weekend"}</span>
      <span class="small">${r.winner ? html`Won by <strong>${r.winner.last}</strong>` : html`<span class="muted">${hiddenFrom(r.season, r.round) && r.started ? "Result hidden" : r.started ? "Awaiting result" : "Upcoming"}</span>`}</span></a>`;
    })}</div>`;
}

function schedule(race) {
  const list = Object.entries(race.sessions).map(([key, s]) => ({
    name: SESSIONS[key], date: s.date, time: s.time, start: `${s.date}T${s.time || "00:00:00Z"}`,
  }));
  list.push({ name: "Race", date: race.date, time: race.time, start: race.start });
  list.sort((a, b) => new Date(a.start) - new Date(b.start));
  return html`<p class="muted">Times are shown in your time zone.</p><div class="panel scroll"><table><thead><tr><th>Session</th><th class="r">Starts</th></tr></thead>
    <tbody>${list.map((s) => html`<tr><td>${s.name}</td><td class="r wrap-ok">${when(s)}</td></tr>`)}</tbody></table></div>`;
}

export async function race([season, round], query) {
  const d = await api(`races/${season}/${round}`), r = d.race;
  document.title = `${r.name} ${season}`;
  const missing = d.results.some((x) => x.position_text === "W");
  const tabs = [
    ["result", "Result", d.results.length, () => resultTable(d.results)],
    ["prediction", "Prediction", d.prediction, () => html`<p class="muted">${BASIS[d.prediction.basis]}${missing ? " Drivers who did not start are left out." : ""}</p>${predictionTable(d.prediction.drivers, { results: d.results })}${missList(d.misses)}`],
    ["strategies", "Strategies", d.strategies.rows.length, () => raceStrategies(d.strategies.rows, d.strategies.laps)],
    ["qualifying", "Qualifying", d.qualifying.length, () => html`<div class="panel scroll"><table><thead><tr><th>Place</th><th>Driver</th><th class="r">Q1</th><th class="r">Q2</th><th class="r">Q3</th></tr></thead>
      <tbody>${d.qualifying.map((q) => html`<tr class="${mine(q.driver_id)}"><td class="place">${q.position}</td><td>${driver(q.driver)}</td>${[q.q1, q.q2, q.q3].map((t) => html`<td class="r">${t || "–"}</td>`)}</tr>`)}</tbody></table></div>`],
    ["sprint", "Sprint", d.sprint.length, () => resultTable(d.sprint)],
    ["schedule", "Schedule", true, () => schedule(r)],
  ].filter((t) => t[2]);
  const tab = tabs.find((t) => t[0] === query.get("tab")) || tabs[0];
  const winners = d.results.slice(0, 3).map((x) => x.driver);
  const link = `${season}/${round}`, hidden = hiddenFrom(r.season, r.round);
  const more = (hidden || d.strategies.rows.length > 0) && html`<div class="actions" style="margin-bottom:32px"><a class="btn primary" href="/replay/${link}">Watch the replay${arrow}</a>${!hidden && html`<a class="btn" href="/whatif/${link}">What if they had pitted earlier?</a>`}</div>`;
  return html`${head(r.name, `Round ${r.round}. ${r.circuit_name}, ${r.locality}, ${r.country}. ${when(r)}.`, html`<a class="btn" href="/races/${season}">All ${season} races</a>`)}${more}
    <div class="cols" style="margin-bottom:48px;align-items:center">${trackMap(r.circuit_id, "draw")}${winners.length === 3 && podiumSteps(winners, (x) => html`<small>${x.team}</small>`)}</div>
    <div class="section"><div class="tabs">${tabs.map((t) => html`<a href="/race/${season}/${round}?tab=${t[0]}" ${current(t === tab)}>${t[1]}</a>`)}</div>${tab[3]()}</div>`;
}

// ---------------------------------------------------------------- standings
function titleRace({ rounds, series }) {
  if (rounds.length < 2) return "";
  const lines = series.map((s, i) => ({ name: full(s.driver), short: s.driver.code, color: `var(--s${i + 1})`, values: s.points }));
  const top = Math.max(1, ...lines.map((s) => s.values.at(-1)));
  const step = [10, 25, 50, 100, 200].find((s) => top / s <= 5) || 200, max = Math.ceil(top / step) * step;
  return html`<section class="section"><h2>Title race: points after each round</h2><div class="panel">
    <div class="legend">${lines.map((s) => html`<span><i style="background:${s.color}"></i>${s.name}</span>`)}</div>
    ${lineChart({
      series: lines, labels: rounds.map((r) => r.round), titles: rounds.map((r) => r.name), min: 0, max,
      ticks: Array.from({ length: max / step + 1 }, (_, i) => i * step), format: (v) => plural(v, "point"),
      label: `Championship points by round for ${lines.map((s) => s.name).join(", ")}. Totals are in the table below.`,
    })}</div></section>`;
}

export async function standings([value], query) {
  const season = await seasonOr(value), d = await api(`standings/${season}`), base = `/standings/${season}`;
  document.title = `Standings ${season}`;
  const view = ["constructors", "pits"].includes(query.get("view")) ? query.get("view") : "drivers", teams = view === "constructors";
  const table = view === "pits" ? pitWallTable(await api(`pitwall/${season}`)) : teams ? standingsTable(d.constructors, "constructor") : html`<div class="stack">${titleRace(d.chart)}${standingsTable(d.drivers, "driver")}</div>`;
  return html`${head("Standings", null, seasonPicker("/standings", season))}
    ${d.drivers.length ? html`<div class="section" style="gap:24px"><div class="tabs"><a href="${base}" ${current(view === "drivers")}>Drivers</a><a href="${base}?view=constructors" ${current(teams)}>Constructors</a><a href="${base}?view=pits" ${current(view === "pits")}>Pit stops</a></div>
    ${table}</div>`
    : empty(`Standings appear after the first race of ${season}.`)}`;
}

// ------------------------------------------------------------------ drivers
export async function drivers([value]) {
  const season = await seasonOr(value), d = await api(`drivers/${season}`);
  document.title = `Drivers ${season}`;
  return html`${head("Drivers", "Follow drivers to see their results on your home page.", seasonPicker("/drivers", season))}
    ${d.drivers.length ? html`<div class="drivers">${d.drivers.map((r, n) => html`<article class="driver-card rise" style="${teamStyle(r.driver.team_id)};--i:${n}">${face(r.driver)}
      <div class="info"><h3><a href="/driver/${r.entity_id}"><small>${r.driver.first}</small>${r.driver.last}</a></h3>
      <div class="foot"><span class="small num">${r.position ? `P${r.position}, ` : ""}${plural(r.points, "point")}<br><span class="muted">${r.driver.team}</span></span>${followButton(r.entity_id)}</div></div></article>`)}</div>`
    : empty(`Drivers appear after the first race of ${season}.`)}`;
}

export async function driverPage([id], query) {
  const d = await api(`driver/${encodeURIComponent(id)}`), p = d.driver;
  document.title = full(p);
  const s = d.seasons.find((x) => x.season === Number(query.get("season"))) || d.seasons[0];
  const favorite = state.me?.favorite === id;
  const actions = html`<div class="actions">${followButton(id)}<button class="btn slim" data-act="favorite" data-id="${id}" ${favorite ? "disabled" : ""}>${favorite ? "★ Your favorite" : "☆ Make favorite"}</button></div>`;
  const about = [p.team, p.number && `number ${p.number}`, p.nationality, p.dob && `born ${day(`${p.dob}T12:00:00`)}`].filter(Boolean).join(", ");
  if (!s) return html`${head(full(p), about, actions)}${empty("No races on record yet.")}`;

  const places = s.races.map((r) => r.position_text === "W" ? null : r.position);
  const describe = (v, i) => {
    const outcome = OUTCOME[s.races[i].position_text];
    return outcome ? `${outcome}${v == null ? "" : `, listed P${v}`}` : `P${v}`;
  };
  const stats = [["Championship", s.place ? `P${s.place}` : "–"], ["Points", points(s.points)], ["Wins", s.wins],
    ["Podiums", s.podiums], ["Starts from first", s.poles], ["Races", s.starts]];
  const base = `/driver/${encodeURIComponent(id)}`, tab = ["telemetry", "strategy"].includes(query.get("tab")) ? query.get("tab") : "overview";
  const picker = html`<label class="inline">Season <select data-query="season">${d.seasons.map((x) => html`<option ${x === s ? "selected" : ""}>${x.season}</option>`)}</select></label>`;
  const top = html`<section class="panel profile" style="${teamStyle(p.team_id)}">${face(p)}<div class="copy"><h1>${full(p)}</h1><p>${about}</p>${actions}</div></section>
    <div class="tabs" style="margin-bottom:40px">${[["overview", "Overview"], ["telemetry", "Telemetry"], ["strategy", "Strategy"]].map(([key, name]) => html`<a href="${base}?tab=${key}" ${current(key === tab)}>${name}</a>`)}</div>`;
  if (tab === "telemetry") return html`${top}${await telemetryTab(p, query)}`;
  if (tab === "strategy") return html`${top}<div style="margin-bottom:32px">${picker}</div>${await strategyTab(p, s.season)}`;
  return html`${top}<div class="stack">
    <section class="section"><h2>${s.season} season with ${s.teams.join(" and ")}</h2>
      <div class="panel stats">${stats.map(([k, v]) => html`<div><span class="muted small">${k}</span><b>${v}</b></div>`)}</div></section>
    ${s.races.length > 1 && html`<section class="section"><h2>Finishing position by round</h2><div class="panel">${lineChart({
      series: [{ name: "Finished", color: "var(--s1)", values: places }], labels: s.races.map((r) => r.round),
      titles: s.races.map((r) => r.name), min: 1, max: Math.max(20, ...places), invert: true, ticks: [1, 5, 10, 15, 20], format: describe,
      label: `Finishing positions of ${full(p)} in ${s.season}. All values are in the table below.`,
    })}</div></section>`}
    <div class="cols"><section class="section"><h2>${s.season} races</h2><div class="panel scroll"><table><thead><tr><th>Race</th><th class="r">Grid</th><th class="r">Finish</th><th class="r">Points</th></tr></thead>
      <tbody>${[...s.races].reverse().map((r) => html`<tr><td><a href="/race/${r.season}/${r.round}">${r.name}</a></td><td class="r">${r.grid || "Pit"}</td><td class="r">${finish(r)}</td><td class="r">${points(r.points)}</td></tr>`)}</tbody></table></div>
      <p class="muted small">Sprint points count in the season total but are not listed here.</p></section>
    <section class="section"><h2>Seasons since ${d.since}</h2><div class="panel scroll"><table><thead><tr><th>Season</th><th class="r">Place</th><th class="r">Wins</th><th class="r">Podiums</th><th class="r">Points</th></tr></thead>
      <tbody>${d.seasons.map((x) => html`<tr class="${x === s ? "mine" : ""}"><td><a href="/driver/${id}?season=${x.season}">${x.season}</a></td><td class="r">${x.place ?? "–"}</td><td class="r">${x.wins}</td><td class="r">${x.podiums}</td><td class="r">${points(x.points)}</td></tr>`)}</tbody></table></div></section></div></div>`;
}

// ----------------------------------------------------------------- accounts
const newPassword = (label) => html`<label>${label}<input name="password" type="password" autocomplete="new-password" required minlength="8" maxlength="200"><small>At least 8 characters.</small></label>`;
const oldPassword = (label, name = "password") => html`<label>${label}<input name="${name}" type="password" autocomplete="current-password" required></label>`;
const email = html`<label>Email<input name="email" type="email" autocomplete="username" required maxlength="254"></label>`;
const submit = (text, kind = "primary") => html`<p class="error" role="alert"></p><button class="btn ${kind}">${text}</button>`;

export const login = () => html`<div class="narrow">${head("Log in")}<form data-form="login">${email}${oldPassword("Password")}${submit("Log in")}</form>
  <p>New here? <a href="/signup">Create an account</a><br><a href="/reset">Forgot your password?</a></p></div>`;

export const signup = () => html`<div class="narrow">${head("Sign up", "Follow drivers, race strategies, make podium picks and join the leaderboards.")}<form data-form="signup">${email}
  <label>Display name<input name="name" autocomplete="nickname" required minlength="2" maxlength="24"><small>Shown on leaderboards and in strategy races.</small></label>
  ${newPassword("Password")}${submit("Create account")}</form><p>Already have an account? <a href="/login">Log in</a></p></div>`;

export const reset = () => html`<div class="narrow">${head("Reset your password", "Use the recovery code you were given when you signed up.")}<form data-form="reset">${email}
  <label>Recovery code<input name="code" autocomplete="off" required></label>${newPassword("New password")}${submit("Reset password")}</form></div>`;

export const account = () => html`<div class="narrow">${head("Your account")}
  <p>${state.me.name}<br><span class="muted">${state.me.email}</span></p><button class="btn" data-act="logout">Log out</button>
  <form data-form="password"><h2>Change password</h2>${oldPassword("Current password", "current")}${newPassword("New password")}${submit("Change password", "")}</form>
  <form data-form="delete"><h2>Delete account</h2><p class="muted">This permanently removes your account, followed drivers, picks and strategies.</p>${oldPassword("Password")}${submit("Delete my account", "danger")}</form></div>`;

export const recoveryCode = (code) => html`<div class="narrow">${head("Save your recovery code", "This is the only way back in if you forget your password. It is shown once, so store it somewhere safe.")}
  <div class="code">${code}</div><a class="btn primary" href="/drivers">I saved it, choose my drivers</a></div>`;

export const about = () => html`${head("About F1 Insights")}<div class="stack">
  <section class="section"><h2>Where the data comes from</h2><p>Results come from the community-run <a href="https://github.com/jolpica/jolpica-f1">Jolpica F1 API</a>, licensed <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/">CC BY-NC-SA 4.0</a>. After each download we check that every driver's race and sprint points add up to the official championship table.</p></section>
  <section class="section"><h2>How predictions work</h2><p>The model scores each driver on their grid slot, recent finishes, recent grid slots and their team's recent finishes. Before each race, four versions of the model score every driver from their starting place, recent results, qualifying gaps and race pace in practice. After the race, the versions that rated the real podium highest gain trust, so the model keeps adjusting by itself. It also studies big misses. Breakdowns, slow pace and extra pit stops are found in the timing data and shown on each race page, and one version ignores results spoiled by breakdowns and crashes. It reads the race-day rain forecast from Open-Meteo: in the wet it weighs each driver's record in earlier rain races and spreads its chances wider. It cannot foresee crashes or the strategy a team will choose, and plans from our strategy game never affect it. <a href="/ai">More about our AI</a>. Treat it as fun and not as betting advice.</p></section>
  <section class="section"><h2>How strategy races work</h2><p>Tire wear, pit stop times and safety car rates are fitted to real laps from <a href="https://openf1.org">OpenF1</a> (CC BY-NC-SA 4.0). The best plan fans have raced at each track joins later races as the Fan Playbook, without anyone's name. If it proves faster than the AI Strategist's own plan over hundreds of simulated races, the AI adopts it. Every car is equally fast. The AI Strategist checks every legal combination of tires and pit laps for a normal race, but like you it cannot know about safety cars or unusual wear in advance.</p></section>
  <section class="section"><h2>How replays and what-ifs work</h2><p>Replays use official lap times, places, tires and race control messages from OpenF1. The commentary is written by rules from that data, so it can miss things the cameras saw. The what-if machine keeps every other car's real race and prices your change with our tire and pit stop figures. It gives a likely range, not a fact.</p><p>The spoiler shield and time machine work on our server: hidden results are never sent to the page, except the replay you choose to open. The strategy games always use today's data.</p></section>
  <section class="section"><h2>Weather</h2><p>Forecasts come from <a href="https://open-meteo.com">Open-Meteo</a> (CC BY 4.0). Only the circuit's location and the race date are sent. How wet past races were is worked out from the tires teams used.</p></section>
  <section class="section"><h2>Track maps and pictures</h2><p>Track outlines come from the <a href="https://github.com/bacinger/f1-circuits">f1-circuits</a> project (MIT license).</p>${state.status.media.credits && html`<p style="white-space:pre-line">${state.status.media.credits}</p>`}</section>
  <section class="section"><h2>What we store about you</h2><p>Your email, display name, a hashed password and recovery code, the drivers you follow, your picks and your strategies. Your display name appears on leaderboards and in other fans' strategy races. We also note the days you visit, and count page views without linking them to anyone. One cookie keeps you logged in. There are no ads or outside trackers. Deleting your account removes all of it.</p></section>
  <section class="section"><h2>Unofficial</h2><p>This app is not associated with Formula 1, the FIA or any team. F1 and related marks belong to their owners.</p></section></div>`;

// -------------------------------------------------------------------- our AI
const check = (title, text) => html`<li><strong>${title}</strong><span class="muted">${text}</span></li>`;

export async function ai() {
  const d = await api("ai"), r = d.record, rain = d.rain, s = d.strategy;
  return html`${head("Our AI", "What it does, what it takes into account and how well it has done. Every number here comes from real races.")}<div class="stack">
  <section class="section"><h2>What it does</h2><div class="cards four">
    <article class="panel card"><p class="eyebrow">1. Calls the podium</p><h3>Chances, not guesses</h3><p class="muted">Before every race it gives each driver a chance of winning and of finishing in the top three. The chances add up, so a 40% favorite is expected to lose more often than not.</p></article>
    <article class="panel card"><p class="eyebrow">2. Plans the strategy</p><h3>The pit plan it would race</h3><p class="muted">It checks every legal mix of tires and pit laps, then races the best one-, two- and three-stop plans through hundreds of simulated races with random safety cars and tire wear.</p></article>
    <article class="panel card"><p class="eyebrow">3. Explains the race</p><h3>What went wrong, and for whom</h3><p class="muted">After a race it looks for breakdowns, slow pace and extra pit stops in the timing data. In What if? it prices any change to a real strategy and shows which rivals the better call would have beaten.</p></article>
    <article class="panel card"><p class="eyebrow">4. Learns by itself</p><h3>Mistakes change the next call</h3><p class="muted">Four versions of the model compete, each looking at different things. After every race the ones that rated the real podium highest earn more trust. Fans' strategies that prove faster are adopted too.</p></article></div></section>

  ${r && html`<section class="section"><div class="title"><h2>How well it has done</h2><a href="/predictions">Race by race</a></div>
    <dl class="facts"><div><dt>Races predicted</dt><dd>${d.predicted}</dd></div><div><dt>Winners called</dt><dd>${d.called}</dd></div><div><dt>Podium places found</dt><dd>${d.podiums} <small class="muted">of ${3 * d.predicted}</small></dd></div></dl>
    <p class="muted">Each of these was predicted using only the races before it, and the record keeps every miss. "Starting order" is the simplest guess: everyone finishes where they start. It is hard to beat, so it is the fair test.</p>${comparison(r)}
    ${d.learning && html`<h3>Which version it trusts now</h3>${expertTable(d.learning)}`}</section>`}

  <section class="section"><h2>What it takes into account</h2><div class="cols">
    <div class="section"><h3>The cars and drivers</h3><ul class="checks">
      ${check("Starting grid", "Where each car starts, with pit-lane starters at the back.")}
      ${check("Qualifying gaps", "How far each driver was from pole in time, not just in places.")}
      ${check("Race pace in practice", "Long runs on the same tires, compared with the field.")}
      ${check("Recent form", "Results of the driver and the team, newest counting most, renamed teams included.")}
      ${check("Bad luck removed", "One version ignores breakdowns and crashes, so one bad day does not sink a fast driver.")}</ul></div>
    <div class="section"><h3>The weather</h3><ul class="checks">
      ${check("Race-day forecast", "Chance of rain and how heavy at the start, from Open-Meteo, from about two weeks out.")}
      ${check("Rain records", `How each driver has done in ${rain ? `the ${rain.races} wet races it has studied` : "earlier wet races"}, compared with their form. Few races are wet, so it is cautious with this.`)}
      ${check("Rain shakes up the order", `In the rain the starting grid counts for less and the favorite's chances shrink. How much was learned from ${rain ? `those ${rain.races}` : "past"} wet races.`)}
      ${rain?.best.length > 0 && html`<li><strong>Best in the wet right now</strong><span class="faces-row">${rain.best.map((b) => html`<span>${avatar(b.driver)} ${b.driver.last}</span>`)}</span></li>`}</ul></div>
    <div class="section"><h3>FIA rules</h3><ul class="checks">
      ${check("Two dry tire types", "In a dry race every car must use two different dry tires. Its strategies always do. The rule lifts once rain tires are used.")}
      ${check("Cheaper stops under the safety car", `A stop behind the safety car or virtual safety car costs about ${Math.round(100 * (1 - s.safety_car_stop))}% less time, so its simulations include them.`)}
      ${check("Parc fermé", "Cars cannot be changed after qualifying, so qualifying pace is the car that races.")}
      ${check("Sprint weekends", "With one practice session there is less pace data. It works with what there is.")}
      ${check("Pit loss per track", `Measured from real stops at each of ${s.tracks} circuits, from ${points(s.laps)} laps in ${s.races} races.`)}</ul></div></div></section>

  <section class="section"><h2>What makes it stand out</h2><div class="cards">
    <article class="panel card"><h3>It shows its working</h3><p class="muted">Every prediction comes with chances, the inputs it used and a public record of how it did, misses included.</p></article>
    <article class="panel card"><h3>It knows when to be unsure</h3><p class="muted">When rain is forecast it spreads its chances, instead of pretending the grid will hold.</p></article>
    <article class="panel card"><h3>You can race it</h3><p class="muted">The same strategy AI enters the daily strategy race. Beat it with a better plan, and it learns your plan.</p></article>
    <article class="panel card"><h3>No spoilers</h3><p class="muted">With the spoiler shield or the time machine on, it only knows the races you have seen.</p></article>
    <article class="panel card"><h3>Real strategies, retested</h3><p class="muted">What if? keeps every other car's real race and moves only your stop, so you see who it would really have beaten.</p></article>
    <article class="panel card"><h3>Free and private</h3><p class="muted">No ads, no betting and no outside trackers. It is made for fans.</p></article></div></section>

  <section class="section"><h2>What it cannot know</h2><p>Crashes, team orders, grid penalties announced after qualifying, and a forecast that changes on the day. Its strategy simulations treat every car as equally fast and do not model laps in the rain. Treat it as a well-informed fan, not as betting advice.</p></section></div>`;
}
