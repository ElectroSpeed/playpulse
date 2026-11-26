#!/usr/bin/env bash
# ===========================================================================
# PlayPulse - script de clustering Cassandra (2 noeuds Docker)
#
#   ./scripts/cluster.sh            # = start : demarre, attend, status, schema
#   ./scripts/cluster.sh status     # nodetool status + describecluster
#   ./scripts/cluster.sh schema     # (re)applique cql/schema.cql
#   ./scripts/cluster.sh cqlsh      # ouvre un shell CQL sur le noeud 1
#   ./scripts/cluster.sh stop       # arrete les conteneurs (donnees conservees)
#   ./scripts/cluster.sh reset      # supprime conteneurs ET volumes (repart de zero)
#
# Sous Windows : lancer depuis Git Bash (Docker Desktop demarre).
# ===========================================================================
set -euo pipefail

# Git Bash convertit les chemins "/tmp/..." en chemins Windows : on le desactive.
export MSYS_NO_PATHCONV=1

cd "$(dirname "$0")/.."            # racine du depot, quel que soit le dossier courant

NODE1="playpulse-cassandra1"
NODE2="playpulse-cassandra2"
EXPECTED_NODES=2
TIMEOUT_S="${TIMEOUT_S:-420}"      # temps max d'attente du cluster (secondes)

log()  { printf '\n\033[1;36m[cluster]\033[0m %s\n' "$*"; }
fail() { printf '\n\033[1;31m[cluster] ERREUR :\033[0m %s\n' "$*" >&2; exit 1; }

require_docker() {
  command -v docker >/dev/null 2>&1 || fail "docker introuvable dans le PATH."
  docker info >/dev/null 2>&1      || fail "le daemon Docker ne repond pas (Docker Desktop est-il lance ?)."
}

# Nombre de noeuds a l'etat UN (Up/Normal) vus par le noeud 1
count_up_normal() {
  docker exec "$NODE1" nodetool status 2>/dev/null | grep -c '^UN' || true
}

# Le noeud repond-il aux requetes CQL ? ($1 = conteneur, $2 = port CQL)
cql_ready() {
  docker exec "$1" cqlsh 127.0.0.1 "$2" -e "SELECT release_version FROM system.local" >/dev/null 2>&1
}

wait_for_cluster() {
  log "Attente des ${EXPECTED_NODES} noeuds (UN + CQL), timeout ${TIMEOUT_S}s..."
  local start=$SECONDS up=0
  while (( SECONDS - start < TIMEOUT_S )); do
    up=$(count_up_normal)
    if [[ "$up" -ge "$EXPECTED_NODES" ]] && cql_ready "$NODE1" 9042 && cql_ready "$NODE2" 9043; then
      log "Cluster pret : ${up} noeuds UN en $(( SECONDS - start ))s."
      return 0
    fi
    printf '  ... %3ss ecoulees, noeuds UN : %s/%s\n' "$(( SECONDS - start ))" "${up:-0}" "$EXPECTED_NODES"
    sleep 10
  done
  docker compose ps
  fail "le cluster n'est pas pret apres ${TIMEOUT_S}s (voir 'docker compose logs')."
}

show_status() {
  log "nodetool status (vu depuis ${NODE1})"
  docker exec "$NODE1" nodetool status
  log "nodetool describecluster (accord sur la version de schema)"
  docker exec "$NODE1" nodetool describecluster | sed -n '1,25p'
}

apply_schema() {
  log "Application de cql/schema.cql"
  docker cp cql/schema.cql "$NODE1":/tmp/schema.cql
  docker exec "$NODE1" cqlsh 127.0.0.1 9042 -f /tmp/schema.cql
  # Les 2 noeuds doivent partager la meme version de schema avant d'ecrire
  docker exec "$NODE1" nodetool describecluster | grep -A3 'Schema versions' || true
  log "Tables du keyspace playpulse :"
  docker exec "$NODE1" cqlsh 127.0.0.1 9042 -e "DESCRIBE TABLES" -k playpulse
}

cmd_start() {
  require_docker
  log "Demarrage du cluster (docker compose up -d)"
  # docker compose demarre cassandra1, attend son healthcheck, puis cassandra2.
  docker compose up -d
  wait_for_cluster
  show_status
  apply_schema
  log "Termine. Etape suivante : python ingest/seed.py --reset"
}

case "${1:-start}" in
  start)  cmd_start ;;
  status) require_docker; show_status ;;
  schema) require_docker; apply_schema ;;
  wait)   require_docker; wait_for_cluster ;;
  cqlsh)  require_docker; docker exec -it "$NODE1" cqlsh 127.0.0.1 9042 -k playpulse ;;
  stop)   require_docker; docker compose stop ;;
  reset)  require_docker; docker compose down -v; log "Conteneurs et volumes supprimes." ;;
  *)      fail "commande inconnue '$1' (start|status|schema|wait|cqlsh|stop|reset)" ;;
esac
