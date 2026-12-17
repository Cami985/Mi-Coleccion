-- Aviso por Telegram cuando alguien se registra (pegar entero en Supabase → SQL Editor → Run; se puede ejecutar más de una vez)
--
-- Al crearse una cuenta nueva (en la web de cartas o en la de juegos, comparten cuentas), la base de datos
-- avisa a la función telegram-bot enviándole solo el identificador interno de la cuenta. La función comprueba
-- con Supabase que esa cuenta existe y se acaba de crear, y entonces te escribe por Telegram.
-- Si el aviso falla, el registro sigue adelante igual: nunca impide que alguien se registre.

create extension if not exists pg_net with schema extensions;

create or replace function public.avisar_registro()
returns trigger
language plpgsql security definer set search_path = public
as $$
begin
  begin
    perform net.http_post(
      url := 'https://ldjxonmaqorxgfcrdpfn.supabase.co/functions/v1/telegram-bot',
      body := jsonb_build_object('tipo', 'nuevo_usuario', 'user_id', new.id),
      headers := '{"Content-Type": "application/json"}'::jsonb
    );
  exception when others then
    null;  -- sin aviso, pero el registro no falla
  end;
  return new;
end;
$$;
revoke all on function public.avisar_registro() from public, anon, authenticated;

drop trigger if exists avisar_registro on auth.users;
create trigger avisar_registro
  after insert on auth.users
  for each row execute function public.avisar_registro();
