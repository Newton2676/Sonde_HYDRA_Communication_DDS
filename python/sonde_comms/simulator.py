"""Simulateur de la sonde — pour tester toute la chaîne sans matériel.

Rejoue la mission du CR (13/12) : descente à 2 m, tenue 30 s, descente à
4 m, remontée en mesurant tous les 50 cm, puis re-émission complète du
journal en surface (REPLAY), comme le fera la vraie sonde.

Par défaut le simulateur tourne en TEMPS RÉEL (~2 min par mission) avec
une cadence de trames comparable au firmware réel :
  - trame D à chaque mesure (palier 2 m, fond 4 m, tous les 50 cm en remontée)
  - trame S à chaque changement d'état + toutes les 5 s
  - rejeu du journal complet en surface (rafale)
  - latence ~0,15 s par trame (temps d'air LoRa + relais) et 1 % de pertes
    (accélérer avec --accel pour les tests, ex. --accel 60)

Envoie les trames en UDP (comme l'ESP station le fera depuis sa liaison
WiFi) vers le bridge (défaut 127.0.0.1:7667).

Utilisation (depuis python/) :
    python -m sonde_comms.simulator                # temps réel, 1 mission
    python -m sonde_comms.simulator --loop 2      # les 2 missions du CR
    python -m sonde_comms.simulator --accel 60    # démo accélérée
"""
from __future__ import annotations

import argparse
import math
import random
import socket
import sys
import time

from .packets import make_data_frame, make_status_frame

# --- physique (eau douce, étang/piscine) ------------------------------------
RHO_G = 9.81          # kPa par mètre d'eau douce
TEMP_SURFACE_C = 19.0
TEMP_GRADIENT = 0.8   # °C perdus par mètre
LIGHT_SURFACE_LUX = 800.0
LIGHT_EXTINCTION_K = 0.45  # décroissance exponentielle (Beer-Lambert)

# --- profil de mission (identique au firmware ESP32) --------------------------
DESCENT_SPEED_MS = 0.10   # m/s (à ajuster selon les essais de flottabilité)
ASCENT_SPEED_MS = 0.08    # m/s
MEAS_STEP_M = 0.50        # mesure tous les 50 cm en remontée
HOLD_DEPTH1_M = 2.0
HOLD_SECONDS = 30.0
TARGET_DEPTH_M = 4.0
STATUS_PERIOD_S = 5.0     # trame S périodique, comme le firmware
TICK_S = 1.0              # résolution de l'horloge du simulateur


def sensor_readings(depth_m: float) -> tuple[float, float, float, float]:
    """Retourne (pression_kPa, profondeur_m, température_°C, lumière_lux)."""
    depth_m = max(0.0, depth_m)
    pressure = depth_m * RHO_G + random.uniform(-0.15, 0.15)
    temp = (TEMP_SURFACE_C - TEMP_GRADIENT * depth_m
            + random.uniform(-0.1, 0.1))
    light = (LIGHT_SURFACE_LUX * math.exp(-LIGHT_EXTINCTION_K * depth_m)
             * random.uniform(0.9, 1.1))
    return pressure, depth_m, temp, light


class Mission:
    """Chronologie de la mission : phases, profondeur, états, mesures."""

    def __init__(self) -> None:
        self.t_2m = HOLD_DEPTH1_M / DESCENT_SPEED_MS                       # 20 s
        self.t_hold_end = self.t_2m + HOLD_SECONDS                         # 50 s
        self.t_4m = self.t_hold_end + (TARGET_DEPTH_M - HOLD_DEPTH1_M) / DESCENT_SPEED_MS  # 70 s
        self.t_end = self.t_4m + TARGET_DEPTH_M / ASCENT_SPEED_MS         # 120 s

    def depth_at(self, t: float) -> float:
        if t <= self.t_2m:
            return min(HOLD_DEPTH1_M, t * DESCENT_SPEED_MS)
        if t <= self.t_hold_end:
            return HOLD_DEPTH1_M
        if t <= self.t_4m:
            return HOLD_DEPTH1_M + (t - self.t_hold_end) * DESCENT_SPEED_MS
        return max(0.0, TARGET_DEPTH_M - (t - self.t_4m) * ASCENT_SPEED_MS)

    def state_at(self, t: float) -> str:
        if t <= self.t_2m:
            return "DESCENT"
        if t <= self.t_hold_end:
            return "HOLD"
        if t <= self.t_4m:
            return "DESCENT"
        return "ASCENT"

    def events(self) -> list[tuple[float, str, float | None]]:
        """Événements triés : (t_s, type, profondeur_de_mesure).
        type : 'mesure' ou 'tick' (horloge 1 s pour les trames S)."""
        ev: list[tuple[float, str, float | None]] = []
        ev.append((self.t_2m, "mesure", HOLD_DEPTH1_M))
        ev.append((self.t_4m, "mesure", TARGET_DEPTH_M))
        # remontée : une mesure à chaque borne de 50 cm
        depth = TARGET_DEPTH_M - MEAS_STEP_M
        t = self.t_4m
        while depth > -1e-9:
            t += MEAS_STEP_M / ASCENT_SPEED_MS
            ev.append((t, "mesure", max(0.0, depth)))
            depth -= MEAS_STEP_M
        ev.append((self.t_end, "mesure", 0.0))   # mesure de surface
        # horloge
        t = 0.0
        while t <= self.t_end:
            ev.append((t, "tick", None))
            t += TICK_S
        ev.sort(key=lambda e: e[0])
        return ev


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Simulateur de la sonde HYDRA (envoi UDP des trames)")
    ap.add_argument("--host", default="127.0.0.1",
                    help="adresse du bridge (défaut 127.0.0.1)")
    ap.add_argument("--port", type=int, default=7667,
                    help="port UDP du bridge (défaut 7667)")
    ap.add_argument("--team", default="PN07", help="numéro d'équipe")
    ap.add_argument("--loop", type=int, default=1, metavar="N",
                    help="nombre de missions successives (défaut 1 ; le CR dit 2)")
    ap.add_argument("--loss", type=float, default=0.01, metavar="P",
                    help="probabilité de perte d'une trame (défaut 0.01, simule LoRa)")
    ap.add_argument("--latency", type=float, default=0.15, metavar="S",
                    help="latence par trame en secondes (défaut 0.15, temps d'air LoRa)")
    ap.add_argument("--accel", type=float, default=1.0, metavar="X",
                    help="accélération du temps (défaut 1 = TEMPS RÉEL, "
                         "mission ~2 min ; --accel 60 pour tester vite)")
    args = ap.parse_args()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rng = random.Random()

    def send(frame: str) -> None:
        if rng.random() < args.loss:
            print(f"  [perte LoRa simulée] {frame}", flush=True)
            return
        sock.sendto(frame.encode("ascii"), (args.host, args.port))
        if args.latency > 0:
            time.sleep(args.latency / args.accel)

    battery_v = 12.5
    for mission_no in range(1, args.loop + 1):
        print(f"=== mission {mission_no}/{args.loop} "
              f"(temps réel x{args.accel:g}) ===", flush=True)
        mission = Mission()
        seq = 0
        log: list[str] = []
        last_t = 0.0
        last_state: str | None = None
        last_status_t = -STATUS_PERIOD_S

        def tick(t: float) -> None:
            """Endort le processus pour suivre le temps mission / accél."""
            nonlocal last_t
            dt = (t - last_t) / args.accel
            if dt > 0:
                time.sleep(dt)
            last_t = t

        for t, kind, depth_hint in mission.events():
            tick(t)
            depth = mission.depth_at(t)
            state = mission.state_at(t)
            piston = 100.0 * depth / TARGET_DEPTH_M

            if kind == "mesure":
                seq += 1
                press, dep, temp, light = sensor_readings(
                    depth_hint if depth_hint is not None else depth)
                frame = make_data_frame(args.team, seq, int(t * 1000),
                                        press, dep, temp, light, "LUX")
                send(frame)
                log.append(frame)
                print(f"  t={t:6.1f}s  {frame}", flush=True)

            if state != last_state or t - last_status_t >= STATUS_PERIOD_S:
                status = make_status_frame(args.team, state, piston, battery_v)
                send(status)
                last_status_t = t
            last_state = state
            battery_v -= 0.005

        # arrivée en surface : statut SURFACE puis rejeu complet en rafale
        tick(mission.t_end + 1.0)
        send(make_status_frame(args.team, "SURFACE", 0.0, battery_v))
        print(f"  SURFACE : rejeu du journal ({len(log)} trames)", flush=True)
        for frame in log:
            send(frame)

    print("simulateur terminé", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
