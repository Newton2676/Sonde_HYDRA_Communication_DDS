"""Logger CSV — souscrit au bus DDS et journalise tout dans des fichiers CSV.

Deux fichiers créés dans logs/<session>/ :
  - samples.csv : toutes les mesures (trames D), une ligne par échantillon
  - status.csv  : les changements d'état de la sonde (trames S)

Utilisation (depuis python/) :
    python -m sonde_comms.logger_csv
    python -m sonde_comms.logger_csv --outdir logs --domain 0
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from datetime import datetime
from pathlib import Path

from . import dds
from .types import SondeSample, SondeStatus

SAMPLE_HEADER = ["rx_time", "team_id", "seq", "t_ms", "pressure_kpa",
                 "depth_m", "temperature_c", "light", "light_unit", "raw"]
STATUS_HEADER = ["rx_time", "team_id", "state", "piston_pct", "battery_v",
                 "error_flags", "raw"]

# logs/ à la racine du projet, quel que soit le répertoire de lancement
PROJECT_LOGS = Path(__file__).resolve().parent.parent.parent / "logs"


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Journalisation CSV des données de la sonde (bus DDS)")
    ap.add_argument("--outdir", default=str(PROJECT_LOGS),
                    help="dossier de sortie (défaut logs/ du projet)")")
    ap.add_argument("--domain", type=int, default=0, help="domaine DDS (défaut 0)")
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="affiche chaque ligne enregistrée")
    args = ap.parse_args()

    session = f"session_{datetime.now():%Y%m%d_%H%M%S}"
    outdir = Path(args.outdir) / session
    outdir.mkdir(parents=True, exist_ok=True)
    path_samples = outdir / "samples.csv"
    path_status = outdir / "status.csv"

    dp = dds.make_participant(args.domain)
    r_sample = dds.sample_reader(dp)
    r_status = dds.status_reader(dp)

    # buffering=1 : flush ligne par ligne (rien à perdre si crash/fermeture)
    f_samples = open(path_samples, "w", newline="", encoding="utf-8", buffering=1)
    f_status = open(path_status, "w", newline="", encoding="utf-8", buffering=1)
    w_samples = csv.writer(f_samples)
    w_status = csv.writer(f_status)
    w_samples.writerow(SAMPLE_HEADER)
    w_status.writerow(STATUS_HEADER)

    n_samples = n_status = 0
    print(f"Logger actif -> {outdir} (Ctrl+C pour arrêter)", flush=True)
    try:
        while True:
            now = time.strftime("%H:%M:%S")
            for s in r_sample.take():
                if not isinstance(s, SondeSample):
                    continue
                w_samples.writerow([now, s.team_id, s.seq, s.t_ms,
                                     f"{s.pressure_kpa:.2f}", f"{s.depth_m:.2f}",
                                     f"{s.temperature_c:.1f}", f"{s.light:.1f}",
                                     s.light_unit.name, s.raw])
                n_samples += 1
                if args.verbose:
                    print(f"[D] {s.raw}", flush=True)
            for st in r_status.take():
                if not isinstance(st, SondeStatus):
                    continue
                w_status.writerow([now, st.team_id, st.state.name,
                                   f"{st.piston_pct:.0f}", f"{st.battery_v:.2f}",
                                   st.error_flags, st.raw])
                n_status += 1
                if args.verbose:
                    print(f"[S] {st.raw}", flush=True)
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        f_samples.close()
        f_status.close()
        print(f"{n_samples} échantillons -> {path_samples}")
        print(f"{n_status} statuts      -> {path_status}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
