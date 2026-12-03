// Vidéos : lecteur YouTube léger, extraits des moments décisifs, résumé officiel sur NBA.com.

import { h, s } from "./dom.js";
import { headshot } from "./components.js";

function playIcon() {
  return s(
    "svg",
    { viewBox: "0 0 68 48", "aria-hidden": "true" },
    s("path", { d: "M66.5 7.7A8.5 8.5 0 0 0 60.5 1.7C55.2.3 34 .3 34 .3s-21.2 0-26.5 1.4A8.5 8.5 0 0 0 1.5 7.7C.1 13 .1 24 .1 24s0 11 1.4 16.3a8.5 8.5 0 0 0 6 6C12.8 47.7 34 47.7 34 47.7s21.2 0 26.5-1.4a8.5 8.5 0 0 0 6-6C67.9 35 67.9 24 67.9 24s0-11-1.4-16.3z", fill: "#e33" }),
    s("path", { d: "M45 24 27 14v20z", fill: "#fff" })
  );
}

// Lecteur YouTube « léger » : une image et un bouton, le vrai lecteur ne se charge qu'au clic
// (rien n'est envoyé à YouTube tant qu'on ne lance pas la vidéo). onError(code) est appelé si
// le lecteur refuse la vidéo (bloquée dans le pays, retirée…).
export function youtubePlayer({ videoId, title, url, embeddable = true, onError = null }) {
  const thumb = `https://i.ytimg.com/vi/${encodeURIComponent(videoId)}/hqdefault.jpg`;
  const link = url || `https://www.youtube.com/watch?v=${encodeURIComponent(videoId)}`;
  if (!embeddable) {
    return h(
      "a",
      { class: "yt-lite", href: link, target: "_blank", rel: "noopener", "aria-label": `Regarder « ${title} » sur YouTube` },
      h("img", { src: thumb, alt: "", loading: "lazy" }),
      h("span", { class: "yt-play" }, playIcon()),
      h("span", { class: "yt-note" }, "Lecture sur YouTube")
    );
  }
  const btn = h(
    "button",
    { type: "button", class: "yt-lite", "aria-label": `Lire la vidéo « ${title} »` },
    h("img", { src: thumb, alt: "", loading: "lazy" }),
    h("span", { class: "yt-play" }, playIcon())
  );
  btn.addEventListener("click", () => {
    const params = new URLSearchParams({ autoplay: "1", rel: "0", enablejsapi: "1", origin: location.origin });
    const frame = h("iframe", {
      class: "yt-frame",
      src: `https://www.youtube-nocookie.com/embed/${encodeURIComponent(videoId)}?${params}`,
      title,
      allow: "autoplay; encrypted-media; picture-in-picture; fullscreen",
      allowfullscreen: "",
      referrerpolicy: "strict-origin-when-cross-origin",
    });
    if (onError) watchErrors(frame, videoId, onError);
    btn.replaceWith(frame);
  });
  return btn;
}

// Le lecteur intégré prévient la page de ses erreurs par postMessage une fois qu'on l'écoute.
function watchErrors(frame, videoId, onError) {
  const onMsg = (e) => {
    if (!frame.isConnected) return window.removeEventListener("message", onMsg);
    if (e.source !== frame.contentWindow || !/youtube(-nocookie)?\.com$/.test(new URL(e.origin).hostname)) return;
    let d;
    try {
      d = typeof e.data === "string" ? JSON.parse(e.data) : e.data;
    } catch {
      return;
    }
    if (d?.event === "onError") {
      window.removeEventListener("message", onMsg);
      onError(Number(d.info) || 0, frame);
    }
  };
  window.addEventListener("message", onMsg);
  frame.addEventListener("load", () => {
    frame.contentWindow?.postMessage(JSON.stringify({ event: "listening", id: videoId, channel: "widget" }), "*");
  });
}

const where = (region) => (!region || region === "FR" ? "en France" : "dans ton pays");

// Vidéo que YouTube ne montre pas ici (droits TV) : on le dit et on propose ce qui marche,
// d'abord le résumé officiel de NBA.com (lecteur de NBA.com, sans le blocage de YouTube).
// recap : { url, image, title, duration } tiré de la page du match sur NBA.com.
export function blockedVideo({ videoId, url, frSearchUrl, region, note, configured, recap }) {
  const thumb = `https://i.ytimg.com/vi/${encodeURIComponent(videoId)}/hqdefault.jpg`;
  const media = recap?.url
    ? h(
        "a",
        { class: "yb-media is-recap", href: recap.url, target: "_blank", rel: "noopener", "aria-label": "Regarder le résumé officiel sur NBA.com" },
        h("img", { src: recap.image || thumb, alt: "", loading: "lazy" }),
        h("span", { class: "yt-play" }, playIcon()),
        h("span", { class: "yt-note" }, `Résumé NBA.com${recap.duration ? ` · ${recap.duration}` : ""}`)
      )
    : h("div", { class: "yb-media" }, h("img", { src: thumb, alt: "", loading: "lazy" }));
  return h(
    "div",
    { class: `yt-blocked${recap?.url ? " has-recap" : ""}`, role: "note" },
    media,
    h(
      "div",
      { class: "yt-blocked-body" },
      h("strong", null, `Résumé YouTube bloqué ${where(region)}`),
      h(
        "p",
        null,
        note ||
          (region === "FR" || !region
            ? "La NBA réserve cette vidéo YouTube aux diffuseurs français (beIN SPORTS, Prime Video)."
            : "La NBA réserve cette vidéo YouTube aux chaînes qui ont les droits TV dans ton pays."),
        recap?.url ? " Le résumé officiel reste visible sur NBA.com, avec son propre lecteur." : ""
      ),
      h(
        "div",
        { class: "yt-blocked-actions" },
        recap?.url ? h("a", { class: "btn primary", href: recap.url, target: "_blank", rel: "noopener" }, "Regarder sur NBA.com ↗") : null,
        frSearchUrl ? h("a", { class: recap?.url ? "btn" : "btn primary", href: frSearchUrl, target: "_blank", rel: "noopener" }, "Chercher un résumé en français ↗") : null,
        url ? h("a", { class: "link", href: url, target: "_blank", rel: "noopener" }, "Essayer sur YouTube") : null
      ),
      configured === false
        ? h("p", { class: "yt-hint" }, "Avec une clé YouTube, Parquet cherche aussi une version française sur YouTube. ", h("a", { href: "#/etat" }, "Ajouter une clé"))
        : null
    )
  );
}

function reportBlocked(videoId) {
  return fetch("/api/video/bloquee", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ videoId }) }).catch(() => {});
}

// Codes d'erreur du lecteur qui veulent dire « pas lisible ici » (et non un souci passager).
const REFUSED = new Set([100, 101, 150, 152, 153]);

// video : { videoId, title, url, embeddable, blocked, alternative, channel, region, frSearchUrl, note }
// onBlocked() (facultatif) peut renvoyer une promesse d'un autre bloc à afficher à la place.
export function youtubeBlock(video, { onBlocked = null } = {}) {
  if (video.blocked && !video.alternative) return h("figure", { class: "yt-block" }, blockedVideo(video));
  let fig;
  const fallBack = async (code) => {
    const blocked = blockedVideo({ ...video, note: REFUSED.has(code) ? null : "YouTube n'arrive pas à lire cette vidéo ici." });
    fig.replaceChildren(blocked);
    if (!REFUSED.has(code)) return;
    await reportBlocked(video.videoId);
    const next = onBlocked ? await onBlocked().catch(() => null) : null;
    if (next && fig.isConnected) fig.replaceWith(next);
  };
  fig = h(
    "figure",
    { class: "yt-block" },
    youtubePlayer({ ...video, onError: fallBack }),
    h(
      "figcaption",
      null,
      h("span", null, video.title, video.alternative ? h("small", { class: "yt-alt" }, `Version française · ${video.channel}`) : null),
      h("a", { class: "link", href: video.url, target: "_blank", rel: "noopener" }, "Ouvrir sur YouTube")
    )
  );
  return fig;
}

// Extrait d'un moment décisif : une vidéo de quelques secondes servie par NBA.com.
export function momentCard(m) {
  const media = m.video
    ? h("video", { class: "moment-video", src: m.video, poster: m.poster || null, controls: "", preload: "none", playsinline: "" })
    : h("div", { class: "moment-video empty" }, m.playerId ? headshot(m.playerId, { alt: "" }) : null, h("span", null, "Vidéo indisponible"));
  return h(
    "article",
    { class: "moment" },
    media,
    h(
      "div",
      { class: "moment-body" },
      h("span", { class: "moment-k" }, `${m.rank ? `#${m.rank} · ` : ""}${m.category || "Moment clé"}${m.seconds ? ` · ${m.seconds} s` : ""}`),
      h("strong", { lang: "en" }, m.title),
      m.summary ? h("p", { lang: "en" }, m.summary) : null
    )
  );
}

export function nbaRecapCard(recap) {
  return h(
    "a",
    { class: "nba-recap", href: recap.url, target: "_blank", rel: "noopener" },
    recap.image ? h("img", { src: recap.image, alt: "", loading: "lazy" }) : h("span", { class: "nba-recap-ph" }, playIcon()),
    h(
      "span",
      { class: "nba-recap-body" },
      h("span", { class: "k" }, `Résumé officiel${recap.duration ? ` · ${recap.duration}` : ""}`),
      h("strong", { lang: "en" }, recap.title),
      recap.excerpt ? h("span", { class: "s", lang: "en" }, recap.excerpt) : null,
      h("span", { class: "go" }, "Regarder sur NBA.com ↗")
    )
  );
}
