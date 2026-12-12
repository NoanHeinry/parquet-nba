// Gérer les accès (#/acces-gestion) : réservé au propriétaire d'un Parquet sur invitation.
// Chaque personne reçoit un lien personnel, valable une fois sur un seul appareil pendant 48 h.

import { api, apiPost } from "../api.js";
import { h } from "../dom.js";
import { errorState, loading } from "../components.js";
import { poster } from "../poster.js";
import { showToast } from "../notifications.js";

const when = (ts) => (ts ? new Date(ts * 1000).toLocaleString("fr-FR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "");

function ago(ts) {
  if (!ts) return "jamais";
  const s = Date.now() / 1000 - ts;
  if (s < 15 * 60) return "à l'instant";
  if (s < 3600 * 20) return `il y a ${Math.max(1, Math.round(s / 3600))} h`;
  const d = Math.round(s / 86400);
  return d <= 1 ? "hier" : `il y a ${d} jours`;
}

// Le lien à envoyer : copier, ou partager (SMS, WhatsApp…) depuis le téléphone.
function linkBox(link, name) {
  const input = h("input", { class: "ac-link-input", value: link, readonly: true, "aria-label": "Lien d'invitation" });
  const copy = h("button", { type: "button", class: "btn primary" }, "Copier le lien");
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(link);
      copy.textContent = "Copié !";
    } catch {
      input.select();
    }
  });
  const shareBtn = navigator.share ? h("button", { type: "button", class: "btn" }, "Envoyer…") : null;
  shareBtn?.addEventListener("click", () =>
    navigator.share({ title: "Parquet", text: `Ton accès personnel à Parquet (à ouvrir sur ton téléphone ou ton ordinateur, il ne marche qu'une fois) :`, url: link }).catch(() => {})
  );
  return h(
    "div",
    { class: "ac-link", role: "status" },
    h("p", null, h("b", null, `Lien d'invitation pour ${name}`), " : à ouvrir une seule fois, sur un seul appareil, dans les 48 heures."),
    input,
    h("div", { class: "ac-actions" }, copy, shareBtn)
  );
}

export async function render(ctx) {
  const top = poster(ctx, { kicker: "Propriétaire", title: "Les accès", size: "slim" });
  const body = h("div", { class: "ac-page" }, loading());
  ctx.outlet.append(top.el, body);

  let data;
  let fresh = null; // { person, link } : le lien qu'on vient de créer, affiché en tête de sa fiche

  const post = async (payload) => {
    try {
      const res = await apiPost("/acces", payload);
      data = res.data;
      return res.data;
    } catch (err) {
      showToast({ title: "Impossible", body: err.message });
      return null;
    }
  };

  const draw = () => {
    const people = data.people;
    const guests = people.filter((p) => !p.admin);
    top.update({
      meta: `${guests.length} ${guests.length > 1 ? "personnes invitées" : "personne invitée"}. Parquet est fermé à tous les autres : la page d'accueil affiche seulement ton adresse de contact.`,
    });

    // Ajouter une personne : son nom, puis le lien à lui envoyer.
    const name = h("input", { class: "ac-input", placeholder: "Prénom et nom", maxlength: 60, "aria-label": "Nom de la personne à inviter" });
    const add = h("button", { type: "submit", class: "btn primary" }, "Inviter");
    const addForm = h("form", { class: "ac-add" }, name, add);
    addForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!name.value.trim()) return name.focus();
      const res = await post({ action: "add", name: name.value });
      if (res) {
        fresh = { person: res.person, link: res.link };
        draw();
      }
    });

    // Adresse affichée aux visiteurs.
    const email = h("input", { class: "ac-input", type: "email", value: data.contact || "", placeholder: "ton.adresse@exemple.com", "aria-label": "Adresse de contact affichée aux visiteurs" });
    const saveEmail = h("button", { type: "submit", class: "btn" }, "Enregistrer");
    const contactForm = h("form", { class: "ac-add" }, email, saveEmail);
    contactForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (await post({ action: "contact", email: email.value })) showToast({ title: "Adresse enregistrée", body: email.value ? "Les visiteurs la voient sur la page d'accueil." : "Plus d'adresse affichée." });
    });

    const card = (p) => {
      const actions = [];
      const invite = h("button", { type: "button", class: "btn" }, p.devices.length ? "Lien pour un autre appareil" : "Nouveau lien");
      invite.addEventListener("click", async () => {
        const res = await post({ action: "invite", person: p.id });
        if (res) {
          fresh = { person: p.id, link: res.link };
          draw();
        }
      });
      actions.push(invite);
      if (!p.admin) {
        const remove = h("button", { type: "button", class: "link ac-danger" }, "Retirer l'accès");
        remove.addEventListener("click", async () => {
          if (!remove.dataset.sure) {
            remove.dataset.sure = "1";
            remove.textContent = `Confirmer : retirer ${p.name} ?`;
            return;
          }
          if (await post({ action: "remove-person", person: p.id })) draw();
        });
        actions.push(remove);
      }
      return h(
        "article",
        { class: `ac-person${p.admin ? " is-owner" : ""}` },
        h("div", { class: "ac-head" }, h("b", null, p.admin ? `${p.name} (toi)` : p.name), h("small", null, p.devices.length ? `${p.devices.length} appareil${p.devices.length > 1 ? "s" : ""}` : "aucun appareil pour l'instant")),
        fresh && fresh.person === p.id ? linkBox(fresh.link, p.name) : null,
        p.devices.length
          ? h(
              "ul",
              { class: "ac-devices" },
              p.devices.map((d) => {
                const out = h("button", { type: "button", class: "link ac-danger", disabled: d.current }, d.current ? "cet appareil" : "Retirer");
                out.addEventListener("click", async () => {
                  if (await post({ action: "remove-device", person: p.id, device: d.id })) draw();
                });
                return h("li", null, h("span", null, h("b", null, d.label), h("small", null, `ajouté le ${when(d.created)} · vu ${ago(d.seen)}`)), out);
              })
            )
          : null,
        p.invites.length
          ? h(
              "ul",
              { class: "ac-devices ac-pending" },
              p.invites.map((i) => {
                const cancel = h("button", { type: "button", class: "link ac-danger" }, "Annuler");
                cancel.addEventListener("click", async () => {
                  if (await post({ action: "cancel-invite", person: p.id, invite: i.id })) draw();
                });
                return h("li", null, h("span", null, h("b", null, "Lien envoyé, pas encore ouvert"), h("small", null, `valable jusqu'au ${when(i.expires)}`)), cancel);
              })
            )
          : null,
        h("div", { class: "ac-actions" }, actions)
      );
    };

    body.replaceChildren(
      h(
        "section",
        { class: "ac-how" },
        h("h2", { class: "section-title" }, "Comment ça marche"),
        h(
          "ol",
          null,
          h("li", null, "Ajoute la personne : Parquet crée son lien d'invitation personnel."),
          h("li", null, "Envoie-lui le lien (SMS, WhatsApp, e-mail). Il ne marche qu'une fois, sur un seul appareil, pendant 48 heures."),
          h("li", null, "Son appareil reste ouvert ensuite. Si elle transmet son lien déjà utilisé, il ne sert plus à rien ; pour un deuxième appareil, crée-lui un nouveau lien."),
          h("li", null, "Tu vois chaque appareil et quand il est venu pour la dernière fois, et tu peux le retirer à tout moment.")
        )
      ),
      h("section", null, h("h2", { class: "section-title" }, "Inviter quelqu'un"), addForm),
      h("section", null, h("h2", { class: "section-title" }, "Les personnes"), h("div", { class: "ac-people" }, [...people.filter((p) => p.admin), ...guests].map(card))),
      h(
        "section",
        null,
        h("h2", { class: "section-title" }, "Adresse affichée aux visiteurs"),
        h("p", { class: "note" }, "Les inconnus voient seulement le logo, un message et cette adresse pour te demander un accès."),
        contactForm
      )
    );
  };

  try {
    data = (await api("/acces", { signal: ctx.signal })).data;
  } catch (err) {
    if (err.name === "AbortError") return;
    body.replaceChildren(
      err.status === 403 || err.status === 404
        ? h("p", { class: "state" }, "Cette page est réservée au propriétaire d'un Parquet accessible sur invitation.")
        : errorState(err, () => location.reload())
    );
    return;
  }
  if (!ctx.active) return;
  draw();
}
