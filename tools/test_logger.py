"""Test du logger CSV — bridge + logger + simulateur en sous-processus.

Usage :  .venv\\Scripts\\python tools\\test_logger.py
Vérifie que les données DDS arrivent bien dans samples.csv / status.csv.
"""
from __future__ import annotations

import csv
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYTHON_DIR = ROOT / "python"
UDP_PORT = 7892


def stop(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()


def main() -> int:
    logs = ROOT / "logs" / "test_logger"
    if logs.exists():
        for f in logs.glob("*.csv"):
            f.unlink()

    bridge = subprocess.Popen(
        [sys.executable, "-m", "sonde_comms.bridge", "--udp-port", str(UDP_PORT)],
        cwd=PYTHON_DIR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    logger = subprocess.Popen(
        [sys.executable, "-m", "sonde_comms.logger_csv", "--outdir", str(logs)],
        cwd=PYTHON_DIR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    time.sleep(2.0)  # découverte DDS

    sim = subprocess.run(
        [sys.executable, "-m", "sonde_comms.simulator",
         "--port", str(UDP_PORT), "--accel", "60", "--loop", "1", "--loss", "0"],
        cwd=PYTHON_DIR, capture_output=True, text=True, timeout=60)
    assert sim.returncode == 0, f"simulateur en échec:\n{sim.stdout}{sim.stderr}"

    time.sleep(3.0)  # laisser le logger écrire
    stop(logger)
    stop(bridge)

    samples_csv = next(logs.glob("*/samples.csv"), None)
    status_csv = next(logs.glob("*/status.csv"), None)
    assert samples_csv, "samples.csv introuvable"
    assert status_csv, "status.csv introuvable"

    with open(samples_csv, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    with open(status_csv, encoding="utf-8") as f:
        st_rows = list(csv.DictReader(f))

    print(f"samples.csv : {len(rows)} lignes")
    print(f"status.csv  : {len(st_rows)} lignes")
    assert len(rows) >= 15, f"trop peu d'échantillons ({len(rows)})"
    assert len(st_rows) >= 8, f"trop peu de statuts ({len(st_rows)})"

    row = rows[-1]
    print("dernière ligne samples.csv :", row["raw"])
    assert row["team_id"] == "PN07" and row["depth_m"] is not None

    states = {r["state"] for r in st_rows}
    assert {"DESCENT", "SURFACE"} <= states, states
    print("LOGGER OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
