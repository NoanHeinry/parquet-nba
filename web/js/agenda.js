// Abonnement à l'agenda : les matchs de toutes les équipes favorites dans l'agenda du téléphone ou
// Google Agenda, à l'heure française, mis à jour tout seul (nouveaux horaires, playoffs…).

import { api } from "./api.js";
import { h } from "./dom.js";
import { favorites } from "./components.js";
import { team } from "./teams.js";
import { sheet } from "./games-ui.js";
import { showToast } from "./notifications.js";

export async function openAgenda(extraTeam = null) {
  const ids = [...new Set([...favorites(), ...(extraTeam ? [extraTeam] : [])])];
  if (!ids.length) {
    showToast({ title: "Aucune équipe favorite", body: "Ajoute une équipe à tes favoris (l'étoile sur sa page) pour t'abonner à ses matchs." });
    return;
  }
  let link;
  try {
    link = (await api(`/agenda/lien?equipes=${ids.join(",")}`)).data;
  } catch (err) {
    showToast({ title: "Agenda indisponible", body: err.message });
    return;
  }
  const https = `${location.origin}${link.path}`;
  const webcal = https.replace(/^https?:/, "webcal:");
  const google = `https://calendar.google.com/calendar/r?cid=${encodeURIComponent(webcal)}`;
  const copy = h("button", { type: "button", class: "btn" }, "Copier l'adresse");
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(https);
      showToast({ title: "Adresse copiée", body: "Colle-la dans ton agenda : « Ajouter un agenda » › « À partir de l'URL »." });
    } catch {
      showToast({ title: "Copie impossible", body: https });
    }
  });
  const local = !/^https:/.test(location.origin);
  sheet(
    "Mes équipes dans mon agenda",
    h("p", null, "Les matchs de ", h("b", null, link.teams.map((t) => team(t)?.name || t).join(", ")), " à l'heure française, sans les scores. L'agenda se met à jour tout seul : horaires changés, matchs de playoffs ajoutés."),
    h(
      "div",
      { class: "ag-actions" },
      h("a", { class: "btn primary", href: google, target: "_blank", rel: "noopener" }, "Google Agenda (Android)"),
      h("a", { class: "btn", href: webcal }, "Agenda de l'iPhone ou du Mac"),
      copy
    ),
    local ? h("p", { class: "note" }, "Parquet est ouvert sur le réseau local : Google Agenda ne pourra pas lire cette adresse. Ouvre Parquet par son adresse https (parquet-nba.fr) pour t'abonner.") : null,
    h("p", { class: "note" }, "Ajoute ou retire une équipe favorite, puis abonne-toi de nouveau : l'adresse dépend des équipes choisies.")
  );
}
