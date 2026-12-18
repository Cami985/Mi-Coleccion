// Weekly audit of the site (run by .github/workflows/auditoria.yml, no AI involved).
// Usage: node scripts/auditoria.mjs <base-url>   e.g. https://tcgtracker.es/
// Writes auditoria.md with the report and exits with code 1 if it found errors.
import fs from "node:fs";
import vm from "node:vm";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");

const BASE = (process.argv[2] || "https://tcgtracker.es/").replace(/\/?$/, "/").toLowerCase();
// The owner's other site, «juegos» (repo Cami985/juegos): same Supabase project and accounts, its own table `games`.
const JUEGOS = { web: "https://cami985.github.io/juegos/", repo: "Cami985/juegos" };
const errores = [], avisos = [], ok = [];
const inseguras = new Set();   // http:// requests made by the pages (should be none: everything over HTTPS)
// Fixes with a known solution, offered as buttons in Telegram (the bot runs them: see telegram-bot).
// id is what the button sends back; only these forms are accepted: precios, catalogo, publicar:<run id>.
const acciones = [];
const accion = (id, texto) => { if (!acciones.some(a => a.id === id)) acciones.push({ id, texto }); };

// 1. Code: every JS file must parse, the Python scripts must compile.
for (const f of ["config.js", "sets.js", "cards.js", "rb.js", "db.js", "pka.js"]) {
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
    if (vacias.length) {
      avisos.push(`${lista}: ${vacias.length} expansiones sin lista de cartas (${vacias.join(", ")}).`);
      accion("catalogo", "📚 Actualizar catálogo");
    }
  }
  if (errores.length === antes) ok.push(`Catálogo correcto: ${SETS.length} expansiones Pokémon y ${RB_SETS.length} de Riftbound.`);
} catch (e) { errores.push(`No se pudo leer el catálogo (sets.js / cards.js / rb.js): ${e.message}`); }

// 3. Browser: load the live pages on desktop and mobile.
const browser = await chromium.launch();
async function revisar(ruta, { movil = false, esperaUrl, nombre: titulo } = {}) {
  const ctx = await browser.newContext(movil
    ? { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }
    : { viewport: { width: 1366, height: 900 } });
  const page = await ctx.newPage();
  let fallos = [], fallidas = [];
  page.on("pageerror", e => fallos.push(e.message));
  page.on("console", m => { if (m.type() === "error") fallos.push(m.text()); });
  page.on("requestfailed", r => fallidas.push(`${r.url()} (${r.failure()?.errorText})`));
  page.on("request", r => { if (r.url().startsWith("http://")) inseguras.add(r.url()); });
  page.on("response", r => { if (r.status() >= 400 && !r.url().endsWith("favicon.ico")) fallidas.push(`${r.url()} (HTTP ${r.status()})`); });
  const nombre = titulo || `\`${ruta || "/"}\`${movil ? " (móvil)" : ""}`;
  const direccion = /^https?:/.test(ruta) ? ruta : BASE + ruta;
  try {
    const resp = await page.goto(direccion, { waitUntil: "networkidle", timeout: 60000 });
    await page.waitForTimeout(2000);
    const texto = await page.evaluate(() => document.body.innerText);
    if (/Esta página no existe/.test(texto)) errores.push(`${nombre}: muestra «Esta página no existe».`);
    if (!esperaUrl && resp && resp.status() >= 400) errores.push(`${nombre}: la página responde HTTP ${resp.status()}`);
    const rotas = await page.$$eval("img", imgs => imgs.filter(i => i.complete && i.naturalWidth === 0 && i.src).map(i => i.src));
    const ancho = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    // 404 responses are expected for the 404 page and for the /<user> redirect.
    const reales = fallidas.filter(u => !(u.toLowerCase().startsWith(BASE + ruta) && /HTTP 404/.test(u) && ruta));
    const unicos = a => [...new Set(a)];
    // GitHub Pages answers /<user> with its 404 page, which then redirects: that 404 is expected.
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
// A public collection: /<user> (change USUARIO if the username changes).
await revisar(process.env.USUARIO || "carles", { esperaUrl: true });
// The «juegos» site (it only shows its login without a session, but it must load cleanly too).
await revisar(JUEGOS.web, { nombre: "Web de juegos" });
await revisar(JUEGOS.web, { nombre: "Web de juegos (móvil)", movil: true });
await browser.close();

// 4. GitHub Actions of the last 7 days (only inside GitHub Actions, where gh has a token).
if (process.env.GITHUB_REPOSITORY) {
  try {
    const desde = new Date(Date.now() - 7 * 864e5).toISOString().slice(0, 10);
    // Only the fields we need, page by page: the full answer is over 1 MB per page (Node's limit:
    // "spawnSync gh ENOBUFS") and «Precios» alone runs every hour, more than one page a week.
    const runs = [];
    for (let pagina = 1; pagina <= 10; pagina++) {
      const lote = JSON.parse(execFileSync("gh", ["api",
        `repos/${process.env.GITHUB_REPOSITORY}/actions/runs?per_page=100&page=${pagina}&created=>=${desde}`,
        "--jq", "{n: (.workflow_runs | length), runs: [.workflow_runs[] | select(.head_branch == \"main\") | {id, name, status, conclusion, html_url}]}"],
        { encoding: "utf8", maxBuffer: 16 * 1024 * 1024 }));
      runs.push(...lote.runs);   // only runs on main: tests launched from a branch do not count
      if (lote.n < 100) break;
    }
    // Runs come newest first. A failure only counts as an error if the latest run failed too:
    // once a fix (or the next scheduled run) works, older failures are just a warning.
    const arreglo = {
      "Precios": r => accion("precios", "🔄 Reintentar precios"),
      "Catálogo": r => accion("catalogo", "📚 Actualizar catálogo"),
      "pages build and deployment": r => accion(`publicar:${r.id}`, "🔄 Volver a publicar la web"),
      "Copia de seguridad": r => accion("copia", "💾 Hacer una copia ahora"),
    };
    for (const nombre of ["Precios", "pages build and deployment", "Catálogo", "Copia de seguridad"]) {
      const suyas = runs.filter(r => r.name === nombre && r.status === "completed" && r.conclusion !== "cancelled");
      const malas = suyas.filter(r => r.conclusion === "failure");
      if (!suyas.length) {
        if (nombre === "Precios" || nombre === "Copia de seguridad") { avisos.push(`«${nombre}» no se ha ejecutado en los últimos 7 días.`); arreglo[nombre](); }
        else if (nombre === "Catálogo") avisos.push(`«${nombre}» no se ha ejecutado en los últimos 7 días.`);
      } else if (suyas[0].conclusion === "failure") {
        errores.push(`«${nombre}» falló en su última ejecución (${malas.length} de ${suyas.length} fallos esta semana): ${suyas[0].html_url}`);
        arreglo[nombre](suyas[0]);
      } else if (malas.length) {
        avisos.push(`«${nombre}» falló ${malas.length} de ${suyas.length} veces esta semana, pero la última ejecución fue bien.`);
      } else ok.push(`«${nombre}»: ${suyas.length} ejecuciones esta semana, todas correctas.`);
    }
  } catch (e) { avisos.push(`No se pudo revisar GitHub Actions: ${e.message.split("\n")[0]}`); }
  // «juegos» has its own daily price task (eBay). Same rule; no Telegram button (the bot only acts on tcg).
  try {
    const desde = new Date(Date.now() - 7 * 864e5).toISOString().slice(0, 10);
    const suyas = JSON.parse(execFileSync("gh", ["api",
      `repos/${JUEGOS.repo}/actions/runs?per_page=100&created=>=${desde}`,
      "--jq", "[.workflow_runs[] | select(.head_branch == \"main\" and .status == \"completed\" and .conclusion != \"cancelled\") | {name, conclusion, html_url}]"],
      { encoding: "utf8", maxBuffer: 16 * 1024 * 1024 }));
    for (const nombre of [...new Set(suyas.map(r => r.name))]) {
      const de = suyas.filter(r => r.name === nombre), malas = de.filter(r => r.conclusion === "failure");
      const n = `«${nombre}» de la web de juegos`;
      if (de[0].conclusion === "failure") errores.push(`${n} falló en su última ejecución (${malas.length} de ${de.length} fallos esta semana): ${de[0].html_url}`);
      else if (malas.length) avisos.push(`${n} falló ${malas.length} de ${de.length} veces esta semana, pero la última ejecución fue bien.`);
      else ok.push(`${n}: ${de.length} ejecuciones esta semana, todas correctas.`);
    }
    if (!suyas.length) avisos.push("La web de juegos no ha ejecutado ninguna tarea automática en los últimos 7 días.");
  } catch (e) { avisos.push(`No se pudieron revisar las tareas de la web de juegos: ${e.message.split("\n")[0]}`); }
}

// 5. Security, as an anonymous visitor (only with the public key of config.js, like any visitor).
// Each test must be refused; if one works, the database rules have a hole. Nothing here changes data
// unless the rules are already broken, and then the report says what to clean up.
// Skipped outside GitHub Actions: a proxy that adds the secret key would make every test look broken.
if (process.env.GITHUB_ACTIONS) {
  const seg = s => `🔒 ${s}`;
  const antes = errores.length;
  try {
    const cfg = {}; vm.createContext(cfg);
    vm.runInContext(fs.readFileSync("config.js", "utf8").replace("window.MC_CONFIG", "this.c"), cfg);
    const { url: SB, key: KEY } = cfg.c;
    const USUARIO = process.env.USUARIO || "carles";
    const pedir = async (ruta, { metodo = "GET", cuerpo, cab = {} } = {}) => {
      const r = await fetch(SB + ruta, { method: metodo, headers: { apikey: KEY, Authorization: `Bearer ${KEY}`,
        "Content-Type": "application/json", Prefer: "return=representation", ...cab },
        body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo) });
      const texto = await r.text(); let json = null; try { json = JSON.parse(texto); } catch {}
      return { status: r.status, json, texto };
    };
    const filas = r => r.status < 300 && Array.isArray(r.json) ? r.json : [];

    // The key in config.js must be the public one, and no secret key may be in the published files.
    if (!/^sb_publishable_/.test(KEY) && !/"role":"anon"/.test(Buffer.from(KEY.split(".")[1] || "", "base64").toString()))
      errores.push(seg("La clave de `config.js` no es la pública (publishable/anon). ¡Cámbiala ya y regenera la secreta en Supabase!"));
    for (const f of ["", "config.js", "entrar.html"]) {
      const t = await (await fetch(BASE + f)).text();
      if (/sb_secret_|service_role/.test(t)) errores.push(seg(`La web publicada (\`${f || "index.html"}\`) contiene una clave secreta de Supabase. Regenérala en Supabase y quítala del código.`));
    }

    // Emails and passwords: Supabase's internal user tables must not be reachable.
    const authRest = await pedir("/rest/v1/users?select=email", { cab: { "Accept-Profile": "auth" } });
    if (authRest.status < 300) errores.push(seg("Se pueden leer los emails de los usuarios (tabla interna auth.users) sin iniciar sesión."));
    const admin = await pedir("/auth/v1/admin/users");
    if (admin.status < 300) errores.push(seg("La administración de usuarios de Supabase responde con la clave pública: se verían todos los emails."));

    // Profiles cannot be listed; a public one is only found by its exact name, and only with user_id and slug.
    const perfiles = await pedir("/rest/v1/profiles?select=*");
    if (filas(perfiles).length) errores.push(seg(`Sin iniciar sesión se puede listar la tabla de perfiles (${filas(perfiles).length} perfiles visibles).`));
    for (const comodin of ["%", "*", "_", ""]) {
      const r = await pedir("/rest/v1/rpc/profile_by_slug", { metodo: "POST", cuerpo: { s: comodin } });
      if (filas(r).length) errores.push(seg(`\`profile_by_slug\` devuelve perfiles con el comodín «${comodin}»: se pueden descubrir usuarios.`));
    }
    const yo = await pedir("/rest/v1/rpc/profile_by_slug", { metodo: "POST", cuerpo: { s: USUARIO } });
    if (!filas(yo).length) avisos.push(seg(`\`profile_by_slug\` no encuentra la colección pública «${USUARIO}» (¿ya no es pública o cambió el nombre?).`));
    else if (Object.keys(filas(yo)[0]).some(k => !["user_id", "slug"].includes(k)))
      errores.push(seg(`\`profile_by_slug\` devuelve más datos de los necesarios: ${Object.keys(filas(yo)[0]).join(", ")}`));
    const miId = filas(yo)[0]?.user_id;

    // The bot's statistics (counts and sizes) are only for the secret key.
    const stats = await pedir("/rest/v1/rpc/bot_estadisticas", { metodo: "POST", cuerpo: {} });
    if (stats.status < 300) errores.push(seg("Sin iniciar sesión se pueden ver las estadísticas del bot (`bot_estadisticas`): quita el permiso a anon y authenticated."));

    // Cards: nothing without the exact name of a public collection, and only that collection.
    const sinNombre = await pedir("/rest/v1/docs?select=user_id&limit=50");
    if (filas(sinNombre).length) errores.push(seg(`Sin iniciar sesión y sin nombre de colección se pueden leer ${filas(sinNombre).length}+ documentos de cartas.`));
    const otro = await pedir("/rest/v1/docs?select=user_id&limit=50", { cab: { "x-tcg-user": "no-existe-auditoria" } });
    if (filas(otro).length) errores.push(seg("Pidiendo una colección que no existe se leen cartas de alguien."));
    if (miId) {
      const mia = await pedir("/rest/v1/docs?select=user_id&limit=1000", { cab: { "x-tcg-user": USUARIO } });
      if (!filas(mia).length) avisos.push(seg(`La colección pública «${USUARIO}» no devuelve ninguna carta.`));
      if (filas(mia).some(d => d.user_id !== miId)) errores.push(seg(`Pidiendo la colección «${USUARIO}» también llegan cartas de otros usuarios.`));
    }

    // Writing without a session must always be refused.
    const insertar = await pedir("/rest/v1/docs", { metodo: "POST",
      cuerpo: { user_id: miId || "00000000-0000-0000-0000-000000000000", coll: "cards", id: "auditoria-prueba", data: {} } });
    if (insertar.status < 300) errores.push(seg("¡Sin iniciar sesión se pueden añadir cartas a una colección! Borra la carta de prueba «auditoria-prueba» que ha creado la auditoría."));
    if (miId) {
      const cambiar = await pedir(`/rest/v1/profiles?user_id=eq.${miId}`, { metodo: "PATCH", cuerpo: { public: true } });
      if (filas(cambiar).length) errores.push(seg("¡Sin iniciar sesión se puede modificar un perfil! (la prueba no cambió nada: puso «público» en un perfil que ya lo era)."));
    }
    const subir = await fetch(`${SB}/storage/v1/object/img/auditoria-prueba.txt`, { method: "POST",
      headers: { apikey: KEY, Authorization: `Bearer ${KEY}`, "Content-Type": "text/plain" }, body: "prueba" });
    if (subir.status < 300) errores.push(seg("¡Sin iniciar sesión se pueden subir archivos a la carpeta de imágenes! Borra «auditoria-prueba.txt» del bucket img."));

    // Sign-up must require confirming the email.
    const ajustes = await (await fetch(`${SB}/auth/v1/settings`, { headers: { apikey: KEY } })).json();
    if (ajustes.mailer_autoconfirm) avisos.push(seg("La confirmación por email está desactivada: alguien podría registrarse con el email de otra persona."));

    // HTTPS on every page: the http:// address must send to https://, and no page may load anything over http://.
    const host = new URL(BASE).host;
    const plano = await fetch(`http://${host}/`, { redirect: "manual" }).catch(() => null);
    const destino = plano?.headers.get("location") || "";
    if (!plano) avisos.push(seg(`No se pudo comprobar la dirección http://${host}/`));
    else if (!(plano.status >= 300 && plano.status < 400 && destino.startsWith("https://")))
      errores.push(seg(`http://${host}/ no redirige a https:// (responde ${plano.status}${destino ? ` hacia ${destino}` : ""}). Marca «Enforce HTTPS» en GitHub → Settings → Pages.`));
    if (inseguras.size) errores.push(seg(`La web carga cosas sin cifrar (http://): ${[...inseguras].slice(0, 3).join(", ")}`));

    // No secret keys anywhere in the repository (code, scripts, SQL, history of the checkout).
    try {
      const hallado = execFileSync("git", ["grep", "-nIE",
        String.raw`github_pat_[A-Za-z0-9_]{20,}|ghp_[A-Za-z0-9]{30,}|sb_secret_[A-Za-z0-9_-]{10,}|[0-9]{8,10}:AA[A-Za-z0-9_-]{30,}|"role"\s*:\s*"service_role"`,
        "--", ".", ":!vendor"], { encoding: "utf8" });
      errores.push(seg(`Hay una clave secreta en el repositorio (cámbiala ya y quítala del código): ${hallado.split("\n")[0].split(":").slice(0, 2).join(":")}`));
    } catch (e) { if (e.status !== 1) throw e; }   // git grep: 1 = nothing found

    // The «juegos» site: its `games` table is private (each account only its own games, nothing without a session).
    const antesJuegos = errores.length;
    const juegos = await pedir("/rest/v1/games?select=id&limit=50");
    if (filas(juegos).length) errores.push(seg(`Sin iniciar sesión se pueden leer ${filas(juegos).length}+ juegos de la tabla \`games\` (web de juegos).`));
    const juegoNuevo = await pedir("/rest/v1/games", { metodo: "POST",
      cuerpo: { user_id: miId || "00000000-0000-0000-0000-000000000000", title: "auditoria-prueba" } });
    if (juegoNuevo.status < 300) errores.push(seg("¡Sin iniciar sesión se pueden añadir juegos! Borra el juego «auditoria-prueba» de la tabla `games`."));
    // Changing or deleting a game that does not exist: harmless, but it must be refused outright.
    const ninguno = "/rest/v1/games?id=eq.00000000-0000-0000-0000-000000000000";
    const juegoCambio = await pedir(ninguno, { metodo: "PATCH", cuerpo: { notes: "auditoria" } });
    const juegoBorrar = await pedir(ninguno, { metodo: "DELETE" });
    // juegos.sql takes every permission on `games` away from anonymous visitors. If one answers OK, the rules
    // still hide other people's games, but that permission should not be there.
    const permisos = [["leer", juegos], ["cambiar", juegoCambio], ["borrar", juegoBorrar]].filter(([, r]) => r.status < 300).map(([n]) => n);
    if (permisos.length && !filas(juegos).length) avisos.push(seg(`La tabla \`games\` deja intentar ${permisos.join(", ")} sin sesión (no se ve ni cambia nada, pero no debería). Vuelve a ejecutar \`supabase/juegos.sql\` del repositorio de juegos en Supabase → SQL Editor.`));
    // Its published files: public key only, no secret keys; and its address goes to https://.
    try {
      const cfgJ = {}; vm.createContext(cfgJ);
      vm.runInContext((await (await fetch(JUEGOS.web + "config.js")).text()).replace("window.MC_CONFIG", "this.c"), cfgJ);
      const kJ = cfgJ.c?.key || "";
      if (!/^sb_publishable_/.test(kJ) && !/"role":"anon"/.test(Buffer.from(kJ.split(".")[1] || "", "base64").toString()))
        errores.push(seg("La clave de `config.js` de la web de juegos no es la pública. ¡Cámbiala ya y regenera la secreta en Supabase!"));
    } catch (e) { avisos.push(seg(`No se pudo leer el config.js de la web de juegos: ${e.message.split("\n")[0]}`)); }
    const htmlJ = await (await fetch(JUEGOS.web)).text();
    if (/sb_secret_|service_role/.test(htmlJ)) errores.push(seg("La web de juegos publicada contiene una clave secreta de Supabase. Regenérala en Supabase y quítala del código."));
    const planoJ = await fetch(JUEGOS.web.replace("https://", "http://"), { redirect: "manual" }).catch(() => null);
    if (planoJ && !(planoJ.status >= 300 && planoJ.status < 400 && (planoJ.headers.get("location") || "").startsWith("https://")))
      errores.push(seg(`La web de juegos no redirige de http:// a https://. Marca «Enforce HTTPS» en GitHub → juegos → Settings → Pages.`));
    // Its repository (public): no secret keys in any file.
    try {
      const dir = fs.mkdtempSync("/tmp/juegos-");
      execFileSync("git", ["clone", "-q", "--depth", "1", `https://github.com/${JUEGOS.repo}.git`, dir], { stdio: "pipe" });
      try {
        const hallado = execFileSync("git", ["-C", dir, "grep", "-nIE",
          String.raw`github_pat_[A-Za-z0-9_]{20,}|ghp_[A-Za-z0-9]{30,}|sb_secret_[A-Za-z0-9_-]{10,}|[0-9]{8,10}:AA[A-Za-z0-9_-]{30,}|"role"\s*:\s*"service_role"`,
          "--", ".", ":!vendor"], { encoding: "utf8" });
        errores.push(seg(`Hay una clave secreta en el repositorio de juegos (cámbiala ya y quítala del código): ${hallado.split("\n")[0].split(":").slice(0, 2).join(":")}`));
      } catch (e) { if (e.status !== 1) throw e; }
    } catch (e) { avisos.push(seg(`No se pudo revisar el repositorio de juegos: ${e.message.split("\n")[0]}`)); }
    if (errores.length === antesJuegos) ok.push(seg("Web de juegos: sin sesión no se puede leer, añadir, cambiar ni borrar ningún juego, usa la clave pública, va por HTTPS y no hay claves secretas ni en la web ni en su repositorio."));

    if (errores.length === antes) ok.push(seg("Seguridad: no se pueden leer emails ni listar perfiles, las colecciones solo se ven por su nombre exacto, sin sesión no se puede escribir nada, todo va por HTTPS y no hay claves secretas en la web ni en el repositorio."));

    // Everything up to date: the copy of supabase-js in vendor/ against the latest published version.
    try {
      const local = (fs.readFileSync("vendor/supabase.js", "utf8").match(/supabase-js\/(\d+\.\d+\.\d+)/) || [])[1];
      const ultima = (await (await fetch("https://registry.npmjs.org/@supabase/supabase-js/latest")).json()).version;
      if (local && ultima && local !== ultima) avisos.push(`Hay una versión nueva de la librería de Supabase (${ultima}; la web usa ${local}). Pide que se actualice vendor/supabase.js.`);
      else if (local) ok.push(`La librería de Supabase está al día (${local}).`);
    } catch { avisos.push("No se pudo comprobar la versión de la librería de Supabase."); }
  } catch (e) { avisos.push(seg(`No se pudieron hacer las comprobaciones de seguridad: ${e.message.split("\n")[0]}`)); }
}

const estado = errores.length ? "❌ Hay errores" : avisos.length ? "⚠️ Todo funciona, con avisos" : "✅ Todo correcto";
const lista = a => a.map(x => `- ${x}`).join("\n");
const md = `## Auditoría semanal — ${new Date().toISOString().slice(0, 10)}\n\n**${estado}** (web revisada: ${BASE})\n\n` +
  (errores.length ? `### Errores\n${lista(errores)}\n\n` : "") +
  (avisos.length ? `### Avisos\n${lista(avisos)}\n\n` : "") +
  (acciones.length ? `### Se puede arreglar desde Telegram\n${lista(acciones.map(a => a.texto))}\n\n` : "") +
  `### Revisado sin problemas\n${lista(ok)}\n`;
// The fixes go at the end as a hidden comment, so /estado in the bot can offer the same buttons,
// and as a Telegram keyboard for the message the workflow sends.
fs.writeFileSync("auditoria.md", md + (acciones.length ? `\n<!-- acciones: ${JSON.stringify(acciones)} -->\n` : ""));
fs.writeFileSync("telegram-botones.json", JSON.stringify(acciones.length
  ? { inline_keyboard: acciones.map(a => [{ text: a.texto, callback_data: `fix:${a.id}` }]) } : {}));
console.log(md);
process.exit(errores.length ? 1 : 0);
