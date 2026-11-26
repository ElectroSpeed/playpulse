#!/usr/bin/env bash
# ===========================================================================
# Execute cql/queries.cql sur le noeud 1 et affiche chaque requete avec son
# resultat (option --echo de cqlsh).
#   ./scripts/run_queries.sh                 # affichage a l'ecran
#   ./scripts/run_queries.sh > docs/queries_output.txt
# ===========================================================================
set -euo pipefail
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.."

NODE1="playpulse-cassandra1"
docker cp cql/queries.cql "$NODE1":/tmp/queries.cql
docker exec "$NODE1" cqlsh 127.0.0.1 9042 --echo -f /tmp/queries.cql
