-- Validación de cartas en la base de datos (pegar entero en Supabase → SQL Editor → Run; se puede ejecutar más de una vez)
--
-- La web ya solo deja guardar cartas que existen en su catálogo. Esto impide además, aunque alguien se salte la web
-- y escriba directamente en la base de datos, guardar idiomas, estados o cantidades inventados, textos larguísimos
-- o datos con otra forma, ni marcar como «comprobada» una carta especial (eso solo lo hace la tarea automática). No afecta a las cartas ya guardadas hasta que se editen, ni a la tarea automática de precios.

create or replace function public.check_card()
returns trigger
language plpgsql
as $$
declare
  d jsonb := new.data;
begin
  if new.coll <> 'cards' or current_user in ('service_role', 'postgres') then
    return new;
  end if;
  if jsonb_typeof(d) <> 'object' or length(d::text) > 4000 then
    raise exception 'Carta no válida';
  end if;
  if coalesce(d->>'lang', '') not in ('Español','Inglés','Japonés','Francés','Alemán','Italiano','Portugués','Coreano','Chino') then
    raise exception 'Idioma no válido';
  end if;
  if coalesce(d->>'cond', '') not in ('MT','NM','EX','GD','LP','PL','PO') then
    raise exception 'Estado no válido';
  end if;
  if jsonb_typeof(d->'qty') is distinct from 'number'
     or (d->>'qty')::numeric < 1 or (d->>'qty')::numeric > 999
     or (d->>'qty')::numeric <> trunc((d->>'qty')::numeric) then
    raise exception 'Cantidad no válida';
  end if;
  if length(coalesce(d->>'name', '')) not between 1 and 120
     or length(coalesce(d->>'setName', '')) > 120
     or length(coalesce(d->>'number', '')) > 20
     or coalesce(d->>'setId', '') !~ '^[a-z0-9.-]{0,20}$'
     or coalesce(d->>'game', 'pk') not in ('pk', 'rb', 'db') then
    raise exception 'Datos de la carta no válidos';
  end if;
  -- "ver" (special card checked in Cardmarket) is only set by the automatic task. A user may keep it when editing
  -- other things (quantity, condition...), but not when the name or the Cardmarket ID change.
  if tg_op = 'UPDATE' and old.data->>'ver' = 'true'
     and old.data->>'name' is not distinct from d->>'name'
     and old.data->>'cmId' is not distinct from d->>'cmId' then
    new.data := d || '{"ver": true}'::jsonb;
  else
    new.data := d - 'ver';
  end if;
  return new;
end
$$;

drop trigger if exists check_card on public.docs;
create trigger check_card before insert or update on public.docs
  for each row execute function public.check_card();
