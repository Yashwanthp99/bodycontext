"use strict";
const $ = (id) => document.getElementById(id);
const state = { day: null, today: null, dayData: null, drafts: [], photo: null, range: "14", month: "", days: 14, charts: {}, history: [], wu: "kg", cu: "cm" };
const LB = 2.20462, IN = 2.54;
const toKg = (v) => (state.wu === "lb" ? v / LB : v), fromKg = (v) => (v == null ? null : state.wu === "lb" ? v * LB : v);
const toCm = (v) => (state.cu === "in" ? v * IN : v), fromCm = (v) => (v == null ? null : state.cu === "in" ? v / IN : v);

// ---------- helpers ----------
async function api(path, options = {}) {
  const opts = { credentials: "same-origin", ...options, headers: { ...(options.headers || {}) } };
  if (opts.body !== undefined) {
    opts.method = opts.method || "POST";
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(opts.body);
  }
  if (opts.method && opts.method !== "GET") opts.headers["X-BodyContext"] = "1";
  const res = await fetch(path, opts);
  const data = await res.json().catch(() => ({}));
  if (res.status === 401) { showSignin(); throw new Error("Please sign in"); }
  if (!res.ok) {
    const detail = typeof data.detail === "string" ? data.detail : null;
    const err = new Error(data.error || detail || `Something went wrong (${res.status}). Please try again.`);
    err.reconnect = data.reconnect;
    throw err;
  }
  return data;
}
let toastTimer;
function toast(message, ms = 3500) {
  const t = $("toast");
  t.textContent = message; t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.hidden = true), ms);
}
function fail(err) {
  if (err.reconnect) {
    toast("Google sign-in expired. Opening sign-in…", 2500);
    setTimeout(() => (location.href = "/login"), 1500);
  } else toast(err.message, 6000);
}
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) k.includes("-") ? node.setAttribute(k, v) : (node[k] = v);
  for (const c of children) if (c != null) node.append(c);
  return node;
}
const fmt = (v, d = 0) => (v == null ? "—" : Number(v).toLocaleString(undefined, { maximumFractionDigits: d }));
function busy(button, on, label) {
  if (on) { button.dataset.label = button.textContent; button.textContent = label; button.disabled = true; }
  else { button.textContent = button.dataset.label || button.textContent; button.disabled = false; }
}

// ---------- sign-in & tabs ----------
function showSignin() {
  $("app").hidden = true; $("tabs").hidden = true; $("signin").hidden = false;
  const reason = new URLSearchParams(location.search).get("login");
  const messages = { denied: "That Google account isn't allowed for this app.", failed: "Sign-in was cancelled or failed.",
    "missing-permissions": "Please allow all requested permissions (Sheets and Fitbit).", "no-refresh-token": "Sign-in didn't return offline access. Try again." };
  if (reason && messages[reason]) { $("signin-msg").textContent = messages[reason]; $("signin-msg").hidden = false; }
}
function showTab(name) {
  for (const b of document.querySelectorAll(".tabs button")) b.classList.toggle("on", b.dataset.tab === name);
  for (const s of ["log", "trends", "body", "chat"]) $("tab-" + s).hidden = s !== name;
  if (name === "trends") loadTrends();
  if (name === "body") loadBody();
  scrollTo(0, 0);
}

// ---------- LOG tab ----------
async function loadDay() {
  const data = await api("/api/day?day=" + encodeURIComponent(state.day));
  state.dayData = data;
  renderProgress(data);
  renderEntries(data.entries);
  renderUsuals();
  const meal = $("meal"), current = meal.value;
  meal.replaceChildren(el("option", { value: "", textContent: "Meal (auto)" }), ...data.meals.map((m) => el("option", { value: m, textContent: m })));
  meal.value = data.meals.includes(current) ? current : "";
  $("day-label").textContent = data.date === data.today ? "Today" : "Earlier day";
  const finished = data.last_is_separator;
  $("finish").textContent = finished ? "Day finished ✓" : `Finish ${shortDate(data.last_food_day)}`;
  $("finish").disabled = finished || !data.last_food_day;
}
function shortDate(iso) {
  if (!iso) return "day";
  if (iso === state.today) return "today";
  return new Date(iso + "T12:00:00").toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
}
// One meter: fill for what you've eaten, target range drawn on top so it stays visible past it.
function meter(id, value, lo, hi, scale, unit, overIsBad) {
  const v = value || 0;
  $(id + "-val").textContent = `${fmt(v)}${lo || hi ? " / " + [...new Set([lo, hi].filter(Boolean))].join("–") : ""} ${unit}`;
  $(id + "-bar").style.width = Math.min(100, (v / scale) * 100) + "%";
  $(id + "-bar").className = "fill" + (overIsBad && hi && v > hi ? " over" : lo && v >= lo ? " good" : "");
  const band = $(id + "-band");
  band.hidden = !(lo && hi);
  if (lo && hi) { band.style.left = (lo / scale) * 100 + "%"; band.style.width = Math.max(1, ((hi - lo) / scale) * 100) + "%"; }
  const note = !lo ? "" : v < lo ? `${fmt(lo - v)} ${unit} to reach your range`
    : hi && v > hi ? (overIsBad ? `${fmt(v - hi)} ${unit} above your range` : "Target reached") : "In your range";
  $(id + "-note").textContent = note;
}
function renderProgress(data) {
  const t = data.totals, g = data.goal || {};
  const pHi = g.protein_g_per_day, pLo = g.protein_g_min || pHi;
  meter("p", t.protein_g, pLo, pHi, Math.max(200, (t.protein_g || 0) * 1.05), "g", false);
  const lo = g.kcal_min, hi = g.kcal_max;
  meter("k", t.kcal, lo, hi, Math.max((hi || lo || 2500) * 1.25, (t.kcal || 0) * 1.05), "kcal", true);
  const extra = data.optional_columns.includes("fiber_g") ? ` · Fiber ${fmt(t.fiber_g)} g` : "";
  $("macro-line").textContent = `Carbs ${fmt(t.carbs_g)} g · Fat ${fmt(t.fat_g)} g${extra}`;
}
// Logged list: grouped by meal in the order you ate, each row with a ⋯ menu.
function renderEntries(entries) {
  const box = $("entries");
  if (!entries.length) { box.replaceChildren(el("p", { className: "muted empty", textContent: "Nothing logged for this day yet." })); return; }
  const groups = [];
  for (const e of entries) {
    const name = e.meal || "No meal set";
    let g = groups.find((x) => x.name === name);
    if (!g) groups.push((g = { name, items: [] }));
    g.items.push(e);
  }
  box.replaceChildren(...groups.map((g) => {
    const eaten = g.items.filter((e) => e.status.toLowerCase() === "consumed");
    const sum = (k) => eaten.reduce((a, e) => a + (e[k] || 0), 0);
    return el("section", { className: "meal-group" },
      el("div", { className: "mg-head" }, el("span", { textContent: g.name }),
        el("span", { className: "mg-total", textContent: `${fmt(sum("kcal"))} kcal · ${fmt(sum("protein_g"))} g P` })),
      el("ul", { className: "entry-list" }, ...g.items.map(entryRow)));
  }));
}
function entryRow(e) {
  const off = e.status.toLowerCase() !== "consumed";
  const open = () => entryActions(e);
  const main = el("button", { type: "button", className: "entry-main", "aria-label": `${e.food}, options` },
    el("span", { className: "entry-name", textContent: e.food }),
    el("span", { className: "entry-sub" }, e.quantity || "", off ? el("span", { className: "pill", textContent: e.status }) : null));
  main.addEventListener("click", open);
  const more = el("button", { type: "button", className: "more-btn", "aria-label": `More options for ${e.food}`, textContent: "⋯" });
  more.addEventListener("click", open);
  return el("li", { className: "entry" + (off ? " off" : "") }, main,
    el("div", { className: "entry-nums" }, el("strong", { textContent: fmt(e.kcal) }), el("span", { textContent: " kcal" }),
      el("br"), `${fmt(e.protein_g, 1)} g P`), more);
}

// ---------- bottom sheet (menus, edit form, "more usuals") ----------
function openSheet(title, ...content) {
  $("sheet-title").textContent = title;
  $("sheet-body").replaceChildren(...content);
  if ($("sheet").hidden) {
    $("sheet").hidden = false;
    document.body.classList.add("sheet-open");
    history.pushState({ sheet: true }, "");  // Android back button closes the sheet
  }
  $("sheet-body").scrollTop = 0;
}
function closeSheet(fromBack = false) {
  if ($("sheet").hidden) return;
  $("sheet").hidden = true;
  document.body.classList.remove("sheet-open");
  if (!fromBack && history.state?.sheet) history.back();
}
function entrySummary(e) {
  return el("div", { className: "sheet-summary" },
    el("div", { className: "sum-name", textContent: e.food }),
    el("div", { className: "muted small", textContent: [e.meal, e.quantity, e.status !== "Consumed" ? e.status : ""].filter(Boolean).join(" · ") }),
    el("div", { className: "sum-nums" }, ...[["kcal", "kcal", 0], ["protein_g", "protein", 1], ["carbs_g", "carbs", 1], ["fat_g", "fat", 1]]
      .map(([k, l, d]) => el("span", {}, el("strong", { textContent: fmt(e[k], d) }), ` ${l}`))),
    e.notes ? el("div", { className: "muted small sum-note", textContent: e.notes }) : null);
}
function action(icon, label, onClick, cls = "") {
  const b = el("button", { type: "button", className: "action " + cls }, el("span", { className: "action-icon", textContent: icon }), el("span", { textContent: label }));
  b.addEventListener("click", onClick);
  return b;
}
function entryActions(e) {
  openSheet("Logged item", entrySummary(e),
    el("div", { className: "actions" },
      action("✎", "Edit", () => editEntry(e)),
      action("↻", `Log again${state.day === state.today ? " today" : ""}`, () => {
        state.drafts.push({ ...e, row: undefined, status: "Consumed", source: "usual", confidence: "high", factor: 1, baseQuantity: e.quantity,
          notes: `Same values as ${shortDate(e.date)}` });
        renderDrafts(); closeSheet(); $("drafts").scrollIntoView({ behavior: "smooth" });
      }),
      action("🗑", "Delete", () => confirmDelete(e), "danger")));
}
function confirmDelete(e) {
  const cancel = el("button", { type: "button", className: "btn", textContent: "Cancel" });
  const del = el("button", { type: "button", className: "btn danger", textContent: "Delete" });
  cancel.addEventListener("click", () => entryActions(e));
  del.addEventListener("click", async () => {
    busy(del, true, "Deleting…");
    try {
      await api("/api/log/delete", { body: { row: e.row, date: e.date, food: e.food } });
      closeSheet(); toast(`Deleted ${e.food}`); await loadDay();
    } catch (err) { busy(del, false); fail(err); }
  });
  openSheet("Delete this item?", entrySummary(e),
    el("p", { className: "muted small", textContent: "This removes the row from your Google Sheet. The day's totals update right away." }),
    el("div", { className: "row gap" }, cancel, del));
}
function mealSelect(value) {
  const meals = state.dayData?.meals || [];
  const sel = el("select", { "aria-label": "Meal" }, el("option", { value: "", textContent: "Meal" }), ...meals.map((m) => el("option", { value: m, textContent: m })));
  if (value && !meals.includes(value)) sel.append(el("option", { value, textContent: value }));
  sel.value = value || "";
  return sel;
}
function editEntry(e) {
  const d = { ...e };
  const field = (key, props = {}, tag = "input") => {
    const node = el(tag, { value: d[key] ?? "", ...props });
    node.addEventListener("input", () => { d[key] = props.type === "number" ? (node.value === "" ? null : Number(node.value)) : node.value; });
    return node;
  };
  const meal = mealSelect(d.meal);
  meal.addEventListener("change", () => (d.meal = meal.value));
  const status = el("select", { "aria-label": "Status" }, ...[["Consumed", "Eaten"], ["Planned", "Planned"], ["Skipped", "Skipped"]].map(([v, t]) => el("option", { value: v, textContent: t })));
  status.value = d.status || "Consumed";
  status.addEventListener("change", () => (d.status = status.value));
  const extras = EXTRA.filter(([k]) => state.dayData?.optional_columns.includes(k));
  const num = (k, label) => el("label", {}, label, field(k, { type: "number", inputMode: "decimal", step: "any", min: "0" }));
  const save = el("button", { type: "button", className: "btn primary wide", textContent: "Save changes" });
  save.addEventListener("click", async () => {
    busy(save, true, "Saving…");
    try {
      await api("/api/log/update", { body: { row: e.row, date: e.date, food: e.food, item: d } });
      closeSheet(); toast("Updated in your sheet"); await loadDay();
    } catch (err) { busy(save, false); fail(err); }
  });
  const name = field("food", { className: "name", rows: 2, "aria-label": "Food" }, "textarea");
  openSheet("Edit item", el("div", { className: "draft edit" },
      el("label", { className: "flabel" }, "Food", name),
      el("label", { className: "flabel" }, "Quantity", field("quantity", { className: "qty", placeholder: "Quantity" })),
      el("div", { className: "two" }, el("label", { className: "flabel" }, "Meal", meal), el("label", { className: "flabel" }, "Status", status)),
      el("div", { className: "grid" }, ...FIELDS.map(([k, l]) => num(k, l)), ...extras.map(([k, l]) => num(k, l)))),
    save);
  const grow = () => { name.style.height = "auto"; name.style.height = name.scrollHeight + 2 + "px"; };
  name.addEventListener("input", grow); requestAnimationFrame(grow);
}

// Speech: Android Chrome supports this directly. Otherwise use the keyboard's mic key.
function setupMic() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const btn = $("mic");
  if (!SR) { btn.addEventListener("click", () => toast("Tap the text box and use your keyboard's 🎤 key")); return; }
  let rec = null;
  btn.addEventListener("click", () => {
    if (rec) { rec.stop(); return; }
    rec = new SR();
    rec.lang = navigator.language || "en-US";
    rec.interimResults = true;
    const before = $("say").value.trim();
    rec.onresult = (ev) => {
      const text = Array.from(ev.results).map((r) => r[0].transcript).join(" ");
      $("say").value = (before ? before + " " : "") + text;
    };
    rec.onerror = (ev) => toast(ev.error === "not-allowed" ? "Allow microphone access for this app" : "Didn't catch that, try again");
    rec.onend = () => { rec = null; btn.classList.remove("listening"); btn.textContent = "🎤 Speak"; };
    rec.start();
    btn.classList.add("listening"); btn.textContent = "■ Stop";
  });
}

// Shrink photos on the phone so uploads are fast and cheap.
function resizeImage(file, max = 1280) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => {
      const s = Math.min(1, max / Math.max(img.width, img.height));
      const c = el("canvas", { width: Math.round(img.width * s), height: Math.round(img.height * s) });
      c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(img.src);
      resolve(c.toDataURL("image/jpeg", 0.85));
    };
    img.onerror = () => reject(new Error("Couldn't read that image"));
    img.src = URL.createObjectURL(file);
  });
}

// ---------- usual foods (learned from your log) ----------
const GROUP_ORDER = ["Beverage", "Breakfast", "Lunch", "Snack", "Protein shake", "Dinner"];
function mealNow() {
  const h = new Date().getHours();
  return h < 11 ? "Breakfast" : h < 15 ? "Lunch" : h < 18 ? "Snack" : "Dinner";
}
// Pick a meal name from the ones your sheet already uses.
function guessMeal() {
  const want = mealNow().toLowerCase(), meals = state.dayData?.meals || [];
  return meals.find((m) => m.toLowerCase() === want) || meals.find((m) => m.toLowerCase().startsWith(want)) || mealNow();
}
function groupsInOrder(usuals) {
  const names = [...new Set(usuals.map((u) => u.group))];
  const known = GROUP_ORDER.filter((g) => names.includes(g)), rest = names.filter((g) => !GROUP_ORDER.includes(g));
  const now = mealNow();
  return [...known.filter((g) => g === now), ...known.filter((g) => g !== now), ...rest];
}
// 2 favourites from every meal (3 where there's room), current meal first.
function quickPicks(all, max = 12) {
  const order = groupsInOrder(all).filter((g) => GROUP_ORDER.includes(g));
  const byGroup = Object.fromEntries(order.map((g) => [g, all.filter((u) => u.group === g && u.score >= 0.3)]));
  const picked = Object.fromEntries(order.map((g) => [g, []]));
  let count = 0;
  for (const round of [0, 1, 2]) for (const g of order) {
    if (count < max && byGroup[g][round]) { picked[g].push(byGroup[g][round]); count++; }
  }
  return order.flatMap((g) => picked[g]);
}
function addUsual(u) {
  state.drafts.push({ ...u, meal: $("meal").value || u.meal || guessMeal(), status: "Consumed", source: "usual", confidence: "high",
    notes: `Your usual, as last logged ${shortDate(u.last_date)}`, factor: 1, baseQuantity: u.quantity });
  renderDrafts();
}
function usualCard(u) {
  const card = el("button", { type: "button", className: "qa", "aria-label": `Add ${u.food}` },
    el("span", { className: "qa-meal", textContent: u.group }),
    el("span", { className: "qa-name", textContent: u.food }),
    el("span", { className: "qa-qty", textContent: u.quantity || "usual portion" }),
    el("span", { className: "qa-nums", textContent: `${fmt(u.kcal)} kcal · ${fmt(u.protein_g)} g P` }),
    el("span", { className: "qa-plus", "aria-hidden": "true", textContent: "+" }));
  card.addEventListener("click", () => {
    addUsual(u);
    card.classList.add("added"); setTimeout(() => card.classList.remove("added"), 1200);
    toast(`Added ${u.food} — check it below, then save`, 2000);
  });
  return card;
}
function renderUsuals() {
  const all = state.dayData?.usuals || [];
  $("usuals-wrap").hidden = !all.length;
  // Typing narrows the list, so "coffee" shows your coffees.
  const words = $("say").value.toLowerCase().split(/[^a-z0-9]+/).filter((w) => w.length > 2);
  const shown = words.length ? all.filter((u) => words.some((w) => u.food.toLowerCase().includes(w))).slice(0, 6) : quickPicks(all);
  $("usuals-hint").textContent = words.length ? (shown.length ? "matching your usuals" : "no usual matches") : `${mealNow().toLowerCase()} first · tap to add`;
  $("usuals").replaceChildren(...shown.map(usualCard));
  $("more-usuals").textContent = `All ${all.length} usual foods`;
}
function showAllUsuals() {
  const all = state.dayData?.usuals || [];
  let added = 0;
  const search = el("input", { type: "search", placeholder: "Search your usual foods", "aria-label": "Search usual foods", className: "sheet-search" });
  const list = el("div", { className: "usual-list" });
  const done = el("button", { type: "button", className: "btn primary wide sheet-done", textContent: "Done" });
  done.addEventListener("click", () => { closeSheet(); if (added) $("drafts").scrollIntoView({ behavior: "smooth" }); });
  const draw = () => {
    const q = search.value.trim().toLowerCase();
    const match = all.filter((u) => !q || u.food.toLowerCase().includes(q) || (u.quantity || "").toLowerCase().includes(q));
    const groups = groupsInOrder(match);
    list.replaceChildren(...(groups.length ? groups.map((g) => el("section", {},
      el("h3", { className: "ul-head", textContent: g }),
      ...match.filter((u) => u.group === g).map((u) => {
        const row = el("button", { type: "button", className: "ul-row" },
          el("span", { className: "ul-text" }, el("span", { className: "ul-name", textContent: u.food }),
            el("span", { className: "muted small", textContent: `${u.quantity || "usual portion"} · ${fmt(u.kcal)} kcal · ${fmt(u.protein_g, 1)} g P` })),
          el("span", { className: "ul-add", "aria-hidden": "true", textContent: "+" }));
        row.addEventListener("click", () => {
          addUsual(u); added++;
          row.classList.add("added"); row.lastChild.textContent = "✓";
          done.textContent = `Done · ${added} added`;
        });
        return row;
      }))) : [el("p", { className: "muted", textContent: "No usual food matches that." })]));
  };
  search.addEventListener("input", draw);
  draw();
  openSheet("Your usual foods", search, list, done);
}

// Portion control: scales the numbers from whatever they are now.
const NUMS = ["kcal", "protein_g", "carbs_g", "fat_g", "fiber_g", "sugar_g", "sodium_mg"];
function setFactor(d, factor) {
  const old = d.factor || 1;
  for (const k of NUMS) if (d[k] != null) d[k] = Math.round((d[k] / old) * factor * 10) / 10;
  d.factor = factor;
  d.baseQuantity = d.baseQuantity ?? d.quantity;
  d.quantity = factor === 1 ? d.baseQuantity : `${factor} × ${d.baseQuantity || "portion"}`;
}

const FIELDS = [["kcal", "kcal"], ["protein_g", "Protein g"], ["carbs_g", "Carbs g"], ["fat_g", "Fat g"]];
const EXTRA = [["fiber_g", "Fiber g"], ["sugar_g", "Sugar g"], ["sodium_mg", "Sodium mg"]];
function renderDrafts() {
  const box = $("drafts"), list = $("draft-list");
  box.hidden = !state.drafts.length;
  const extras = EXTRA.filter(([k]) => state.dayData?.optional_columns.includes(k));
  list.replaceChildren(...state.drafts.map((d, i) => {
    const input = (key, props = {}, tag = "input") => {
      const node = el(tag, { value: d[key] ?? "", ...props });
      node.addEventListener("input", () => { d[key] = props.type === "number" ? (node.value === "" ? null : Number(node.value)) : node.value; });
      return node;
    };
    const mealSel = mealSelect(d.meal);
    mealSel.addEventListener("change", () => (d.meal = mealSel.value));
    const status = el("select", { "aria-label": "Status" }, ...[["Consumed", "Eaten"], ["Planned", "Planned"]].map(([v, t]) => el("option", { value: v, textContent: t })));
    status.value = d.status || "Consumed";
    status.addEventListener("change", () => (d.status = status.value));
    const portion = el("select", { "aria-label": "Portion" }, ...[0.5, 1, 1.5, 2, 3].map((f) => el("option", { value: f, textContent: `× ${f}` })));
    portion.value = String(d.factor || 1);
    portion.addEventListener("change", () => { setFactor(d, Number(portion.value)); renderDrafts(); });
    const remove = el("button", { className: "link", textContent: "Remove", type: "button" });
    remove.addEventListener("click", () => { state.drafts.splice(i, 1); renderDrafts(); });
    const num = (k, label) => el("label", {}, label, input(k, { type: "number", inputMode: "decimal", step: "any", min: "0" }));
    return el("div", { className: "draft" },
      input("food", { className: "name", rows: 1, "aria-label": "Food" }, "textarea"),
      input("quantity", { className: "qty", placeholder: "Quantity", "aria-label": "Quantity" }),
      el("div", { className: "three" }, portion, mealSel, status),
      el("div", { className: "grid" }, ...FIELDS.map(([k, l]) => num(k, l)), ...extras.map(([k, l]) => num(k, l))),
      d.recipe ? recipeBox(d.recipe) : null,
      el("div", { className: "draft-meta small" },
        el("span", { className: "badge" + (d.confidence === "low" ? " low" : "") + (d.source === "usual" ? " usual" : ""),
          textContent: d.source === "usual" ? "your usual" : `${d.source || "manual"} · ${d.confidence || "—"}` }),
        d.notes ? el("span", { className: "muted note", textContent: d.notes }) : null,
        remove));
  }));
  for (const t of list.querySelectorAll("textarea.name")) {
    const grow = () => { t.style.height = "auto"; t.style.height = t.scrollHeight + 2 + "px"; };
    t.addEventListener("input", grow); requestAnimationFrame(grow);
  }
  const data = state.dayData;
  const prevOpen = data && data.last_food_day && data.last_food_day < state.day && !data.last_is_separator;
  $("close-prev-wrap").hidden = !prevOpen;
  if (prevOpen) $("close-prev-text").textContent = `Mark ${shortDate(data.last_food_day)} as finished`;
  $("keep-closed-wrap").hidden = !(state.day < state.today);
}

// Home-cooked dish: show the batch math so you can sanity-check it.
function recipeBox(r) {
  const pct = r.portion_fraction ? ` · you ate ${Math.round(r.portion_fraction * 100)}%` : "";
  const size = r.batch_cooked_g ? ` · ~${fmt(r.batch_cooked_g)} g cooked` : "";
  return el("details", { className: "recipe" },
    el("summary", { textContent: `Recipe: batch ≈ ${fmt(r.batch?.kcal)} kcal, ${fmt(r.batch?.protein_g)} g P${size}${pct}` }),
    el("ul", {}, ...r.ingredients.map((i) => el("li", {},
      el("span", { textContent: `${i.name} — ${i.amount}` }),
      el("span", { className: "muted", textContent: `${fmt(i.kcal)} kcal · ${fmt(i.protein_g, 1)} g P` })))),
    r.yield_note ? el("p", { className: "muted", textContent: r.yield_note }) : null);
}

async function estimate() {
  const text = $("say").value.trim();
  if (!text && !state.photo) { toast("Type, speak, or add a photo first"); return; }
  const btn = $("estimate");
  busy(btn, true, "Estimating…");
  try {
    const { items } = await api("/api/log/parse", { body: { text, image: state.photo, meals: state.dayData?.meals || [] } });
    const chosen = $("meal").value;
    for (const item of items) state.drafts.push({ ...item, meal: chosen || item.meal || guessMeal(), status: "Consumed", factor: 1, baseQuantity: item.quantity });
    renderDrafts();
    $("drafts").scrollIntoView({ behavior: "smooth" });
  } catch (err) { fail(err); } finally { busy(btn, false); }
}

async function save() {
  const btn = $("save");
  for (const d of state.drafts) if (!d.meal) d.meal = guessMeal();
  busy(btn, true, "Saving…");
  try {
    const res = await api("/api/log/save", { body: {
      date: state.day, items: state.drafts,
      close_previous: !$("close-prev-wrap").hidden && $("close-prev").checked,
      keep_closed: !$("keep-closed-wrap").hidden && $("keep-closed").checked } });
    toast(`Saved ${res.rows.length} item${res.rows.length === 1 ? "" : "s"} to your sheet`);
    state.drafts = []; $("say").value = ""; clearPhoto();
    renderDrafts();
    await loadDay();
  } catch (err) { fail(err); } finally { busy(btn, false); }
}
function clearPhoto() { state.photo = null; $("photo").value = ""; $("photo-pick").value = ""; $("photo-preview").hidden = true; }

// ---------- TRENDS tab ----------
function css(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
// Target range drawn ON TOP of the bars (like the Log tab meters): shaded band + dashed edges.
const targetBand = {
  id: "targetBand",
  afterDatasetsDraw(ch, _args, opts) {
    if (!opts || opts.lo == null) return;
    const { ctx, chartArea: a, scales: { y } } = ch;
    const top = y.getPixelForValue(opts.hi ?? opts.lo), bottom = y.getPixelForValue(opts.lo);
    ctx.save();
    if (bottom - top > 1) { ctx.fillStyle = css("--overlay"); ctx.fillRect(a.left, top, a.right - a.left, bottom - top); }
    ctx.strokeStyle = css("--text"); ctx.lineWidth = 1.5; ctx.setLineDash([5, 3]);
    for (const yy of new Set([top, bottom])) { ctx.beginPath(); ctx.moveTo(a.left, yy); ctx.lineTo(a.right, yy); ctx.stroke(); }
    ctx.restore();
  },
};
// Legend keys: a line for line series, a block for bars, plus extra keys (colors, target range).
function legendLabels(extra) {
  return (ch) => [
    ...Chart.defaults.plugins.legend.labels.generateLabels(ch).map((l) => {
      const ds = ch.data.datasets[l.datasetIndex];
      return ds.type === "line"
        ? { ...l, pointStyle: "line", strokeStyle: ds.borderColor, lineWidth: 2.5 }
        : { ...l, pointStyle: "rectRounded", fillStyle: ds.legendColor || l.fillStyle, strokeStyle: ds.legendColor || l.fillStyle, lineWidth: 0 };
    }),
    ...extra.map((x) => ({ hidden: false, fontColor: css("--text-2"), lineWidth: 0, ...x })),
  ];
}
const bandKey = (text) => ({ text, pointStyle: "rect", fillStyle: css("--overlay"), strokeStyle: css("--text"), lineWidth: 1.5 });
const lineKey = (text) => ({ text, pointStyle: "line", strokeStyle: css("--text"), lineWidth: 1.5 });
const colorKey = (text, color) => ({ text, pointStyle: "rectRounded", fillStyle: color, strokeStyle: color });

function chart(id, config) {
  state.charts[id]?.destroy();
  const ink = css("--text-2"), grid = css("--line"), extra = config.legendExtra || [];
  Chart.defaults.color = ink; Chart.defaults.font.family = "system-ui, sans-serif";
  const band = config.band;
  config.options = { responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
    plugins: {
      legend: { display: config.data.datasets.length > 1 || extra.length > 0,
        labels: { boxWidth: 12, usePointStyle: true, pointStyleWidth: 18, generateLabels: legendLabels(extra) },
        onClick: (e, item, legend) => { if (item.datasetIndex != null) Chart.defaults.plugins.legend.onClick(e, item, legend); } },
      targetBand: band || {},
      tooltip: { callbacks: { title: (items) => (state.weekly ? `Week of ${items[0].label}` : items[0].label) } },
    },
    scales: { x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkip: true, maxTicksLimit: 7 } },
              y: { grid: { color: grid }, border: { display: false }, beginAtZero: config.beginAtZero ?? true,
                   suggestedMax: band ? (band.hi ?? band.lo) * 1.08 : undefined } },
    ...config.options };
  config.plugins = [targetBand];
  state.charts[id] = new Chart($(id), config);
}
function shortDay(iso) { return new Date(iso + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" }); }
function rangeName() {
  return { "7": "Last 7 days", "14": "Last 14 days", "28": "Last 28 days", "3m": "Last 3 months", "6m": "Last 6 months", "9m": "Last 9 months", max: "All time" }[state.range];
}
// Average each Monday–Sunday week. Food numbers only from finished log days, like the tiles.
function byWeek(daily) {
  const weeks = [];
  for (const r of daily) {
    const day = new Date(r.date + "T12:00:00");
    day.setDate(day.getDate() - ((day.getDay() + 6) % 7));
    const key = `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
    let w = weeks[weeks.length - 1];
    if (!w || w.date !== key) weeks.push((w = { date: key, rows: [] }));
    w.rows.push(r);
  }
  const mean = (rows, k) => {
    const v = rows.map((r) => r[k]).filter((x) => x != null);
    return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
  };
  return weeks.map(({ date, rows }) => {
    const food = rows.filter((r) => r.food_log_complete);
    return { date, days: rows.length, food_days: food.length,
      intake_kcal: mean(food, "intake_kcal"), protein_g: mean(food, "protein_g"),
      total_burn_kcal_estimate: mean(rows, "total_burn_kcal_estimate"), steps: mean(rows, "steps"),
      weight_kg: mean(rows, "weight_kg"), waist_cm: mean(rows, "waist_cm") };
  });
}
// Month picker: every month from your first logged day to now, newest first.
function fillMonths(first) {
  const sel = $("month");
  if (!first || sel.dataset.first === first) return;
  sel.dataset.first = first;
  const opts = [];
  const cur = new Date(state.today + "T12:00:00"), end = new Date(first + "T12:00:00");
  for (let d = new Date(cur.getFullYear(), cur.getMonth(), 1); d >= new Date(end.getFullYear(), end.getMonth(), 1); d.setMonth(d.getMonth() - 1)) {
    const value = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    if (value + "-01" >= state.today) continue;  // this month only once it has a finished day
    opts.push(el("option", { value, textContent: d.toLocaleDateString(undefined, { month: "long", year: "numeric" }) }));
  }
  sel.replaceChildren(el("option", { value: "", textContent: "Choose…" }), ...opts);
  sel.value = state.month;
}
function tile(label, value, note) {
  return el("div", { className: "tile" }, el("div", { className: "v", textContent: value }), el("div", { className: "k", textContent: label }),
    note ? el("div", { className: "k", textContent: note }) : null);
}
async function loadTrends() {
  if (!window.Chart) { setTimeout(loadTrends, 300); return; }
  try {
    if (state.month || !["7", "14", "28"].includes(state.range)) {
      $("range-note").hidden = false;
      $("range-note").textContent = "Loading… The first long view also pulls your older Fitbit history (can take up to a minute, only once).";
    }
    const ctx = await api("/api/dashboard?" + (state.month ? "month=" + state.month : "range=" + state.range));
    const s = ctx.summary, c = ctx.coverage, view = ctx.view, weekly = view.by === "week";
    fillMonths(ctx.first_day);
    const tb0 = ctx.today_body;
    // Long ranges: one bar per week (Mon–Sun average) so the charts stay readable.
    const d = weekly ? byWeek(tb0 ? [...ctx.daily, { date: state.today, ...tb0, today: true }] : ctx.daily) : ctx.daily;
    $("range-note").hidden = false;
    $("range-note").textContent = weekly
      ? `${view.label || rangeName()} · each bar and point is that week's average (Mon–Sun). Food averages use finished log days only; days without data are skipped.`
      : `${view.label || rangeName()} · day by day${view.label ? "" : ", ending yesterday"}.`;
    state.weekly = weekly;
    const bal = s.mean_estimated_balance_kcal_on_paired_days;
    $("tiles").replaceChildren(
      tile("Avg protein / day", s.mean_protein_g_on_complete_days == null ? "—" : fmt(s.mean_protein_g_on_complete_days) + " g",
        s.protein_target_min_g ? `${s.protein_target_days_met}/${c.complete_food_days} days ≥ ${s.protein_target_min_g} g` : null),
      tile("Avg calories / day", fmt(s.mean_intake_kcal_on_complete_days),
        s.kcal_target_days_in_range != null ? `${s.kcal_target_days_in_range}/${c.complete_food_days} days in range` : null),
      tile("Avg balance vs. burn", bal == null ? "—" : (bal > 0 ? "+" : "") + fmt(bal) + " kcal", `${c.paired_energy_days} matched days · estimate`),
      tile("Weekly weight change", s.weekly_mean_weight_change_kg == null ? "—" : (s.weekly_mean_weight_change_kg > 0 ? "+" : "") + s.weekly_mean_weight_change_kg + " kg",
        s.mean_protein_g_per_kg_on_complete_days ? `${s.mean_protein_g_per_kg_on_complete_days} g protein per kg` : null));
    const labels = d.map((r) => (weekly ? shortDay(r.date) : r.date.slice(5)));
    const blue = css("--accent"), red = css("--over"), green = css("--good"), ink = css("--text");
    const n = (v) => fmt(v);
    // Calories: bars turn soft red on days you ate more than Fitbit says you burned.
    const lo = s.kcal_target_min, hi = s.kcal_target_max;
    const overBurn = (r) => r.intake_kcal != null && r.total_burn_kcal_estimate != null && r.intake_kcal > r.total_burn_kcal_estimate;
    chart("c-kcal", {
      band: lo && hi ? { lo, hi } : null,
      legendExtra: [colorKey("Ate more than burned", red), ...(lo && hi ? [bandKey(`Target ${n(lo)}–${n(hi)}`)] : [])],
      data: { labels, datasets: [
        { type: "bar", label: "Food logged", data: d.map((r) => r.intake_kcal), backgroundColor: d.map((r) => (overBurn(r) ? red : blue)),
          legendColor: blue, borderRadius: 4, maxBarThickness: 18, order: 2 },
        { type: "line", label: "Fitbit burn", data: d.map((r) => r.total_burn_kcal_estimate), borderColor: ink, backgroundColor: ink,
          borderWidth: 2, pointRadius: 3, spanGaps: true, order: 1 }] } });
    // Protein: green once you reach the bottom of your range.
    const g = state.goal || {};
    const pHi = g.protein_g_per_day ?? s.protein_target_g, pLo = g.protein_g_min ?? s.protein_target_min_g ?? pHi;
    chart("c-protein", {
      band: pLo ? { lo: pLo, hi: pHi } : null,
      legendExtra: pLo ? [colorKey(`Reached ${n(pLo)} g`, green), bandKey(pLo === pHi ? `Target ${n(pHi)} g` : `Target ${n(pLo)}–${n(pHi)} g`)] : [],
      data: { labels, datasets: [{ type: "bar", label: "Protein", data: d.map((r) => r.protein_g),
        backgroundColor: d.map((r) => (pLo && r.protein_g >= pLo ? green : blue)), legendColor: blue, borderRadius: 4, maxBarThickness: 18 }] } });
    // Body charts also show today's entry (food trends stop at yesterday).
    const tb = weekly ? null : ctx.today_body;
    const bLabels = tb ? [...labels, "today"] : labels;
    const series = (key, conv) => [...d.map((r) => conv(r[key])), ...(tb ? [conv(tb[key] ?? null)] : [])].map((v) => (v == null ? null : Math.round(v * 10) / 10));
    const line = (label, data) => ({ type: "line", label, data, borderColor: blue, backgroundColor: blue, borderWidth: 2, pointRadius: 4, spanGaps: true });
    chart("c-weight", { beginAtZero: false, data: { labels: bLabels, datasets: [line(`Weight (${state.wu})`, series("weight_kg", fromKg))] } });
    chart("c-waist", { beginAtZero: false, data: { labels: bLabels, datasets: [line(`Waist (${state.cu})`, series("waist_cm", fromCm))] } });
    const weighIns = c.weight_days + (tb && tb.weight_kg != null ? 1 : 0);
    $("weight-note").textContent = weighIns ? `${weighIns} weigh-ins in this period. Weekly change needs 3+ weigh-ins in each of the last two weeks.` : "No weigh-ins yet. Add them in the Body tab.";
    const waists = series("waist_cm", fromCm).filter((v) => v != null);
    $("waist-note").textContent = waists.length >= 2 ? `${waists[waists.length - 1] - waists[0] > 0 ? "+" : ""}${(waists[waists.length - 1] - waists[0]).toFixed(1)} ${state.cu} over this period.` : "Measure your waist about once a week in the Body tab.";
    const stepGoal = s.steps_target || 10000;
    chart("c-steps", {
      band: { lo: stepGoal },
      legendExtra: [colorKey(`${n(stepGoal)}+ steps`, green), lineKey(`Goal ${n(stepGoal)}`)],
      data: { labels, datasets: [{ type: "bar", label: "Steps", data: d.map((r) => r.steps),
        backgroundColor: d.map((r) => (r.steps >= stepGoal ? green : blue)), legendColor: blue, borderRadius: 4, maxBarThickness: 18 }] } });
    state.cal = { daily: ctx.daily, summary: s };
    renderCalendar();
    $("warnings").replaceChildren(...ctx.warnings.map((w) => el("li", { textContent: w })));
  } catch (err) { fail(err); }
}

// ---------- consistency calendar ----------
// Each day: 2 = hit (both targets for "Both"), 1 = one of two, 0 = missed, null = no data.
function dayStatus(r, metric) {
  const g = state.goal || {}, s = state.cal.summary;
  const pLo = g.protein_g_min ?? s.protein_target_min_g, kLo = g.kcal_min, kHi = g.kcal_max, steps = s.steps_target || 10000;
  const food = r.food_log_complete && r.intake_kcal != null;
  const p = food && pLo ? r.protein_g >= pLo : null;
  const k = food && (kLo || kHi) ? (!kLo || r.intake_kcal >= kLo) && (!kHi || r.intake_kcal <= kHi) : null;
  if (metric === "protein") return p == null ? null : p ? 2 : 0;
  if (metric === "kcal") return k == null ? null : k ? 2 : 0;
  if (metric === "steps") return r.steps == null ? null : r.steps >= steps ? 2 : 0;
  if (p == null && k == null) return null;
  return (p ? 1 : 0) + (k ? 1 : 0) + (p == null || k == null ? (p || k ? 1 : 0) : 0);
}
const CAL_TEXT = {
  both: ["Missed both", "Hit one", "Hit protein + calories"],
  protein: ["Below protein", "", "Protein reached"],
  kcal: ["Outside calorie range", "", "In calorie range"],
  steps: ["Under step goal", "", "Step goal hit"],
};
function dayDetail(r) {
  const parts = [];
  if (r.food_log_complete && r.intake_kcal != null) parts.push(`${fmt(r.intake_kcal)} kcal`, `${fmt(r.protein_g)} g protein`);
  else parts.push("food log not finished");
  if (r.steps != null) parts.push(`${fmt(r.steps)} steps`);
  if (r.weight_kg != null) parts.push(`${fromKg(r.weight_kg).toFixed(1)} ${state.wu}`);
  return `${new Date(r.date + "T12:00:00").toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" })}: ${parts.join(" · ")}`;
}
function renderCalendar() {
  if (!state.cal) return;
  const metric = state.calMetric || "both", daily = state.cal.daily, text = CAL_TEXT[metric];
  const status = new Map(daily.map((r) => [r.date, dayStatus(r, metric)]));
  const byDate = new Map(daily.map((r) => [r.date, r]));
  const scored = daily.filter((r) => status.get(r.date) != null);
  const hits = scored.filter((r) => status.get(r.date) === 2);
  // Streaks count hit days in a row; days without data are skipped, not counted.
  let best = 0, run = 0;
  for (const r of scored) { run = status.get(r.date) === 2 ? run + 1 : 0; best = Math.max(best, run); }
  const stat = (v, k) => el("div", { className: "cal-stat" }, el("strong", { textContent: v }), el("span", { textContent: k }));
  $("cal-stats").replaceChildren(
    stat(scored.length ? `${Math.round((hits.length / scored.length) * 100)}%` : "—", `${hits.length} of ${scored.length} days`),
    stat(`${run}`, run === 1 ? "day streak now" : "days streak now"),
    stat(`${best}`, "best streak"));
  const levels = metric === "both" ? [2, 1, 0] : [2, 0];
  $("cal-legend").replaceChildren(...levels.map((l) => el("span", {}, el("i", { className: `cal-dot s${l}` }), text[l])),
    el("span", {}, el("i", { className: "cal-dot none" }), "No data"));

  // Calendar months covering the range, newest first.
  const first = new Date(daily[0].date + "T12:00:00"), last = new Date(daily[daily.length - 1].date + "T12:00:00");
  const months = [];
  for (let m = new Date(last.getFullYear(), last.getMonth(), 1); m >= new Date(first.getFullYear(), first.getMonth(), 1); m.setMonth(m.getMonth() - 1)) months.push(new Date(m));
  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  $("cal-months").replaceChildren(...months.map((m) => {
    const cells = ["M", "T", "W", "T", "F", "S", "S"].map((x) => el("span", { className: "cal-head", textContent: x }));
    for (let i = 0; i < (m.getDay() + 6) % 7; i++) cells.push(el("span"));
    for (let d = new Date(m); d.getMonth() === m.getMonth(); d.setDate(d.getDate() + 1)) {
      const key = iso(d), r = byDate.get(key);
      if (!r) { cells.push(el("span", { className: "cal-day out", textContent: d.getDate() })); continue; }
      const st = status.get(key);
      const cell = el("button", { type: "button", className: `cal-day ${st == null ? "none" : "s" + st}`, textContent: d.getDate(),
        "aria-label": `${key}: ${st == null ? "no data" : text[st]}` });
      cell.addEventListener("click", () => {
        for (const c of document.querySelectorAll(".cal-day.sel")) c.classList.remove("sel");
        cell.classList.add("sel");
        $("cal-info").textContent = dayDetail(r) + (st == null ? "" : ` — ${text[st]}`);
      });
      cells.push(cell);
    }
    return el("section", { className: "cal-month" },
      el("div", { className: "cal-title", textContent: m.toLocaleDateString(undefined, { month: "long", year: "numeric" }) }),
      el("div", { className: "cal-grid" }, ...cells));
  }));
  // Hit rate by weekday: shows patterns like weekends slipping.
  const names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  $("cal-weekdays").replaceChildren(...names.map((n, i) => {
    const days = scored.filter((r) => (new Date(r.date + "T12:00:00").getDay() + 6) % 7 === i);
    const rate = days.length ? days.filter((r) => status.get(r.date) === 2).length / days.length : null;
    const box = el("div", { className: "cal-wd" }, el("span", { className: "muted", textContent: n }),
      el("strong", { textContent: rate == null ? "—" : `${Math.round(rate * 100)}%` }));
    if (rate != null) box.style.setProperty("--rate", rate);
    return box;
  }));
}

// ---------- BODY tab ----------
function setUnits() {
  for (const b of document.querySelectorAll("[data-wu]")) b.classList.toggle("on", b.dataset.wu === state.wu);
  for (const b of document.querySelectorAll("[data-cu]")) b.classList.toggle("on", b.dataset.cu === state.cu);
  try { localStorage.setItem("units", JSON.stringify({ wu: state.wu, cu: state.cu })); } catch {}
}
async function loadBody() {
  try {
    const data = await api("/api/body");
    state.bodyEntries = data.entries;
    state.body = data;
    if (data.created_tab) toast("Created a Body tab in your sheet");
    renderBody();
  } catch (err) { fail(err); }
}
function renderBody() {
  renderComposition();
  const entries = state.bodyEntries || [];
  const list = $("b-entries");
  if (!entries.length) { list.replaceChildren(el("li", { className: "muted", textContent: "No entries yet." })); return; }
  list.replaceChildren(...entries.map((e, i) => {
    const prev = entries.slice(i + 1).find((p) => p.weight_kg != null);
    const delta = e.weight_kg != null && prev ? fromKg(e.weight_kg) - fromKg(prev.weight_kg) : null;
    const extra = [e.waist_cm != null ? `${fromCm(e.waist_cm).toFixed(1)} ${state.cu} waist` : "", e.body_fat_pct != null ? `${fmt(e.body_fat_pct, 1)}% fat` : ""].filter(Boolean).join(" · ");
    return el("li", {},
      el("div", {}, el("div", {}, shortDate(e.date), e.source === "fitbit" ? el("span", { className: "pill", textContent: "Fitbit" }) : null),
        delta != null ? el("div", { className: "delta", textContent: `${delta > 0 ? "+" : ""}${delta.toFixed(1)} ${state.wu} vs. previous` }) : null),
      el("div", { className: "nums" }, e.weight_kg != null ? `${fromKg(e.weight_kg).toFixed(1)} ${state.wu}` : "—", el("br"), extra));
  }));
}

// ---------- body composition ----------
function renderComposition() {
  const data = state.body;
  if (!data) return;
  const days = state.compDays || 91;
  const since = new Date(state.today + "T12:00:00");
  since.setDate(since.getDate() - days);
  const sinceIso = since.toISOString().slice(0, 10);
  const rows = (data.composition || []).filter((r) => r.date >= sinceIso);
  const weights = rows.filter((r) => r.weight_kg != null), fats = rows.filter((r) => r.body_fat_pct != null);
  const comp = rows.filter((r) => r.lean_mass_kg != null);
  const first = (a) => a[0], last = (a) => a[a.length - 1];
  const kg = (v) => `${fromKg(v).toFixed(1)}`;
  // Change text: green only when it moves the recomposition way (fat down, lean up).
  const change = (a, key, unit, goodWhenUp, conv = (v) => v) => {
    if (a.length < 2) return el("span", { className: "comp-delta", textContent: a.length ? `on ${shortDate(last(a).date)}` : "no data yet" });
    const d = conv(last(a)[key]) - conv(first(a)[key]);
    const good = goodWhenUp != null && Math.abs(d) >= 0.05 && (goodWhenUp ? d > 0 : d < 0);
    const md = new Date(first(a).date + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" });
    return el("span", { className: "comp-delta" + (good ? " good" : ""), textContent: `${d > 0 ? "+" : d < 0 ? "−" : "±"}${Math.abs(d).toFixed(1)}${unit} since ${md}` });
  };
  const tile = (label, value, unit, delta) => el("div", { className: "comp-tile" },
    el("span", { className: "comp-label", textContent: label }),
    el("span", { className: "comp-value" }, value ?? "—", value != null ? el("small", { textContent: unit }) : null), delta);
  $("comp-tiles").replaceChildren(
    tile("Weight", weights.length ? kg(last(weights).weight_kg) : null, ` ${state.wu}`, change(weights, "weight_kg", ` ${state.wu}`, null, fromKg)),
    tile("Body fat", fats.length ? fmt(last(fats).body_fat_pct, 1) : null, "%", change(fats, "body_fat_pct", " pts", false)),
    tile("Lean mass", comp.length ? kg(last(comp).lean_mass_kg) : null, ` ${state.wu}`, change(comp, "lean_mass_kg", ` ${state.wu}`, true, fromKg)));

  // Chart: lean and fat mass as change from the first reading, on one kg axis.
  const showChart = comp.length >= 2;
  $("comp-chart-wrap").hidden = !showChart;
  const empty = $("comp-empty");
  empty.hidden = showChart;
  if (!showChart) {
    const connect = !data.fitbit_body_connected
      ? el("a", { className: "btn small", href: "/login", textContent: "Allow Fitbit scale data" }) : null;
    empty.replaceChildren(
      el("strong", { textContent: comp.length === 1 ? "One reading so far" : "Track fat vs. muscle" }),
      el("p", { textContent: comp.length === 1
        ? "Add body fat again in 2–4 weeks (same scale, same time of day) to see whether you're losing fat and keeping or gaining muscle."
        : "Add your body fat % when you log weight, from a gym scan (InBody, DEXA) or a smart scale. Lean mass and fat mass are worked out for you." }),
      el("p", { className: "muted", textContent: data.fitbit_body_connected
        ? "A Fitbit Aria scale (or body fat logged in the Fitbit app) will appear here automatically."
        : "Have a Fitbit Aria scale later? Allow access once and its readings appear here automatically." }),
      connect);
    state.charts["c-comp"]?.destroy();
    return;
  }
  const base = first(comp);
  $("comp-since").textContent = shortDate(base.date);
  const series = (key) => comp.map((r) => Math.round((fromKg(r[key]) - fromKg(base[key])) * 10) / 10);
  const blue = css("--accent"), orange = css("--burn");
  const line = (label, data, color) => ({ type: "line", label, data, borderColor: color, backgroundColor: color, borderWidth: 2, pointRadius: 3, spanGaps: true });
  chart("c-comp", { beginAtZero: false, band: { lo: 0 },
    data: { labels: comp.map((r) => r.date.slice(5)), datasets: [line(`Lean mass (${state.wu})`, series("lean_mass_kg"), blue), line(`Fat mass (${state.wu})`, series("fat_mass_kg"), orange)] },
    legendExtra: [] });
  const dl = last(series("lean_mass_kg")), df = last(series("fat_mass_kg"));
  const sign = (v) => `${v > 0 ? "+" : v < 0 ? "−" : "±"}${Math.abs(v).toFixed(1)} ${state.wu}`;
  const verdict = dl >= 0 && df < 0 ? "recomposition is working." : dl < 0 && df < 0 ? "losing both — check protein and training." : df > 0 && dl > 0 ? "gaining both — a slow bulk." : "keep logging to see a clearer trend.";
  $("comp-read").textContent = `Lean ${sign(dl)}, fat ${sign(df)} since ${shortDate(base.date)}: ${verdict}`;
}
async function saveBody() {
  const w = $("b-weight").value, c = $("b-waist").value, f = $("b-fat").value;
  if (!w && !c && !f) { toast("Enter a weight, waist or body fat value"); return; }
  const btn = $("b-save");
  busy(btn, true, "Saving…");
  try {
    const r = await api("/api/body", { body: { date: $("b-date").value || state.today,
      weight_kg: w ? Math.round(toKg(Number(w)) * 100) / 100 : null, waist_cm: c ? Math.round(toCm(Number(c)) * 100) / 100 : null,
      body_fat_pct: f ? Number(f) : null } });
    toast(r.updated ? `Updated ${shortDate(r.date)}` : `Saved for ${shortDate(r.date)}`);
    $("b-weight").value = ""; $("b-waist").value = ""; $("b-fat").value = "";
    await loadBody();
  } catch (err) { fail(err); } finally { busy(btn, false); }
}

// ---------- CHAT tab ----------
function addMessage(role, text) {
  $("messages").append(el("div", { className: "msg " + role, textContent: text }));
  scrollTo(0, document.body.scrollHeight);
}
async function askQuestion(ev) {
  ev.preventDefault();
  const q = $("question").value.trim();
  if (!q) return;
  if (!$("allow").checked) { toast("Tick the box above to allow sending summaries first"); return; }
  $("question").value = "";
  addMessage("user", q);
  const thinking = el("div", { className: "msg assistant muted", textContent: "Looking at your data…" });
  $("messages").append(thinking);
  try {
    const { answer } = await api("/api/chat", { body: { question: q, history: state.history, days: state.days, allow: true } });
    thinking.remove(); addMessage("assistant", answer);
    state.history.push({ role: "user", content: q }, { role: "assistant", content: answer });
  } catch (err) { thinking.remove(); fail(err); }
}

// ---------- start ----------
async function start() {
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
  let me;
  try { me = await api("/api/me"); } catch { return; }
  $("signin").hidden = true; $("app").hidden = false; $("tabs").hidden = false;
  state.today = state.day = me.today;
  state.goal = me.goal || {};
  $("day").value = me.today; $("day").max = me.today;
  try { $("allow").checked = localStorage.getItem("allowChat") === "1"; } catch {}
  $("allow").addEventListener("change", () => { try { localStorage.setItem("allowChat", $("allow").checked ? "1" : "0"); } catch {} });
  $("day").addEventListener("change", () => { state.day = $("day").value || state.today; loadDay().catch(fail); renderDrafts(); });
  for (const b of document.querySelectorAll(".tabs button")) b.addEventListener("click", () => showTab(b.dataset.tab));
  const pickRange = (range, month) => {
    state.range = range; state.month = month;
    for (const o of document.querySelectorAll("[data-range]")) o.classList.toggle("on", !month && o.dataset.range === range);
    $("month").value = month;
    // Chat looks at up to 28 days of daily detail.
    state.days = Math.min(28, Number(range) || 28);
    $("question").placeholder = `Ask about your last ${state.days} days`;
    loadTrends();
  };
  for (const b of document.querySelectorAll("[data-range]")) b.addEventListener("click", () => pickRange(b.dataset.range, ""));
  for (const b of document.querySelectorAll("[data-cal]")) b.addEventListener("click", () => {
    state.calMetric = b.dataset.cal;
    for (const o of document.querySelectorAll("[data-cal]")) o.classList.toggle("on", o === b);
    $("cal-info").textContent = "Tap a day to see its numbers.";
    renderCalendar();
  });
  $("month").addEventListener("change", () => ($("month").value ? pickRange(state.range, $("month").value) : pickRange(state.range, "")));

  // Camera opens the rear camera directly; the gallery button picks an existing photo.
  for (const id of ["photo", "photo-pick"]) $(id).addEventListener("change", async () => {
    const file = $(id).files[0];
    $(id).value = "";
    if (!file) return;
    try { state.photo = await resizeImage(file); $("photo-img").src = state.photo; $("photo-preview").hidden = false; }
    catch (err) { fail(err); }
  });
  $("photo-clear").addEventListener("click", clearPhoto);
  $("estimate").addEventListener("click", estimate);
  $("say").addEventListener("input", renderUsuals);
  $("save").addEventListener("click", save);
  $("discard").addEventListener("click", () => { state.drafts = []; renderDrafts(); });
  $("finish").addEventListener("click", async () => {
    try { const r = await api("/api/log/finish-day", { body: {} }); toast(r.closed ? `${shortDate(r.closed)} marked finished` : r.message); await loadDay(); }
    catch (err) { fail(err); }
  });
  $("refresh").addEventListener("click", async () => {
    try { const r = await api("/api/sync", { body: {} }); toast(r.warnings.length ? r.warnings[0] : "Synced with Sheet and Fitbit");
      await loadDay(); if (!$("tab-trends").hidden) loadTrends(); } catch (err) { fail(err); }
  });
  $("chat-form").addEventListener("submit", askQuestion);
  $("more-usuals").addEventListener("click", showAllUsuals);
  $("sheet-close").addEventListener("click", () => closeSheet());
  $("sheet").addEventListener("click", (ev) => { if (ev.target === $("sheet")) closeSheet(); });
  addEventListener("popstate", () => closeSheet(true));
  addEventListener("keydown", (ev) => { if (ev.key === "Escape") closeSheet(); });
  try { Object.assign(state, JSON.parse(localStorage.getItem("units") || "{}")); } catch {}
  setUnits();
  $("b-date").value = me.today; $("b-date").max = me.today;
  for (const b of document.querySelectorAll("[data-wu]")) b.addEventListener("click", () => { state.wu = b.dataset.wu; setUnits(); renderBody(); });
  for (const b of document.querySelectorAll("[data-cu]")) b.addEventListener("click", () => { state.cu = b.dataset.cu; setUnits(); renderBody(); });
  $("b-save").addEventListener("click", saveBody);
  for (const b of document.querySelectorAll("[data-comp]")) b.addEventListener("click", () => {
    state.compDays = Number(b.dataset.comp);
    for (const o of document.querySelectorAll("[data-comp]")) o.classList.toggle("on", o === b);
    renderComposition();
  });
  setupMic();
  loadDay().catch(fail);
}
start();
