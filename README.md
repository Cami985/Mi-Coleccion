# TCG

Colección de cartas Pokémon y Riftbound, con su valor de mercado.

**Web:** https://tcgtracker.es · cada colección pública en `https://tcgtracker.es/<usuario>` (por ejemplo https://tcgtracker.es/carles).

- **Web:** GitHub Pages (`index.html`) con dominio propio `tcgtracker.es` (archivo `CNAME`). La página principal no muestra cartas: cada uno entra o crea su cuenta, y las colecciones visibles se abren con el nombre de usuario exacto, en solo lectura.
- **Datos:** Supabase (tablas y reglas de seguridad en `supabase/schema.sql`). Cada usuario solo puede cambiar sus propias cartas.
- **Precios:** `.github/workflows/precios.yml` ejecuta `scripts/sync.py` cada día (todas las cartas) y cada hora (solo las nuevas o cambiadas); al añadir una carta Pokémon, la web ya muestra al momento su precio provisional de TCGdex. Fuentes: índice oficial de Cardmarket, TCGdex, TCGplayer (en euros con el cambio del BCE) y CardTrader.

Secretos del repositorio (Settings → Secrets and variables → Actions):
- `SUPABASE_SECRET_KEY`: la Secret key del proyecto de Supabase (obligatoria).
- `CARDTRADER_TOKEN`: la clave de la API de CardTrader (opcional, para el precio en tu idioma).

**© 2026 tcgtracker.es. Todos los derechos reservados.** El código es visible solo para publicar la web; no se puede copiar ni reutilizar (ver `LICENSE`).
