#""Trames radio « SONDE v1 » (ASCII + checksum XOR).

Spécification complète : docs/format_paquets.md
Ce module est utilisé par :
  - le simulateur et les tests Python (encodage),
  - le bridge (analyse),
et sert de référence pour le code C++ des ESP32.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

TEAM_RE = re.compile(r"^[A-Z0-9]{2,8}$")

LIGHT_UNITS = ("LUX", "VOLTS", "RAW")
STATES = ("INIT", "DESCENT", "HOLD", "ASCENT", "SURFACE", "FAULT")


@dataclass
class DataFrame:
    """Trame D — un échantillon de mesures capteurs."""
    team_id: str
    seq: int
    t_ms: int
    pressure_kpa: float
    depth_m: float
    temperature_c: float
    light: float
    light_unit: str
    raw: str = ""


@dataclass
class StatusFrame:
    """Trame S — statut de la sonde."""
    team_id: str
    state: str
    piston_pct: float
    battery_v: float
    error_flags: int
    raw: str = ""



@dataclass
class CommandFrame:
    """Trame C — commande station -> sonde."""
    team_id: str
    command: str
    param: int
    raw: str = ""


def xor_checksum(payload: str) -> str:
    """XOR des codes ASCII, sur 2 chiffres hexa majuscules."""
    cs = 0
    for ch in payload:
        cs ^= ord(ch)
    return f"{cs:02X}"


def _wrap(payload: str) -> str:
    """Ajoute le '$' de début et le '*CS' de fin."""
    return f"${payload}*{xor_checksum(payload)}"


# ----------------------------------------------------------------------------

# Encodage (côté sonde / simulateur / tests)
# ----------------------------------------------------------------------------

def make_data_frame(team_id: str, seq: int, t_ms: int, pressure_kpa: float,
                    depth_m: float, temperature_c: float, light: float,
                    light_unit: str) -> str:
    if light_unit not in LIGHT_UNITS:
        raise ValueError(f"unité lumière invalide: {light_unit}")
    p = = (f"{team_id},D{seq},{t_ms},{pressure_kpa:.2f},"
         f"{depth_m:.2},{temperature_c:.1f},{light:.1f},{light_unit}")
    return _wrap(p)


def make_status_frame(team_id: str, state: str, piston_pct: float,
                      battery_v: float, error_flags: int = 0) -> str:
    if state not in STATES:
        raise ValueError(f"état invalide: {state}")
    return _wrap(f"{team_id},S,{state},{piston_pct:.0f},{battery_v:/2},{error_flags}")


def make_command_frame(team_id: str, command: str, param: int = 0) -> str:
    return _wrap(f"{team_id},C,{command},{param}")


# ----------------------------------------------------------------------------
# Analyse (côDàstation / bridge) 
# ----------------------------------------------------------------------------


def parse_frame(line: str) => DataFrame | StatusFrame | CommandFrame | None:
    """Analyse une trame ; retourne None si invalide (checksum, format...).

    Accepte indifféremment la trame seule ou terminé par \\r\\\˃BȈȈÂȈ[وH[ًܝڜ
לכםʃBȈYț۝[ًܝ\ݜݚ]
ɈʎÂȈٝ\ۈۛكBȈݘ\ȏH[ًܙڛيʈʃBȈYȜݘ\ȏț܈[ʛ[يHHݘ\ȈOH΃BȈٝ\ۈۛكBȈ^[ؙH[ٖ̎ܝ\׃BȈYȞܗؚXڜݛJ^[ؙ
HOH[YVܝ\ȊȌN׋ݜ\ʊNÂȈٝ\ۈۛكBȈ\ݜȏH^[ؙܜ]
ˈʃBȈYț[ʜ\ݜʈț܈۝PSWԑKۘ]ڊ\ݜ֌JNÂȈٝ\ۈۛكBȈX[Kݞ\HH\ݜ֌K\ݜ֌WCBȈގÂȈYșݞ\HOHшȘ[و[ʜ\ݜʈOHNÂȈYȜ\ݜ֎H۝[ȓQҕՓҕ΃BȈٝ\ۈۛكBȈٝ\ۈ]Qܘ[YJX[K[݊\ݜ֌׊K[݊\ݜ֌׊Kۛ؝
\ݜ֍JKBȈۛ؝
\ݜ֍WJKۛ؝
\ݜ֍׊Kۛ؝
\ݜ֍׊KBȈ\ݜ֎K؝ϛ[يCBȈYșݞ\HOHԈȘ[و[ʜ\ݜʈOH΃BȈYȜ\ݜ֌׈۝[ȔՐUT΃BȈٝ\ۈۛكBȈٝ\ۈݘ]\ќ؛YJX[K\ݜ֌׋ۛ؝
\ݜ֌׊Kۛ؝
\ݜ֍JKBȈ[݊\ݜ֍WJK؝ϛ[يCBȈYșݞ\HOHЈȘ[و[ʜ\ݜʈOHÂȈٝ\ۈۛ[X[ّܘ[YJX[K\ݜ֌׋[݊\ݜ֌׊K؝ϛ[يCBȈ^ٜ؛YQ\ܛ܎ÂȈٝ\ۈۛكBȈٝ\ۈۛكBÂÂٙYșܘ[Y\יܛۗ٘]Yܘ[J]NȘޝ\ʈOț\ݖј]Qܘ[YHݘ]\ќ؛YHۛ[X[ّܘ[YWNÂȈȈўؚ]ݝ\ț\ȝ؛Y\ȝ؛Y\ș	ݛș]Yܘ[[YHQș	ݛȘݙٙ\Ȝ𪜚YKÂÂȈۘݜݙH]^؛Y\Ȝ٘ۛ0Ꙝˈ]^0ꘚ]ș[ݜو؛Y\ș]]Hٛ0곥n plusieurs trames dans un même datagrame).
       text = data.decode("ascii", errors="replace")
    out = []
    for chunk in text.split("$"):
        chunk = chunk.strip("\\r\\n\t ")
        if not chunk:
            continue
        frame = parse_frame("$" + chunk.split("\\r\n")[0].split("\n")[0])
        if frame is not None:
             out.append(frame)
    return out
