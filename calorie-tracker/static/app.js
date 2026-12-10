"use strict";

/* ====================================================================
   Calorieën-tracker – frontend (vanilla JS, geen build-stap)
   ==================================================================== */

const MEAL_TYPES = ["ontbijt", "lunch", "avondeten", "snack"];
const MEAL_LABEL = { ontbijt: "Ontbijt", lunch: "Lunch", avondeten: "Avondeten", snack: "Snack" };
const MACROS = [
  { key: "kcal", label: "Calorieën", unit: "kcal" },
  { key: "protein_g", label: "Eiwit", unit: "g" },
  { key: "carbs_g", label: "Koolhydraten", unit: "g" },
  { key: "fat_g", label: "Vet", unit: "g" },
];

const $ = (sel, root = document) => root.querySelector(sel);
const nf0 = new Intl.NumberFormat("nl-NL", { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat("nl-NL", { maximumFractionDigits: 1 });
const fmt = (n, dec = 0) => (dec ? nf1 : nf0).format(Number(n) || 0);

const state = {
  date: todayISO(),
  day: null,
  week: null,
  editor: null, // { mode: "new" | "edit", id?: number, date: string }
};

/* ------------------------------------------------------------ datums */
function iso(d) {
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}
function parseISO(s) {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d);
}
function todayISO() { return iso(new Date()); }
function addDays(s, n) { const d = parseISO(s); d.setDate(d.getDate() + n); return iso(d); }
function dayName(s, opts = { weekday: "long", day: "numeric", month: "long" }) {
  return parseISO(s).toLocaleDateString("nl-NL", opts);
}
function relativeDay(s) {
  const t = todayISO();
  if (s === t) return "Vandaag";
  if (s === addDays(t, -1)) return "Gisteren";
  if (s === addDays(t, 1)) return "Morgen";
  const txt = dayName(s);
  return txt.charAt(0).toUpperCase() + txt.slice(1);
}
function sundayOf(s) { // week loopt van maandag t/m zondag
  const d = parseISO(s);
  const dow = (d.getDay() + 6) % 7; // ma=0 … zo=6
  d.setDate(d.getDate() + (6 - dow));
  return iso(d);
}

/* ------------------------------------------------------------ API */
async function api(path, opts = {}) {
  const init = { headers: {}, ...opts };
  if (opts.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(opts.body);
  }
  let res;
  try {
    res = await fetch(path, init);
  } catch {
    throw new Error("Kan de server niet bereiken. Draait de app nog?");
  }
  if (res.status === 204) return null;
  let data = null;
  try { data = await res.json(); } catch { /* geen JSON */ }
  if (!res.ok) {
    const detail = data && data.detail;
    throw new Error(typeof detail === "string" ? detail : `Er ging iets mis (HTTP ${res.status}).`);
  }
  return data;
}

/* ------------------------------------------------------------ toast */
let toastTimer;
function toast(msg, kind = "info") {
  const el = $("#toast");
  el.textContent = msg;
  el.className = "toast" + (kind === "error" ? " error" : "");
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.hidden = true), kind === "error" ? 7000 : 2800);
}

/* ------------------------------------------------------------ laden */
async function refresh() {
  $("#date-text").textContent = relativeDay(state.date);
  $("#date-input").value = state.date;
  $("#today-btn").hidden = state.date === todayISO();
  try {
    const [day, week] = await Promise.all([
      api(`/api/day?date=${state.date}`),
      api(`/api/week?end=${sundayOf(state.date)}`),
    ]);
    state.day = day;
    state.week = week;
    renderDay();
    renderMeals();
    renderWeek();
    fillGoals(day.goals);
  } catch (e) {
    toast(e.message, "error");
  }
}

function setDate(s) {
  if (!s) return;
  state.date = s;
  refresh();
}

/* ------------------------------------------------------------ dagoverzicht */
function renderDay() {
  const { totals, goals } = state.day;
  $("#day-title").textContent = relativeDay(state.date);
  $("#day-kcal").textContent = fmt(totals.kcal);
  $("#day-goal").textContent = `/ ${fmt(goals.kcal)} kcal`;

  const wrap = $("#progress");
  wrap.replaceChildren();
  for (const m of MACROS) {
    const val = totals[m.key];
    const goal = goals[m.key];
    const pct = goal > 0 ? (val / goal) * 100 : 0;
    const over = goal > 0 && val > goal;
    const row = document.createElement("div");
    row.className = "progress" + (over ? " over" : "");
    const diff = over ? ` · ${fmt(val - goal, m.unit === "g" ? 1 : 0)} ${m.unit} boven doel` : "";
    row.innerHTML = `
      <div class="label">
        <span>${m.label}</span>
        <span class="val${over ? " over" : ""}">${fmt(val, m.unit === "g" ? 1 : 0)} / ${fmt(goal)} ${m.unit}${diff}</span>
      </div>
      <div class="track" role="progressbar" aria-label="${m.label}"
           aria-valuemin="0" aria-valuemax="${goal}" aria-valuenow="${Math.round(val)}">
        <div class="fill" style="width:${Math.min(100, pct).toFixed(1)}%"></div>
      </div>`;
    wrap.append(row);
  }
}

/* ------------------------------------------------------------ maaltijden */
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function renderMeals() {
  const wrap = $("#meals");
  wrap.replaceChildren();
  const meals = state.day.meals;
  if (!meals.length) {
    wrap.innerHTML = `<p class="empty">Nog niets ingevoerd voor ${relativeDay(state.date).toLowerCase()}.</p>`;
    return;
  }
  for (const type of MEAL_TYPES) {
    const group = meals.filter((m) => m.meal_type === type);
    if (!group.length) continue;
    const kcal = group.reduce((s, m) => s + m.totals.kcal, 0);
    const sec = document.createElement("div");
    sec.className = "meal-group";
    sec.innerHTML = `<h3><span>${MEAL_LABEL[type]}</span><span>${fmt(kcal)} kcal</span></h3>`;
    for (const meal of group) sec.append(mealCard(meal));
    wrap.append(sec);
  }
}

function mealCard(meal) {
  const t = meal.totals;
  const el = document.createElement("article");
  el.className = "meal";
  const rows = meal.items.map((i) => `
    <tr>
      <td>${esc(i.name)}${i.portion ? `<span class="portion">${esc(i.portion)}</span>` : ""}</td>
      <td class="n">${fmt(i.kcal)} kcal</td>
      <td class="n">E ${fmt(i.protein_g, 1)}</td>
      <td class="n">K ${fmt(i.carbs_g, 1)}</td>
      <td class="n">V ${fmt(i.fat_g, 1)}</td>
    </tr>`).join("");
  el.innerHTML = `
    <div class="meal-top">
      <div class="meal-desc">${esc(meal.description)}</div>
      <div class="meal-kcal">${fmt(t.kcal)} kcal</div>
    </div>
    <div class="meal-macros">Eiwit ${fmt(t.protein_g, 1)} g · Koolh. ${fmt(t.carbs_g, 1)} g · Vet ${fmt(t.fat_g, 1)} g</div>
    <details>
      <summary>${meal.items.length} onderde${meal.items.length === 1 ? "el" : "len"}</summary>
      <table class="meal-items"><tbody>${rows}</tbody></table>
      ${meal.assumptions ? `<p class="meal-assume">${esc(meal.assumptions)}</p>` : ""}
    </details>
    <div class="meal-actions">
      <button type="button" class="btn ghost small" data-act="edit">Bewerken</button>
      <button type="button" class="btn ghost small" data-act="delete">Verwijderen</button>
    </div>`;
  el.querySelector('[data-act="edit"]').addEventListener("click", () =>
    openEditor({ mode: "edit", id: meal.id, date: iso(parseISO(meal.date)), ...meal }));
  el.querySelector('[data-act="delete"]').addEventListener("click", () => deleteMeal(meal));
  return el;
}

async function deleteMeal(meal) {
  if (!confirm(`“${meal.description}” verwijderen?`)) return;
  try {
    await api(`/api/meals/${meal.id}`, { method: "DELETE" });
    if (state.editor && state.editor.id === meal.id) closeEditor();
    toast("Maaltijd verwijderd.");
    refresh();
  } catch (e) { toast(e.message, "error"); }
}

/* ------------------------------------------------------------ invoer + AI */
function defaultMealType() {
  const h = new Date().getHours() + new Date().getMinutes() / 60;
  if (h >= 4 && h < 10.5) return "ontbijt";
  if (h >= 11.5 && h < 14.5) return "lunch";
  if (h >= 17 && h < 21) return "avondeten";
  return "snack";
}
function selectedType() { return $('#estimate-form input[name="meal_type"]:checked')?.value || "snack"; }

function setLoading(btn, on) {
  btn.disabled = on;
  btn.classList.toggle("loading", on);
}

async function runEstimate(description, mealType, btn) {
  setLoading(btn, true);
  const label = btn.querySelector(".btn-label");
  const old = label ? label.textContent : btn.textContent;
  if (label) label.textContent = "AI schat…"; else btn.textContent = "AI schat…";
  try {
    return await api("/api/estimate", { method: "POST", body: { description, meal_type: mealType } });
  } finally {
    setLoading(btn, false);
    if (label) label.textContent = old; else btn.textContent = old;
  }
}

$("#estimate-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const description = $("#description").value.trim();
  if (description.length < 2) { toast("Beschrijf eerst wat je gegeten hebt.", "error"); return; }
  try {
    const est = await runEstimate(description, selectedType(), $("#estimate-btn"));
    openEditor({ mode: "new", date: state.date, ...est });
  } catch (e) { toast(e.message, "error"); }
});

$("#description").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) $("#estimate-form").requestSubmit();
});

$("#manual-btn").addEventListener("click", () => {
  openEditor({
    mode: "new", date: state.date, meal_type: selectedType(),
    description: $("#description").value.trim(), assumptions: "",
    items: [{ name: "", portion: "", kcal: "", protein_g: "", carbs_g: "", fat_g: "" }],
  });
});

/* ------------------------------------------------------------ editor */
function openEditor(data) {
  state.editor = { mode: data.mode, id: data.id, date: data.date || state.date };
  $("#editor-title").textContent = data.mode === "edit" ? "Maaltijd bewerken" : "Controleer de schatting";
  $("#editor-type").value = data.meal_type;
  $("#editor-desc").value = data.description || "";
  $("#editor-assumptions").value = data.assumptions || "";
  const list = $("#items");
  list.replaceChildren();
  for (const it of data.items) list.append(itemRow(it));
  $("#save-btn").textContent = data.mode === "edit" ? "Wijzigingen opslaan" : "Opslaan";
  updateEditorTotal();
  const ed = $("#editor");
  ed.hidden = false;
  ed.scrollIntoView({ behavior: "smooth", block: "start" });
}

function closeEditor() {
  state.editor = null;
  $("#editor").hidden = true;
}

function itemRow(it) {
  const li = $("#item-tpl").content.firstElementChild.cloneNode(true);
  $(".i-name", li).value = it.name ?? "";
  $(".i-portion", li).value = it.portion ?? "";
  $(".i-kcal", li).value = numText(it.kcal);
  $(".i-protein", li).value = numText(it.protein_g);
  $(".i-carbs", li).value = numText(it.carbs_g);
  $(".i-fat", li).value = numText(it.fat_g);
  li.addEventListener("input", updateEditorTotal);
  $(".i-del", li).addEventListener("click", () => { li.remove(); updateEditorTotal(); });
  return li;
}

// Getalvelden zijn tekstvelden zodat zowel "0,4" als "0.4" werkt.
function numText(v) {
  if (v === "" || v === null || v === undefined) return "";
  return String(Math.round(Number(v) * 10) / 10).replace(".", ",");
}
function num(input) {
  const v = String(input.value).trim().replace(/\s/g, "").replace(",", ".");
  return v === "" ? NaN : Number(v);
}

function readItems() {
  return [...$("#items").children].map((li) => ({
    name: $(".i-name", li).value.trim(),
    portion: $(".i-portion", li).value.trim(),
    kcal: num($(".i-kcal", li)),
    protein_g: num($(".i-protein", li)),
    carbs_g: num($(".i-carbs", li)),
    fat_g: num($(".i-fat", li)),
  }));
}

function updateEditorTotal() {
  const items = readItems();
  const sum = (k) => items.reduce((s, i) => s + (Number.isFinite(i[k]) ? i[k] : 0), 0);
  $("#editor-total").innerHTML = items.length
    ? `<strong>Totaal ${fmt(sum("kcal"))} kcal</strong>
       <span>Eiwit ${fmt(sum("protein_g"), 1)} g</span>
       <span>Koolh. ${fmt(sum("carbs_g"), 1)} g</span>
       <span>Vet ${fmt(sum("fat_g"), 1)} g</span>`
    : `<span>Geen onderdelen. Voeg er een toe of annuleer.</span>`;
}

function validateEditor() {
  const items = readItems();
  if (!items.length) return "Voeg minstens één onderdeel toe.";
  for (const [i, it] of items.entries()) {
    const n = it.name || `onderdeel ${i + 1}`;
    if (!it.name) return `Geef onderdeel ${i + 1} een naam.`;
    for (const k of ["kcal", "protein_g", "carbs_g", "fat_g"]) {
      if (!Number.isFinite(it[k])) return `Vul alle getallen in bij “${n}” (gebruik 0 als het niet van toepassing is).`;
      if (it[k] < 0) return `Waarden mogen niet negatief zijn (“${n}”).`;
    }
  }
  if (!$("#editor-desc").value.trim()) return "Vul een omschrijving in.";
  return null;
}

$("#add-item").addEventListener("click", () => {
  const li = itemRow({ name: "", portion: "", kcal: "", protein_g: "", carbs_g: "", fat_g: "" });
  $("#items").append(li);
  $(".i-name", li).focus();
  updateEditorTotal();
});

$("#cancel-btn").addEventListener("click", closeEditor);

$("#reestimate-btn").addEventListener("click", async () => {
  const description = $("#editor-desc").value.trim();
  if (description.length < 2) { toast("Vul eerst een omschrijving in.", "error"); return; }
  try {
    const est = await runEstimate(description, $("#editor-type").value, $("#reestimate-btn"));
    $("#editor-assumptions").value = est.assumptions;
    $("#items").replaceChildren(...est.items.map(itemRow));
    updateEditorTotal();
    toast("Nieuwe schatting geladen – controleer en sla op.");
  } catch (e) { toast(e.message, "error"); }
});

$("#save-btn").addEventListener("click", async () => {
  const err = validateEditor();
  if (err) { toast(err, "error"); return; }
  const ed = state.editor;
  const body = {
    date: ed.date,
    meal_type: $("#editor-type").value,
    description: $("#editor-desc").value.trim(),
    assumptions: $("#editor-assumptions").value.trim(),
    items: readItems(),
  };
  const btn = $("#save-btn");
  btn.disabled = true;
  try {
    if (ed.mode === "edit") {
      await api(`/api/meals/${ed.id}`, { method: "PUT", body });
      toast("Wijzigingen opgeslagen.");
    } else {
      await api("/api/meals", { method: "POST", body });
      $("#description").value = "";
      toast(`Opgeslagen bij ${relativeDay(ed.date).toLowerCase()}.`);
    }
    closeEditor();
    if (ed.date !== state.date) setDate(ed.date); else refresh();
  } catch (e) {
    toast(e.message, "error");
  } finally {
    btn.disabled = false;
  }
});

/* ------------------------------------------------------------ doelen */
function fillGoals(goals) {
  const f = $("#goals-form");
  if (f.contains(document.activeElement)) return; // niet overschrijven tijdens typen
  for (const m of MACROS) f.elements[m.key].value = goals[m.key];
}

$("#goals-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = ev.target;
  const body = Object.fromEntries(MACROS.map((m) => [m.key, num(f.elements[m.key])]));
  try {
    await api("/api/goals", { method: "PUT", body });
    toast("Dagdoelen opgeslagen.");
    document.activeElement?.blur();
    refresh();
  } catch (e) { toast(e.message, "error"); }
});

/* ------------------------------------------------------------ weekgrafiek */
const SVG_NS = "http://www.w3.org/2000/svg";
function svgEl(tag, attrs = {}, text) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (text !== undefined) el.textContent = text;
  return el;
}
function niceStep(max) {
  const raw = max / 4;
  const pow = 10 ** Math.floor(Math.log10(raw || 1));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * pow >= raw) return m * pow;
  return 10 * pow;
}
function barPath(x, y, w, h, r) { // afgeronde bovenkant, vlak op de basislijn
  r = Math.min(r, w / 2, h);
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
}

function renderWeek() {
  const { days, goals, average_kcal, start, end } = state.week;
  const goal = goals.kcal;
  const logged = days.filter((d) => d.meal_count > 0).length;
  const rng = `${dayName(start, { day: "numeric", month: "short" })} – ${dayName(end, { day: "numeric", month: "short" })}`;
  $("#week-title").textContent = `Kcal per dag · ${rng}`;
  $("#week-sub").textContent = logged
    ? `Gemiddeld ${fmt(average_kcal)} kcal over ${logged} gelogde dag${logged === 1 ? "" : "en"} · doel ${fmt(goal)} kcal`
    : `Nog geen maaltijden deze week · doel ${fmt(goal)} kcal`;

  const wrap = $("#chart");
  const W = Math.max(280, wrap.clientWidth || 600);
  const H = Math.round(Math.min(260, Math.max(190, W * 0.42)));
  const m = { top: 20, right: 8, bottom: 26, left: 40 };
  const pw = W - m.left - m.right;
  const ph = H - m.top - m.bottom;
  const maxVal = Math.max(goal * 1.15, ...days.map((d) => d.kcal * 1.08), 500);
  const step = niceStep(maxVal);
  const yMax = Math.ceil(maxVal / step) * step;
  const y = (v) => m.top + ph - (v / yMax) * ph;
  const band = pw / days.length;
  const bw = Math.min(44, band * 0.62);

  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img",
    "aria-label": `Staafdiagram van kcal per dag, ${rng}` });

  for (let v = 0; v <= yMax + 0.1; v += step) {
    svg.append(svgEl("line", { class: "grid", x1: m.left, x2: W - m.right, y1: y(v), y2: y(v) }));
    svg.append(svgEl("text", { class: "axis-label", x: m.left - 6, y: y(v) + 4, "text-anchor": "end" }, fmt(v)));
  }

  days.forEach((d, i) => {
    const ds = d.date;
    const cx = m.left + band * i + band / 2;
    const isSel = ds === state.date;
    if (d.kcal > 0) {
      const top = y(d.kcal);
      svg.append(svgEl("path", { class: "bar", d: barPath(cx - bw / 2, top, bw, m.top + ph - top, 4) }));
      if (isSel) {
        svg.append(svgEl("text", { class: "val-label", x: cx, y: top - 6, "text-anchor": "middle" }, fmt(d.kcal)));
      }
    }
    const lbl = parseISO(ds).toLocaleDateString("nl-NL", { weekday: "short" }).replace(".", "");
    svg.append(svgEl("text", { class: "day-label" + (isSel ? " sel" : ""), x: cx, y: H - 8, "text-anchor": "middle" }, lbl));

    const hit = svgEl("rect", { class: "bar-hit", x: m.left + band * i, y: m.top, width: band, height: ph + m.bottom,
      tabindex: 0, role: "button", "aria-label": `${dayName(ds)}: ${fmt(d.kcal)} kcal` });
    const show = (ev) => showTip(ev, d);
    hit.addEventListener("mousemove", show);
    hit.addEventListener("mouseenter", show);
    hit.addEventListener("mouseleave", hideTip);
    hit.addEventListener("focus", (ev) => showTip(ev, d));
    hit.addEventListener("blur", hideTip);
    hit.addEventListener("click", () => { hideTip(); setDate(ds); });
    hit.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); setDate(ds); } });
    svg.append(hit);
  });

  // doellijn bovenop de staven
  svg.append(svgEl("line", { class: "goal", x1: m.left, x2: W - m.right, y1: y(goal), y2: y(goal) }));
  svg.append(svgEl("text", { class: "goal-label", x: W - m.right, y: y(goal) - 5, "text-anchor": "end" }, `doel ${fmt(goal)}`));

  wrap.replaceChildren(svg);
  renderWeekTable(days);
}

function renderWeekTable(days) {
  const rows = days.map((d) => `
    <tr>
      <td>${esc(dayName(d.date, { weekday: "short", day: "numeric", month: "short" }))}</td>
      <td>${fmt(d.kcal)}</td><td>${fmt(d.protein_g, 1)}</td><td>${fmt(d.carbs_g, 1)}</td><td>${fmt(d.fat_g, 1)}</td>
    </tr>`).join("");
  $("#week-table").innerHTML = `
    <thead><tr><th>Dag</th><th>kcal</th><th>Eiwit g</th><th>Koolh. g</th><th>Vet g</th></tr></thead>
    <tbody>${rows}</tbody>`;
}

function showTip(ev, d) {
  const tip = $("#tooltip");
  const goal = state.week.goals.kcal;
  const diff = d.kcal - goal;
  tip.innerHTML = `<strong>${esc(relativeDay(d.date))}</strong>
    ${fmt(d.kcal)} kcal${d.meal_count ? ` (${diff > 0 ? "+" : "−"}${fmt(Math.abs(diff))} t.o.v. doel)` : ""}<br>
    E ${fmt(d.protein_g, 1)} g · K ${fmt(d.carbs_g, 1)} g · V ${fmt(d.fat_g, 1)} g<br>
    <span class="muted">${d.meal_count} maaltijd${d.meal_count === 1 ? "" : "en"} · klik om te openen</span>`;
  tip.hidden = false;
  let x, yy;
  if (ev.clientX !== undefined && ev.type !== "focus") { x = ev.clientX; yy = ev.clientY; }
  else { const r = ev.target.getBoundingClientRect(); x = r.left + r.width / 2; yy = r.top + 20; }
  const tw = tip.offsetWidth, th = tip.offsetHeight;
  tip.style.left = Math.max(8, Math.min(window.innerWidth - tw - 8, x - tw / 2)) + "px";
  tip.style.top = Math.max(8, yy - th - 14) + "px";
}
function hideTip() { $("#tooltip").hidden = true; }

let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => state.week && renderWeek(), 120);
});

/* ------------------------------------------------------------ navigatie */
$("#prev-day").addEventListener("click", () => setDate(addDays(state.date, -1)));
$("#next-day").addEventListener("click", () => setDate(addDays(state.date, 1)));
$("#today-btn").addEventListener("click", () => setDate(todayISO()));
$("#date-input").addEventListener("change", (ev) => setDate(ev.target.value));
$("#prev-week").addEventListener("click", () => setDate(addDays(state.date, -7)));
$("#next-week").addEventListener("click", () => setDate(addDays(state.date, 7)));

/* ------------------------------------------------------------ start */
$(`#estimate-form input[value="${defaultMealType()}"]`).checked = true;
refresh();
