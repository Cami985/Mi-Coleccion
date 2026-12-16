// Weekly audit of the site (run by .github/workflows/auditoria.yml, no AI involved).
// Usage: node scripts/auditoria.mjs <base-url>   e.g. https://cami985.github.io/tcg/
// Writes auditoria.md with the report and exits with code 1 if it found errors.
import fs from "node:fs";
import vm from "node:vm";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");

const BASE = (process.argv[2] || "https://cami985.github.io/tcg/").replace(/\/?$/, "/").toLowerCase();
const errores = [], avisos = [], ok = [];

// 1. Code: every JS file must parse, the Python scripts must compile.
for (const f of ["config.js", "sets.js", "cards.js", "rb.js"]) {
  try { execFileSync("node", ["--check", f], { stdio: "pipe" }); }
  catch (e) { errores.push(`\`${f}\` tiene un error de sintaxis: ${String(e.stderr).split("\n").slice(0, 3).join(" ")}`); }
}
for (const f of fs.readdirSync("scripts").filter(f => f.endsWith(".py"))) {
  try { execFileSync("python3", ["-m", "py_compile", `scripts/${f}`], { stdio: "pipe" }); }
  catch (e) { errores.push(`\`scripts/${f}\` no compila: ${String(e.stderr).trim().split("\n").pop()}`); }
}
if (!errores.length) ok.push("Los archivos JS y Python no tienen errores de sintaxis.");

// 2. Catalogue data: sets and cards must be consistent.
try {
  const ctx = {}; vm.createContext(ctx);
  vm.runInContext(["sets.js", "cards.js", "rb.js"].map(f => fs.readFileSync(f, "utf8")).join("\n;") +
    ";this.d={SETS,CARDS,RB_SETS,RB_CARDS}", ctx);
  const { SETS, CARDS, RB_SETS, RB_CARDS } = ctx.d;
  const antes = errores.length;
  for (const [lista, sets, cards] of [["Pokémon", SETS, CARDS], ["Riftbound", RB_SETS, RB_CARDS]]) {
    const ids = sets.map(s => s[0]);
    const dup = ids.filter((id, i) => ids.indexOf(id) !== i);
    if (dup.length) errores.push(`${lista}: expansiones repetidas: ${[...new Set(dup)].join(", ")}`);
    const malas = sets.filter(s => !s[0] || !s[1] || typeof s[4] !== "number");
    if (malas.length) errores.push(`${lista}: ${malas.length} expansiones mal formadas (p. ej. ${JSON.stringify(malas[0])})`);
    const huerfanas = Object.keys(cards).filter(k => !ids.includes(k));
    if (huerfanas.length) errores.push(`${lista}: cartas de expansiones que no existen: ${huerfanas.join(", ")}`);
    for (const [set, lst] of Object.entries(cards)) {
      const rotas = lst.filter(c => !Array.isArray(c) || !c[0] || !c[1]);
      if (rotas.length) errores.push(`${lista}: ${rotas.length} cartas mal formadas en ${set}`);
    }
    const vacias = ids.filter(id => !cards[id] || !cards[id].length);
    if (vacias.length) avisos.push(`${lista}: ${vacias.length} expansiones sin lista de cartas (${vacias.join(", ")}).`);
  }
  if (errores.length === antes) ok.push(`Catálogo correcto: ${SETS.length} expansiones Pokémon y ${RB_SETS.length} de Riftbound.`);
} catch (e) { errores.push(`No se pudo leer el catálogo (sets.js / cards.js / rb.js): ${e.message}`); }

// 3. Browser: load the live pages on desktop and mobile.
const browser = await chromium.launch();
async function revisar(ruta, { movil = false, esperaUrl } = {}) {
  const ctx = await browser.newContext(movil
    ? { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }
    : { viewport: { width: 1366, height: 900 } });
  const page = await ctx.newPage();
  let fallos = [], fallidas = [];
  page.on("pageerror", e => fallos.push(e.message));
  page.on("console", m => { if (m.type() === "error") fallos.push(m.text()); });
  page.on("requestfailed", r => fallidas.push(`${r.url()} (${r.failure()?.errorText})`));
  page.on("response", r => { if (r.status() >= 400 && !r.url().endsWith("favicon.ico")) fallidas.push(`${r.url()} (HTTP ${r.status()})`); });
  const nombre = `\`${ruta || "/"}\`${movil ? " (móvil)" : ""}`;
  try {
    const resp = await page.goto(BASE + ruta, { waitUntil: "networkidle", timeout: 60000 });
    await page.waitForTimeout(2000);
    const texto = await page.evaluate(() => document.body.innerText);
    if (/Esta página no existe/.test(texto)) errores.push(`${nombre}: muestra «Esta página no existe».`);
    if (!esperaUrl && resp && resp.status() >= 400) errores.push(`${nombre}: la página responde HTTP ${resp.status()}`);
    const rotas = await page.$$eval("img", imgs => imgs.filter(i => i.complete && i.naturalWidth === 0 && i.src).map(i => i.src));
    const ancho = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    // 404 responses are expected for the 404 page and for the /tcg/<user> redirect.
    const reales = fallidas.filter(u => !(u.toLowerCase().startsWith(BASE + ruta) && /HTTP 404/.test(u) && ruta));
    const unicos = a => [...new Set(a)];
    // GitHub Pages answers /tcg/<user> with its 404 page, which then redirects: that 404 is expected.
    if (esperaUrl) fallos = fallos.filter(f => !/status of 404/.test(f));
    if (fallos.length) errores.push(`${nombre}: errores de JavaScript:\n${unicos(fallos).slice(0, 5).map(x => `  - ${x}`).join("\n")}`);
    if (reales.length) errores.push(`${nombre}: peticiones fallidas:\n${unicos(reales).slice(0, 8).map(x => `  - ${x}`).join("\n")}`);
    if (rotas.length) avisos.push(`${nombre}: ${rotas.length} imágenes que no cargan (p. ej. ${rotas[0]}).`);
    if (ancho > 4) avisos.push(`${nombre}: la página es ${ancho}px más ancha que la pantalla (scroll horizontal).`);
    if (!fallos.length && !reales.length && !rotas.length && ancho <= 4) ok.push(`${nombre} carga sin errores.`);
  } catch (e) {
    errores.push(`${nombre}: no carga (${e.message.split("\n")[0]})`);
  }
  await ctx.close();
}
await revisar("");
await revisar("", { movil: true });
await revisar("entrar.html");
// A public collection: /tcg/<user> (change USUARIO if the username changes).
await revisar(process.env.USUARIO || "carles", { esperaUrl: true });
await browser.close();

// 4. GitHub Actions of the last 7 days (only inside GitHub Actions, where gh has a token).
if (process.env.GITHUB_REPOSITORY) {
  try {
    const desde = new Date(Date.now() - 7 * 864e5).toISOString().slice(0, 10);
    const runs = JSON.parse(execFileSync("gh", ["api",
      `repos/${process.env.GITHUB_REPOSITORY}/actions/runs?per_page=100&created=>=${desde}`], { encoding: "utf8" })).workflow_runs;
    for (const nombre of ["Precios", "pages build and deployment"]) {
      const suyas = runs.filter(r => r.name === nombre && r.status === "completed");
      const malas = suyas.filter(r => r.conclusion === "failure");
      if (!suyas.length) avisos.push(`«${nombre}» no se ha ejecutado en los últimos 7 días.`);
      else if (malas.length) errores.push(`«${nombre}» falló ${malas.length} de ${suyas.length} veces esta semana. Última: ${malas[0].html_url}`);
      else ok.push(`«${nombre}»: ${suyas.length} ejecuciones esta semana, todas correctas.`);
    }
  } catch (e) { avisos.push(`No se pudo revisar GitHub Actions: ${e.message.split("\n")[0]}`); }
}

const estado = errores.length ? "❌ Hay errores" : avisos.length ? "⚠️ Todo funciona, con avisos" : "✅ Todo correcto";
const lista = a => a.map(x => `- ${x}`).join("\n");
const md = `## Auditoría semanal — ${new Date().toISOString().slice(0, 10)}\n\n**${estado}** (web revisada: ${BASE})\n\n` +
  (errores.length ? `### Errores\n${lista(errores)}\n\n` : "") +
  (avisos.length ? `### Avisos\n${lista(avisos)}\n\n` : "") +
  `### Revisado sin problemas\n${lista(ok)}\n`;
fs.writeFileSync("auditoria.md", md);
console.log(md);
process.exit(errores.length ? 1 : 0);
