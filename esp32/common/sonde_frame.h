// =============================================================================
// sonde_frame.h — construction des trames radio « SONDE v1 » côté ESP32.
//
// Source de vérité du format : docs/format_paquets.md (projet sonde HYDRA).
// Même format que sonde_comms/packets.py (Python) — checksum XOR, trame ASCII.
//
// Ce fichier est partagé par les deux sketches (sonde + station).
// Si votre IDE Arduino refuse l'inclusion "../common/sonde_frame.h",
// copiez ce fichier à côté du .ino et remplacez l'inclusion par
// #include "sonde_frame.h"
// =============================================================================
#pragma once
#include <Arduino.h>

// ---- paramètres à ajuster ---------------------------------------------------
static const char SONDE_TEAM_ID[] = "PN07";   // numéro d'équipe MATE (à remplacer)

// ---- taille max d'une trame --------------------------------------------------
#define SONDE_FRAME_MAX 128

// Checksum : XOR des caractères entre '$' (exclu) et '*' (exclu), 2 hexa maj.
static inline uint8_t sonde_xor(const char* s) {
  uint8_t x = 0;
  while (*s) x ^= (uint8_t)*s++;
  return x;
}

// Trame D : $<TEAM>,D,<seq>,<t_ms>,<press_kPa>,<depth_m>,<temp_c>,<light>,<unit>*CS
static inline void sonde_frame_data(char* buf, size_t len,
                                    uint32_t seq, uint32_t t_ms,
                                    float press_kpa, float depth_m,
                                    float temp_c, float light,
                                    const char* unit) {
  char payload[SONDE_FRAME_MAX];
  snprintf(payload, sizeof(payload),
           "%s,D,%lu,%lu,%.2f,%.2f,%.1f,%.1f,%s",
           SONDE_TEAM_ID, (unsigned long)seq, (unsigned long)t_ms,
           (double)press_kpa, (double)depth_m,
           (double)temp_c, (double)light, unit);
  snprintf(buf, len, "$%s*%02X", payload, sonde_xor(payload));
}

// Trame S : $<TEAM>,S,<STATE>,<piston_pct>,<batt_v>,<err>*CS
static inline void sonde_frame_status(char* buf, size_t len,
                                      const char* state, float piston_pct,
                                      float batt_v, uint16_t err) {
  char payload[SONDE_FRAME_MAX];
  snprintf(payload, sizeof(payload),
           "%s,S,%s,%.0f,%.2f,%u",
           SONDE_TEAM_ID, state, (double)piston_pct,
           (double)batt_v, (unsigned)err);
  snprintf(buf, len, "$%s*%02X", payload, sonde_xor(payload));
}

// Trame C : $<TEAM>,C,<CMD>,<param>*CS
static inline void sonde_frame_command(char* buf, size_t len,
                                       const char* cmd, int32_t param) {
  char payload[SONDE_FRAME_MAX];
  snprintf(payload, sizeof(payload), "%s,C,%s,%ld",
           SONDE_TEAM_ID, cmd, (long)param);
  snprintf(buf, len, "$%s*%02X", payload, sonde_xor(payload));
}

// Vérifie une trame reçue : '$' en tête, checksum '*xx' correct.
// La trame peut comporter des \r\n finaux (ignorés).
static inline bool sonde_frame_check(const char* buf, size_t len) {
  if (len < 5 || buf[0] != '$') return false;
  const char* star = (const char*)memchr(buf, '*', len);
  if (star == nullptr) return false;
  uint8_t given = 0;
  uint8_t digits = 0;
  for (const char* p = star + 1; *p; p++) {
    uint8_t v;
    if (*p == '\r' || *p == '\n' || *p == ' ' || *p == '\t') continue;
    if (*p >= '0' && *p <= '9')      v = *p - '0';
    else if (*p >= 'A' && *p <= 'F') v = *p - 'A' + 10;
    else if (*p >= 'a' && *p <= 'f') v = *p - 'a' + 10;
    else return false;
    if (++digits > 2) return false;
    given = (given << 4) | v;
  }
  if (digits != 2) return false;
  // checksum = XOR des caractères entre '$' et '*' (tous deux exclus)
  uint8_t cs = 0;
  for (const char* p = buf + 1; p < star; p++) cs ^= (uint8_t)*p;
  return given == cs;
}
