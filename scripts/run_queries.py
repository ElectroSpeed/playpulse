"""Execute cql/queries.cql requete par requete et ecrit docs/queries_output.md.

cqlsh -f n'affiche que les resultats ; ce script garde chaque requete, son
commentaire et son resultat cote a cote, pour la documentation.

    python scripts/run_queries.py
"""
import sys
from pathlib import Path

from cassandra import ConsistencyLevel
from cassandra.query import SimpleStatement

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ingest"))
from db import get_session  # noqa: E402


def strip_comment(line: str) -> str:
    """Retire un commentaire de fin de ligne ('--'), sauf s'il est dans une chaine '...'."""
    in_string = False
    for i, char in enumerate(line):
        if char == "'":
            in_string = not in_string
        elif not in_string and line.startswith("--", i):
            return line[:i]
    return line


def split_statements(text: str) -> list[tuple[list[str], str]]:
    """Decoupe le fichier CQL en (lignes de commentaire, requete).

    Une requete se termine par ';' ; un BATCH se termine par 'APPLY BATCH;'.
    """
    blocks, comment, current, in_batch = [], [], [], False
    for line in text.splitlines():
        stripped = line.strip()
        if not current:
            if stripped.startswith("--"):
                text_part = stripped[2:].strip()
                if text_part.strip("-="):        # on ignore les lignes de tirets
                    comment.append(text_part)
                continue
            if not stripped:
                continue
        # on retire un commentaire de fin de ligne ("CONSISTENCY ONE;  -- ...")
        code = strip_comment(line).rstrip()
        current.append(code)
        code = code.strip()
        if code.upper().startswith("BEGIN"):
            in_batch = True
        if code.endswith(";") and (not in_batch or code.upper().startswith("APPLY BATCH")):
            blocks.append((comment, "\n".join(current)))
            comment, current, in_batch = [], [], False
    return blocks


def format_rows(result) -> str:
    """Tableau texte aligne, comme cqlsh."""
    columns = result.column_names or []
    rows = [["null" if v is None else str(v) for v in row] for row in result]
    if not columns:
        return "(ok)"
    widths = [max([len(c)] + [len(r[i]) for r in rows]) for i, c in enumerate(columns)]
    lines = [" | ".join(c.ljust(w) for c, w in zip(columns, widths)),
             "-+-".join("-" * w for w in widths)]
    lines += [" | ".join(v.ljust(w) for v, w in zip(r, widths)) for r in rows]
    lines.append(f"\n({len(rows)} rows)")
    return "\n".join(lines)


def main() -> int:
    session = get_session(keyspace=None)
    consistency = ConsistencyLevel.ONE
    blocks = split_statements((ROOT / "cql" / "queries.cql").read_text(encoding="utf-8"))
    out = ["# Sortie de cql/queries.cql", "",
           "Genere par `python scripts/run_queries.py` (chaque requete est suivie de son resultat).", ""]
    errors = 0
    for comment, statement in blocks:
        keyword = statement.split()[0].upper()
        if keyword == "USE":
            session.set_keyspace(statement.split()[1].rstrip(";"))
            continue
        if comment:
            out += ["> " + line for line in comment] + [""]
        out += ["```sql", statement, "```"]
        if keyword == "CONSISTENCY":
            level = statement.split()[1].rstrip(";").upper()
            consistency = ConsistencyLevel.name_to_value[level]
            out += ["```text", f"Consistency level set to {level}.", "```", ""]
            continue
        try:
            result = session.execute(SimpleStatement(statement.rstrip(";"), consistency_level=consistency))
            output = format_rows(result)
        except Exception as exc:                 # on documente aussi les erreurs
            output = f"ERREUR : {exc}"
            errors += 1
        out += ["```text", output, "```", ""]

    target = ROOT / "docs" / "queries_output.md"
    target.write_text("\n".join(out), encoding="utf-8")
    print(f"{len(blocks)} instructions executees, {errors} erreur(s) -> {target.relative_to(ROOT)}")
    session.cluster.shutdown()
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
