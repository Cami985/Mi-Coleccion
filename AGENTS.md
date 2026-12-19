# Guía para agentes (Codex, Claude, etc.)

Documento de traspaso: todo lo necesario para mantener esta web. Léelo entero antes de cambiar nada.
Ideas aprobadas para más adelante: `PENDIENTE.md`.

## Cómo trabajar con la persona dueña de la web

- **Idioma:** habla siempre en **español**, y escribe en español los mensajes de commit, las pull requests y los textos de la web.
  Los comentarios del código pueden ir en inglés, como los que ya hay.
- **Persona no técnica**, que muchas veces trabaja desde el **móvil**. Explica cada paso manual con detalle:
  dónde pulsar, qué pegar, qué debería salir. Da enlaces directos.
- **Nada de IA ni tokens en las automatizaciones.** La auditoría, el bot y las tareas automáticas no usan ningún modelo
  de IA. No añadas nada que gaste tokens o cueste dinero sin preguntar antes.
- **Secretos:** nunca en el código, en el chat ni en un commit. Van en los secretos del repositorio de GitHub o en los
  secretos de las Edge Functions de Supabase. Si la persona dueña pega uno en el chat, recomiéndale regenerarlo.
- **Flujo de cambios:** trabaja en una rama y abre una pull request; la persona dueña la fusiona. No subas directamente a `main`
  salvo que te lo pida.
- **Después de cada cambio,** comprueba que funciona (por ejemplo lanzando la auditoría, ver más abajo) y di claramente
  qué pasos manuales quedan, por ejemplo un SQL que ejecutar o una función que volver a publicar.

## Qué es

Web para guardar colecciones de cartas **Pokémon**, **Riftbound** y **Dragon Ball Super** (Masters y Fusion World) con su valor de mercado. Varios usuarios (la persona dueña y
sus amigos); cada uno gestiona su colección, y una colección pública se ve en solo lectura con su nombre de usuario exacto.

- **Web:** https://tcgtracker.es (dominio propio, archivo `CNAME`; DNS en Hostinger). Colecciones: `https://tcgtracker.es/<usuario>`,
  por ejemplo https://tcgtracker.es/carles. La dirección antigua `https://cami985.github.io/tcg/` redirige al dominio.
- **Repositorio:** https://github.com/Cami985/tcg (público). Hay otra web de la misma persona, **juegos**
  (https://github.com/Cami985/juegos), que comparte el proyecto de Supabase y las cuentas de usuario (ver más abajo).

## Arquitectura

Web **estática, sin paso de compilación**, publicada con **GitHub Pages** desde `main` (carpeta raíz, `.nojekyll`).

| Archivo | Qué es |
|---|---|
| `index.html` | Toda la web: HTML, CSS y JS en un solo archivo (colección, filtros, buscador, alta/edición de cartas, perfil, cuenta). Incluye el tema claro/oscuro (sigue al sistema si no se ha elegido; se guarda en `localStorage`, clave `tcg-theme`) y el selector de estilo 🎨 (Grafito, Pokémon, TCG y Dragon Ball; la persona dueña no quiere más de 2 o 3 extra). En el desplegable de precios, CardTrader sale como «ofertas desde», por idioma y estado; el precio principal es el de Cardmarket. |
| `entrar.html` | Página de inicio de sesión y registro (email y contraseña). |
| `404.html` | GitHub Pages no tiene la página `/<usuario>`: este 404 redirige a `/?u=<usuario>` y la web vuelve a mostrar `/<usuario>`. Funciona en el dominio propio (`/`) y en github.io (`/tcg/`). |
| `config.js` | URL de Supabase y **clave pública** (publishable). Son públicas a propósito: la seguridad está en las reglas de la base de datos. |
| `sets.js`, `cards.js` | Catálogo Pokémon (`SETS`, `CARDS`, `PRINTED`). Lo amplía solo la tarea «Catálogo» (desde TCGdex). Hay sets hechos a mano que TCGdex no tiene: `metal` (cartas metálicas) y `151c` (Collect 151, chino simplificado, de CardTrader; su precio e imagen salen de CardTrader según `CT_PK_SETS` en `scripts/refresh_prices.py`). |
| `rb.js` | Catálogo Riftbound (`RB_SETS`, `RB_CARDS`, `RB_PRINTED`). |
| `db.js` | Catálogo Dragon Ball Super (Masters y Fusion World, de CardTrader; ~15.000 cartas, ~230 KB comprimido). **No se carga con la página**: `loadDb()` lo descarga solo al abrir «Añadir/Editar carta» (si el juego elegido no es Pokémon ni Riftbound) y lo une a `SETS`/`CARDS`/`PRINTED`. Formato compacto: `DB_CARDS[setId] = [id, nombre, rareza (índice en DB_R), producto de Cardmarket o 0, blueprint de CardTrader]`; el número impreso es el id hasta `~`. |
| `pka.js` | Colecciones Pokémon que no están en TCGdex en inglés: **japonesas y asiáticas** (y unas pocas solo francesas), de CardTrader (~530 sets, ~39.000 cartas, ~460 KB comprimido). Como `db.js`, **no se carga con la página**: `loadPa()` lo descarga al abrir «Añadir/Editar carta» de Pokémon. `PA_SETS = ["ct"+expansión de CardTrader, nombre, "", serie (Japón, China…), cartas, expansión, idioma por defecto]`, `PA_CARDS[setId] = [número impreso, nombre, producto de Cardmarket o 0, blueprint]`, `PA_SKIP` = expansiones ya revisadas que no van aquí. Lo amplía la tarea «Catálogo» (`asia()` en `scripts/catalogo.py`). Precio e imagen: `ct_pk_exp()` en `scripts/refresh_prices.py`. |
| `vendor/supabase.js` | Cliente de Supabase (copia local). |
| `img/` | Imágenes de la propia web. |
| `scripts/` | Python y Node de las tareas automáticas (ver más abajo). |
| `supabase/` | SQL de la base de datos y la función del bot de Telegram. |
| `CLAUDE.md`, `.claude/agents/` | Solo para Claude Code: reparto del trabajo entre modelos (subagentes `lector` y `programador`). Otros agentes, como Codex, pueden ignorarlos; las reglas del proyecto están en este archivo. |

## Supabase

- **Proyecto:** «Mi-Coleccion», `https://ldjxonmaqorxgfcrdpfn.supabase.co`, plan gratuito (500 MB de base de datos y 1 GB de archivos).
- **Cuentas:** email y contraseña, con **confirmación por email activada**. En Authentication → URL Configuration:
  Site URL `https://cami985.github.io/tcg/` y Redirect URL `https://cami985.github.io/tcg/**`.
  **Pendiente:** cuando tcgtracker.es funcione, poner Site URL `https://tcgtracker.es/` y añadir `https://tcgtracker.es/**`.
- **Tablas:**
  - `profiles` (`user_id`, `slug` = nombre de usuario, `public`): una fila por usuario.
  - `docs` (`user_id`, `coll`, `id`, `data` jsonb): `coll` es `cards` (cartas, las escribe el usuario), `prices` y `meta`
    (precios e histórico, los escribe la tarea de precios con la clave secreta). Cada carta lleva `reverse` y `holo`
    (acabado Holo reverse / Holo, casillas del formulario, solo Pokémon): cambian el precio que se busca.
  - `games`: es de la **web de juegos**, no de esta. No la toques desde aquí.
  - Bucket de Storage `img` (público, solo lectura): imágenes de las cartas; solo la tarea automática sube archivos.
- **Seguridad (RLS):** cada usuario solo lee y escribe lo suyo. Nadie puede listar perfiles. Una colección pública solo se lee
  pidiéndola por su nombre exacto: la web manda la cabecera `x-tcg-user` y la función `requested_owner()` la valida;
  `profile_by_slug(s)` busca un perfil público por su nombre exacto. Los emails y contraseñas los gestiona Supabase Auth
  y no están en ninguna tabla propia.
- **SQL** (se ejecuta a mano en Supabase → SQL Editor; todos se pueden volver a ejecutar sin problema). Orden:
  1. `supabase/schema.sql`: tablas, reglas básicas y bucket.
  2. `supabase/privacidad.sql`: perfiles no listables y colecciones solo por nombre exacto.
  3. `supabase/validacion.sql`: trigger que impide guardar cartas inventadas o mal formadas (juegos `pk`, `rb` y `db`; nombre hasta 120 caracteres).
  4. `supabase/estadisticas.sql`: función `bot_estadisticas()` (solo números, solo para la clave secreta) para el bot.
  5. `supabase/aviso-registro.sql`: trigger en `auth.users` que avisa al bot cuando alguien se registra.
  6. `supabase/limites.sql` (después de `validacion.sql`): máximo 20.000 cartas por usuario, id de carta de hasta 100 caracteres
     y nombre de usuario con las mismas reglas que la web (restricciones `NOT VALID`: no se revisan las filas que ya existen).
- **Si cambias la estructura de la base de datos,** añade o modifica un `.sql` en `supabase/` y dile a la persona dueña que lo ejecute.
  No puedes ejecutar SQL desde fuera: no hay clave de administración de la cuenta de Supabase.

## Tareas automáticas (GitHub Actions, `.github/workflows/`)

| Workflow | Cuándo | Qué hace |
|---|---|---|
| `precios.yml` («Precios») | Cada día ~06:17 (completa) y cada hora (solo cartas nuevas) | `scripts/sync.py` + `scripts/refresh_prices.py`: precios de Cardmarket (guía oficial; Dragon Ball usa la guía 13 y la imagen de CardTrader), TCGdex, TCGplayer (en euros con el cambio del BCE) y CardTrader. Una vez al mes hace un commit pequeño (`.ultima-actualizacion`) para que GitHub no pause las tareas programadas. Lee las cartas por páginas de 1.000 (límite de Supabase); si una fuente falla, la carta conserva su precio anterior. Si falla en `main`, avisa por Telegram con botón para repetir. |
| `catalogo.yml` («Catálogo») | Lunes ~04:23 | `scripts/catalogo.py`: añade sets y cartas nuevos (Pokémon de TCGdex, Riftbound de dotgg, Dragon Ball de CardTrader con `CARDTRADER_TOKEN`). Solo añade, nunca cambia ni borra. Si falla una parte, guarda las demás, sale en rojo y avisa por Telegram (en `main`). |
| `auditoria.yml` («Auditoría semanal») | Lunes ~08:23 y a mano | Ver «Auditoría». |
| `copia.yml` («Copia de seguridad») | Cada día ~03:41 y a mano | `scripts/copia.py`: copia de `profiles`, `docs`, `games`, las cuentas (sin contraseñas) y las imágenes del bucket `img`, **cifrada** con `BACKUP_PASSWORD` (el repositorio es público). Se guarda 30 días como «artifact» de la ejecución. Para abrirla: `openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -in copia-FECHA.tar.gz.enc \| tar xz`. Supabase gratis no hace copias propias. Para restaurarla: `scripts/restaurar.py` (por defecto solo simula; escribe con `--aplicar`; ver `--help`). Si falla en `main`, avisa al momento por Telegram con un botón para repetirla. |
| `bot-telegram.yml` («Configurar bot de Telegram») | Solo a mano | Conecta el bot con la función de Supabase y pone el menú de órdenes. Con «Solo comprobar» no cambia nada: muestra el estado de la conexión y hace una prueba. |

**Secretos del repositorio** (Settings → Secrets and variables → Actions). Solo se listan los nombres:
- `SUPABASE_SECRET_KEY`: clave secreta de Supabase (precios).
- `CARDTRADER_TOKEN`: API de CardTrader (opcional).
- `TELEGRAM_TOKEN`: token del bot (de @BotFather). Debe ser **una sola línea**, sin texto extra.
- `TELEGRAM_CHAT_ID`: chat de la persona dueña, al que el bot escribe.
- `BACKUP_PASSWORD`: contraseña con la que se cifran las copias de seguridad. Sin ella la copia falla (y la auditoría avisa).

`.github/dependabot.yml` abre cada mes una pull request si hay versiones nuevas de las acciones de los workflows.

## Auditoría semanal (`scripts/auditoria.mjs`)

Sin IA. Se ejecuta con Node y Playwright en GitHub Actions contra la web publicada (`https://tcgtracker.es/`):
1. Sintaxis de los JS (`node --check`) y de los Python (`py_compile`).
2. Coherencia del catálogo: sets repetidos o mal formados, cartas de sets que no existen y sets sin cartas.
3. Navegador: portada (ordenador y móvil), `entrar.html` y la colección `carles` (cambiable con la variable `USUARIO`).
   Busca errores de JS, peticiones fallidas, imágenes rotas y scroll horizontal. El 404 inicial de `/<usuario>` es esperado.
4. Ejecuciones en `main` (las de prueba desde una rama no cuentan) de los últimos 7 días de «Precios», del despliegue de Pages, de «Catálogo» y de «Copia de seguridad».
   Un fallo cuenta como error solo si la última ejecución también falló.
5. 🔒 Seguridad como visitante anónimo, solo con la clave pública: no se leen emails, no se listan perfiles, `profile_by_slug`
   no acepta comodines, sin nombre no se leen cartas, sin sesión no se escribe ni se sube nada, `bot_estadisticas` no es
   accesible, la web no contiene claves secretas y la confirmación por email sigue activa. Además: `http://` redirige a
   `https://` y ninguna página carga nada por `http://`, y no hay claves secretas en ningún archivo del repositorio.
6. Versión de `vendor/supabase.js` frente a la última publicada (aviso si hay una nueva).
7. **Web de juegos** (https://cami985.github.io/juegos/, repositorio `Cami985/juegos`): que carga sin errores (ordenador y móvil),
   que sus tareas automáticas no fallan, y 🔒 que sin sesión no se puede leer, añadir, cambiar ni borrar nada de la tabla `games`,
   que su `config.js` lleva la clave pública, que va por HTTPS y que no hay claves secretas en la web ni en su repositorio.
   Sus fallos no tienen botón de arreglo en Telegram (el bot solo actúa sobre `tcg`).

**Arreglos desde Telegram (sin IA):** si encuentra un fallo con solución conocida, el informe lleva botones que el bot
ejecuta: reintentar «Precios», lanzar «Catálogo», repetir una publicación fallida de Pages o lanzar «Copia de seguridad».
Lo que no tenga arreglo conocido, la persona dueña lo pasa a un agente.

**Resultado:** el informe (`auditoria.md`) se publica como comentario en el issue fijo «Informes de auditoría»
(etiqueta `informe-auditoria`, ahora el #5; GitHub lo manda por email) y por Telegram. Si hay errores, la ejecución sale en rojo.
Si se lanza desde una rama que no es `main`, no publica nada: sirve para probar cambios.
**Si la persona dueña cambia su nombre de usuario,** actualiza el `carles` de `scripts/auditoria.mjs`.

## Bot de Telegram (`supabase/functions/telegram-bot/index.ts`)

Edge Function de Supabase (Deno), sin IA. Órdenes: `/auditoria` (lanza el workflow de auditoría), `/estado` (último informe),
`/usuarios` (cuentas y actividad, separando cartas y juegos), `/almacenamiento` (base de datos por web, imágenes y tamaño de los
repositorios `tcg` y `juegos`), `/copia` (última copia de seguridad, tamaño y cuántas hay guardadas; con botón si falló) y `/ayuda`. Cada lunes llega solo el informe de la auditoría.
También avisa de cada registro nuevo (con el email enmascarado, por ejemplo `c***@g***.com`).

- **Botones:** `callback_data` = `fix:precios`, `fix:catalogo`, `fix:copia` o `fix:publicar:<id de la ejecución>`; cualquier otra
  forma se rechaza. El webhook debe incluir `callback_query` en `allowed_updates` (lo pone «Configurar bot de Telegram»).
- **Seguridad:** solo responde al chat `TELEGRAM_CHAT_ID`, y solo acepta llamadas de Telegram con la cabecera
  `X-Telegram-Bot-Api-Secret-Token` igual al **sha256 (hex) del token del bot**. El workflow la configura con `setWebhook`.
  «Verify JWT» está **desactivado** en esta función: Telegram no manda JWT.
- **Secretos de la función** (Supabase → Edge Functions → Secrets): `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID` y `GITHUB_TOKEN`
  (token *fine-grained* de GitHub con «Actions: read and write» solo en `tcg`, para `/auditoria`; con la caducidad que se eligió al crearlo; recomendado 1 año).
  `SUPABASE_URL` y la clave secreta las pone Supabase solo.
- **Publicar cambios:** no hay CLI ni clave de administración. La persona dueña pega el código en Supabase → Edge Functions →
  `telegram-bot` → editor → Deploy. Dale el enlace «raw» del archivo en la rama. Si cambias el menú de órdenes, que ejecute también
  «Configurar bot de Telegram».
- **Si deja de responder:** ejecuta «Configurar bot de Telegram» con «Solo comprobar» y mira `last_error_message`.
  Un 401 casi siempre es que el `TELEGRAM_TOKEN` de Supabase no es idéntico al de GitHub.

## Cómo comprobar que todo va bien

- Lanzar la auditoría: Actions → «Auditoría semanal» → Run workflow, o `/auditoria` en el bot. Debe salir «✅ Todo correcto».
- Probar cambios de la auditoría sin publicar el informe: lanzarla desde tu rama (`ref` = la rama).

## Seguridad: estado y pendiente

- **Decidido:** sin comprobación anti-bots (CAPTCHA) en los formularios; la persona dueña no la quiere. No la añadas sin preguntar.
- **Decidido:** «Prevent use of leaked passwords» de Supabase sigue desactivado: solo existe en el plan Pro (de pago).
- **Decidido:** nada de archivos falsos ni trampas en el repositorio para despistar a quien lo copie: confundirían a los agentes
  que lo mantienen. La protección es `LICENSE` (todos los derechos reservados) y, más adelante, el repositorio privado (`PENDIENTE.md`).

- **Hecho:** HTTPS vigilado por la auditoría; ninguna clave secreta en el repositorio ni en su historial; copia de seguridad diaria
  cifrada; Dependabot y aviso de versión de supabase-js; los errores de la web solo muestran mensajes amables (el detalle va a la
  consola del navegador); las contraseñas nuevas piden al menos 8 caracteres en la web.
- **Hecho en paneles (diciembre de 2026):** HTTPS forzado, secreto `BACKUP_PASSWORD` (sin esa contraseña las copias no se abren: debe estar en un gestor de
  contraseñas de la persona dueña), límite de intentos de inicio de sesión en Supabase (recomendado: 15 cada 5 minutos), ramas viejas borradas
  y «Automatically delete head branches» activado.

## Pendiente

- **Contraseña mínima de 8 caracteres** en Supabase → Authentication → Providers → Email (si no está hecho).
- **Token `GITHUB_TOKEN` del bot:** se pegó una vez en un chat; conviene regenerarlo y actualizarlo en Supabase.
- **Supabase → URL Configuration:** si no está hecho, poner Site URL `https://tcgtracker.es/` y añadir `https://tcgtracker.es/**`.
- **Ideas aprobadas:** ver `PENDIENTE.md` (avisos por email de subidas de precio con Brevo; pasar el código a privado con Cloudflare Pages).
