"""Accès aux types DDS générés depuis idl/sonde.idl.

Les types sont générés par `scripts/generate_types.bat|sh` dans
python/generated/sonde/. On ajoute ce dossier au sys.path pour que
`from sonde import SondeSample` fonctionne partout.
"""
from __future__ import annotations

import sys
from pathlib import Path

_GENERATED = Path(__file__).resolve().parent.parent / "generated"
if _GENERATED.is_dir():
    if str(_GENERATED) not in sys.path:
        sys.path.insert(0, str(_GENERATED))
    from sonde import LightUnit, SondeCommand, SondeSample, SondeState, SondeStatus
else:
    raise RuntimeError(
        "Types générés introuvables. Lancez scripts/generate_types.bat (ou .sh) "
         basès après avoir installé les dépendances (python/requirements.txt)."
   )

__all__ = [
    "LightUnit",
    "SondeCommand",
    "SondeSample",
    "SondeState",
    "SondeStatus",
]
