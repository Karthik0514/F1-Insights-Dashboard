// One function per page. Each returns the page's markup.

import {
  $, OUTCOME, api, comparison, current, day, driver, finish, followButton, full, head, html,
  lineChart, mine, pct, plural, podium, points, predictionTable, put, raceIso, resultTable,
  seasonPicker, standingsTable, state, tag, teamStyle, until, when,
} from "./core.js";

const BASIS = {
  grid: "Uses the official starting grid and only races held before this one.",
  qualifying: "Uses the qualifying order. Grid penalties are not included.",
  form: "Uses recent form only. It will update after qualifying.",
};
const SESSIONS = {
  FirstPractice: "Practice 1", SecondPractice: "Practice 2", ThirdPractice: "Practice 3",
  SprintQualifying: "Sprint qualifying", SprintShootout: "Sprint qualifying",
  Sprint: "Sprint", Qualifying: "Qualifying",
};
const seasonOr = async (value) => Number(value) || (await api("home")).season;
const empty = (text) => html`<div class="panel empty"><p>${text}</p></div>`;
const joinActions = html`<div class="actions"><a class="btn primary" href="/signup">Sign up</a><a class="btn" href="/login">Log in</a></div>`;

// --------------------------------------------------------------------- home
function hero(d) {
  const [champion, second] = d.drivers;
  if (d.next) {
    const { race, prediction } = d.next, link = `/race/${race.season}/${race.round}`;
    return html`<div><p class="muted">Round ${race.round}, ${race.locality}, ${race.country}</p><h1>${race.name}</h1>
      <p>${when(race)}<br><strong>${race.started ? "Waiting for the official result" : until(race.start)}</strong></p>
      <div class="actions">${race.started ? html`<a class="btn primary" href="${link}">Race details</a>`
        : html`<a class="btn primary" href="/picks">Pick your podium</a><a class="btn" href="${link}">Race details</a>`}</div></div>
      <div>${prediction ? html`<h2>Predicted podium</h2>${podium(prediction.drivers.slice(0, 3).map((p) => [p.driver, `${pct(p.podium)} podium chance`]))}`
        : html`<h2>Prediction</h2><p class="muted">Our prediction appears here once qualifying is over.</p>`}</div>`;
  }
  if (d.finished && champion) {
    const { race } = d.last;
    return html`<div><p class="muted">${d.season} world champion</p><h1>${full(champion.driver)}</h1>
      <p>${plural(champion.points, "point")} and ${plural(champion.wins, "win")} for ${champion.driver.team}${second ? `, ${plural(champion.points - second.points, "point")} ahead of ${full(second.driver)}` : ""}.</p>
      <p class="muted">The season is over. The next races will appear here when the calendar is published.</p>
      <div class="actions"><a class="btn primary" href="/simulator">Build a starting grid</a><a class="btn" href="/standings/${d.season}">Final standings</a></div></div>
      <div><h2>${race.name}</h2><p class="muted small">Final race, ${day(raceIso(race))}</p>${podium(d.last.podium.map((r) => [r.driver, r.driver.team]))}
      <a href="/race/${race.season}/${race.round}">Full result and prediction</a></div>`;
  }
  return html`<div><h1>${d.season} season</h1><p>${d.races_done} of ${d.races_total} races completed.</p></div>
    <div><h2>Next race</h2><p class="muted">The next race has not been announced.</p></div>`;
}

const followCard = (f) => html`<article class="panel follow-card">
  <div class="title">${driver(f.driver)}${state.me.favorite === f.driver.id && html`<span class="tag">★ Favorite</span>`}</div>
  ${f.standing ? html`<dl><div><dt>Championship</dt><dd>${f.standing.position ? `P${f.standing.position}` : "–"}</dd></div><div><dt>Points</dt><dd>${points(f.standing.points)}</dd></div><div><dt>Wins</dt><dd>${f.standing.wins}</dd></div></dl>`
    : html`<p class="muted">Not racing this season.</p>`}
  ${f.recent.length > 0 && html`<div class="section" style="gap:6px"><span class="muted small">Last ${plural(f.recent.length, "race")}, newest first</span>
    <div class="form">${f.recent.map((r) => html`<a href="/race/${r.season}/${r.round}" title="${r.name} ${r.season}" aria-label="${r.name}: ${finish(r)}">${finish(r)}</a>`)}</div></div>`}</article>`;

export async function home() {
  const d = await api("home"), { me } = state;
  return html`<div class="stack"><section class="hero">${hero(d)}</section>
    <section class="section"><div class="title"><h2>Your drivers</h2>${me && html`<a href="/drivers/${d.season}">Find drivers</a>`}</div>
    ${d.followed.length ? html`<div class="cols">${d.followed.map(followCard)}</div>` : html`<div class="panel empty"><p>${me
      ? "You are not following anyone yet. Follow a driver to see their results here."
      : "Create a free account to follow your favorite drivers and see their results here."}</p>
      ${me ? html`<a class="btn primary" href="/drivers/${d.season}">Choose drivers</a>` : joinActions}</div>`}</section>
    <div class="cols"><section class="section"><div class="title"><h2>Drivers' championship</h2><a href="/standings/${d.season}">Full table</a></div>${standingsTable(d.drivers, "driver", true)}</section>
    <section class="section"><div class="title"><h2>Constructors' championship</h2><a href="/standings/${d.season}?view=constructors">Full table</a></div>${standingsTable(d.constructors, "constructor", true)}</section></div>
    ${d.record && html`<section class="section"><div class="title"><h2>How our ${d.season} predictions did</h2><a href="/predictions/${d.season}">Race by race</a></div>${comparison(d.record)}</section>`}</div>`;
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
    <section class="section"><h2>Race by race</h2><div class="panel scroll"><table><thead><tr><th>Race</th><th>We picked</th><th>Winner</th><th class="wide">Podium drivers found</th></tr></thead>
      <tbody>${[...d.races].reverse().map((r) => html`<tr><td><a href="/race/${r.season}/${r.round}?tab=prediction">${r.name}</a></td><td>${r.pick.last}</td>
      <td>${tag(r.hit, `✓ ${r.winner.last}`, r.winner.last)}</td><td class="wide">${r.podium_hits} of 3</td></tr>`)}</tbody></table></div></section>`
      : empty(`There are no completed predictions for ${season} yet.`)}</div>`;
}

// ---------------------------------------------------------------- simulator
const sim = { drivers: {}, order: [], start: [], turn: 0 };
const arrow = (up) => html`<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="${up ? "M3 10l5-5 5 5" : "M3 6l5 5 5-5"}"/></svg>`;
const gridSlots = () => sim.order.map((id, i) => {
  const d = sim.drivers[id], last = i === sim.order.length - 1;
  return html`<li class="slot" draggable="true" data-i="${i}"><span class="pos">${i + 1}</span><div class="driver" style="${teamStyle(d.team_id)}"><span>${d.last}</span></div>
    <div class="move"><button data-act="up" data-i="${i}" ${i === 0 ? "disabled" : ""} aria-label="Move ${d.last} up one place">${arrow(true)}</button><button data-act="down" data-i="${i}" ${last ? "disabled" : ""} aria-label="Move ${d.last} down one place">${arrow(false)}</button></div></li>`;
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
    <div class="panel scroll"><table><thead><tr><th>Round</th><th>Race</th><th class="wide">Circuit</th><th>Date</th><th>Winner</th></tr></thead>
    <tbody>${d.races.map((r) => html`<tr><td class="place">${r.round}</td><td><a href="/race/${r.season}/${r.round}">${r.name}</a>${r.sessions.Sprint && html` <span class="tag">Sprint</span>`}</td>
    <td class="wide muted">${r.circuit_name}</td><td class="num">${day(raceIso(r), { day: "numeric", month: "short" })}</td>
    <td>${r.winner ? driver(r.winner, false) : html`<span class="muted">${r.started ? "Awaiting result" : "Upcoming"}</span>`}</td></tr>`)}</tbody></table></div>`;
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
    ["prediction", "Prediction", d.prediction, () => html`<p class="muted">${BASIS[d.prediction.basis]}${missing ? " Drivers who did not start are left out." : ""}</p>${predictionTable(d.prediction.drivers, { results: d.results })}`],
    ["qualifying", "Qualifying", d.qualifying.length, () => html`<div class="panel scroll"><table><thead><tr><th>Place</th><th>Driver</th><th class="r">Q1</th><th class="r">Q2</th><th class="r">Q3</th></tr></thead>
      <tbody>${d.qualifying.map((q) => html`<tr class="${mine(q.driver_id)}"><td class="place">${q.position}</td><td>${driver(q.driver)}</td>${[q.q1, q.q2, q.q3].map((t) => html`<td class="r">${t || "–"}</td>`)}</tr>`)}</tbody></table></div>`],
    ["sprint", "Sprint", d.sprint.length, () => resultTable(d.sprint)],
    ["schedule", "Schedule", true, () => schedule(r)],
  ].filter((t) => t[2]);
  const tab = tabs.find((t) => t[0] === query.get("tab")) || tabs[0];
  return html`${head(r.name, `Round ${r.round}. ${r.circuit_name}, ${r.locality}, ${r.country}. ${when(r)}.`, html`<a class="btn" href="/races/${season}">All ${season} races</a>`)}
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
  const teams = query.get("view") === "constructors";
  return html`${head("Standings", null, seasonPicker("/standings", season))}
    ${d.drivers.length ? html`<div class="section" style="gap:24px"><div class="tabs"><a href="${base}" ${current(!teams)}>Drivers</a><a href="${base}?view=constructors" ${current(teams)}>Constructors</a></div>
    ${teams ? standingsTable(d.constructors, "constructor") : html`<div class="stack">${titleRace(d.chart)}${standingsTable(d.drivers, "driver")}</div>`}</div>`
    : empty(`Standings appear after the first race of ${season}.`)}`;
}

// ------------------------------------------------------------------ drivers
export async function drivers([value]) {
  const season = await seasonOr(value), d = await api(`drivers/${season}`);
  document.title = `Drivers ${season}`;
  return html`${head("Drivers", "Follow drivers to see their results on your home page.", seasonPicker("/drivers", season))}
    ${d.drivers.length ? html`<div class="panel scroll"><table><thead><tr><th>Place</th><th>Driver</th><th class="wide">Nationality</th><th class="r">Points</th><th><span class="skip">Follow</span></th></tr></thead>
    <tbody>${d.drivers.map((r) => html`<tr class="${mine(r.entity_id)}"><td class="place">${r.position ?? "–"}</td><td>${driver(r.driver)}</td><td class="wide muted">${r.driver.nationality}</td><td class="r">${points(r.points)}</td><td class="r">${followButton(r.entity_id)}</td></tr>`)}</tbody></table></div>`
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
  return html`${head(full(p), about, actions)}<div class="stack">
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

// -------------------------------------------------------------------- picks
function pickForm(d) {
  if (!d.next) return html`<div class="section"><p>There is no race to pick yet. Picks open when the next calendar is published.</p><div class="actions"><a class="btn" href="/simulator">Try the grid simulator</a></div></div>`;
  if (d.next.started) return html`<p>Picks are closed. Scores appear when the official result is in.</p>`;
  if (!state.me) return html`<div class="section"><p>Log in to make your picks. They close when the race starts, ${when(d.next)}.</p>${joinActions}</div>`;
  const saved = d.mine.find((m) => m.round === d.next.round);
  return html`<form data-form="picks" data-race="${d.next.season}/${d.next.round}">${["Winner", "Second", "Third"].map((name, n) => html`<label>${name}
    <select name="p${n + 1}" required><option value="">Choose a driver</option>${d.options.map((o) => html`<option value="${o.id}" ${saved?.picks[n].id === o.id ? "selected" : ""}>${full(o)}</option>`)}</select></label>`)}
    <p class="error" role="alert"></p><button class="btn primary">${saved ? "Update picks" : "Save picks"}</button><p class="muted small">You can change them until the race starts, ${when(d.next)}.</p></form>`;
}

export async function picks() {
  const d = await api("picks"), { model } = d;
  return html`${head("Podium picks", "Pick the top three before each race. You get 10 points for a driver in the exact place and 5 for a podium driver in the wrong place.")}
    <div class="cols"><section class="section"><h2>${d.next ? d.next.name : "Next race"}</h2><div class="panel pad">${pickForm(d)}</div>
    ${d.mine.length > 0 && html`<h2>Your ${d.season} picks</h2><div class="panel scroll"><table><thead><tr><th>Race</th><th>Picks</th><th class="r">Points</th></tr></thead>
      <tbody>${d.mine.map((m) => html`<tr><td><a href="/race/${d.season}/${m.round}">${m.race}</a></td><td>${m.picks.map((x) => x.code).join(", ")}</td><td class="r">${m.points ?? "Pending"}</td></tr>`)}</tbody></table></div>`}</section>
    <section class="section"><h2>${d.season} leaderboard</h2>${d.leaderboard.length ? html`<div class="panel scroll"><table><thead><tr><th>Rank</th><th>Player</th><th class="r">Races</th><th class="r">Points</th></tr></thead>
      <tbody>${d.leaderboard.map((b) => html`<tr class="${b.name === state.me?.name ? "mine" : ""}"><td class="place">${b.rank}</td><td>${b.name}</td><td class="r">${b.races}</td><td class="r">${b.points}</td></tr>`)}</tbody></table></div>`
      : empty(`Nobody has scored in ${d.season} yet.`)}
      ${model.races > 0 && html`<p class="muted">Our model would have scored ${plural(model.points, "point")} from ${plural(model.races, "race")}, an average of ${(model.points / model.races).toFixed(1)}.</p>`}</section></div>`;
}

// ----------------------------------------------------------------- accounts
const newPassword = (label) => html`<label>${label}<input name="password" type="password" autocomplete="new-password" required minlength="8" maxlength="200"><small>At least 8 characters.</small></label>`;
const oldPassword = (label, name = "password") => html`<label>${label}<input name="${name}" type="password" autocomplete="current-password" required></label>`;
const email = html`<label>Email<input name="email" type="email" autocomplete="username" required maxlength="254"></label>`;
const submit = (text, kind = "primary") => html`<p class="error" role="alert"></p><button class="btn ${kind}">${text}</button>`;

export const login = () => html`<div class="narrow">${head("Log in")}<form data-form="login">${email}${oldPassword("Password")}${submit("Log in")}</form>
  <p>New here? <a href="/signup">Create an account</a><br><a href="/reset">Forgot your password?</a></p></div>`;

export const signup = () => html`<div class="narrow">${head("Sign up", "Follow drivers, make podium picks and join the leaderboard.")}<form data-form="signup">${email}
  <label>Display name<input name="name" autocomplete="nickname" required minlength="2" maxlength="24"><small>Shown on the leaderboard.</small></label>
  ${newPassword("Password")}${submit("Create account")}</form><p>Already have an account? <a href="/login">Log in</a></p></div>`;

export const reset = () => html`<div class="narrow">${head("Reset your password", "Use the recovery code you were given when you signed up.")}<form data-form="reset">${email}
  <label>Recovery code<input name="code" autocomplete="off" required></label>${newPassword("New password")}${submit("Reset password")}</form></div>`;

export const account = () => html`<div class="narrow">${head("Your account")}
  <p>${state.me.name}<br><span class="muted">${state.me.email}</span></p><button class="btn" data-act="logout">Log out</button>
  <form data-form="password"><h2>Change password</h2>${oldPassword("Current password", "current")}${newPassword("New password")}${submit("Change password", "")}</form>
  <form data-form="delete"><h2>Delete account</h2><p class="muted">This permanently removes your account, followed drivers and picks.</p>${oldPassword("Password")}${submit("Delete my account", "danger")}</form></div>`;

export const recoveryCode = (code) => html`<div class="narrow">${head("Save your recovery code", "This is the only way back in if you forget your password. It is shown once, so store it somewhere safe.")}
  <div class="code">${code}</div><a class="btn primary" href="/drivers">I saved it, choose my drivers</a></div>`;

export const about = () => html`${head("About F1 Insights")}<div class="stack">
  <section class="section"><h2>Where the data comes from</h2><p>Results come from the community-run <a href="https://github.com/jolpica/jolpica-f1">Jolpica F1 API</a>, licensed <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/">CC BY-NC-SA 4.0</a>. After each download we check that every driver's race and sprint points add up to the official championship table.</p></section>
  <section class="section"><h2>How predictions work</h2><p>The model scores each driver on their grid slot, recent finishes, recent grid slots and their team's recent finishes. It turns those scores into chances of winning and reaching the podium. It does not know about weather, crashes, upgrades or tire strategy, so treat it as fun and not as betting advice.</p></section>
  <section class="section"><h2>What we store about you</h2><p>Your email, display name, a hashed password and recovery code, the drivers you follow and your picks. One cookie keeps you logged in. There are no ads or trackers. Deleting your account removes all of it.</p></section>
  <section class="section"><h2>Unofficial</h2><p>This app is not associated with Formula 1, the FIA or any team. F1 and related marks belong to their owners.</p></section></div>`;
