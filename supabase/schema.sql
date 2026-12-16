-- Mi Colección: tablas y seguridad (pegar entero en Supabase → SQL Editor → Run)

-- Perfil de cada usuario: si su colección se puede ver públicamente y con qué nombre corto
create table if not exists public.profiles (
  user_id uuid primary key references auth.users on delete cascade,
  slug text unique,
  public boolean not null default false,
  created_at timestamptz not null default now()
);

-- Documentos de cada usuario: cartas (cards), precios (prices) y estado/histórico (meta)
create table if not exists public.docs (
  user_id uuid not null default auth.uid() references auth.users on delete cascade,
  coll text not null check (coll in ('cards','prices','meta')),
  id text not null,
  data jsonb not null,
  updated_at timestamptz not null default now(),
  primary key (user_id, coll, id)
);

alter table public.profiles enable row level security;
alter table public.docs enable row level security;

-- Perfiles: cada uno ve el suyo; los públicos los ve cualquiera
drop policy if exists "perfil propio o publico" on public.profiles;
create policy "perfil propio o publico" on public.profiles for select
  using (public or user_id = auth.uid());
drop policy if exists "crear mi perfil" on public.profiles;
create policy "crear mi perfil" on public.profiles for insert
  with check (user_id = auth.uid());
drop policy if exists "editar mi perfil" on public.profiles;
create policy "editar mi perfil" on public.profiles for update
  using (user_id = auth.uid()) with check (user_id = auth.uid());

-- Documentos: leer los propios o los de un perfil público
drop policy if exists "leer propios o publicos" on public.docs;
create policy "leer propios o publicos" on public.docs for select
  using (user_id = auth.uid()
         or exists (select 1 from public.profiles p where p.user_id = docs.user_id and p.public));
-- Escribir: solo tus propias cartas (precios y estado los escribe la tarea automática)
drop policy if exists "crear mis cartas" on public.docs;
create policy "crear mis cartas" on public.docs for insert
  with check (user_id = auth.uid() and coll = 'cards');
drop policy if exists "editar mis cartas" on public.docs;
create policy "editar mis cartas" on public.docs for update
  using (user_id = auth.uid() and coll = 'cards') with check (user_id = auth.uid() and coll = 'cards');
drop policy if exists "borrar mis cartas" on public.docs;
create policy "borrar mis cartas" on public.docs for delete
  using (user_id = auth.uid() and coll = 'cards');

grant select on public.profiles, public.docs to anon, authenticated;
grant insert, update on public.profiles to authenticated;
grant insert, update, delete on public.docs to authenticated;
grant all on public.profiles, public.docs to service_role;

-- Imágenes de las cartas: carpeta pública de solo lectura (solo la tarea automática sube)
insert into storage.buckets (id, name, public) values ('img', 'img', true)
  on conflict (id) do update set public = true;
