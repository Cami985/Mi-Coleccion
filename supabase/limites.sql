-- Límites por usuario (pegar entero en Supabase → SQL Editor → Run; se puede ejecutar más de una vez)
--
-- Ejecútalo DESPUÉS de validacion.sql (orden: schema.sql → privacidad.sql → validacion.sql → limites.sql).
-- El plan gratuito de Supabase tiene 500 MB: esto evita que un solo usuario (o alguien que se salte la web) llene la base de datos.
--   * Máximo 20.000 cartas por usuario (no afecta a la tarea automática ni a editar cartas que ya existen).
--   * El id de cada carta no puede pasar de 100 caracteres.
--   * El nombre de usuario (slug) debe cumplir las mismas reglas que la web y no ser un nombre reservado.
-- Las restricciones se añaden como NOT VALID: se aplican a lo que se guarde a partir de ahora, pero las filas que ya
-- existen NO se vuelven a comprobar (así no bloquean nada).

-- Índice para contar rápido las cartas de un usuario (la clave primaria ya empieza por user_id, coll; esto es por si faltara)
create index if not exists docs_user_coll_idx on public.docs (user_id, coll);

create or replace function public.check_card_limit()
returns trigger
language plpgsql
as $$
begin
  -- Same distinction as check_card() in validacion.sql: the automatic task (service key) is not limited.
  if new.coll <> 'cards' or current_user in ('service_role', 'postgres') then
    return new;
  end if;
  -- The web saves with upsert, which fires BEFORE INSERT even when the card already exists: editing is always allowed.
  if exists (select 1 from public.docs d where d.user_id = new.user_id and d.coll = new.coll and d.id = new.id) then
    return new;
  end if;
  if (select count(*) from public.docs d where d.user_id = new.user_id and d.coll = 'cards') >= 20000 then
    raise exception 'Has llegado al límite de 20.000 cartas';
  end if;
  return new;
end
$$;

drop trigger if exists check_card_limit on public.docs;
create trigger check_card_limit before insert on public.docs
  for each row execute function public.check_card_limit();

do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'docs_card_id_len' and conrelid = 'public.docs'::regclass) then
    alter table public.docs add constraint docs_card_id_len
      check (coll <> 'cards' or length(id) <= 100) not valid;
  end if;
  -- Same rule as SLUG_RE and RESERVED in index.html (slug is stored in lowercase). Existing rows are not rechecked.
  if not exists (select 1 from pg_constraint where conname = 'profiles_slug_format' and conrelid = 'public.profiles'::regclass) then
    alter table public.profiles add constraint profiles_slug_format
      check (slug is null or (slug ~ '^[a-z0-9][a-z0-9_-]{2,19}$'
        and slug not in ('entrar','index','404','img','vendor','scripts','supabase'))) not valid;
  end if;
end
$$;
