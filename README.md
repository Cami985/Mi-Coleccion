# Mi colección

Mi colección de cartas Pokémon y Riftbound, con su valor de mercado.

- **Web:** GitHub Pages (`index.html`). Los visitantes ven la colección pública en solo lectura; la dueña entra con su email para añadir y editar cartas.
- **Datos:** Supabase (tablas y reglas de seguridad en `supabase/schema.sql`). Cada usuario solo puede cambiar sus propias cartas.
- **Precios:** `.github/workflows/precios.yml` ejecuta `scripts/sync.py` cada día (todas las cartas) y cada 15 minutos (solo las nuevas o cambiadas). Fuentes: índice oficial de Cardmarket, TCGdex, TCGplayer (en euros con el cambio del BCE) y CardTrader.

Secretos del repositorio (Settings → Secrets and variables → Actions):
- `SUPABASE_SECRET_KEY`: la Secret key del proyecto de Supabase (obligatoria).
- `CARDTRADER_TOKEN`: la clave de la API de CardTrader (opcional, para el precio en tu idioma).
