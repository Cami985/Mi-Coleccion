-- Máxima privacidad (pegar entero en Supabase → SQL Editor → Run; se puede ejecutar más de una vez)
--
-- Antes: cualquiera podía pedir a la base de datos la lista de perfiles públicos y las cartas de todos ellos.
-- Ahora:
--   * Nadie puede listar perfiles: cada usuario solo lee el suyo.
--   * Un perfil público solo se encuentra con su nombre de usuario EXACTO (función profile_by_slug).
--   * Las cartas, precios e histórico de una colección pública solo se pueden leer si se pide esa colección
--     por su nombre exacto (la web lo envía en la cabecera x-tcg-user). Sin el nombre no se ve nada.
--   * Las colecciones privadas solo las ve su dueño.

-- Busca un perfil público por su nombre exacto (no admite comodines ni listas)
create or replace function public.profile_by_slug(s text)
returns table (user_id uuid, slug text)
language sql stable security definer set search_path = public
as $$
  select p.user_id, p.slug from public.profiles p
  where p.public and p.slug = lower(s)
$$;
revoke all on function public.profile_by_slug(text) from public;
grant execute on function public.profile_by_slug(text) to anon, authenticated;

-- Dueño de la colección pública que pide la web (cabecera x-tcg-user), o null
create or replace function public.requested_owner()
returns uuid
language sql stable security definer set search_path = public
as $$
  select p.user_id from public.profiles p
  where p.public
    and p.slug = lower(nullif(coalesce(current_setting('request.headers', true)::json ->> 'x-tcg-user', ''), ''))
$$;
revoke all on function public.requested_owner() from public;
grant execute on function public.requested_owner() to anon, authenticated;

-- Perfiles: cada uno ve solo el suyo
drop policy if exists "perfil propio o publico" on public.profiles;
drop policy if exists "solo mi perfil" on public.profiles;
create policy "solo mi perfil" on public.profiles for select
  using (user_id = auth.uid());

-- Documentos: los propios, o los de la colección pública pedida por su nombre exacto
drop policy if exists "leer propios o publicos" on public.docs;
drop policy if exists "leer propios o el publico pedido" on public.docs;
create policy "leer propios o el publico pedido" on public.docs for select
  using (user_id = auth.uid() or user_id = (select public.requested_owner()));
