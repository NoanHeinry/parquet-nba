// Plus ou moins (#/jeux/plus-ou-moins) : deux joueurs, une stat de la saison en cours ; lequel a la
// meilleure moyenne ? On continue tant qu'on a juste. Le record reste dans le navigateur.

import { h } from "../dom.js";
import * as f from "../format.js";
import { errorState, headshot, loading, teamLogo } from "../components.js";
import { poster } from "../poster.js";
import { teamColor } from "../teams.js";
import { playerIndex } from "../search.js";
import { load, save, share } from "../games-ui.js";

const STATS = [
  { key: "pts", label: "points", min: 8 },
  { key: "reb", label: "rebonds", min: 4 },
  { key: "ast", label: "passes décisives", min: 3 },
];
const BEST = "parquet-plusmoins-record";

export async function render(ctx) {
  const top = poster(ctx, { kicker: "Jeu", title: "Plus ou moins", size: "slim" });
  const body = h("div", { class: "hl-page" }, loading());
  ctx.outlet.append(top.el, body);
  let players;
  try {
    players = (await playerIndex()).filter((p) => p.active && p.statsTf !== "Career" && p.pts !== null && p.teamId);
  } catch (err) {
    if (err.name !== "AbortError") body.replaceChildren(errorState(err, () => location.reload()));
    return;
  }
  if (!ctx.active) return;
  if (players.length < 20) {
    body.replaceChildren(h("p", { class: "state" }, "Pas encore assez de stats cette saison pour jouer."));
    return;
  }
  let streak = 0;
  let record = load(BEST, 0);
  top.update({ meta: "Qui a la meilleure moyenne cette saison ? Touche le bon joueur ; une erreur et la série s'arrête.", stats: [{ label: "Record", v: record }] });

  const draw2 = () => {
    let stat, a, b;
    for (let k = 0; k < 200; k++) {
      stat = STATS[Math.floor(Math.random() * STATS.length)];
      const pool = players.filter((p) => (p[stat.key] || 0) >= stat.min);
      a = pool[Math.floor(Math.random() * pool.length)];
      b = pool[Math.floor(Math.random() * pool.length)];
      // Pas le même joueur, et un écart qui se voit (sinon c'est du pile ou face).
      if (a && b && a.id !== b.id && Math.abs(a[stat.key] - b[stat.key]) >= 0.4) break;
    }
    const card = (p) => {
      const btn = h(
        "button",
        { type: "button", class: "hl-card", style: { "--tc": teamColor(p.teamId) } },
        headshot(p.id, { size: "big", alt: "" }),
        h("span", { class: "hl-id" }, teamLogo(p.teamId, 22), h("b", null, p.full)),
        h("span", { class: "hl-val num", hidden: true }, `${f.num(p[stat.key])} ${stat.key === "pts" ? "pts" : stat.key === "reb" ? "reb" : "pd"}`)
      );
      btn.addEventListener("click", () => answer(p));
      return btn;
    };
    const ca = card(a);
    const cb = card(b);
    const answer = (p) => {
      const other = p === a ? b : a;
      const ok = p[stat.key] > other[stat.key];
      for (const c of [ca, cb]) {
        c.disabled = true;
        c.querySelector(".hl-val").hidden = false;
      }
      (p === a ? ca : cb).classList.add(ok ? "is-ok" : "is-bad");
      (p === a ? cb : ca).classList.add(ok ? "is-other" : "is-ok");
      if (ok) {
        streak += 1;
        if (streak > record) {
          record = streak;
          save(BEST, record);
        }
        status.textContent = `Série : ${streak}`;
        setTimeout(() => ctx.active && draw2(), 1100);
      } else {
        const shareBtn = h("button", { type: "button", class: "btn" }, "Partager");
        shareBtn.addEventListener("click", () => share(`Parquet · Plus ou moins : série de ${streak} (record ${record})`));
        const again = h("button", { type: "button", class: "btn primary" }, "Rejouer");
        again.addEventListener("click", () => {
          streak = 0;
          draw2();
        });
        status.remove();
        body.append(h("div", { class: "hl-end" }, h("p", null, h("b", null, `Série de ${streak}`), streak && streak >= record ? " : nouveau record !" : ` (record : ${record})`), h("div", { class: "gr-actions" }, again, shareBtn)));
      }
      top.update({ stats: [{ label: "Série", v: streak }, { label: "Record", v: record }] });
    };
    const status = h("p", { class: "hl-status" }, `Série : ${streak}`);
    body.replaceChildren(
      h("p", { class: "hl-q" }, "Qui a le plus de ", h("b", null, stat.label), " par match cette saison ?"),
      h("div", { class: "hl-duel" }, ca, h("span", { class: "hl-vs", "aria-hidden": "true" }, "ou"), cb),
      status
    );
  };
  draw2();
}
