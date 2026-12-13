"""Helpers DDS : participants, topics, QoS.

QoS choisis pour la télémétrie temps réel :
  - fiabilité BEST EFFORT : pas de retransmission, latence minimale
    (les pertes éventuelles viennent de la radio, pas du bus)
  - historique KEEP LAST (200) : un consommateur lent ne bloque personne
"""
from __future__ import annotations

from cyclonedds.domain import DomainParticipant
from cyclonedds.qos import Policy, Qos
from cyclonedds.sub import DataReader
from cyclonedds.topic import Topic
from cyclonedds.pub import DataWriter

from . import types as dt

TOPIC_SAMPLE = "SondeSample"     # trames D : mesures capteurs
TOPIC_STATUS = "SondeStatus"     # trames S : état de la sonde
TOPIC_COMMAND = "SondeCommand"   # trames C : commandes station -> sonde


def make_qos(depth: int = 200) -> Qos:
    return Qos(
        Policy.Reliability.BestEffort,
        Policy.History.KeepLast(depth),
    )


def make_participant(domain: int = 0) -> DomainParticipant:
    return DomainParticipant(domain)


def sample_writer(dp: DomainParticipant, qos: Qos | None = None) -> DataWriter:
    return DataWriter(dp, Topic(dp, TOPIC_SAMPLE, dt.SondeSample),
                      qos or make_qos())


def status_writer(dp: DomainParticipant, qos: Qos | None = None) -> DataWriter:
    return DataWriter(dp, Topic(dp, TOPIC_STATUS, dt.SondeStatus),
                      qos or make_qos())


def sample_reader(dp: DomainParticipant, qos: Qos | None = None) -> DataReader:
    return DataReader(dp, Topic(dp, TOPIC_SAMPLE, dt.SondeSample),
                      qos or make_qos())


def status_reader(dp: DomainParticipant, qos: Qos | None = None) -> DataReader:
    return DataReader(dp, Topic(dp, TOPIC_STATUS, dt.SondeStatus),
                      qos or make_qos())


def command_writer(dp: DomainParticipant, qos: Qos | None = None) -> DataWriter:
    return DataWriter(dp, Topic(dp, TOPIC_COMMAND, dt.SondeCommand),
                      qos or make_qos())


def command_reader(dp: DomainParticipant, qos: Qos | None = None) -> DataReader:
    return DataReader(dp, Topic(dp, TOPIC_COMMAND, dt.SondeCommand),
                      qos or make_qos())
