// Accent color and small movements. Everything here is optional decoration.

import { TEAM } from "./core.js";

export const still = matchMedia("(prefers-reduced-motion: reduce)");

// ------------------------------------------------------------------- accent
const channels = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const luminance = (rgb) => rgb.map((v) => v / 255)
  .map((v) => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)
  .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
const contrast = (a, b) => {
  const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
};

// Use a team color, lightened until it is readable on the dark page.
export function setAccent(teamId) {
  const page = [13, 14, 18];
  let color = channels(TEAM[teamId] || "#2ad4bf");
  while (contrast(color, page) < 5.5) color = color.map((v) => Math.min(255, Math.round(v + (255 - v) * 0.08) + 1));
  document.documentElement.style.setProperty("--accent", `rgb(${color})`);
}

// -------------------------------------------------------------- after render
function splitHeadline(heading) {
  let n = 0;
  const words = heading.textContent.trim().split(/\s+/);
  heading.textContent = "";
  for (const word of words) {
    const outer = document.createElement("span"), inner = document.createElement("span");
    outer.className = "word";
    inner.style.setProperty("--n", n++);
    inner.textContent = word;
    outer.append(inner);
    heading.append(outer, " ");
  }
}

function countUp(element) {
  const text = element.textContent, match = text.match(/^(\D*)([\d,]+)$/);
  const target = match && Number(match[2].replaceAll(",", ""));
  if (!target) return;
  const start = performance.now();
  (function tick(now) {
    if (!element.isConnected) return;
    const t = Math.min(1, (now - start) / 900), eased = 1 - (1 - t) ** 4;
    element.textContent = t < 1 ? match[1] + Math.round(target * eased).toLocaleString() : text;
    if (t < 1) requestAnimationFrame(tick);
  })(start);
}

// "2d 07h 14m 09s" until a moment, then a page refresh through onDone.
function countdown(element, onDone) {
  const end = new Date(element.dataset.until);
  // A visitor's clock can run ahead of the server. Refresh only after really counting down.
  let counted = false;
  (function tick() {
    if (!element.isConnected) return;
    const left = Math.floor((end - Date.now()) / 1000);
    if (left <= 0) {
      if (counted) onDone(); else element.textContent = "a moment";
      return;
    }
    counted = true;
    const parts = [[Math.floor(left / 86400), "d"], [Math.floor(left / 3600) % 24, "h"], [Math.floor(left / 60) % 60, "m"], [left % 60, "s"]];
    while (parts.length > 2 && !parts[0][0]) parts.shift();
    element.textContent = parts.map(([v, u], i) => `${i ? String(v).padStart(2, "0") : v}${u}`).join(" ");
    setTimeout(tick, 1000);
  })();
}

export function enhance(root, { first, onDone }) {
  root.querySelectorAll("[data-until]").forEach((e) => countdown(e, onDone));
  if (still.matches) {
    root.querySelectorAll("video").forEach((v) => { v.pause(); v.removeAttribute("autoplay"); });
    root.querySelectorAll("[data-act=pause]").forEach((b) => { b.textContent = "Play video"; });
  }
  if (still.matches || !first) {
    if (!first) root.querySelectorAll(".rise").forEach((e) => e.classList.remove("rise"));
    return;
  }
  root.querySelectorAll("h1").forEach(splitHeadline);
  root.querySelectorAll(".stats b, .facts dd:not([data-until]), [data-count]").forEach(countUp);
}
