-- Estadísticas para el bot de Telegram, de las dos webs del proyecto: cartas (tcg) y juegos (pegar entero en Supabase → SQL Editor → Run; se puede ejecutar más de una vez)
--
-- Una sola función que devuelve números (nunca emails, nombres ni cartas concretas): cuántos usuarios hay,
-- cuántos han entrado últimamente y cuánto ocupa la base de datos y la carpeta de imágenes.
-- Solo la puede usar la clave secreta (la función del bot); los visitantes y usuarios de la web no.

create or replace function public.bot_estadisticas()
returns jsonb
language plpgsql stable security definer set search_path = public
as $$
declare
  j record;
begin
  -- public.games belongs to the other website: if it does not exist, those numbers are 0 instead of an error
  if to_regclass('public.games') is not null then
    execute 'select count(distinct user_id) as con_juegos, count(*) as juegos_total,
             pg_total_relation_size(''public.games'') as games_bytes from public.games' into j;
  else
    select 0 as con_juegos, 0 as juegos_total, 0 as games_bytes into j;
  end if;
  return jsonb_build_object(
    'usuarios',            (select count(*) from auth.users),
    'confirmados',         (select count(*) from auth.users where email_confirmed_at is not null),
    'activos_7d',          (select count(*) from auth.users where last_sign_in_at > now() - interval '7 days'),
    'activos_30d',         (select count(*) from auth.users where last_sign_in_at > now() - interval '30 days'),
    'nuevos_30d',          (select count(*) from auth.users where created_at > now() - interval '30 days'),
    'perfiles',            (select count(*) from public.profiles),
    'publicos',            (select count(*) from public.profiles where public),
    'con_cartas',          (select count(distinct user_id) from public.docs where coll = 'cards'),
    'cartas_distintas',    (select count(*) from public.docs where coll = 'cards'),
    'cartas_total',        (select coalesce(sum(greatest(case when data->>'qty' ~ '^\d{1,6}$' then (data->>'qty')::int else 1 end, 1)), 0)
                              from public.docs where coll = 'cards'),
    'con_juegos',          coalesce(j.con_juegos, 0),
    'juegos_total',        coalesce(j.juegos_total, 0),
    'games_bytes',         coalesce(j.games_bytes, 0),
    'bd_bytes',            pg_database_size(current_database()),
    'docs_bytes',          pg_total_relation_size('public.docs'),
    'imagenes_archivos',   (select count(*) from storage.objects),
    'imagenes_bytes',      (select coalesce(sum((metadata->>'size')::bigint), 0) from storage.objects)
  );
end
$$;
revoke all on function public.bot_estadisticas() from public, anon, authenticated;
grant execute on function public.bot_estadisticas() to service_role;
