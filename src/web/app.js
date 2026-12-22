// Routing, page chrome and user actions.

import { $, api, current, head, hideReadout, html, put, state } from "./core.js";
import { enhance, setAccent, still } from "./motion.js";
import * as pages from "./pages.js";
import * as games from "./play.js";
import * as past from "./relive.js";

const ROUTES = {
  "": [pages.home, "F1 Insights"], predictions: [pages.predictions, "Predictions"],
  simulator: [pages.simulator, "Starting grid simulator"], picks: [games.picks, "Podium picks"],
  play: [games.play, "Play"], strategy: [games.strategy, "Strategy race"], leaderboards: [games.leaderboards, "Leaderboards"],
  relive: [past.relive, "Relive"], replay: [past.replay, "Replay"], whatif: [past.whatIf, "What if?"],
  races: [pages.races, "Races"], race: [pages.race, "Race"], standings: [pages.standings, "Standings"],
  drivers: [pages.drivers, "Drivers"], driver: [pages.driverPage, "Driver"], login: [pages.login, "Log in"],
  signup: [pages.signup, "Sign up"], reset: [pages.reset, "Reset your password"],
  account: [pages.account, "Your account"], about: [pages.about, "About"],
  ai: [pages.ai, "Our AI"],
};
const NAV = [["", "Home"], ["play", "Play"], ["relive", "Relive"], ["predictions", "Predictions"], ["ai", "Our AI"],
  ["races", "Races"], ["standings", "Standings"], ["drivers", "Drivers"]];
const main = $("#main");
const segments = () => location.pathname.split("/").filter(Boolean).map((s) => {
  try { return decodeURIComponent(s); } catch { return s; }
});

function paintChrome() {
  const { me, status } = state, here = segments()[0] || "";
  const favorite = me?.favorite, own = here === "driver" && segments()[1] === favorite;
  const active = own ? "my" : { race: "races", driver: "drivers", strategy: "play", picks: "play", simulator: "play", leaderboards: "play", replay: "relive", whatif: "relive" }[here] || here;
  $("#nav").innerHTML = put([NAV.map(([path, name]) => html`<a href="/${path}" ${current(path === active)}>${name}</a>`),
    favorite && html`<a href="/driver/${favorite}?tab=telemetry" ${current(own)}>My driver</a>`]);
  $("#account").innerHTML = put(me ? html`<a href="/account" ${current(here === "account")}>${me.name}</a>`
    : html`<a href="/login">Log in</a><a class="btn primary slim" href="/signup">Sign up</a>`);
  const notice = put(past.banner());
  $("#banner").innerHTML = notice;
  $("#banner").hidden = !notice;
  const tab = $("#nav [aria-current]");
  if (tab) $("#nav").scrollLeft = tab.offsetLeft - ($("#nav").clientWidth - tab.offsetWidth) / 2;
  const updated = status.updated && new Date(status.updated * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  $("#footer").innerHTML = put(html`${updated && html`<div>Data updated ${updated}.${status.problems ? " Some results are still being checked against the official standings." : ""}</div>`}
    <div>Unofficial app, not associated with Formula 1. Data from Jolpica F1 and OpenF1 (CC BY-NC-SA 4.0). <a href="/about">About, data and privacy</a></div>`);
}

let visit = 0;
function go(path) {
  history.pushState(null, "", path);
  return render();
}

async function render({ stay = false, focus } = {}) {
  const id = ++visit, [name = "", ...rest] = segments();
  if (state.me && ["login", "signup", "reset"].includes(name)) return go("/");
  if (!state.me && name === "account") return go("/login");
  hideReadout();
  paintChrome();
  let view;
  try {
    // Counted once per page change, without saying who looked.
    const ask = stay ? "status" : `status?page=${encodeURIComponent(name || "home")}`;
    try { state.status = await api(ask); } catch (error) {
      if (error.status !== 404) throw error;
      past.goBack();                      // the remembered race is not on record any more
      past.shieldOff();
      state.status = await api(ask);
    }
    setAccent(state.me?.team || state.status.leader_team);
    if (id !== visit) return undefined;
    const [page, title] = Object.hasOwn(ROUTES, name) ? ROUTES[name] : [];
    document.title = title || "Page not found";
    view = page ? await page(rest, new URLSearchParams(location.search))
      : html`<div class="narrow">${head("Page not found", "That page does not exist.")}<a class="btn primary" href="/">Go to the home page</a></div>`;
  } catch (error) {
    const waiting = error.status === 503;
    view = html`<div class="narrow">${head(waiting ? "Getting things ready" : "This page could not load", error.message)}
      <a class="btn primary" href="${location.pathname}${location.search}">Try again</a></div>`;
    if (waiting) setTimeout(() => { if (id === visit) render({ stay: true }); }, 8000);
  }
  if (id !== visit) return undefined;     // a newer navigation replaced this one
  const swap = () => {
    main.innerHTML = put(view);
    paintChrome();
    if (!stay) scrollTo(0, 0);
    past.ready();
    enhance(main, { first: !stay, onDone: () => render({ stay: true }) });
  };
  // Cross-fade between pages where the browser supports it.
  if (!stay && id > 1 && !still.matches && document.startViewTransition) {
    await document.startViewTransition(swap).updateCallbackDone;
  } else swap();
  if (id !== visit) return undefined;
  if (focus) $(focus)?.focus();
  else if (!stay && id > 1) main.focus({ preventScroll: true });
  return undefined;
}

let toastTimer;
function toast(text) {
  $("#toast").textContent = text;
  $("#toast").classList.add("on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("#toast").classList.remove("on"), 2600);
}

const loadMe = async () => { state.me = (await api("me")).user; };
async function showCode(code) {
  await loadMe();
  visit++;
  paintChrome();
  main.innerHTML = put(pages.recoveryCode(code));
  scrollTo(0, 0);
  main.focus({ preventScroll: true });
}

const actions = {
  async follow({ id }) {
    if (!state.me) return go("/signup");
    const on = state.me.follows.includes(id);
    state.me = (await api(`follow/${id}`, on ? "DELETE" : "PUT")).user;
    toast(on ? "Unfollowed" : "Following");
    return render({ stay: true, focus: `[data-act=follow][data-id="${id}"]` });
  },
  async favorite({ id }) {
    if (!state.me) return go("/signup");
    state.me = (await api(`favorite/${id}`, "PUT")).user;
    toast("Saved as your favorite");
    return render({ stay: true, focus: "[data-act=follow]" });
  },
  async logout() {
    await api("logout", "POST");
    state.me = null;
    toast("Logged out");
    return go("/");
  },
  up: ({ i }) => pages.moveSlot(Number(i), Number(i) - 1, "up"),
  down: ({ i }) => pages.moveSlot(Number(i), Number(i) + 1, "down"),
  shuffle: pages.shuffleGrid,
  "reset-grid": pages.resetGrid,
  pick: (data) => games.pick(data),
  unpick: games.unpick,
  async "save-picks"() {
    toast(await games.savePicks());
    return render();
  },
  tire: games.setTire,
  "add-stop": games.addStop,
  "drop-stop": games.dropStop,
  async enter() {
    if (!state.me) return go("/signup");
    await games.enterDaily();
    toast("You are in today's race");
    return render({ stay: true });
  },
  race: games.startRace,
  replay: games.watchDaily,
  "play-race": past.playRace,
  speed: past.setSpeed,
  "follow-car": past.followCar,
  zoom: past.zoom,
  "try-lesson": past.tryLesson,
  rival: past.compareWith,
  try: past.tryPlan,
  "real-plan": past.realPlan,
  "best-plan": past.bestPlan,
  "shield-on"() { past.shieldOn(); toast("Shield is on"); return render({ stay: true, focus: "[data-act=shield-off]" }); },
  "shield-off"() { past.shieldOff(); toast("Shield is off"); return render({ stay: true, focus: "[data-act=shield-on]" }); },
  seen(data) { past.seen(data); return data.go ? go(data.go) : render(); },
  travel(data) { past.travelTo(data); return go("/"); },
  return() { past.goBack(); toast("Back to today"); return go("/relive"); },
  skip: games.skipReplay,
  pause(_, button) {
    const video = $(".opening video");
    if (video.paused) video.play(); else video.pause();
    button.textContent = video.paused ? "Play video" : "Pause video";
  },
};

const forms = {
  async travel(values) { past.travelTo(values); return go("/"); },
  async login(values) { await api("login", "POST", values); await loadMe(); return go("/"); },
  async signup(values) { return showCode((await api("signup", "POST", values)).recovery_code); },
  async reset(values) { return showCode((await api("reset", "POST", values)).recovery_code); },
  async password(values, form) { await api("password", "POST", values); form.reset(); toast("Password changed"); },
  async delete(values) {
    await api("delete-account", "POST", values);
    state.me = null;
    toast("Account deleted");
    return go("/");
  },
};

// If the session ended in the meantime, show the page as logged out.
async function expired(error) {
  if (error.status !== 401 || !state.me) return false;
  state.me = null;
  toast("You were logged out. Log in again.");
  await go("/login");
  return true;
}

document.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-act]");
  if (button) {
    button.disabled = true;
    try { await actions[button.dataset.act](button.dataset, button); }
    catch (error) { if (!await expired(error)) toast(error.message); }
    if (button.isConnected) button.disabled = false;
    return;
  }
  const link = event.target.closest("a[href]");
  if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  if (link.origin !== location.origin || link.getAttribute("href").startsWith("#")) return;
  event.preventDefault();
  go(link.pathname + link.search);
});

document.addEventListener("change", ({ target }) => {
  if (target.dataset.nav) go(`${target.dataset.nav}/${target.value}`);
  if (target.dataset.query) {
    const query = new URLSearchParams(location.search);
    query.set(target.dataset.query, target.value);
    history.pushState(null, "", `${location.pathname}?${query}`);
    render({ stay: true, focus: `[data-query="${target.dataset.query}"]` });
  }
});

document.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target, button = form.querySelector("button"), message = form.querySelector(".error");
  message.textContent = "";
  button.disabled = true;
  try { await forms[form.dataset.form](Object.fromEntries(new FormData(form)), form); }
  catch (error) { if (!await expired(error)) message.textContent = error.message; }
  button.disabled = false;
});

// Drag and drop on the starting grid.
// The same handlers let a driver be dragged onto a podium step.
let dragged = null;
const slotOf = (event) => event.target.closest?.(dragged?.id ? "button.step" : ".slot");
const clearOver = () => document.querySelectorAll(".over").forEach((s) => s.classList.remove("over"));
document.addEventListener("dragstart", (event) => {
  const slot = event.target.closest?.(".slot, .chip");
  if (!slot) return;
  dragged = { i: Number(slot.dataset.i), id: slot.dataset.id };
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("text/plain", slot.textContent.trim());
});
document.addEventListener("dragover", (event) => {
  const slot = slotOf(event);
  if (!slot || dragged === null) return;
  event.preventDefault();
  clearOver();
  slot.classList.add("over");
});
document.addEventListener("drop", async (event) => {
  const slot = slotOf(event);
  if (!slot || dragged === null) return;
  event.preventDefault();
  const from = dragged.i, { id } = dragged;
  dragged = null;
  if (id) { games.pick({ id }, Number(slot.dataset.i)); return; }
  try { await pages.moveSlot(from, Number(slot.dataset.i)); } catch (error) { toast(error.message); }
});
document.addEventListener("dragend", () => { dragged = null; clearOver(); });

addEventListener("popstate", () => render());
const loadTracks = async () => { state.tracks = await (await fetch("/static/tracks.json")).json(); };
Promise.allSettled([loadMe(), loadTracks()]).then(() => render());
