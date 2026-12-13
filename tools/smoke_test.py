"""Test de bout en bout de la chaîne de comm — SANS matériel.

Chaîne testée :
  simulator (mission complète, UDP) -> bridge (UDP -> DDS) -> ce script
  (abonné DDS) -> vérifications -> graphique PNG (backend Agg).

Usage :  .venv\\Scripts\\python tools\\smoke_test.py
Sortie : OK / échec + logs/smoke_test_plot.png
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("MPLBACKEND", "Agg")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))

import matplotlib.pyplot as plt  # noqa: E402

from sonde_comms import dds  # noqa: E402
from sonde_comms.packets import (  # noqa: E402
    frames_from_datagram,
    make_data_frame,
    make_status_frame,
    parse_frame,
    xor_checksum,
)
from sonde_comms.types import SondeSample, SondeStatus  # noqa: E402

UDP_PORT = 7891  # port de test (ne pas gêner un bridge déjà lancé)


def check_packets() -> None:
    """Vérifie l'encodage/analyse des trames (référence : docs/format_paquets.md)."""
    # checksum de la spec
    assert xor_checksum("PN07,S,DESCENT,35,11.85,0") == "3D"
    # trame complète qui passe l'aller-retour
    f = make_data_frame("PN07", 42, 183450, 19.98, 2.04, 18.6, 37.5, "LUX")
    assert f.startswith("$PN07,D,42,183450,19.98,2.04,18.6,37.5,LUX*"), f
    frame = parse_frame(f)
    assert frame is not None and frame.team_id == "PN07" and frame.seq == 42
    assert abs(frame.depth_m - 2.04) < 1e-9 and frame.light_unit == "LUX"
    # checksums invalides / formats invalides rejetés
    assert parse_frame(f.replace("*", "*FF")) is None
    assert parse_frame("$PN07,D,42,x,19.98,2.04,18.6,37.5,LUX*20") is None
    assert parse_frame("PN07,D,42,183450,19.98,2.04,18.6,37.5,LUX*20") is None
    # rafale de plusieurs trames dans un datagramme (replay)
    burst = ((make_status_frame("PN07", "SURFACE", 100, 11.42) + "\r\n"
              + make_data_frame("PN07", 1, 0, 0.00, 0.00, 19.0, 800.0, "LUX"))
             .encode("ascii"))
    frames = frames_from_datagram(burst)
    assert len(frames) == 2, frames
    # trame C
    cmd = parse_frame("$PN07,C,START,0*06")
    assert cmd is not None and cmd.command == "START" and cmd.param == 0
    print("packets           OK")


def wait_for_samples(r_sample, r_status, min_samples: int, timeout_s: float):
    samples: list[SondeSample] = []
    statuses: list[SondeStatus] = []
    deadline = time.time() + timeout_s
    quiet_since = None
    while time.time() < deadline:
        samples.extend(r_sample.take())
        statuses.extend(r_status.take())
        if len(samples) >= min_samples:
            if quiet_since is None:
                quiet_since = time.time()
            elif time.time() - quiet_since > 2.5:
                break  # plus rien de nouveau depuis 2,5 s : mission finie
        time.sleep(0.2)
    return samples, statuses


def make_plot(samples, path: Path) -> None:
    samples.sort(key=lambda s: s.t_ms)
    t = [s.t_ms / 1000.0 for s in samples]
    fig, axes = plt.subplots(3, 1, figsize=(10, 8), sharex=True)
    fig.suptitle("Test de bout en bout — simulateur → bridge → DDS → Matplotlib")
    axes[0].plot(t, [s.depth_m for s in samples], ".-")
    axes[0].set_ylabel("profondeur (m)")
    axes[0].invert_yaxis()
    axes[0].grid(alpha=0.3)
    axes[1].plot(t, [s.temperature_c for s in samples], ".-", color="tab:red")
    axes[1].set_ylabel("température (°C)")
    axes[1].grid(alpha=0.3)
    axes[2].plot(t, [s.light for s in samples], ".-", color="tab:orange")
    axes[2].set_ylabel("lumière (lux)")
    axes[2].set_xlabel("temps mission (s)")
    axes[2].grid(alpha=0.3)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    print(f"graphique          OK -> {path}")


def main() -> int:
    check_packets()

    # --- abonné DDS d'abord (pour ne rien manquer) --------------------------
    dp = dds.make_participant(0)
    r_sample = dds.sample_reader(dp)
    r_status = dds.status_reader(dp)

    # --- bridge en sous-processus ------------------------------------------
    bridge = subprocess.Popen(
        [sys.executable, "-m", "sonde_comms.bridge", "--udp-port", str(UDP_PORT)],
        cwd=str(ROOT / "python"),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    time.sleep(2.0)  # découverte DDS

    # --- simulateur : mission complète, accélérée ---------------------------
    print("simulation de la mission (accélérée) ...")
    sim = subprocess.run(
        [sys.executable, "-m", "sonde_comms.simulator",
         "--port", str(UDP_PORT), "--accel", "40", "--loop", "1", "--loss", "0"],
        cwd=str(ROOT / "python"),
        capture_output=True, text=True, timeout=120,
    )
    assert sim.returncode == 0, f"simulateur en échec:\n{sim.stdout}\n{sim.stderr}"

    samples, statuses = wait_for_samples(r_sample, r_status,
                                         min_samples=15, timeout_s=30)
    bridge.terminate()
    try:
        bridge.wait(5)
    except subprocess.TimeoutExpired:
        bridge.kill()

    # --- vérifications ------------------------------------------------------
    n_live = len(samples)
    print(f"reçu via DDS : {n_live} mesures, {len(statuses)} statuts")
    assert n_live >= 15, f"trop peu de mesures reçues ({n_live})"

    # trames valides côté bus : la trame brute doit se ré-analyser à l'identique
    for s in samples[:5]:
        frame = parse_frame(s.raw)
        assert frame is not None, f"trame brute corrompue: {s.raw}"
        assert abs(frame.depth_m - s.depth_m) < 1e-6

    # physique cohérente : pression ≈ profondeur × 9,81 kPa
    for s in samples:
        assert abs(s.pressure_kpa - s.depth_m * 9.81) < 1.0, \
            f"pression incohérente: {s.pressure_kpa} kPa pour {s.depth_m} m"
        assert 10.0 <= s.temperature_c <= 25.0
        assert 0 <= s.light <= 1200

    # états vus : au moins DESCENT, HOLD, ASCENT, SURFACE
    states = {st.state.name for st in statuses}
    assert {"DESCENT", "HOLD", "ASCENT", "SURFACE"} <= states, states

    # la mesure la plus profonde doit être proche de 4 m
    max_depth = max(s.depth_m for s in samples)
    assert 3.5 <= max_depth <= 4.2, f"profondeur max {max_depth} inattendue"

    make_plot(samples, ROOT / "logs" / "smoke_test_plot.png")
    print("\nTOUS LES TESTS SONT PASSÉS — chaîne complète OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
