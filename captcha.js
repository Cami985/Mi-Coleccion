// Anti-bot check (Cloudflare Turnstile) for the sign-in and sign-up forms.
// Off while config.js has no "captcha" site key; once there is one, Supabase must also have CAPTCHA
// turned on (Authentication → Attack Protection) with the matching secret key. See AGENTS.md.
window.TCGCaptcha = (function () {
  const key = (window.MC_CONFIG || {}).captcha || "";
  let listo = null, widget = null, token = "";
  function cargar() {
    if (!listo) listo = new Promise((ok, mal) => {
      const s = document.createElement("script");
      s.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
      s.async = true; s.onload = ok; s.onerror = mal;
      document.head.appendChild(s);
    });
    return listo;
  }
  return {
    activo: !!key,
    // Draws the check inside the element (only once).
    async mostrar(el) {
      if (!key || !el || widget !== null) return;
      await cargar();
      widget = window.turnstile.render(el, {
        sitekey: key, language: "es", theme: "auto",
        callback: t => { token = t; }, "expired-callback": () => { token = ""; }, "error-callback": () => { token = ""; },
      });
    },
    // Token for Supabase; undefined when the check is off.
    token() { return key ? token : undefined; },
    // A token is single use: ask for a new one after every attempt.
    reiniciar() { if (key && widget !== null && window.turnstile) { token = ""; window.turnstile.reset(widget); } },
  };
})();
