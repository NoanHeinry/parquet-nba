// La grille (#/jeux/grille) : 9 cases au croisement de deux équipes (ou d'une équipe et d'un
// critère). Il faut un joueur qui coche les deux ; un joueur ne sert qu'une fois.
// Trois modes : Facile (essais et indices illimités, on peut révéler une case), Normal (18 essais,
// 6 indices), Expert (9 essais, sans indice : la grille classique).
// Grille du jour (la même toute la journée) ou partie libre (#/jeux/grille/<graine>).

import { h } from "../dom.js";
import * as f from "../format.js";
import { headshot, segmented, teamLogo } from "../components.js";
import { poster } from "../poster.js";
import { teamColor } from "../teams.js";
import { playerIndex } from "../search.js";
import { dayLabel, gameData, load, playerPicker, randomSeed, save, share, sheet } from "../games-ui.js";

export const MODES = {
  facile: { label: "Facile", guesses: Infinity, hints: Infinity, reveal: true, text: "Essais et indices illimités. Bloqué ? Demande des indices, ou fais révéler la case." },
  normal: { label: "Normal", guesses: 18, hints: 6, reveal: false, text: "18 essais et 6 indices pour toute la grille." },
  expert: { label: "Expert", guesses: 9, hints: 0, reveal: false, text: "9 essais, aucun indice : la grille classique." },
};
const MODE_KEY = "parquet-grille-mode";
const HINT_LEVELS = 3;

function header(spec) {
  if (spec.kind === "team") {
    return h("div", { class: "gr-head is-team", style: { "--tc": teamColor(spec.id) }, title: spec.label }, teamLogo(spec.id, 44), h("small", null, spec.label.split(" ").slice(-1)[0]));
  }
  return h("div", { class: "gr-head is-crit" }, h("span", null, spec.label));
}

// Originalité d'une réponse : 0 pour le joueur le plus évident de la case, 100 pour le plus rare.
function originality(answers, pid) {
  const i = answers.findIndex((a) => a[0] === pid);
  if (i < 0 || answers.length < 2) return 0;
  return Math.round((i / (answers.length - 1)) * 100);
}

// Partie enregistrée. Les parties d'avant les modes (« left ») deviennent des parties Expert.
function loadState(key) {
  const fresh = (mode) => ({ mode, tries: 0, misses: 0, cells: {}, hints: {}, hintsUsed: 0, revealed: {} });
  const s = load(key);
  if (!s) return fresh(MODES[load(MODE_KEY)] ? load(MODE_KEY) : "normal");
  if (!s.mode) return { ...fresh("expert"), cells: s.cells || {}, tries: 9 - (s.left ?? 9), misses: s.misses || 0 };
  return { ...fresh(s.mode), ...s };
}

// Indice n (1 à 3) sur un joueur : sa carrière, puis son origine, puis ses initiales.
function hintText(p, level) {
  if (!p) return "";
  if (level === 1) {
    const pos = f.position(p.pos) || p.pos;
    const years = p.from ? `en NBA de ${p.from} à ${p.to || "aujourd'hui"}` : "";
    return [pos ? `Un ${pos.toLowerCase()}` : "Un joueur", years].filter(Boolean).join(", ") + ".";
  }
  if (level === 2) {
    const country = p.country && !/^(USA|United States)$/.test(p.country) ? `né hors des États-Unis (${f.country(p.country) || p.country})` : "américain";
    const draft = p.draftYear ? `drafté en ${p.draftYear}${p.draftNumber ? `, choix n° ${p.draftNumber}` : ""}` : "jamais drafté";
    return `Il est ${country}, ${draft}${p.college ? `, formé à ${p.college}` : ""}.`;
  }
  const mask = (w) => `${w[0]}${"·".repeat(Math.max(0, w.length - 1))}`;
  return `Son nom : ${p.full.split(" ").map(mask).join(" ")} (${p.full.replace(/\s/g, "").length} lettres).`;
}

export async function render(ctx) {
  const seedParam = ctx.params[0] || "";
  const top = poster(ctx, { kicker: "Jeu", title: "La grille", size: "slim" });
  const body = h("div", { class: "gr-page" });
  ctx.outlet.append(top.el, body);
  const g = await gameData(`/jeux/grille${seedParam ? `?graine=${seedParam}` : ""}`, body, ctx);
  if (!g || !ctx.active) return;
  const players = await playerIndex().catch(() => []);
  const byId = new Map(players.map((p) => [p.id, p]));
  const key = `parquet-grille-${g.seed}`;
  let state = loadState(key);
  const daily = !seedParam;
  top.update({
    kicker: daily ? `Grille du ${dayLabel(g.seed)}` : "Grille libre",
    meta: "Trouve, pour chaque case, un joueur qui a porté le maillot des deux équipes (ou qui coche le critère). Un joueur ne sert qu'une fois. Plus ta réponse est rare, plus ton score d'originalité grimpe.",
  });

  const mode = () => MODES[state.mode] || MODES.normal;
  const used = () => new Set(Object.values(state.cells));
  const filled = () => Object.keys(state.cells).length;
  const triesLeft = () => mode().guesses - state.tries;
  const hintsLeft = () => mode().hints - state.hintsUsed;
  const over = () => filled() === 9 || triesLeft() <= 0 || Boolean(state.gaveUp);
  const persist = () => save(key, state);
  const started = () => state.tries > 0 || state.hintsUsed > 0 || filled() > 0;

  const modeBox = h("div", { class: "gr-mode" });
  const status = h("div", { class: "gr-status" });
  const board = h("div", { class: "gr-board" });
  const after = h("div", { class: "gr-after" });
  body.replaceChildren(modeBox, status, board, after);

  const name = (pid) => byId.get(pid)?.full || `Joueur ${pid}`;
  // Joueur sur lequel portent les indices d'une case : le plus évident, s'il n'est pas déjà pris.
  const target = (i, j) => {
    const taken = used();
    const a = g.cells[i][j].find((x) => !taken.has(x[0]) && byId.has(x[0]));
    return a ? byId.get(a[0]) : null;
  };

  const ask = (i, j) => {
    const cellKey = `${i}-${j}`;
    const answers = g.cells[i][j];
    const counter = () =>
      [Number.isFinite(mode().guesses) ? `${triesLeft()} ${triesLeft() > 1 ? "essais restants" : "essai restant"}` : "Essais illimités",
        mode().hints === 0 ? "pas d'indice en Expert" : Number.isFinite(mode().hints) ? `${hintsLeft()} indice${hintsLeft() > 1 ? "s" : ""} en réserve` : "indices illimités"].join(" · ") + ".";
    const note = h("p", { class: "note" }, counter());
    const hintsBox = h("div", { class: "gr-hints" });
    const actions = h("div", { class: "gr-hint-actions" });
    const s = sheet(`${g.rows[i].label} × ${g.cols[j].label}`, note);

    const drawHints = () => {
      const level = state.hints[cellKey] || 0;
      const p = target(i, j);
      hintsBox.replaceChildren(
        ...Array.from({ length: level }, (_, k) => h("p", { class: "gr-hint" }, h("small", null, `Indice ${k + 1}`), hintText(p, k + 1)))
      );
      actions.replaceChildren();
      if (mode().hints > 0 && level < HINT_LEVELS && hintsLeft() > 0 && p) {
        const b = h("button", { type: "button", class: "btn" }, level ? "Un autre indice" : "Un indice");
        b.addEventListener("click", () => {
          state.hints[cellKey] = level + 1;
          state.hintsUsed += 1;
          persist();
          note.textContent = counter();
          drawHints();
          draw();
        });
        actions.append(b);
      }
      if (mode().reveal && p) {
        const r = h("button", { type: "button", class: "link" }, "Révéler la case");
        r.addEventListener("click", () => {
          state.cells[cellKey] = p.id;
          state.revealed[cellKey] = true;
          persist();
          s.close();
          draw();
        });
        actions.append(r);
      }
      if (!p) actions.append(h("p", { class: "note" }, "Tous les joueurs de cette case sont déjà pris ailleurs."));
    };

    const picker = playerPicker({
      exclude: used(),
      onPick: (p) => {
        state.tries += 1;
        // Deux joueurs peuvent porter le même nom : on accepte celui des deux qui coche la case.
        const hit = answers.find((a) => a[0] === p.id) || answers.find((a) => byId.get(a[0])?.key === p.key && !used().has(a[0]));
        note.textContent = counter();
        if (hit) {
          state.cells[cellKey] = hit[0];
          s.close();
        } else {
          state.misses += 1;
          s.panel.querySelector(".gr-miss")?.remove();
          s.panel.insertBefore(h("p", { class: "gr-miss", role: "alert" }, `Non : ${p.full} ne coche pas les deux cases.`), hintsBox);
          if (triesLeft() <= 0) s.close();
        }
        persist();
        draw();
      },
    });
    s.panel.insertBefore(picker.el, note.nextSibling);
    s.panel.append(hintsBox, actions);
    drawHints();
  };

  const drawMode = () => {
    const seg = segmented(
      Object.entries(MODES).map(([value, m]) => ({ value, label: m.label })),
      state.mode,
      (value) => {
        if (value === state.mode) return;
        try {
          localStorage.setItem(MODE_KEY, JSON.stringify(value));
        } catch {
          /* rien */
        }
        if (!started()) {
          state.mode = value;
          persist();
          draw();
          return;
        }
        // Partie commencée : changer de mode, c'est recommencer la grille.
        drawMode();
        const again = h("button", { type: "button", class: "btn" }, `Recommencer en ${MODES[value].label}`);
        again.addEventListener("click", () => {
          state = { mode: value, tries: 0, misses: 0, cells: {}, hints: {}, hintsUsed: 0, revealed: {} };
          persist();
          draw();
        });
        modeBox.append(h("p", { class: "gr-mode-warn" }, "La partie est commencée : changer de mode la recommence. ", again));
      },
      "Difficulté"
    );
    modeBox.replaceChildren(seg, h("p", { class: "gr-mode-text" }, mode().text));
  };

  const draw = () => {
    drawMode();
    const found = Object.keys(state.cells).filter((k) => !state.revealed[k]);
    const score = found.reduce((sum, k) => {
      const [i, j] = k.split("-").map(Number);
      return sum + originality(g.cells[i][j], state.cells[k]);
    }, 0);
    const orig = found.length ? Math.round(score / found.length) : 0;
    status.replaceChildren(...[
      h("span", null, h("b", { class: "num" }, `${found.length}/9`), " trouvées"),
      Number.isFinite(mode().guesses)
        ? h("span", null, h("b", { class: "num" }, triesLeft()), triesLeft() > 1 ? " essais restants" : " essai restant")
        : h("span", null, h("b", { class: "num" }, state.misses), state.misses > 1 ? " erreurs" : " erreur"),
      mode().hints > 0 ? h("span", null, h("b", { class: "num" }, state.hintsUsed), state.hintsUsed > 1 ? " indices pris" : " indice pris") : null,
      h("span", null, "Originalité ", h("b", { class: "num" }, orig)),
    ].filter(Boolean));
    // Partie finie : chaque case vide montre la réponse la plus évidente (un joueur différent par case).
    const shown = new Set(Object.values(state.cells));
    const answerFor = (answers) => {
      const a = answers.find((x) => !shown.has(x[0]) && byId.has(x[0])) || answers.find((x) => !shown.has(x[0]));
      if (a) shown.add(a[0]);
      return a ? a[0] : null;
    };
    const cells = [h("div", { class: "gr-corner" })];
    g.cols.forEach((c) => cells.push(header(c)));
    g.rows.forEach((r, i) => {
      cells.push(header(r));
      g.cols.forEach((_, j) => {
        const k = `${i}-${j}`;
        const pid = state.cells[k];
        const answers = g.cells[i][j];
        if (pid) {
          cells.push(
            h(
              "a",
              { class: `gr-cell is-ok${state.revealed[k] ? " is-revealed" : ""}`, href: `#/joueur/${pid}`, title: name(pid) },
              headshot(pid, { alt: "" }),
              h("span", { class: "gr-name" }, name(pid)),
              h("small", { class: "gr-rare" }, state.revealed[k] ? "Révélée" : `${originality(answers, pid)} % original`)
            )
          );
        } else if (over() && answerFor(answers) !== null) {
          const ans = [...shown].at(-1);
          cells.push(
            h(
              "a",
              { class: "gr-cell is-answer", href: `#/joueur/${ans}`, title: `Réponse possible : ${name(ans)} (${answers.length} réponses en tout)` },
              headshot(ans, { alt: "" }),
              h("span", { class: "gr-name" }, name(ans)),
              h("small", { class: "gr-rare" }, "Réponse")
            )
          );
        } else {
          const level = state.hints[k] || 0;
          const btn = h(
            "button",
            { type: "button", class: `gr-cell${level ? " has-hint" : ""}`, disabled: over(), "aria-label": `${g.rows[i].label} et ${g.cols[j].label}` },
            over() ? h("small", null, `${answers.length} réponses`) : "+",
            level && !over() ? h("small", { class: "gr-cell-hint" }, `${level} indice${level > 1 ? "s" : ""}`) : null
          );
          btn.addEventListener("click", () => ask(i, j));
          cells.push(btn);
        }
      });
    });
    board.replaceChildren(...cells);
    after.replaceChildren();
    if (over()) {
      const marks = g.rows
        .map((_, i) => g.cols.map((_, j) => (state.revealed[`${i}-${j}`] ? "🟨" : state.cells[`${i}-${j}`] ? (state.hints[`${i}-${j}`] ? "🟦" : "🟩") : "⬜")).join(""))
        .join("\n");
      const extra = [mode().label, state.misses ? `${state.misses} erreur${state.misses > 1 ? "s" : ""}` : "sans faute", state.hintsUsed ? `${state.hintsUsed} indice${state.hintsUsed > 1 ? "s" : ""}` : null].filter(Boolean).join(" · ");
      const text = `Parquet · La grille ${daily ? `du ${dayLabel(g.seed)}` : "libre"}\n${marks}\n${found.length}/9 · originalité ${orig}\n${extra}`;
      const shareBtn = h("button", { type: "button", class: "btn primary" }, "Partager mon résultat");
      shareBtn.addEventListener("click", () => share(text));
      const answersBtn = h("button", { type: "button", class: "btn" }, "Voir les réponses");
      answersBtn.addEventListener("click", () => {
        const list = h(
          "div",
          { class: "gr-answers" },
          g.rows.flatMap((r, i) =>
            g.cols.map((c, j) => {
              const a = g.cells[i][j];
              const pick = (arr) => arr.map((x) => name(x[0])).join(", ");
              return h(
                "div",
                null,
                h("b", null, `${r.label} × ${c.label}`),
                h("p", null, h("small", null, "Les plus évidents : "), pick(a.slice(0, 4))),
                a.length > 6 ? h("p", null, h("small", null, "Les plus rares : "), pick(a.slice(-3))) : null,
                h("p", { class: "note" }, `${a.length} réponses possibles`)
              );
            })
          )
        );
        sheet("Les réponses", list);
      });
      after.append(
        h("p", { class: "gr-end" }, found.length === 9 ? "Grille complète, bravo !" : filled() === 9 ? `Grille finie : ${found.length} trouvée${found.length > 1 ? "s" : ""}, ${9 - found.length} révélée${9 - found.length > 1 ? "s" : ""}.` : `Terminé : ${found.length} case${found.length > 1 ? "s" : ""} sur 9.`),
        h("p", { class: "gr-legend note" }, "🟩 trouvée · 🟦 trouvée avec indice · 🟨 révélée · ⬜ pas trouvée (la grille montre alors la réponse la plus évidente, en gris)"),
        h("div", { class: "gr-actions" }, shareBtn, answersBtn, h("a", { class: "btn", href: `#/jeux/grille/${randomSeed()}` }, "Nouvelle grille"))
      );
    } else {
      const actions = [];
      if (filled() > 0 || state.tries > 0) {
        const giveUp = h("button", { type: "button", class: "link" }, "Abandonner et voir les réponses");
        giveUp.addEventListener("click", () => {
          state.tries = Number.isFinite(mode().guesses) ? mode().guesses : state.tries;
          state.gaveUp = true;
          if (!Number.isFinite(mode().guesses)) {
            // Mode facile : on « termine » en révélant ce qui manque.
            g.rows.forEach((_, i) => g.cols.forEach((_, j) => {
              const k = `${i}-${j}`;
              const p = !state.cells[k] && target(i, j);
              if (p) {
                state.cells[k] = p.id;
                state.revealed[k] = true;
              }
            }));
          }
          persist();
          draw();
        });
        actions.push(giveUp);
      }
      if (daily) actions.unshift(h("a", { class: "btn", href: `#/jeux/grille/${randomSeed()}` }, "Partie libre"));
      if (actions.length) after.append(h("div", { class: "gr-actions" }, ...actions));
    }
  };
  draw();
}
