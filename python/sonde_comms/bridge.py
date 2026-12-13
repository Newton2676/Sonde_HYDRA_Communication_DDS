"""Bridge : réception UDP/série depuis la station ESP32 -> publication sur le bus DDS.

Utilisation (depuis le dossier python/) :
    python -m sonde_comms.bridge                       # UDP seul, port 7667
    python -m sonde_comms.bridge --serial COM5         # + liaison USB (115200)
    python -m sonde_comms.bridge --station-ip 192.168.1.50
                                                      # + envoi des commandes
                                                      #   vers l'ESP station

Flux montants (ESP -> bus DDS) :
    UDP :7667  ─┐
                ├─> analyse trame -> SondeSample (topic SondeSample)
    série COMx ─┘                    -> SondeStatus (topic SondeStatus)
Flux descendant (bus DDS -> ESP) :
    topic SondeCommand -> trame C encodée -> série et/ou UDP :7668 de l'ESP
"""
from __future__ import annotations

import argparse
import queue
import socket
import sys
import threading
import time

from . import dds
from .packets import (
    CommandFrame,
    DataFrame,
    StatusFrame,
    frames_from_datagram,
    make_command_frame,
)
from .types import LightUnit, SondeCommand, SondeSample, SondeState, SondeStatus

UDP_CMD_PORT = 7668  # port d'écoute de l'ESP station pour les commandes


def publish_frame(w_sample, w_status, frame, verbose: bool) -> bool:
    """Traduit une trame radio en type IDL et la publie. True si publiée."""
    if isinstance(frame, DataFrame):
        w_sample.write(SondeSample(
            team_id=frame.team_id,
            seq=frame.seq,
            t_ms=frame.t_ms,
            pressure_kpa=frame.pressure_kpa,
            depth_m=frame.depth_m,
            temperature_c=frame.temperature_c,
            light=frame.light,
            light_unit=LightUnit[frame.light_unit],
            raw=frame.raw,
        ))
        if verbose:
            print(f"[DDS] SondeSample  {frame.raw}", flush=True)
        return True
    if isinstance(frame, StatusFrame):
        w_status.write(SondeStatus(
            team_id=frame.team_id,
            state=SondeState[frame.state],
            piston_pct=frame.piston_pct,
            battery_v=frame.battery_v,
            error_flags=frame.error_flags,
            raw=frame.raw,
        ))
        if verbose:
            print(f"[DDS] SondeStatus {frame.raw}", flush=True)
        return True
    if isinstance(frame, CommandFrame):
        # trame C radio (PING/PONG poignée de main, ou vraie commande) :
        # pas publiée sur le bus, mais affichée pour le debug
        if verbose:
            print(f"[radio-cmd] {frame.raw}", flush=True)
    return False


def serial_worker(port: str, baud: int, q: "queue.Queue[str]") -> None:
    """Thread : lit les lignes du port série et les met en file."""
    import serial  # pyserial, import tardif : optionnel
    try:
        with serial.Serial(port, baud, timeout=0.2) as ser:
            print(f"[série] {port} ouvert à {baud} bauds", flush=True)
            while True:
                line = ser.readline().decode("ascii", errors="replace")
                if line:
                    q.put(line)
    except Exception as exc:  # noqa: BLE001
        print(f"[série] ERREUR sur {port}: {exc}", file=sys.stderr, flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Bridge station ESP32 (UDP/série) -> bus DDS Cyclone")
    ap.add_argument("--udp-port", type=int, default=7667,
                    help="port d'écoute UDP des trames de la station (défaut 7667)")
    ap.add_argument("--udp-ip", default="0.0.0.0",
                    help="adresse d'écoute (défaut toutes)")
    ap.add_argument("--serial", metavar="PORT",
                    help="port série de l'ESP station (ex. COM5)")
    ap.add_argument("--baud", type=int, default=115200,
                    help="vitesse série (défaut 115200)")
    ap.add_argument("--domain", type=int, default=0,
                    help="domaine DDS (défaut 0)")
    ap.add_argument("--station-ip", metavar="IP",
                    help="IP de l'ESP station pour lui envoyer les commandes (UDP :7668)")
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="affiche chaque trame publiée")
    args = ap.parse_args()

    dp = dds.make_participant(args.domain)
    w_sample = dds.sample_writer(dp)
    w_status = dds.status_writer(dp)
    r_command = dds.command_reader(dp)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((args.udp_ip, args.udp_port))
    sock.settimeout(0.05)

    cmd_sock = None
    cmd_addr = None
    if args.station_ip:
        cmd_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        cmd_addr = (args.station_ip, UDP_CMD_PORT)

    line_q: "queue.Queue[str]" = queue.Queue()
    if args.serial:
        threading.Thread(target=serial_worker,
                         args=(args.serial, args.baud, line_q),
                         daemon=True).start()

    print(f"[bridge] UDP :{args.udp_port} -> bus DDS (domaine {args.domain})",
          flush=True)
    if args.station_ip:
        print(f"[bridge] commandes DDS -> UDP {args.station_ip}:{UDP_CMD_PORT}",
              flush=True)

    n_frames = 0
    current_team: str | None = None  # numéro d'équipe appris via les trames reçues
    try:
        while True:
            # --- flux montant UDP ---------------------------------------
            try:
                while True:
                    data, _ = sock.recvfrom(4096)
                    for frame in frames_from_datagram(data):
                        current_team = frame.team_id
                        if publish_frame(w_sample, w_status, frame, args.verbose):
                            n_frames += 1
            except socket.timeout:
                pass

            # --- flux montant série -------------------------------------
            while not line_q.empty():
                line = line_q.get_nowait()
                for frame in frames_from_datagram(line.encode("ascii")):
                    current_team = frame.team_id
                    if publish_frame(w_sample, w_status, frame, args.verbose):
                        n_frames += 1

            # --- flux descendant : commandes DDS -> ESP -----------------
            for cmd in r_command.take():
                if not isinstance(cmd, SondeCommand):
                    continue
                # numéro d'équipe appris depuis la première trame reçue
                if current_team is None:
                    current_team = "PN07"
                frame = make_command_frame(current_team, cmd.command, int(cmd.param))
                print(f"[cmd] {frame}", flush=True)
                if cmd_sock is not None:
                    cmd_sock.sendto(frame.encode("ascii"), cmd_addr)
    except KeyboardInterrupt:
        print(f"\n[bridge] arrêt — {n_frames} trames publiées", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
