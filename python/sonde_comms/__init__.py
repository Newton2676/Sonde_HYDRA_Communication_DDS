"""Chaîne de communication de la sonde HYDRA.

Trame radio -> bridge -> bus DDS (Cyclone, UDP multicast) -> consommateurs.

Modules :
  packets    : encodage/analyse des trames radio ASCII (docs/format_paquets.md)
  types      : types DDS générés depuis idl/sonde.idl (SondeSample, ...)
  dds        : helpers participants/topics/QoS
  bridge     : UDP/série -> bus DDS                        (exécutable)
  simulator  : simule la sonde (tests sans matériel)   (exécutable)
  live_plot  : graphiques temps réel (Matplotlib)      (exécutable)
  logger_csv : journalisation CSV                       (exécutable)
"""

__version__ = "1.0.0"
