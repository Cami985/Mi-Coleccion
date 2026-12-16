// Bot de Telegram de la auditoría (sin IA): responde a órdenes fijas.
//   /auditoria → lanza ahora la auditoría en GitHub Actions (el informe llega por Telegram en unos minutos)
//   /estado    → envía el último informe
//   /ayuda     → lista de órdenes
//
// Secretos de la función (Supabase → Edge Functions → Secrets):
//   TELEGRAM_TOKEN    token del bot (de @BotFather)
//   TELEGRAM_CHAT_ID  tu chat: el bot ignora a cualquier otra persona
//   GITHUB_TOKEN      token de GitHub con permiso «Actions: read and write» solo en el repositorio tcg
// Seguridad: Telegram firma cada llamada con una clave derivada del token del bot (la configura
// el workflow «Configurar bot de Telegram»), así que nadie más puede hacerse pasar por Telegram.

const REPO = "Cami985/tcg";
const WORKFLOW = "auditoria.yml";
const TOKEN = Deno.env.get("TELEGRAM_TOKEN") ?? "";
const CHAT = Deno.env.get("TELEGRAM_CHAT_ID") ?? "";
const GH = Deno.env.get("GITHUB_TOKEN") ?? "";

// Misma clave que calcula el workflow: sha256 del token del bot, en hexadecimal.
async function claveWebhook(): Promise<string> {
  const h = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(TOKEN));
  return [...new Uint8Array(h)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function responder(texto: string) {
  await fetch(`https://api.telegram.org/bot${TOKEN}/sendMessage`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chat_id: CHAT, text: texto.slice(0, 4000), disable_web_page_preview: true }),
  });
}

function github(ruta: string, init: RequestInit = {}) {
  return fetch(`https://api.github.com/repos/${REPO}${ruta}`, {
    ...init,
    headers: {
      Accept: "application/vnd.github+json",
      "User-Agent": "tcg-auditoria-bot",
      ...(GH ? { Authorization: `Bearer ${GH}` } : {}),
      ...(init.headers ?? {}),
    },
  });
}

async function lanzarAuditoria(): Promise<string> {
  if (!GH) return "Falta el secreto GITHUB_TOKEN en Supabase: no puedo lanzar la auditoría.";
  const r = await github(`/actions/workflows/${WORKFLOW}/dispatches`, {
    method: "POST",
    body: JSON.stringify({ ref: "main" }),
  });
  if (r.status === 204) return "🔎 Auditoría lanzada. En 2-3 minutos te llega el informe por aquí.";
  return `No se pudo lanzar la auditoría (GitHub respondió ${r.status}). Revisa que GITHUB_TOKEN tenga permiso «Actions: read and write» en el repositorio tcg.`;
}

async function ultimoInforme(): Promise<string> {
  const issues = await (await github("/issues?state=open&labels=informe-auditoria&per_page=1")).json();
  const num = Array.isArray(issues) && issues[0]?.number;
  if (!num) return "Todavía no hay ningún informe.";
  // Los comentarios salen del más antiguo al más nuevo: pide la última página.
  const total = issues[0].comments ?? 0;
  if (!total) return "Todavía no hay ningún informe.";
  const pagina = Math.ceil(total / 100);
  const comentarios = await (await github(`/issues/${num}/comments?per_page=100&page=${pagina}`)).json();
  const c = comentarios[comentarios.length - 1];
  const texto = String(c.body).replace(/\*\*/g, "").replace(/`/g, "").replace(/^#+ /gm, "");
  return `${texto.slice(0, 3500)}\n\nInforme completo: ${c.html_url}`;
}

const AYUDA = "Órdenes:\n/auditoria – lanza la auditoría ahora\n/estado – último informe\n/ayuda – esta lista";

Deno.serve(async (req) => {
  // Solo Telegram, con la clave correcta, y solo mensajes de tu chat.
  if (req.method !== "POST" || !TOKEN || !CHAT) return new Response("no", { status: 404 });
  if (req.headers.get("x-telegram-bot-api-secret-token") !== await claveWebhook()) {
    return new Response("no", { status: 401 });
  }
  const update = await req.json().catch(() => ({}));
  const msg = update.message;
  if (!msg || String(msg.chat?.id) !== CHAT) return new Response("ok"); // otra persona: se ignora en silencio

  const orden = String(msg.text ?? "").trim().split(/[\s@]/)[0].toLowerCase();
  try {
    if (orden === "/auditoria") await responder(await lanzarAuditoria());
    else if (orden === "/estado") await responder(await ultimoInforme());
    else await responder(AYUDA);
  } catch (e) {
    await responder(`Algo ha fallado: ${e instanceof Error ? e.message : e}`);
  }
  return new Response("ok");
});
