-- =====================================================================
-- Sistema de Gestión de Clases UVM · cambios en Supabase (dic 2026)
-- Ejecutar en Supabase > SQL Editor. Las partes A y B se pueden correr
-- en cualquier momento. La parte C (seguridad) SOLO después de poner la
-- llave service_role en los secretos de Streamlit (ver nota).
-- =====================================================================

-- ---------------- A. Campos propios (la app los usa si existen) ----------------
-- Tipo de alta de cada clase (Nueva materia, Reposición/adelanto, Cambio interno TyL,
-- Eventos u otros, Reserva de escenario).
alter table clases            add column if not exists tipo_alta text;
alter table clases_archivadas add column if not exists tipo_alta text;
-- OJO: si la función archivar_clase / recuperar_clase copia filas con "select *",
-- las dos tablas deben tener las mismas columnas en el mismo orden (por eso se agrega a ambas).

-- Edificios a cargo de cada prefecto (antes iban escritos al final del nombre).
create table if not exists prefecto_edificios (
  usuario     text primary key,
  edificios   text not null,          -- ej. 'J, K'
  actualizado timestamptz default now()
);

-- ---------------- B. Bitácora de cambios (quién agrega/modifica/elimina) ----------------
create table if not exists bitacora (
  id bigint generated always as identity primary key,
  fecha timestamptz not null default now(),
  usuario text,
  rol text,
  accion text not null,
  objeto text not null,
  crn integer,
  periodo_id text,
  detalle text
);
create index if not exists bitacora_fecha_idx on bitacora (fecha desc);

-- Opcional: tipos de uso permitidos por materia (catálogo SZATUSO editable desde la app)
alter table materias add column if not exists tipos_uso_permitidos text;

-- ---------------- C. Seguridad: que la llave pública ya no pueda leer ni modificar ----------------
-- 1) Activar protección por filas (RLS) en TODAS las tablas del esquema public.
--    Sin políticas, la llave pública (anon) queda sin acceso; la llave service_role
--    (que usará la app desde el servidor de Streamlit) sí tiene acceso.
do $$
declare t record;
begin
  for t in select tablename from pg_tables where schemaname = 'public' loop
    execute format('alter table public.%I enable row level security', t.tablename);
  end loop;
end $$;

-- 2) Que la llave pública tampoco pueda ejecutar funciones (crear/eliminar usuarios, etc.)
--    ni leer vistas.
revoke execute on all functions in schema public from anon;
revoke select on all tables in schema public from anon;
alter default privileges in schema public revoke execute on functions from anon;
alter default privileges in schema public revoke select on tables from anon;

-- Para deshacer la parte C si algo falla (la app volvería a usar la llave pública):
--   do $$ declare t record; begin for t in select tablename from pg_tables where schemaname='public' loop
--     execute format('alter table public.%I disable row level security', t.tablename); end loop; end $$;
--   grant execute on all functions in schema public to anon;
--   grant select on all tables in schema public to anon;
