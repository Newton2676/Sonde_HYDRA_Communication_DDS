#!/usr/bin/env bash
# =============================================================================
# Génère les types Python depuis idl/sonde.idl vers python/generated/
# (nécessite .venv avec le paquet `cyclonedds` installé — cf. README)
#
# Le compilateur idlc est embarqué dans le wheel cyclonedds ; il a besoin de :
#   - le python du venv en tête de PATH (il appelle `python -m cyclonedds.__idlc__`)
#   - le dossier cyclonedds.libs en PATH (DLLs cycloneddsidl.dll + ddsc.dll)
# =============================================================================
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV="$ROOT/.venv"

if [ ! -f "$VENV/Scripts/python.exe" ] && [ ! -f "$VENV/bin/python" ]; then
  echo "ERREUR: venv introuvable. Lancez d'abord:" >&2
  echo "  python -m venv .venv && .venv/Scripts/python -m pip install -r python/requirements.txt" >&2
  exit 1
fi

# idlc.exe (Windows) ou idlc (Linux/macOS) dans le wheel cyclonedds
IDLC="$(find "$VENV" -path "*cyclonedds/.libs/idlc*" -type f | head -n1)"
if [ -z "$IDLC" ]; then
  echo "ERREUR: idlc introuvable dans le venv (cyclonedds installé ?)" >&2
  exit 1
fi
LIBS="$(dirname "$IDLC" | sed 's|cyclonedds/\.libs|cyclonedds.libs|')"

rm -rf "$ROOT/python/generated/sonde"
mkdir -p "$ROOT/python/generated"

# Le backend py écrit les fichiers relativement au répertoire courant
cd "$ROOT/python/generated"
PATH="$VENV/Scripts:$VENV/bin:$LIBS:$PATH" "$IDLC" -l py "$ROOT/idl/sonde.idl"

echo "Types générés dans python/generated/sonde/:"
ls -1 sonde/
