#!/usr/bin/env bash
# ============================================================
# Equipo 3 - BoliviaDistribución
# Fragmentación vertical de clientes + replicación lógica
# de productos_catalogo.
#
# Requisitos:
#   - Ejecutar desde la raíz del repositorio.
#   - .env con PG_USER, PG_PASSWORD y PG_DB.
#   - Los seis servicios Docker deben estar activos.
#   - Haber ejecutado previamente:
#       ./scripts/aplicar_fragmentacion.sh
#   - Ejecutar antes de que el Equipo 5 cargue productos en
#     los nodos suscriptores.
#
# Este script NO modifica la fragmentación horizontal ni FDW.
# No usa DROP ... CASCADE para evitar borrar dependencias.
# ============================================================

set -Eeuo pipefail
cd "$(dirname "$0")/.."
source .env

: "${PG_USER:?Falta PG_USER en .env}"
: "${PG_PASSWORD:?Falta PG_PASSWORD en .env}"
: "${PG_DB:?Falta PG_DB en .env}"

psql_nodo() {
  local nodo="$1"
  shift
  docker compose exec -T "$nodo" \
    psql -X -U "$PG_USER" -d "$PG_DB" -v ON_ERROR_STOP=1 "$@"
}

valor_nodo() {
  local nodo="$1"
  local sql="$2"
  docker compose exec -T "$nodo" \
    psql -X -U "$PG_USER" -d "$PG_DB" -v ON_ERROR_STOP=1 -tAc "$sql" \
    | tr -d '[:space:]'
}

echo ">>> 1. Comprobando que los seis nodos estén activos"
for i in 1 2 3 4 5 6; do
  if ! docker compose ps --services --status running | grep -qx "nodo$i"; then
    echo "ERROR: nodo$i no está en ejecución." >&2
    echo "Ejecuta: docker compose up -d --wait" >&2
    exit 1
  fi
done
echo "    Los seis nodos están activos."

echo ">>> 2. Comprobando tablas requeridas"
for i in 1 2 3 4 5 6; do
  for tabla in clientes_financiero productos_catalogo; do
    existe=$(valor_nodo "nodo$i" \
      "SELECT to_regclass('public.$tabla') IS NOT NULL;")
    if [[ "$existe" != "t" ]]; then
      echo "ERROR: falta public.$tabla en nodo$i." >&2
      echo "Ejecuta primero: ./scripts/aplicar_fragmentacion.sh" >&2
      exit 1
    fi
  done
done
echo "    Las tablas requeridas existen en los seis nodos."

echo ">>> 3. Prevalidación para evitar pérdida o duplicación de datos"

# clientes_financiero debe estar centralizada en nodo1.
# No se elimina una tabla secundaria que contenga registros.
for i in 2 3 4 5 6; do
  filas=$(valor_nodo "nodo$i" \
    "SELECT count(*) FROM public.clientes_financiero;")
  if [[ "$filas" != "0" ]]; then
    echo "ERROR: nodo$i.clientes_financiero contiene $filas fila(s)." >&2
    echo "Migra y valida esos datos en nodo1 antes de volver a ejecutar." >&2
    exit 1
  fi
done

# La copia inicial de la replicación lógica necesita que las tablas
# de los suscriptores no tengan filas previas si aún no hay suscripción.
for i in 2 3 4 5 6; do
  suscripcion=$(valor_nodo "nodo$i" \
    "SELECT EXISTS (SELECT 1 FROM pg_subscription WHERE subname = 'sub_productos_n$i');")
  if [[ "$suscripcion" != "t" ]]; then
    filas=$(valor_nodo "nodo$i" \
      "SELECT count(*) FROM public.productos_catalogo;")
    if [[ "$filas" != "0" ]]; then
      echo "ERROR: nodo$i.productos_catalogo contiene $filas fila(s) y aún no tiene la suscripción." >&2
      echo "Respalda/compara esos datos y deja la tabla lista para la copia inicial antes de continuar." >&2
      exit 1
    fi
  fi
done
echo "    No se detectaron datos que el script deba borrar."

echo ">>> 4. Aplicando fragmentación vertical de clientes"

# El fragmento financiero queda centralizado en nodo1.
# Se usa DROP sin CASCADE: si hay dependencias, PostgreSQL detendrá
# el proceso en vez de eliminarlas silenciosamente.
for i in 2 3 4 5 6; do
  psql_nodo "nodo$i" -q <<'SQL'
DROP TABLE IF EXISTS public.clientes_financiero;
SQL
  echo "    clientes_financiero retirada de nodo$i"
done

# Verificación: tabla presente en nodo1 y ausente en nodos 2..6.
central=$(valor_nodo nodo1 \
  "SELECT to_regclass('public.clientes_financiero') IS NOT NULL;")
[[ "$central" == "t" ]] || {
  echo "ERROR: clientes_financiero no está disponible en nodo1." >&2
  exit 1
}
for i in 2 3 4 5 6; do
  existe=$(valor_nodo "nodo$i" \
    "SELECT to_regclass('public.clientes_financiero') IS NOT NULL;")
  [[ "$existe" == "f" ]] || {
    echo "ERROR: clientes_financiero todavía existe en nodo$i." >&2
    exit 1
  }
done
echo "    Fragmentación vertical verificada."

echo ">>> 5. Configurando publicación lógica en nodo1"

# PG_USER es el usuario de PostgreSQL creado por POSTGRES_USER.
# En la imagen oficial, ese usuario es el administrador inicial.
# La conexión de los suscriptores usa las credenciales del .env.
psql_nodo nodo1 -q <<'SQL'
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_publication WHERE pubname = 'pub_productos'
  ) THEN
    CREATE PUBLICATION pub_productos
      FOR TABLE public.productos_catalogo;
  ELSIF NOT EXISTS (
    SELECT 1
    FROM pg_publication_tables
    WHERE pubname = 'pub_productos'
      AND schemaname = 'public'
      AND tablename = 'productos_catalogo'
  ) THEN
    ALTER PUBLICATION pub_productos
      ADD TABLE public.productos_catalogo;
  END IF;
END
$$;
SQL
echo "    Publicación pub_productos lista."

echo ">>> 6. Creando suscripciones en nodos 2 al 6"

# Escapa valores para conninfo de libpq (comillas simples y barras).
conn_escape() {
  local value="$1"
  value="${value//\\/\\\\}"
  value="${value//\'/\\\'}"
  printf "'%s'" "$value"
}

CONNINFO="host=nodo1 port=5432 dbname=$(conn_escape "$PG_DB") user=$(conn_escape "$PG_USER") password=$(conn_escape "$PG_PASSWORD")"

for i in 2 3 4 5 6; do
  nombre="sub_productos_n$i"
  existe=$(valor_nodo "nodo$i" \
    "SELECT EXISTS (SELECT 1 FROM pg_subscription WHERE subname = '$nombre');")

  if [[ "$existe" == "t" ]]; then
    echo "    $nombre ya existe; no se duplica."
    continue
  fi

  # La variable psql :'conninfo' se convierte en literal SQL seguro.
  psql_nodo "nodo$i" -q -v conninfo="$CONNINFO" <<SQL
CREATE SUBSCRIPTION $nombre
  CONNECTION :'conninfo'
  PUBLICATION pub_productos
  WITH (copy_data = true, create_slot = true, enabled = true);
SQL
  echo "    $nombre creada en nodo$i"
done

echo ">>> 7. Verificación final"

pub=$(valor_nodo nodo1 \
  "SELECT EXISTS (SELECT 1 FROM pg_publication WHERE pubname = 'pub_productos');")
[[ "$pub" == "t" ]] || {
  echo "ERROR: no se encontró pub_productos en nodo1." >&2
  exit 1
}

for i in 2 3 4 5 6; do
  sus=$(valor_nodo "nodo$i" \
    "SELECT count(*) FROM pg_subscription WHERE subname = 'sub_productos_n$i';")
  if [[ "$sus" != "1" ]]; then
    echo "ERROR: no se encontró la suscripción esperada en nodo$i." >&2
    exit 1
  fi
done

echo
echo "RESULTADO: configuración del Equipo 3 aplicada."
echo " - clientes_financiero: centralizada en nodo1."
echo " - productos_catalogo: publicada desde nodo1 y suscrita en nodos 2..6."
echo
echo "Nota: la sincronización inicial puede tardar. Verifica el estado"
echo "de las suscripciones y la llegada de datos antes de darla por concluida."
