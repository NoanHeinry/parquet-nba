// Draft ton 5 majeur (#/jeux/draft) : 5 tours, à chaque tour une franchise tirée au sort et six
// joueurs de son histoire. On en choisit un par tour, sans voir leurs stats ; à la fin, la note de
// l'équipe d'après ce que chacun a produit avec cette franchise, comparée au meilleur choix possible.

import { h } from "../dom.js";
import * as f from "../format.js";
import { headshot, teamLogo } from "../components.js";
import { poster } from "../poster.js";
import { team, teamColor } from "../teams.js";
import { dayLabel, gameData, load, randomSeed, save, share } from "../games-ui.js";

function grade(ratio) {
  if (ratio >= 0.97) return "A+";
  if (ratio >= 0.9) return "A";
  if (ratio >= 0.82) return "B";
  if (ratio >= 0.72) return "C";
  return "D";
}

const years = (p) => (p.from ? `${p.from}–${p.to || ""}` : "");

export async function render(ctx) {
  const seedParam = ctx.params[0] || "";
  const top = poster(ctx, { kicker: "Jeu", title: "Draft ton 5", size: "slim" });
  const body = h("div", { class: "dg-page" });
  ctx.outlet.append(top.el, body);
  const d = await gameData(`/jeux/draft${seedParam ? `?graine=${seedParam}` : ""}`, body, ctx);
  if (!d || !ctx.active) return;
  const daily = !seedParam;
  const key = `parquet-draft-${d.seed}`;
  const state = load(key, { picks: [] });
  top.update({
    kicker: daily ? `Draft du ${dayLabel(d.seed)}` : "Draft libre",
    meta: "5 tours, une franchise par tour : choisis un joueur de son histoire. Ta note dépend de ce que tes joueurs ont produit avec cette franchise (points, rebonds, passes, interceptions, contres par match).",
  });

  const draw = () => {
    const round = state.picks.length;
    const team5 = h(
      "ol",
      { class: "dg-team" },
      d.rounds.map((rd, i) => {
        const p = rd.players.find((x) => x.id === state.picks[i]);
        return h(
          "li",
          { class: p ? "is-filled" : i === round ? "is-now" : "", style: { "--tc": teamColor(rd.teamId) } },
          p ? headshot(p.id, { alt: "" }) : teamLogo(rd.teamId, 28),
          h("span", null, p ? p.name : i === round ? "À toi de choisir" : `Tour ${i + 1}`)
        );
      })
    );
    if (round < d.rounds.length) {
      const rd = d.rounds[round];
      const t = team(rd.teamId);
      body.replaceChildren(
        team5,
        h(
          "section",
          { class: "dg-round", style: { "--tc": teamColor(rd.teamId) } },
          h("h2", { class: "dg-round-title" }, teamLogo(rd.teamId, 40), h("span", null, h("small", null, `Tour ${round + 1} sur ${d.rounds.length}`), t?.fullName || "")),
          h(
            "div",
            { class: "dg-choices" },
            rd.players.map((p) => {
              const b = h(
                "button",
                { type: "button", class: "dg-player" },
                headshot(p.id, { alt: "" }),
                h("b", null, p.name),
                h("small", null, [f.position(p.pos), years(p)].filter(Boolean).join(" · "))
              );
              b.addEventListener("click", () => {
                state.picks.push(p.id);
                save(key, state);
                draw();
              });
              return b;
            })
          )
        )
      );
      return;
    }
    // Bilan.
    const chosen = d.rounds.map((rd, i) => ({ rd, p: rd.players.find((x) => x.id === state.picks[i]), best: rd.players.reduce((a, b) => (b.impact > a.impact ? b : a)) }));
    const total = Math.round(chosen.reduce((s, c) => s + (c.p?.impact || 0), 0) * 10) / 10;
    const ratio = d.best ? total / d.best : 0;
    const g = grade(ratio);
    const text = `Parquet · Draft ton 5 ${daily ? `du ${dayLabel(d.seed)}` : "(partie libre)"}\nNote ${g} · ${Math.round(ratio * 100)} % du meilleur 5 possible\n${chosen.map((c) => (c.p?.id === c.best.id ? "🟩" : "🟨")).join("")}`;
    const shareBtn = h("button", { type: "button", class: "btn primary" }, "Partager");
    shareBtn.addEventListener("click", () => share(text));
    body.replaceChildren(
      team5,
      h(
        "div",
        { class: "dg-result" },
        h("div", { class: `dg-grade is-${g[0].toLowerCase()}` }, h("b", null, g), h("small", null, `${Math.round(ratio * 100)} % du meilleur 5 possible`)),
        h(
          "div",
          { class: "dg-lines" },
          chosen.map(({ rd, p, best }) =>
            h(
              "div",
              { class: "dg-line", style: { "--tc": teamColor(rd.teamId) } },
              teamLogo(rd.teamId, 28),
              h(
                "span",
                null,
                h("b", null, p?.name || "?"),
                p ? h("small", null, `${f.num(p.pts)} pts, ${f.num(p.reb)} reb, ${f.num(p.ast)} pd par match en ${f.plural(p.gp, "match", "matchs")} avec ${team(rd.teamId)?.name || "eux"}`) : null,
                best.id !== p?.id ? h("small", { class: "dg-best" }, `Meilleur choix : ${best.name} (${f.num(best.pts)} pts, ${f.num(best.reb)} reb, ${f.num(best.ast)} pd)`) : h("small", { class: "dg-best is-top" }, "Le meilleur choix du tour !")
              ),
              h("b", { class: "num dg-impact" }, p ? f.num(p.impact) : "–")
            )
          )
        ),
        h("p", { class: "note" }, `Impact : points + 1,2 × rebonds + 1,5 × passes + 2 × (interceptions + contres), par match avec la franchise. Ton 5 : ${f.num(total)} ; le meilleur possible : ${f.num(d.best)}.`),
        h("div", { class: "gr-actions" }, shareBtn, h("a", { class: "btn", href: `#/jeux/draft/${randomSeed()}` }, "Nouvelle draft"))
      )
    );
  };
  draw();
}
