// =============================================================================
// SONDE HYDRA — firmware de la sonde (Heltec WiFi LoRa 32 V3)
//
// Deux modes au démarrage (MODE_TEST_COMM ci-dessous) :
//
//   MODE_TEST_COMM = 1  : TEST DE LA COMM SEULE (premier allumage)
//     1. la station (l'autre Heltec) doit être déjà allumée : elle écoute
//     2. la sonde envoie "PING" et attend "PONG" => connectée (LED fixe)
//     3. une fois connectée, elle envoie une trame D (données simulées)
//        toutes les TEST_SEND_PERIOD_S secondes + une trame S toutes les
//        TEST_STATUS_PERIOD_S secondes, en continu
//     -> suffit pour valider radio + station + bridge + graphiques
//
//   MODE_TEST_COMM = 0  : MISSION COMPLETE du CR (13/12)
//     descente 2 m -> tenue 30 s -> 4 m -> remontée en mesurant tous les
//     50 cm -> surface + rejeu du journal. Capteurs en SENSOR_STUB tant
//     que les vrais drivers ne sont pas intégrés dans lire_*().
//
// Bibliothèques nécessaires (Gestionnaire de bibliothèques Arduino) :
//   - RadioLib                        (LoRa SX1262)
//   - (capteurs réels, à intégrer) : BlueRobotics MS5837, OneWire +
//     DallasTemperature (DS18B20), Adafruit TSL2591
//
// IDE Arduino : sélectionner la carte « Heltec WiFi LoRa 32 (V3) ».
// =============================================================================
#include <RadioLib.h>
#include <Wire.h>
#include "../common/sonde_frame.h"

// ---- MODE --------------------------------------------------------------------
#define MODE_TEST_COMM 1        // 1 = test de comm / 0 = mission complète

// ---- configuration LoRa (identique sur la station !) ------------------------
#define LORA_NSS   8      // SX1262 : chip select
#define LORA_DIO1  14     // SX1262 : interruption (nommée DIO0 dans le variant)
#define LORA_RST   12     // SX1262 : reset
#define LORA_BUSY  13     // SX1262 : busy
#define LORA_FREQ  915.0  // MHz (antenne 915 MHz du BOM)
#define LORA_BW    125.0  // kHz
#define LORA_SF    8      // spreading factor (7 = plus rapide, 12 = + de portée)
#define LORA_CR    5      // 4/5
#define LORA_PWR   14     // dBm (max 22 pour SX1262)
#define LORA_TCXO  1.8    // V : tension TCXO de la carte V3 — NE PAS CHANGER

// ---- cadences du test de comm -------------------------------------------------
#define PING_PERIOD_MS        2000  // re-PING tant que pas de réponse
#define TEST_SEND_PERIOD_MS   2000  // période des trames D une fois connecté
#define TEST_STATUS_PERIOD_MS 10000 // période des trames S en test

// ---- broches capteurs/actionneurs (libres sur la V3 : 33,34,26,38,2..7) -----
#define PIN_STEP       26    // TMC2209 : STEP
#define PIN_DIR        4     // TMC2209 : DIR
#define PIN_EN         5     // TMC2209 : EN (actif bas)
#define PIN_MAG_STOP   6     // butée à aimant (entrée, pull-up interne)
#define PIN_DS18B20    7     // sonde 1-Wire Dallas
#define PIN_VBAT_EN    37    // pont diviseur batterie (tirer bas pour lire)
#define PIN_VBAT_ADC   1     // ADC batterie (~1/4,9 de Vbat)
#define PIN_LED        35    // LED blanche embarquée (haute = allumée)
#define PIN_VEXT       36    // alim périphériques (basse = ON)

// ---- mission (référence : CR du 13/12) ---------------------------------------
#define SENSOR_STUB    true  // true = valeurs simulées (tests de la comm)
#define DEPTH_MAX_M    4.0   // profondeur cible (m)
#define HOLD_DEPTH_M   2.0   // palier intermédiaire (m)
#define HOLD_TIME_S    30.0  // tenue au palier (s)
#define MEAS_STEP_M    0.5   // mesure tous les 50 cm en remontée
#define SPEED_DESCENT   0.10 // m/s (modèle piston ; asservir sur Bar02 ensuite)
#define SPEED_ASCENT    0.08
#define STATUS_PERIOD_MS 5000ul  // trame S périodique (mission)
#define LOG_MAX        64     // trames D mémorisées pour le rejeu

SX1262 radio = new Module(LORA_NSS, LORA_DIO1, LORA_RST, LORA_BUSY);

// ---- machine à états ---------------------------------------------------------
enum class Etat : uint8_t { INIT, DESCENT, HOLD, ASCENT, SURFACE, FAULT };
static const char* ETAT_NOM[] =
    { "INIT", "DESCENT", "HOLD", "ASCENT", "SURFACE", "FAULT" };
Etat etat = Etat::INIT;

uint32_t t_depart_ms = 0;
uint32_t t_ms() { return millis() - t_depart_ms; }

// chronologie de la mission (secondes), calculée une fois au départ
float  t_fin_desc1 = 0, t_fin_hold = 0, t_fin_desc2 = 0, t_fin_asc = 0;

float    profondeur_m = 0.0f;
float    piston_pct   = 0.0f;
uint32_t seq = 0;

char     journal[LOG_MAX][SONDE_FRAME_MAX];
uint16_t journal_n = 0;
bool     mesure_2m_faite = false, mesure_4m_faite = false;
float    prochaine_borne = 0.0f;    // prochaine profondeur multiple de 50 cm
uint32_t dernier_statut_ms = 0;

// =============================================================================
// Radio : interruption DIO1 (RX ou TX terminé)
// =============================================================================
volatile bool radio_flag = false;   // événement DIO1 à traiter dans loop()
volatile bool irq_enabled = true;   // false pendant NOS émissions

void on_dio1() {
  if (irq_enabled) radio_flag = true;
}

bool envoyer(const char* trame) {
  Serial.print("[TX] "); Serial.println(trame);
  irq_enabled = false;          // ne pas s'auto-notifier notre TX
  radio_flag = false;
  digitalWrite(PIN_LED, HIGH);
  int st = radio.transmit((uint8_t*)trame, strlen(trame));
  digitalWrite(PIN_LED, LOW);
  irq_enabled = true;
  if (st != RADIOLIB_ERR_NONE) {
    Serial.print("[TX] echec code "); Serial.println(st);
    return false;
  }
  return true;
}

// Écoute pendant attente_ms ; true si une trame valide est arrivée dans buf.
bool ecouter(char* buf, size_t max_len, unsigned long attente_ms) {
  radio_flag = false;
  radio.startReceive();
  unsigned long t0 = millis();
  while (!radio_flag && millis() - t0 < attente_ms) delay(5);
  if (!radio_flag) { radio.standby(); return false; }
  radio_flag = false;
  size_t len = radio.getPacketLength();
  if (len == 0 || len > max_len - 1) { radio.startReceive(); return false; }
  int st = radio.readData((uint8_t*)buf, len);
  radio.startReceive();                    // rester à l'écoute
  if (st != RADIOLIB_ERR_NONE) return false;
  buf[len] = 0;
  return sonde_frame_check(buf, len);
}

// Lit une trame déjà en attente (non bloquant, pour rester à l'écoute).
bool trame_en_attente(char* buf, size_t max_len) {
  if (!radio_flag) return false;
  radio_flag = false;
  size_t len = radio.getPacketLength();
  if (len == 0 || len > max_len - 1) { radio.startReceive(); return false; }
  int st = radio.readData((uint8_t*)buf, len);
  radio.startReceive();
  if (st != RADIOLIB_ERR_NONE) return false;
  buf[len] = 0;
  return sonde_frame_check(buf, len);
}

// =============================================================================
// Capteurs — stubs à remplacer par les vrais drivers (SENSOR_STUB)
// =============================================================================
float lire_pression_kpa() {         // Bar02 (MS5837-02BA, I2C 0x76)
  // TODO(SENSOR_STUB=false) : bibliothèque BlueRobotics MS5837
  return profondeur_m * 9.81f;      // pression hydrostatique (kPa)
}
float lire_temperature_c() {        // DS18B20 (OneWire sur PIN_DS18B20)
  // TODO(SENSOR_STUB=false) : DallasTemperature
  return 19.0f - 0.8f * profondeur_m;
}
float lire_lumiere() {              // TSL2591 (I2C 0x29) -> lux
  // TODO(SENSOR_STUB=false) : Adafruit_TSL2591
  return 800.0f * expf(-0.45f * profondeur_m);
}
float lire_batterie_v() {           // pont diviseur de la V3 (x4,9 environ)
  digitalWrite(PIN_VBAT_EN, LOW);
  delayMicroseconds(100);
  float v = analogRead(PIN_VBAT_ADC) * 3.3f / 4096.0f * 4.9f;
  digitalWrite(PIN_VBAT_EN, HIGH);
  return SENSOR_STUB ? 11.9f : v;
}

// =============================================================================
// Emission des trames métier
// =============================================================================
bool envoyer_mesure() {
  char trame[SONDE_FRAME_MAX];
  seq++;
  sonde_frame_data(trame, sizeof(trame), seq, t_ms(),
                   lire_pression_kpa(), profondeur_m,
                   lire_temperature_c(), lire_lumiere(), "LUX");
  if (journal_n < LOG_MAX) {
    strncpy(journal[journal_n], trame, SONDE_FRAME_MAX - 1);
    journal[journal_n][SONDE_FRAME_MAX - 1] = 0;
    journal_n++;
  }
  return envoyer(trame);
}

void envoyer_statut() {
  char trame[SONDE_FRAME_MAX];
  sonde_frame_status(trame, sizeof(trame), ETAT_NOM[(uint8_t)etat],
                     piston_pct, lire_batterie_v(), 0);
  envoyer(trame);
  dernier_statut_ms = millis();
}

void changer_etat(Etat e) {
  if (etat == e) return;
  etat = e;
  Serial.print("[FSM] -> "); Serial.println(ETAT_NOM[(uint8_t)etat]);
  envoyer_statut();
}

// =============================================================================
// MODE TEST : connexion PING/PONG puis envoi périodique
// =============================================================================
bool attendre_connexion() {
  char ping[SONDE_FRAME_MAX], recu[SONDE_FRAME_MAX];
  sonde_frame_command(ping, sizeof(ping), "PING", 0);
  Serial.println("[COMM] recherche de la station (PING toutes les 2 s)...");
  int n_ping = 0;
  while (true) {
    if (!envoyer(ping)) delay(1000);
    n_ping++;
    if (ecouter(recu, sizeof(recu), PING_PERIOD_MS)) {
      if (strstr(recu, ",C,PONG,") != nullptr) {
        Serial.print("[COMM] connecte a la station apres ");
        Serial.print(n_ping);
        Serial.println(" PING (RSSI indique par la station)");
        return true;
      }
      Serial.print("[COMM] trame inattendue : ");
      Serial.println(recu);
    }
    digitalWrite(PIN_LED, !digitalRead(PIN_LED));  // clignote : en attente
  }
}

// profondeur simulée du test : triangle 0 -> 4 -> 0 m aux vitesses réelles
float profondeur_test(uint32_t t_ms_dep) {
  float t = t_ms_dep / 1000.0f;
  float t_desc = DEPTH_MAX_M / SPEED_DESCENT;
  float t_asc  = DEPTH_MAX_M / SPEED_ASCENT;
  float cycle = fmodf(t, t_desc + t_asc);
  if (cycle < t_desc) return cycle * SPEED_DESCENT;
  return DEPTH_MAX_M - (cycle - t_desc) * SPEED_ASCENT;
}

void boucle_test() {
  static uint32_t t_connect = 0;
  static uint32_t dernier_d = 0, dernier_s = 0;
  if (t_connect == 0) {              // premier passage : on est connecté
    t_connect = millis();
    t_depart_ms = t_connect;         // t_ms() = temps depuis la connexion
    dernier_d = dernier_s = millis();
    digitalWrite(PIN_LED, HIGH);     // LED fixe : connecté
    envoyer_statut();
    radio.startReceive();            // rester à l'écoute après ce premier TX
  }

  // trame D toutes les TEST_SEND_PERIOD_MS
  if (millis() - dernier_d >= TEST_SEND_PERIOD_MS) {
    dernier_d = millis();
    profondeur_m = profondeur_test(millis() - t_connect);
    piston_pct = 100.0f * profondeur_m / DEPTH_MAX_M;
    // direction : la profondeur dans 200 ms dit si on descend ou on remonte
    etat = (profondeur_test((millis() - t_connect) + 200) < profondeur_m)
           ? Etat::ASCENT : Etat::DESCENT;
    envoyer_mesure();
    radio.startReceive();            // se remettre à l'écoute après l'émission
  }

  // trame S toutes les TEST_STATUS_PERIOD_MS
  if (millis() - dernier_s >= TEST_STATUS_PERIOD_MS) {
    dernier_s = millis();
    envoyer_statut();
    radio.startReceive();            // idem
  }

  // rester à l'écoute (au cas où la station parle) — juste afficher
  char recu[SONDE_FRAME_MAX];
  if (trame_en_attente(recu, sizeof(recu))) {
    Serial.print("[RX] "); Serial.println(recu);
  }
}

// =============================================================================
// MODE MISSION — profil de profondeur selon le temps (seconde de mission)
// =============================================================================
float profil_profondeur(float t_s) {
  if (t_s < t_fin_desc1)  return t_s * SPEED_DESCENT;
  if (t_s < t_fin_hold)   return HOLD_DEPTH_M;
  if (t_s < t_fin_desc2)  return HOLD_DEPTH_M + (t_s - t_fin_hold) * SPEED_DESCENT;
  if (t_s < t_fin_asc)    return DEPTH_MAX_M - (t_s - t_fin_desc2) * SPEED_ASCENT;
  return 0.0f;
}

void demarrer_mission() {
  t_fin_desc1 = HOLD_DEPTH_M / SPEED_DESCENT;                       // ex 20 s
  t_fin_hold  = t_fin_desc1 + HOLD_TIME_S;                          // ex 50 s
  t_fin_desc2 = t_fin_hold + (DEPTH_MAX_M - HOLD_DEPTH_M) / SPEED_DESCENT;
  t_fin_asc   = t_fin_desc2 + DEPTH_MAX_M / SPEED_ASCENT;           // ex 120 s
  t_depart_ms = millis();
  journal_n = 0;
  seq = 0;
  mesure_2m_faite = false;
  mesure_4m_faite = false;
  prochaine_borne = DEPTH_MAX_M - MEAS_STEP_M;                       // 3,5 m
  Serial.println("[MISSION] depart !");
  changer_etat(Etat::DESCENT);
}

void gerer_mission() {
  if (etat == Etat::INIT || etat == Etat::FAULT) return;

  float t_s = t_ms() / 1000.0f;
  profondeur_m = profil_profondeur(t_s);
  piston_pct = 100.0f * profondeur_m / DEPTH_MAX_M;

  // --- mesures déclenchées par le profil -------------------------------------
  if (!mesure_2m_faite && t_s >= t_fin_desc1) { mesure_2m_faite = true; envoyer_mesure(); }
  if (!mesure_4m_faite && t_s >= t_fin_desc2) { mesure_4m_faite = true; envoyer_mesure(); }

  // --- remontée : une mesure à chaque borne de 50 cm ------------------------
  if (t_s > t_fin_desc2) {
    if (prochaine_borne >= 0.0f && profondeur_m <= prochaine_borne + 0.01f) {
      envoyer_mesure();
      prochaine_borne -= MEAS_STEP_M;
    }
    // arrivée en surface : rejeu complet en rafale puis fin de mission
    if (t_s >= t_fin_asc) {
      changer_etat(Etat::SURFACE);
      envoyer_mesure();
      Serial.print("[SURFACE] rejeu du journal : ");
      Serial.println(journal_n);
      for (uint16_t i = 0; i < journal_n; i++) envoyer(journal[i]);
      journal_n = 0;
      changer_etat(Etat::INIT);            // prêt pour la 2e plongée
      return;
    }
  }

  // --- état courant selon la phase -------------------------------------------
  if (t_s < t_fin_desc1)        changer_etat(Etat::DESCENT);
  else if (t_s < t_fin_hold)    changer_etat(Etat::HOLD);
  else if (t_s < t_fin_desc2)   changer_etat(Etat::DESCENT);
  else                          changer_etat(Etat::ASCENT);

  // --- trame S périodique -----------------------------------------------------
  if (millis() - dernier_statut_ms >= STATUS_PERIOD_MS) envoyer_statut();
}

// =============================================================================
// Initialisation
// =============================================================================
void setup() {
  Serial.begin(115200);
  delay(2000);                       // laisser le temps d'ouvrir le moniteur
  Serial.println("\n=== SONDE HYDRA — firmware v1 ===");
#if MODE_TEST_COMM
  Serial.println("=== MODE TEST DE COMM (MODE_TEST_COMM = 1) ===");
#else
  Serial.println("=== MODE MISSION COMPLETE (MODE_TEST_COMM = 0) ===");
#endif

  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_VEXT, OUTPUT);
  digitalWrite(PIN_VEXT, LOW);       // périphériques ON (Vext actif bas)
  pinMode(PIN_VBAT_EN, OUTPUT);
  digitalWrite(PIN_VBAT_EN, HIGH);
  pinMode(PIN_MAG_STOP, INPUT_PULLUP);
  pinMode(PIN_EN, OUTPUT);           // TMC2209 désactivé pour l'instant
  digitalWrite(PIN_EN, HIGH);
  pinMode(PIN_STEP, OUTPUT);
  pinMode(PIN_DIR, OUTPUT);

  Wire.begin(17, 18);                // I2C capteurs + OLED (V3 : SDA 17, SCL 18)

  int st = radio.begin(LORA_FREQ, LORA_BW, LORA_SF, LORA_CR,
                      0x12, LORA_PWR, 8, LORA_TCXO);
  if (st != RADIOLIB_ERR_NONE) {
    Serial.print("[LoRa] initialisation echouee, code ");
    Serial.println(st);
    while (true) { delay(100); }     // pas de mission sans radio
  }
  radio.setDio1Action(on_dio1);
  Serial.println("[LoRa] SX1262 initialise (915 MHz, SF8, BW125, TCXO 1.8V)");

#if MODE_TEST_COMM
  // --- test de comm : attendre la station puis envoyer périodiquement --------
  attendre_connexion();
  radio.startReceive();              // rester à l'écoute entre les émissions
#else
  // --- mission : départ auto après 10 s (bouton PRG = départ immédiat) -------
  delay(500);
  envoyer_statut();
  Serial.println("depart de la mission dans 10 s (PRG = depart immediat)");
  uint32_t t0 = millis();
  while (millis() - t0 < 10000) {
    if (digitalRead(0) == LOW) break;   // bouton PRG
    delay(10);
  }
  demarrer_mission();
#endif
}

void loop() {
#if MODE_TEST_COMM
  boucle_test();
  delay(10);
#else
  // 2e plongée (le CR dit qu'on fait ça deux fois) : bouton PRG pour relancer
  if (etat == Etat::INIT && t_depart_ms != 0 && digitalRead(0) == LOW) {
    delay(50);                                   // anti-rebond
    if (digitalRead(0) == LOW) demarrer_mission();
  }
  gerer_mission();
  delay(50);
#endif
}
