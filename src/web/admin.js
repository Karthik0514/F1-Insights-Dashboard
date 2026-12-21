// The owner's dashboard. The server refuses all of this without the address and password.

import { $, api, driver, head, html, lineChart, pct, plural, points, put } from "./core.js";
import { expertTable } from "./insights.js";

const main = $("#main"), base = `admin/${location.pathname.split("/")[1]}`;
const date = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
const moment = (seconds) => seconds ? new Date(seconds * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "Never";
const stat = (label, value) => html`<div><span class="muted small">${label}</span><b>${points(value)}</b></div>`;
const none = (text) => html`<div class="panel empty"><p class="muted">${text}</p></div>`;
const planText = (plan) => plan.start[0] + plan.stops.map((s) => ` ${s.lap} ${s.tire[0]}`).join("");
const password = (label, name, kind) => html`<label>${label}<input name="${name}" type="password" autocomplete="${kind}" required ${kind === "new-password" ? html`minlength="12"` : ""} maxlength="200">${kind === "new-password" && html`<small>At least 12 characters. A few random words work well.</small>`}</label>`;
const button = (text) => html`<p class="error" role="alert"></p><button class="btn primary">${text}</button>`;

function trend(title, days, values, word) {
  const most = Math.max(4, ...values), step = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 5000].find((s) => most / s <= 5) || 10000;
  const max = Math.ceil(most / step) * step;
  return html`<section class="section"><h2>${title}</h2><div class="panel">${lineChart({
    half: true, series: [{ name: title, color: "var(--s1)", values }], labels: days.map(date), titles: days.map(date), min: 0, max, dots: false,
    ticks: Array.from({ length: max / step + 1 }, (_, i) => i * step), format: (v) => plural(v, word), label: `${title} over the last 30 days`,
  })}</div></section>`;
}
const table = (columns, rows) => html`<div class="panel scroll"><table><thead><tr>${columns.map(([name, right]) => html`<th class="${right ? "r" : ""}">${name}</th>`)}</tr></thead>
  <tbody>${rows.map((r) => html`<tr>${r.map((v, i) => html`<td class="${columns[i][1] ? "r" : ""}">${v}</td>`)}</tr>`)}</tbody></table></div>`;
const board = (rows) => rows.length ? table([["Rank"], ["Player"], ["Points", 1]], rows.map((r) => [r.rank, r.name, points(r.points)])) : none("Nobody has scored this month.");

function dashboard(d) {
  const { fans, model, system } = d, busy = d.pages[0]?.views || 1;
  const healthy = !system.problems.length && !system.errors.length;
  return html`${head("Dashboard", `Updated ${new Date().toLocaleTimeString(undefined, { timeStyle: "short" })}. Days follow UTC.`, html`<div class="actions"><a class="btn slim" href="/">Open the site</a><button class="btn slim" data-do="refresh">Refresh</button><button class="btn slim" data-do="logout">Log out</button></div>`)}
  <div class="stack"><section class="section"><h2>Fans</h2><div class="panel stats">${stat("Accounts", fans.total)}${stat("New this week", fans.new_week)}${stat("Active today", fans.active_today)}${stat("Active in 7 days", fans.active_week)}${stat("Active in 30 days", fans.active_month)}${stat("Chose a favorite", fans.with_favorite)}</div></section>
  <div class="cols">${trend("Sign-ups", d.days, d.signups, "sign-up")}${trend("Active fans", d.days, d.active, "fan")}</div>
  <div class="cols">${trend("Page views", d.days, d.views, "view")}
    <section class="section"><h2>Most viewed pages, 30 days</h2>${d.pages.length ? html`<div class="panel scroll"><table class="chances"><thead><tr><th>Page</th><th class="r">Views</th></tr></thead><tbody>${d.pages.slice(0, 8).map((p) => html`<tr><td>${p.page}</td><td><div class="chance"><span><i style="width:${(100 * p.views / busy).toFixed(1)}%"></i></span><span>${points(p.views)}</span></div></td></tr>`)}</tbody></table></div>` : none("No page views counted yet.")}</section></div>
  <div class="cols"><section class="section"><h2>Fan favorites</h2>${d.favorites.length ? table([["Rank"], ["Driver"], ["Favorite of", 1], ["Followers", 1]], d.favorites.slice(0, 15).map((f, i) => [i + 1, driver(f, false), f.favorites, f.followers])) : none("Nobody follows a driver yet.")}</section>
    <section class="section"><h2>Games</h2><div class="panel stats">${stat("Strategy entries", d.games.strategy_total)}${stat("Rewind plays", d.games.rewind_total)}${stat("Race picks", d.games.picks_total)}</div>
    <h3>Strategy leaderboard this month</h3>${board(d.boards.strategy)}<h3>Rewind leaderboard this month</h3>${board(d.boards.rewind)}</section></div>
  <section class="section"><h2>Latest fans</h2>${d.list.length ? table([["Name"], ["Joined"], ["Last active"], ["Favorite"], ["Strategy", 1], ["Rewind", 1], ["Picks", 1]], d.list.map((f) => [f.name, moment(f.joined), f.last_active ? date(f.last_active) : "–", f.favorite || "–", f.strategy, f.rewind, f.picks])) : none("No accounts yet.")}
    <p class="muted small">Email addresses are left out on purpose. You rarely need them, and this keeps them safer.</p></section>
  <section class="section"><h2>Prediction model</h2>${model ? html`<p>Trained on ${plural(model.races, "race")}, most recently ${model.through}. Winner picked ${pct(model.summary.model.winner)} of the time, against ${pct(model.summary.grid.winner)} for the starting order.</p>${expertTable(model)}` : none("The model is still being prepared.")}</section>
  <section class="section"><h2>Learned from fan strategies</h2>${d.learned.length ? table([["Track"], ["Best fan plan"], ["Beats the AI", 1], ["Average gain", 1], ["Plans tried", 1], ["Used by the AI"]], d.learned.map((l) => [l.track.replaceAll("_", " "), planText(JSON.parse(l.plan)), pct(l.beats), `${l.gain.toFixed(2)} s`, l.tried, l.proven ? "Yes" : "No"])) : none("Fans have not raced any strategies yet.")}</section>
  <section class="section"><h2>System</h2><p><span class="tag ${healthy ? "good" : ""}">${healthy ? "All good" : "Needs a look"}</span></p>
    ${table([["Check"], ["Status"]], [["Running since", moment(system.up_since)], ["Last results update", moment(system.last_sync)], ["Database size", `${system.database_mb} MB`],
      ["Lap data loaded", system.laps.length ? system.laps.map((l) => `${l.season}: ${plural(l.sessions, "session")}`).join(", ") : "Not yet"],
      ["Data problems", system.problems.length ? system.problems.join("; ") : "None"],
      ["Errors since start", system.errors.length ? system.errors.slice(0, 8).map((e) => `${moment(e.at)}: ${e.what} at ${e.where}`).join("; ") : "None"]])}</section>
  <section class="section"><h2>Change password</h2><form data-form="password" style="max-width:430px">${password("Current password", "current", "current-password")}${password("New password", "password", "new-password")}${button("Change password")}</form></section></div>`;
}

async function show() {
  let view;
  try {
    const now = await api(`${base}/state`);
    if (now.setup) view = html`<div class="narrow">${head("Choose your password", "This page is yours. The password can only be chosen once here, so pick one you will remember or save it.")}<form data-form="setup">${password("New password", "password", "new-password")}${button("Save and open")}</form></div>`;
    else if (!now.signed_in) view = html`<div class="narrow">${head("Private page")}<form data-form="login">${password("Password", "password", "current-password")}${button("Log in")}</form></div>`;
    else view = dashboard(await api(`${base}/dashboard`));
  } catch (error) {
    view = html`<div class="narrow">${head("This page could not load", error.message)}<button class="btn primary" data-do="refresh">Try again</button></div>`;
  }
  main.innerHTML = put(view);
}

document.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target, message = form.querySelector(".error"), submit = form.querySelector("button");
  message.textContent = "";
  submit.disabled = true;
  try {
    await api(`${base}/${form.dataset.form}`, "POST", Object.fromEntries(new FormData(form)));
    await show();
    scrollTo(0, 0);
  } catch (error) { message.textContent = error.message; }
  submit.disabled = false;
});
document.addEventListener("click", async (event) => {
  const act = event.target.closest("[data-do]")?.dataset.do;
  if (act === "logout") await api(`${base}/logout`, "POST").catch(() => {});
  if (act) await show();
});
show();
