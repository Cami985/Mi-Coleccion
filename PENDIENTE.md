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

Aparcado: hacerlo cuando tcgtracker.es ya funcione con GitHub Pages, para no mezclar cambios de DNS.

- **Objetivo:** que el repositorio (el código) sea privado sin pagar GitHub Pro. La web seguiría siendo pública en tcgtracker.es.
- **Cómo:** conectar Cloudflare Pages a la cuenta de GitHub, publicar desde el repositorio privado (sin paso de compilación,
  carpeta raíz) y poner el dominio tcgtracker.es en Cloudflare (cambiar los DNS en Hostinger según indique Cloudflare).
- Las rutas /<usuario> dependen de `404.html` (GitHub Pages lo sirve para páginas que no existen): en Cloudflare habrá que
  comprobarlo o añadir un `_redirects` equivalente.
- Las tareas automáticas (precios, catálogo, auditoría) siguen en GitHub Actions: en privado hay 2.000 minutos/mes gratis
  y se gastan unos 800.
- Al final: poner el repositorio en privado, quitar el dominio de GitHub Pages y actualizar Supabase (Site URL / Redirect URLs) si cambia algo.
