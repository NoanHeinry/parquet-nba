// Outils communs aux jeux (#/jeux/…) : recherche d'un joueur, attente des données, mémoire des
// parties, partage du résultat.

import { api } from "./api.js";
import { h } from "./dom.js";
import { headshot, loading, errorState } from "./components.js";
import { playerIndex, searchPlayers } from "./search.js";
import { showToast } from "./notifications.js";

// --- Mémoire locale (une partie du jour par jeu, records) ---------------------------------

export function load(key, fallback = null) {
  try {
    const v = JSON.parse(localStorage.getItem(key) || "null");
    return v ?? fallback;
  } catch {
    return fallback;
  }
}

export function save(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* stockage indisponible : la partie n'est simplement pas retenue */
  }
}

export function randomSeed() {
  return Math.random().toString(36).slice(2, 10);
}

// --- Données préparées par le serveur ------------------------------------------------------

// Les jeux qui ont besoin des 30 listes de joueurs des franchises attendent qu'elles soient prêtes
// (la toute première fois seulement, une trentaine de secondes).
export async function gameData(path, box, ctx) {
  for (let attempt = 0; attempt < 90; attempt++) {
    let res;
    try {
      res = await api(path, { signal: ctx.signal });
    } catch (err) {
      if (err.name === "AbortError") return null;
      box.replaceChildren(errorState(err, () => location.reload()));
      return null;
    }
    const d = res.data;
    if (d.ready) return d;
    if (d.status === "error") {
      box.replaceChildren(errorState(new Error(`Données des franchises indisponibles (${d.error}).`), () => location.reload()));
      return null;
    }
    box.replaceChildren(
      h(
        "div",
        { class: "state gm-prep" },
        h("p", null, h("b", null, "Préparation des jeux…")),
        h("p", null, `Parquet récupère une fois pour toutes les joueurs de l'histoire de chaque franchise (${d.done} sur ${d.total}). Ça ne prend qu'une trentaine de secondes, et seulement la première fois.`),
        h("div", { class: "gm-prep-bar" }, h("i", { style: { width: `${Math.round((d.done / d.total) * 100)}%` } }))
      )
    );
    await new Promise((r) => setTimeout(r, 2000));
    if (!ctx.active) return null;
  }
  box.replaceChildren(errorState(new Error("La préparation prend trop de temps."), () => location.reload()));
  return null;
}

export function waiting(text) {
  return loading(text);
}

// --- Recherche d'un joueur -----------------------------------------------------------------

// Champ de recherche avec suggestions ; onPick(joueur) au choix. exclude : identifiants déjà pris.
export function playerPicker({ placeholder = "Nom d'un joueur…", onPick, exclude = new Set(), autofocus = true }) {
  const input = h("input", { type: "search", class: "gm-input", placeholder, autocomplete: "off", spellcheck: "false", "aria-label": placeholder });
  const list = h("ul", { class: "gm-suggest", role: "listbox" });
  const el = h("div", { class: "gm-picker" }, input, list);
  let players = [];
  let items = [];
  let active = -1;
  playerIndex()
    .then((p) => {
      players = p;
      if (input.value) draw();
    })
    .catch(() => {});
  const pick = (p) => {
    input.value = "";
    list.replaceChildren();
    items = [];
    onPick(p);
  };
  const draw = () => {
    items = searchPlayers(players, input.value, 7).filter((p) => !exclude.has(p.id));
    active = items.length ? 0 : -1;
    list.replaceChildren(
      ...items.map((p, i) => {
        const li = h(
          "li",
          { role: "option", class: i === active ? "is-active" : "", "aria-selected": i === active ? "true" : "false" },
          headshot(p.id, { alt: "" }),
          h("span", null, h("b", null, p.full), h("small", null, [p.from, p.to].filter(Boolean).join("–")))
        );
        li.addEventListener("pointerdown", (e) => {
          e.preventDefault();
          pick(p);
        });
        return li;
      })
    );
  };
  input.addEventListener("input", draw);
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!items.length) return;
      active = (active + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
      [...list.children].forEach((li, i) => {
        li.classList.toggle("is-active", i === active);
        li.setAttribute("aria-selected", i === active ? "true" : "false");
      });
    } else if (e.key === "Enter" && items[active]) {
      e.preventDefault();
      pick(items[active]);
    }
  });
  if (autofocus) setTimeout(() => input.focus(), 50);
  return { el, input };
}

// --- Fenêtre (feuille) au-dessus du jeu ----------------------------------------------------

export function sheet(title, ...content) {
  const close = () => {
    wrap.remove();
    document.removeEventListener("keydown", onKey);
    window.removeEventListener("hashchange", close);
  };
  const onKey = (e) => {
    if (e.key === "Escape") close();
  };
  const closeBtn = h("button", { type: "button", class: "gm-sheet-close", "aria-label": "Fermer" }, "×");
  closeBtn.addEventListener("click", close);
  const panel = h("div", { class: "gm-sheet", role: "dialog", "aria-modal": "true", "aria-label": title }, h("div", { class: "gm-sheet-head" }, h("strong", null, title), closeBtn), ...content);
  const wrap = h("div", { class: "gm-sheet-wrap" }, panel);
  wrap.addEventListener("pointerdown", (e) => {
    if (e.target === wrap) close();
  });
  document.addEventListener("keydown", onKey);
  window.addEventListener("hashchange", close);
  document.body.append(wrap);
  return { close, panel };
}

// --- Partage ---------------------------------------------------------------------------------

export async function share(text) {
  try {
    if (navigator.share && matchMedia("(pointer: coarse)").matches) {
      await navigator.share({ text });
      return;
    }
    await navigator.clipboard.writeText(text);
    showToast({ title: "Résultat copié", body: "Colle-le où tu veux pour défier tes amis." });
  } catch (err) {
    if (err?.name !== "AbortError") showToast({ title: "Copie impossible", body: text });
  }
}

export function dayLabel(seed) {
  return /^\d{4}-\d{2}-\d{2}$/.test(seed) ? new Date(`${seed}T12:00:00Z`).toLocaleDateString("fr-FR", { day: "numeric", month: "long" }) : "partie libre";
}
