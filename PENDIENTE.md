# Ideas pendientes

## Avisos por email cuando una carta sube de precio

Idea aprobada, para hacer más adelante.

- **Qué hace:** cada usuario elige en su **Perfil** un porcentaje (p. ej. 30 %) o lo deja desactivado.
  La tarea diaria de precios compara cada carta y, si su precio sube más de ese porcentaje, le manda **un email**
  con las cartas que han subido, cuánto y su precio nuevo.
- **Servicio de correo:** **Brevo** (gratis hasta 300 emails/día, sin dominio propio).
  Pasos de la usuaria: crear cuenta en brevo.com, verificar su email como remitente y crear una clave de API.
  La clave irá como secreto del repositorio (p. ej. `BREVO_API_KEY`), nunca en el chat ni en el código.
- **Por decidir:** con qué precio se compara:
  - hace 7 días (propuesta: detecta subidas de la semana; un +30 % en un día es muy raro),
  - el día anterior,
  - o el precio que tenía al añadirla a la colección.
- **Detalles previstos:**
  - Ignorar cartas baratas (p. ej. < 1 €) para no avisar de subidas de céntimos.
  - Avisar solo una vez por subida (guardar el último aviso de cada carta).
  - Guardar el porcentaje elegido en `profiles` (nueva columna; habrá que ejecutar un SQL en Supabase).
  - El email del usuario se obtiene con la clave secreta desde la tarea de GitHub, no desde la web.

## Código privado con Cloudflare Pages (gratis)

Ya se puede hacer: tcgtracker.es funciona. Pedido por la persona dueña para que no le copien la web (diciembre de 2026).

- **Objetivo:** que el repositorio (el código, los scripts, el SQL y la documentación) sea privado sin pagar GitHub Pro.
  La web sigue pública en tcgtracker.es y nadie pierde su cuenta ni sus cartas (los datos están en Supabase, no en GitHub).
- **Límite honesto:** el HTML, CSS y JS que ve el navegador siempre se pueden descargar desde la web; ser privado evita copiar
  el repositorio entero (tareas, catálogo, historial), no el aspecto de la página. La protección legal es `LICENSE`
  («todos los derechos reservados»), que permite pedir la retirada de una copia (DMCA en GitHub y en la mayoría de hostings).
- **Cómo:** conectar Cloudflare Pages a la cuenta de GitHub, publicar desde el repositorio privado (sin paso de compilación,
  carpeta raíz) y poner el dominio tcgtracker.es en Cloudflare (cambiar los DNS en Hostinger según indique Cloudflare).
  Para no cortar la web: primero comprobarla en la dirección `*.pages.dev` y solo después cambiar el dominio.
- Las rutas /<usuario> dependen de `404.html` (GitHub Pages lo sirve para páginas que no existen): en Cloudflare habrá que
  comprobarlo o añadir un `_redirects` equivalente (`/:usuario  /?u=:usuario  302`, sin tapar `entrar.html` ni los `.js`).
- **Minutos de GitHub Actions:** en privado hay 2.000 minutos/mes gratis. Medido en una semana de diciembre de 2026
  (con muchas pruebas): unos 700/mes, de los que ~270 son la publicación de GitHub Pages, que desaparece con Cloudflare.
- **Espacio de Actions:** en privado hay 500 MB gratis para «artifacts». Las copias de seguridad ocupan ~4 MB cada una × 30 días
  (~120 MB, y crece con las imágenes). Si se llena, la copia falla y avisa por Telegram: entonces bajar `retention-days`.
- **Qué hay que adaptar en el código al pasar a privado:**
  - `scripts/auditoria.mjs`: la comprobación de «pages build and deployment» → revisar el estado del despliegue de Cloudflare
    (estado del commit en GitHub o la API de Cloudflare); quitar el botón `publicar:<id>` del bot y de la auditoría.
  - Bot: el enlace «raw» para publicar la función ya no se abre sin sesión; la persona dueña, con su sesión de GitHub iniciada,
    abre el archivo y usa «Copy raw file». `/almacenamiento` sigue funcionando (el token del bot ya puede leer `tcg`).
  - El repositorio `juegos` también es público: decidir si se pasa a privado igual (misma idea, otra web de Cloudflare Pages).
- Al final: poner el repositorio en privado, quitar el dominio de GitHub Pages y actualizar Supabase (Site URL / Redirect URLs) si cambia algo.
