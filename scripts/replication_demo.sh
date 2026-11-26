#!/usr/bin/env bash
# ===========================================================================
# PlayPulse - demonstration de la replication (RF = 2) et des niveaux de coherence
#
#   ./scripts/replication_demo.sh          # demo complete (~3 min)
#   ./scripts/replication_demo.sh quick    # seulement : noeud 2 arrete, ONE vs QUORUM
#
# Rappel : RF = 2 -> chaque ligne existe sur les 2 noeuds.
#   ONE    : 1 replique doit repondre    -> fonctionne avec 1 noeud sur 2
#   QUORUM : floor(RF/2)+1 = 2 repliques -> exige les 2 noeuds (lecture ET ecriture)
# Avec un noeud arrete, l'echec de QUORUM est le comportement ATTENDU.
# ===========================================================================
set -uo pipefail                    # pas de -e : certaines requetes DOIVENT echouer
export MSYS_NO_PATHCONV=1           # Git Bash : ne pas convertir les chemins /...
cd "$(dirname "$0")/.."

NODE1="playpulse-cassandra1"; PORT1=9042
NODE2="playpulse-cassandra2"; PORT2=9043
PLAYER="c01f36bf-3e6d-458b-b367-c28de1b294de"   # WildWizard625 (seed 42)
DAY="2026-11-14"
DEMO_DAY="2026-11-26"                            # hors de la periode analysee
DEMO_SESSION="0b5c1d2e-3f40-4a51-8b62-7c83d94e5f99"
READ="SELECT COUNT(*) AS nb_evenements FROM events_by_player_day WHERE player_id = ${PLAYER} AND day = '${DAY}';"
WRITE="INSERT INTO events_by_player_day (player_id, day, event_ts, event_type, session_id, latency_ms)
VALUES (${PLAYER}, '${DEMO_DAY}', '${DEMO_DAY} 21:00:00.000+0000', 'debug', ${DEMO_SESSION}, 250) USING TTL 3600;"
READ_DEMO="SELECT event_ts, event_type, TTL(latency_ms) AS ttl_s FROM events_by_player_day WHERE player_id = ${PLAYER} AND day = '${DEMO_DAY}';"

step() { printf '\n\033[1;33m=== %s ===\033[0m\n' "$*"; }
info() { printf '\033[0;36m> %s\033[0m\n' "$*"; }

# cql <conteneur> <port> <requetes>
cql() { docker exec "$1" cqlsh 127.0.0.1 "$2" -k playpulse -e "$3" 2>&1; }

# Attend que <observateur> voie au moins <n> noeuds UN
wait_up_count() {
  local observer=$1 expected=$2 n
  for _ in $(seq 1 60); do
    n=$(docker exec "$observer" nodetool status 2>/dev/null | grep -c '^UN')
    [[ "$n" -ge "$expected" ]] && return 0
    sleep 5
  done
  echo "timeout en attendant ${expected} noeud(s) UN"; return 1
}

# Attend que <observateur> voie un noeud DN (Down)
wait_down() {
  for _ in $(seq 1 30); do
    docker exec "$1" nodetool status 2>/dev/null | grep -q '^DN' && return 0
    sleep 2
  done
}

# Attend que le noeud reponde en CQL
wait_cql() {
  for _ in $(seq 1 60); do
    docker exec "$1" cqlsh 127.0.0.1 "$2" -e "SELECT now() FROM system.local" >/dev/null 2>&1 && return 0
    sleep 3
  done
}

step "0. Etat initial : 2 noeuds Up/Normal"
docker exec "$NODE1" nodetool status
info "Repliques de la partition (WildWizard625, ${DAY}) :"
docker exec "$NODE1" nodetool getendpoints playpulse events_by_player_day "${PLAYER}:${DAY}"
info "-> 2 adresses : la partition est stockee sur les 2 noeuds (RF = 2)."

step "1. Les 2 noeuds en ligne : ONE et QUORUM fonctionnent"
cql "$NODE1" $PORT1 "CONSISTENCY ONE; ${READ}"
cql "$NODE1" $PORT1 "CONSISTENCY QUORUM; ${READ}"

step "2. Arret du noeud 2 (docker stop ${NODE2})"
docker stop "$NODE2" >/dev/null
wait_down "$NODE1"
docker exec "$NODE1" nodetool status | grep -E '^(UN|DN)'

step "3. Noeud 2 arrete : lecture en CONSISTENCY ONE -> OK"
cql "$NODE1" $PORT1 "CONSISTENCY ONE; ${READ}"
info "La replique du noeud 1 suffit : la donnee reste disponible."

step "4. Noeud 2 arrete : lecture en CONSISTENCY QUORUM -> ECHEC attendu"
cql "$NODE1" $PORT1 "CONSISTENCY QUORUM; ${READ}"
info "QUORUM exige 2 repliques vivantes, il n'y en a qu'une : Cassandra refuse"
info "(Unavailable) plutot que de renvoyer une reponse dont la coherence n'est pas garantie."

step "5. Noeud 2 arrete : ecriture en QUORUM -> ECHEC attendu, en ONE -> OK"
cql "$NODE1" $PORT1 "CONSISTENCY QUORUM; ${WRITE}"
info "Meme regle en ecriture : 2 accuses de reception impossibles avec 1 noeud."
cql "$NODE1" $PORT1 "CONSISTENCY ONE; ${WRITE}"
info "En ONE l'ecriture est acceptee. Le noeud 1 garde un 'hint' (l'ecriture"
info "manquee) qu'il rejouera vers le noeud 2 a son retour : c'est le hinted handoff."
info "La preuve qu'il a ete livre est faite a l'etape 7 (lecture sur le noeud 2 seul)."

if [[ "${1:-full}" == "quick" ]]; then
  step "Redemarrage du noeud 2"
  docker start "$NODE2" >/dev/null
  wait_up_count "$NODE1" 2 && wait_cql "$NODE2" $PORT2
  docker exec "$NODE1" nodetool status | grep -E '^(UN|DN)'
  exit 0
fi

step "6. Redemarrage du noeud 2 : il rejoint l'anneau et recoit les hints"
docker start "$NODE2" >/dev/null
wait_up_count "$NODE1" 2 && wait_cql "$NODE2" $PORT2
info "On laisse 15 s au noeud 1 pour rejouer ses hints vers le noeud 2..."
sleep 15
docker exec "$NODE1" nodetool status | grep -E '^(UN|DN)'

step "7. Preuve de la replication : on arrete le noeud 1 et on lit sur le noeud 2 seul"
docker stop "$NODE1" >/dev/null
wait_down "$NODE2"
docker exec "$NODE2" nodetool status | grep -E '^(UN|DN)'
info "Donnees du seed, lues sur le noeud 2 uniquement (ONE) :"
cql "$NODE2" $PORT2 "CONSISTENCY ONE; ${READ}"
info "Ligne ecrite pendant que le noeud 2 etait arrete (livree par hinted handoff) :"
cql "$NODE2" $PORT2 "CONSISTENCY ONE; ${READ_DEMO}"
info "Et QUORUM echoue de nouveau (1 replique vivante sur 2) :"
cql "$NODE2" $PORT2 "CONSISTENCY QUORUM; ${READ}"

step "8. Retour a la normale"
docker start "$NODE1" >/dev/null
wait_up_count "$NODE2" 2 && wait_cql "$NODE1" $PORT1
cql "$NODE1" $PORT1 "DELETE FROM events_by_player_day WHERE player_id = ${PLAYER} AND day = '${DEMO_DAY}';" >/dev/null
docker exec "$NODE1" nodetool status
info "Bilan : avec RF = 2, chaque noeud possede 100 % des donnees ('Owns 100%')."
info "ONE privilegie la disponibilite ; QUORUM garantit la coherence (W + R > RF)"
info "mais ne tolere aucune panne quand RF = 2 (il faudrait RF = 3 pour cela)."
