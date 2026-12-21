// Routing, page chrome and user actions.

import { $, api, current, head, hideReadout, html, put, state } from "./core.js";
import * as pages from "./pages.js";

const ROUTES = {
  "": [pages.home, "F1 Insights"], predictions: [pages.predictions, "Predictions"],
  simulator: [pages.simulator, "Starting grid simulator"], picks: [pages.picks, "Podium picks"],
  races: [pages.races, "Races"], race: [pages.race, "Race"], standings: [pages.standings, "Standings"],
  drivers: [pages.drivers, "Drivers"], driver: [pages.driverPage, "Driver"], login: [pages.login, "Log in"],
  signup: [pages.signup, "Sign up"], reset: [pages.reset, "Reset your password"],
  account: [pages.account, "Your account"], about: [pages.about, "About"],
};
const NAV = [["", "Home"], ["predictions", "Predictions"], ["simulator", "Simulator"], ["picks", "Picks"],
  ["races", "Races"], ["standings", "Standings"], ["drivers", "Drivers"]];
const main = $("#main");
const segments = () => location.pathname.split("/").filter(Boolean).map((s) => {
  try { return decodeURIComponent(s); } catch { return s; }
});

function paintChrome() {
  const { me, status } = state, here = segments()[0] || "";
  const active = { race: "races", driver: "drivers" }[here] || here;
  $("#nav").innerHTML = put(NAV.map(([path, name]) => html`<a href="/${path}" ${current(path === active)}>${name}</a>`));
  $("#account").innerHTML = put(me ? html`<a href="/account" ${current(here === "account")}>${me.name}</a>`
    : html`<a href="/login">Log in</a><a class="solid" href="/signup">Sign up</a>`);
  const tab = $("#nav [aria-current]");
  if (tab) $("#nav").scrollLeft = tab.offsetLeft - ($("#nav").clientWidth - tab.offsetWidth) / 2;
  const updated = status.updated && new Date(status.updated * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  $("#footer").innerHTML = put(html`${updated && html`<div>Data updated ${updated}.${status.problems ? " Some results are still being checked against the official standings." : ""}</div>`}
    <div>Unofficial app, not associated with Formula 1. Data from Jolpica F1 (CC BY-NC-SA 4.0). <a href="/about">About, data and privacy</a></div>`);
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
    state.status = await api("status");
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
  main.innerHTML = put(view);
  paintChrome();
  if (focus) $(focus)?.focus();
  else if (!stay) {
    scrollTo(0, 0);
    if (id > 1) main.focus({ preventScroll: true });
  }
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
};

const forms = {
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
  async picks(values, form) {
    if (new Set(Object.values(values)).size < 3) throw new Error("Choose three different drivers.");
    await api(`picks/${form.dataset.race}`, "PUT", values);
    toast("Picks saved");
    return render({ stay: true });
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
    try { await actions[button.dataset.act](button.dataset); }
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
let dragged = null;
const slotOf = (event) => event.target.closest?.(".slot");
const clearOver = () => document.querySelectorAll(".over").forEach((s) => s.classList.remove("over"));
document.addEventListener("dragstart", (event) => {
  const slot = slotOf(event);
  if (!slot) return;
  dragged = Number(slot.dataset.i);
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("text/plain", slot.dataset.i);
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
  const from = dragged;
  dragged = null;
  try { await pages.moveSlot(from, Number(slot.dataset.i)); } catch (error) { toast(error.message); }
});
document.addEventListener("dragend", () => { dragged = null; clearOver(); });

addEventListener("popstate", () => render());
loadMe().catch(() => {}).then(() => render());
