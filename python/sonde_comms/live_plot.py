"""Graphiques temps réel de la sonde (Matplotlib) — souscrit au bus DDS.

Trois courbes en fonction du temps mission : profondeur, température,
lumière, plus un bandeau avec la dernière trame reçue et l'état de la sonde.

Utilisation (depuis python/) :
    python -m sonde_comms.live_plot
    python -m sonde_comms.live_plot --domain 0 --max-points 5000

Fonctionne aussi en rafale (rejeu du journal en surface) : les points sont
triés par temps mission à chaque rafraîchissement.
Touche « s » : enregistre un instantané PNG dans logs/.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation

from . import dds
from .types import SondeSample, SondeStatus

POLL_MS = 200          # période de lecture DDS (ms)
DEFAULT_MAX_POINTS = 20000


class SondeLivePlot:
    def __init__(self, max_points: int = DEFAULT_MAX_POINTS) -> None:
        self.samples: list[SondeSample] = []
        self.last_status: SondeStatus | None = None
        self.max_points = max_points

        self.fig, self.axes = plt.subplots(3, 1, figsize=(10, 8), sharex=True)
        self.fig.suptitle("Sonde HYDRA — télémétrie temps réel (bus DDS)")
        (self.ax_depth, self.ax_temp, self.ax_light) = self.axes

        self.ax_depth.set_ylabel("profondeur (m)")
        self.ax_depth.invert_yaxis()
        self.ax_depth.grid(True, alpha=0.3)

        self.ax_temp.set_ylabel("température (°C)")
        self.ax_temp.grid(True, alpha=0.3)

        self.ax_light.set_ylabel("lumière (lux)")
        self.ax_light.set_xlabel("temps mission (s)")
        self.ax_light.grid(True, alpha=0.3)

        self.banner = self.fig.text(0.01, 0.995, "en attente de données...",
                                    va="top", fontsize=9, family="monospace")
        self.lines = [ax.plot([], [], ".-")[0] for ax in self.axes]

        self.fig.canvas.manager.set_window_title("sonde — télémétrie")
        self.fig.tight_layout()
        self.fig.canvas.mpl_connect("key_press_event", self._on_key)

    def _on_key(self, event) -> None:
        if event.key == "s":
            out = Path(__file__).resolve().parent.parent.parent / "logs"
            out.mkdir(exist_ok=True)
            name = out / f"sonde_plot_{datetime.now():%Y%m%d_%H%M%S}.png"
            self.fig.savefig(name, dpi=150)
            print(f"instantané enregistré : {name}", flush=True)

    def poll_dds(self, r_sample, r_status) -> None:
        new = r_sample.take()
        if new:
            self.samples.extend(new)
            self.samples.sort(key=lambda s: s.t_ms)
            if len(self.samples) > self.max_points:
                self.samples = self.samples[-self.max_points:]
        st = r_status.take()
        if st:
            self.last_status = st[-1]

    def redraw(self) -> None:
        if not self.samples:
            return
        t = [s.t_ms / 1000.0 for s in self.samples]
        depth = [s.depth_m for s in self.samples]
        temp = [s.temperature_c for s in self.samples]
        light = [s.light for s in self.samples]
        for line, y in zip(self.lines, (depth, temp, light)):
            line.set_data(t, y)
        for ax in self.axes:
            ax.relim()
            ax.autoscale_view()

        s = self.samples[-1]
        state = self.last_status.state.name if self.last_status else "?"
        batt = f"{self.last_status.battery_v:.2f} V" if self.last_status else "?"
        self.banner.set_text(
            f"équipe {s.team_id} | seq {s.seq} | t={s.t_ms/1000:.1f}s | "
            f"état {state} | batterie {batt} | {len(self.samples)} pts\n"
            f"pression {s.pressure_kpa:.2f} kPa | prof {s.depth_m:.2f} m | "
            f"temp {s.temperature_c:.1f} °C | lumière {s.light:.1f} {s.light_unit.name}\n"
            f"trame : {s.raw}")


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Graphiques temps réel de la sonde (bus DDS -> Matplotlib)")
    ap.add_argument("--domain", type=int, default=0, help="domaine DDS (défaut 0)")
    ap.add_argument("--max-points", type=int, default=DEFAULT_MAX_POINTS)
    args = ap.parse_args()

    dp = dds.make_participant(args.domain)
    r_sample = dds.sample_reader(dp)
    r_status = dds.status_reader(dp)

    view = SondeLivePlot(args.max_points)

    def update(_frame):
        view.poll_dds(r_sample, r_status)
        view.redraw()

    print("Affichage des données de la sonde — Ctrl+C pour arrêter, "
          "« s » pour un instantané PNG", flush=True)
    anim = FuncAnimation(view.fig, update, interval=POLL_MS, cache_frame_data=False)
    try:
        plt.show()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
