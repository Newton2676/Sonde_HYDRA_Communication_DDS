<div align="center">

# Sonde HYDRA — chaîne de communication

**Capteurs → LoRa 915 MHz → bus DDS (UDP) → graphiques Matplotlib temps réel**

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![C++](https://img.shields.io/badge/C%2B%2B-Arduino-00599C?style=flat-square&logo=arduino&logoColor=white)
![ESP32](https://img.shields.io/badge/ESP32-Heltec%20V3-E7352B?style=flat-square&logo=espressif&logoColor=white)
![LoRa](https://img.shields.io/badge/Radio-LoRa%20915%20MHz-326CE5?style=flat-square&logo=lorawan&logoColor=white)
![DDS](https://img.shields.io/badge/Bus-DDS%20Cyclone%20(UDP)-2C2255?style=flat-square&logo=eclipse&logoColor=white)
![IDL](https://img.shields.io/badge/Types-OMG%20IDL-9B0059?style=flat-square)
![Matplotlib](https://img.shields.io/badge/Graphiques-Matplotlib-11557C?style=flat-square)

[Architecture](#architecture) · [Matériel](#le-matériel) · [Installation](#installation) · [Procédures](#procédures) · [Format des paquets](#format-des-paquets) · [Dépannage](#dépannage)

</div>

---

Télémétrie de la sonde du projet MATE ROV HYDRA (CR du 13/12) : la sonde
plonge (2 m → tenue 30 s → 4 m → remontée en mesurant tous les 50 cm) et
envoie ses mesures à la station par radio. La chaîne est **testable sans
aucun matériel** grâce à un simulateur de mission, et **prête pour le
premier branchement** grâce à un mode test de comm avec poignée de main
PING/PONG.

## Cartouche technique

| Élément | Choix |
|---|---|
| Langages | C++ (Arduino, ESP32-S3) · Python 3.12+ |
| Radio | LoRa 915 MHz · SX1262 via RadioLib · SF8 / BW 125 kHz / 4-5 · CRC matériel |
| Trames radio | ASCII type NMEA + checksum XOR ([spec](docs/format_paquets.md)) |
| Bus PC | Eclipse Cyclone DDS sur UDP multicast, QoS best-effort (instantané) |
| Types de données | OMG IDL (`idl/sonde.idl`) → génération Python par `idlc -l py` |
| Affichage | Matplotlib temps réel + journalisation CSV |
| Cible | 2 × Heltec WiFi LoRa 32 V3 (ESP32-S3) + Bar02, DS18B20, TSL2591, TMC2209 |

## Architecture

```mermaid
flowchart LR
    subgraph plonge["Dans la sonde (Heltec V3)"]
        C["Bar02 + DS18B20 + TSL2591<br/>stepper + seringue + butée aimant"]
        E1["sonde_firmware.ino<br/>(machine à états mission)"]
        C --> E1
    end
    E1 -- "LoRa 915 MHz (SX1262)<br/>trames ASCII + checksum XOR" --> E2
    subgraph station["Station au bord du bassin (Heltec V3 en USB)"]
        E2["station_firmware.ino<br/>(RX + OLED + relais commandes)"]
    end
    E2 -- "USB série 115200<br/>et/ou UDP WiFi :7667" --> B
    subgraph pc["PC station"]
        B["bridge.py<br/>(analyse des trames)"] -- "publie" --> D
        D(("bus DDS<br/>Cyclone DDS<br/>UDP multicast"))
        D -- "SondeSample" --> P["live_plot.py<br/>graphiques Matplotlib"]
        D -- "SondeSample/SondeStatus" --> L["logger_csv.py<br/>CSV horodaté"]
    end
    D -. "n'importe quel autre<br/>consommateur du LAN" .-> X["2ᵉ PC, dashboard,<br/>outil d'analyse..."]
    P2["Commandes (START/ABORT)<br/>depuis le PC"] --> D
    B -- "UDP :7668 -> LoRa" --> E2
```

Pourquoi ce découpage (mise en œuvre de la proposition du 13/12) :

- **DDS** (Data Distribution Service) entre les « calculateurs » : standard
  OMG au-dessus d'UDP multicast, auto-découvrant, sans broker. **Cyclone
  DDS** (libre, installable par `pip`) ; chaque programme du LAN peut
  rejoindre le bus sans rien changer à l'émetteur.
- **IDL** : `idl/sonde.idl` est la source de vérité des types
  (`SondeSample`, `SondeStatus`, `SondeCommand`). On en génère les types
  Python (`idlc -l py`) — et plus tard C++ (`idlc -l cxx`) ou Micro XRCE
  pour mettre un ESP directement sur le bus.
- **Trame radio ASCII** : lisible au moniteur série, compacte pour LoRa,
  checksum XOR en plus du CRC du SX1262.
- La sonde émet en direct au mieux (l'antenne reste en surface via le
  mât) **et rejoue tout son journal en rafale à la surface** : aucune
  mesure perdue même si des paquets LoRa tombent.

## Le matériel

> [!WARNING]
> **Toujours brancher l'antenne 915 MHz (u.FL/IPEX) avant d'allumer une
> Heltec** — émettre sans antenne peut détruire l'étage radio du SX1262.

| Élément | Rôle | Bus / broche (Heltec V3) |
|---|---|---|
| Heltec WiFi LoRa 32 V3 ×2 | sonde + station | — |
| Bar02 (MS5837-02BA) | pression → profondeur | I²C `0x76` sur SDA 17 / SCL 18 |
| DS18B20 (étanche) | température | OneWire GPIO 7 + **pull-up 4,7 kΩ** vers 3V3 |
| TSL2591 (ou TMG ESILV) | lumière | I²C `0x29` sur SDA 17 / SCL 18 |
| TMC2209 + moteur pas-à-pas | piston de la seringue | EN 5 · STEP 26 · DIR 4 |
| Butée à aimant | position initiale du piston | GPIO 6 (pull-up interne) |
| Antenne 915 MHz ×2 | radio LoRa | connecteur u.FL, hors de l'eau via le mât |
| Batterie NiMH + fusible | alimentation sonde | entrée batterie V3, ADC GPIO 1 (activation GPIO 37) |
| USB-C + PC | station | série 115200 (et/ou WiFi → PC) |

Brochage V3 utilisé (vérifié, cf.
[espboards.dev](https://www.espboards.dev/esp32/heltec-wifi-lora-32-v3/)) :
SX1262 = NSS 8 / SCK 9 / MOSI 10 / MISO 11 / RST 12 / BUSY 13 / DIO1 14,
TCXO **1,8 V** ; OLED SSD1306 `0x3C` (SDA 17 / SCL 18 / RST 21) ; LED
GPIO 35 ; Vext GPIO 36 (actif bas).

## Installation

### 1. Sur le PC (outils graphiques / bus DDS)

Prérequis : Python 3.12+ ([python.org](https://www.python.org), cocher
« Add to PATH »).

```bat
git clone <repo> && cd sonde
scripts\setup.bat        :: venv + dépendances + génération des types IDL
```

Équivalent Linux/macOS :

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r python/requirements.txt
scripts/generate_types.sh
```

### 2. Sur l'ESP32 (IDE Arduino)

1. **Arduino IDE 2.x** ([arduino.cc](https://www.arduino.cc/en/software)).
2. **Cartes** : Gestionnaire de cartes → installer **« esp32 by Espressif
   Systems »** → sélectionner la carte **« Heltec WiFi LoRa 32(V3) »**
   pour les deux sketches. Si le moniteur série reste muet : activer
   *USB CDC On Boot* dans les options de carte.
3. **Bibliothèques** (Gestionnaire de bibliothèques) : **RadioLib** et
   **U8g2** (capteurs plus tard : BlueRobotics MS5837, OneWire,
   DallasTemperature, Adafruit TSL2591).
4. **Configurer la station** (`esp32/station_firmware/`) :
   ```cpp
   const char* WIFI_SSID = "HYDRA-STATION";  // hotspot du PC (ou box)
   const char* WIFI_PASS = "hydrasonde";
   const char* PC_IP     = "192.168.4.1";     // IP du PC qui exécute le bridge
   ```
5. **Configurer la sonde** (`esp32/sonde_firmware/`) : `MODE_TEST_COMM`
   (1 = test de comm, 0 = mission du CR) et `SONDE_TEAM_ID` dans
   `esp32/common/sonde_frame.h` (numéro MATE le jour J).
6. **Téléverser** chaque sketch sur sa carte, antennes branchées.

> Si l'IDE râle sur `#include "../common/sonde_frame.h"` : copier
> `esp32/common/sonde_frame.h` à côté du `.ino` et remplacer l'inclusion
> par `#include "sonde_frame.h"`.

## Procédures

### P0 — Démo sans matériel (avant d'avoir les cartes)

```bat
scripts\demo.bat
```

3 fenêtres (bridge, graphiques, simulateur) + la fenêtre Matplotlib. Par
défaut le simulateur joue la mission **en temps réel** (~2 min par
mission) : trames S toutes les 5 s, mesures aux paliers puis tous les
50 cm en remontée, rejeu du journal en surface, 150 ms de latence et
1 % de pertes LoRa simulées. Accélérer avec
`run_simulator.bat --accel 60`, stresser avec `--loss 0.2`.

### P1 — Premier allumage : tester juste la comm entre les deux cartes

Le firmware sonde est livré en **mode test de comm** (`MODE_TEST_COMM = 1`) :

1. **Allumer la station d'abord** : elle écoute en permanence et répond
   `PONG` à chaque `PING` (OLED : « SONDE CONNECTEE », compteur pong).
2. **Allumer la sonde** : elle envoie `PING` toutes les 2 s (LED qui
   clignote) jusqu'à recevoir `PONG` → LED fixe = connectée.
3. Une fois connectée, elle envoie **une trame D toutes les 2 s**
   (`TEST_SEND_PERIOD_MS`, réglable) + une trame S toutes les 10 s, avec
   une profondeur simulée triangulaire 0→4→0 m.

Sur le PC :

```bat
scripts\run_bridge.bat --serial COM5 -v      :: -v affiche les PING/PONG
scripts\run_plot.bat
```

Console du bridge :

```text
[bridge] UDP :7667 -> bus DDS (domaine 0)
[radio-cmd] $PN07,C,PING,0*56     <- la sonde cherche la station
[radio-cmd] $PN07,C,PONG,0*50     <- la station a répondu : connectés
[DDS] SondeSample  $PN07,D,1,2000,1.96,0.20,18.8,730.6,LUX*..   <- toutes les 2 s
```

### P2 — Mission complète du CR

1. Dans `sonde_firmware.ino` : `MODE_TEST_COMM 0`, re-téléverser.
2. Lancer bridge + `run_plot.bat` (+ `run_logger.bat` pour les CSV).
3. Allumer la sonde : départ automatique 10 s après le boot (bouton
   **PRG** = départ immédiat). Descente 2 m → tenue 30 s → 4 m →
   remontée en mesurant tous les 50 cm → surface : rejeu du journal.
4. 2ᵉ plongée : appuyer sur **PRG** après la première.

### P3 — Jour de compétition

- [ ] Station : antenne + USB + PC (bridge `-v` + grapheur + logger)
- [ ] Sonde : antenne dans le mât, hors de l'eau ; numéro MATE dans
      `SONDE_TEAM_ID` (recompiler avant) ; fusible + sécurité NiMH vérifiés
- [ ] P1 de contrôle (poignée de main PING/PONG vue au bridge)
- [ ] Lancer la mission, surveiller tension/état dans le bandeau du grapheur
- [ ] Les CSV sont dans `logs\session_*\` (eau/plongée + horodatage)

## Format des paquets

Spécification complète : [docs/format_paquets.md](docs/format_paquets.md).
Résumé :

```text
$PN07,D,42,183450,19.98,2.04,18.6,37.5,LUX*20   <- mesure (trame D)
$PN07,S,DESCENT,35,11.85,0*3D                   <- état (trame S)
$PN07,C,START,0*06                              <- commande (trame C)
```

Champs conformes à la liste du CR (équipe, temps mission, pression,
profondeur, température, lumière) ; checksum = XOR entre `$` et `*`, en
2 hexa. Correspondance DDS : D → topic `SondeSample`, S → `SondeStatus`,
C → `SondeCommand`.

## Structure du projet

```text
sonde/
├── idl/sonde.idl                    # source de vérité des types (IDL OMG)
├── docs/format_paquets.md           # spécification du format radio
├── esp32/
│   ├── common/sonde_frame.h        # trames en C++ (partagé sonde/station)
│   ├── sonde_firmware/              # sonde : mission + capteurs + TX LoRa
│   └── station_firmware/            # station : RX LoRa -> série/UDP + OLED
├── python/
│   ├── sonde_comms/
│   │   ├── packets.py               # encodage/analyse des trames (référence)
│   │   ├── types.py                 # import des types générés
│   │   ├── dds.py                   # participants/topics/QoS Cyclone
│   │   ├── bridge.py                # UDP/série -> bus DDS
│   │   ├── simulator.py             # simulateur de mission (temps réel)
│   │   ├── live_plot.py             # graphiques Matplotlib temps réel
│   │   └── logger_csv.py            # journalisation CSV
│   ├── generated/                   # types Python générés (ne pas éditer)
│   └── requirements.txt
├── scripts/                         # setup, démo, lancements (.bat/.sh)
├── tools/                            # smoke_test.py, test_logger.py
└── logs/                             # sorties CSV/PNG (gitignoré)
```

Pour modifier un type : éditer `idl/sonde.idl` → `scripts\generate_types.bat`
→ mettre à jour le mapping dans `bridge.py` (et `live_plot.py` si besoin).
Le format radio se change dans les **trois** implémentations identiques :
`docs/format_paquets.md`, `packets.py` et `sonde_frame.h`.

## Tests

```bat
.venv\Scripts\python tools\smoke_test.py    :: chaîne complète : simulateur
                                           :: -> bridge -> DDS -> PNG
.venv\Scripts\python tools\test_logger.py   :: logger CSV
```

État vérifié (13/12, sans matériel) : 20-22 mesures + 12-26 statuts
transitent du simulateur au bus DDS, physique cohérente
(p ≈ profondeur × 9,81 kPa), compatibilité croisée C++↔Python du format
(checksums, rejet des trames corrompues), cadence temps réel observée
trame par trame, poignée de main PING/PONG visible au bridge.

## Dépannage

| Symptôme | Piste |
|---|---|
| `[LoRa] initialisation echouee, code -2/-20` | antenne branchée ? carte = Heltec V3 (pas V2) ? TCXO 1,8 V inchangé ? |
| Moniteur série muet | carte « Heltec WiFi LoRa 32(V3) », activer **USB CDC On Boot**, vitesse 115200 |
| PING envoyés, jamais de PONG | station pas allumée / pas flashée, ou paramètres LoRa différents des deux côtés (fréquence, SF, sync word `0x12`) |
| La station ne reçoit rien | antennes des deux côtés, distance raisonnable, `sonde_frame_check` OK au moniteur série de la station |
| Le bridge ne voit rien en `--serial` | bon port COM (Gestionnaire de périphériques), port fermé dans le moniteur série de l'IDE |
| Le bridge ne voit rien en UDP | WiFi de la station connecté ? `PC_IP` correct ? pare-feu Windows : autoriser Python en réseau privé |
| `generate_types.bat` échoue | lancer `scripts\setup.bat` d'abord (le venv doit exister, idlc vient du wheel `cyclonedds`) |
| Le grapheur s'ouvre mais reste vide | démarrer le grapheur AVANT ou PENDANT les émissions (DDS best-effort : pas d'historique), relancer la mission |

## Reste à faire (côté matériel)

- intégrer les vrais drivers capteurs dans `lire_*()` (`SENSOR_STUB` → false) ;
- piloter le stepper TMC2209 + butée aimant, asservir la profondeur sur le
  Bar02 (remplacer le profil temporel de la mission) ;
- essais de portée LoRa (ajuster SF/puissance au besoin) ;
- numéro d'équipe MATE (`SONDE_TEAM_ID`) + règles de sécurité du CR
  (fusible unique près de la batterie, mesure du courant, bouchon/valve).

---

Projet HYDRA (Proteus · DeVinci) — sonde MATE ROV. CR du 13/12, mise en
œuvre de la proposition d'architecture de comm du 13/12 (UDP + DDS + IDL +
Python + Matplotlib).
