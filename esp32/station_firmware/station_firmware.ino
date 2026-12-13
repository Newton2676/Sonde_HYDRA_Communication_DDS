// =============================================================================
// SONDE HYDRA — firmware de la station (Heltec WiFi LoRa 32 V3)
//
// Reçoit les trames LoRa de la sonde et les retransmet au PC de deux façons
// (le bridge Python accepte les deux, voir python/sonde_comms/bridge.py) :
//   1. USB série   : la même trame + CRLF sur le port série (115200 bauds)
//   2. UDP (WiFi)  : la même trame envoyée à PC_IP:PC_PORT
//   3. réception des commandes (trames C) en UDP sur le port CMD_PORT,
//      retransmises par LoRa vers la sonde.
//
// L'OLED affiche la dernière trame reçue (debug sur le terrain).
//
// Bibliothèques : RadioLib + Wifi (incluse). OLED : U8g2 (facultatif,
// géré par USE_OLED).
//
// IDE Arduino : carte « Heltec WiFi LoRa 32 (V3) ».
// =============================================================================
#include <RadioLib.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <Wire.h>

#define USE_OLED 1
#if USE_OLED
#include <U8g2lib.h>
#endif

#include "../common/sonde_frame.h"

// ---- configuration LoRa (identique sur la sonde !) ---------------------------
#define LORA_NSS   8
#define LORA_DIO1  14
#define LORA_RST   12
#define LORA_BUSY  13
#define LORA_FREQ  915.0
#define LORA_BW    125.0
#define LORA_SF    8
#define LORA_CR    5
#define LORA_PWR   14
#define LORA_TCXO  1.8     // V — TCXO de la V3

// ---- configuration réseau (à adapter au WiFi de la compétition) -------------
const char* WIFI_SSID = "HYDRA-STATION";   // SSID du WiFi (ou point d'accès)
const char* WIFI_PASS = "hydrasonde";
const char* PC_IP     = "192.168.4.1";    // IP du PC qui exécute le bridge
#define PC_PORT    7667                    // port du bridge (UDP)
#define CMD_PORT   7668                    // port d'écoute des commandes
// Le plus simple au bord du bassin : créer un point d'accès sur le PC
// (Mobile hotspot Windows) et mettre son IP/SSID ci-dessus.

// ---- broches V3 ---------------------------------------------------------------
#define PIN_LED    35
#define PIN_VEXT   36    // actif bas

SX1262 radio = new Module(LORA_NSS, LORA_DIO1, LORA_RST, LORA_BUSY);

#if USE_OLED
// V3 : OLED SSD1306 0x3C sur SDA=17, SCL=18, RST=21 (alimenté par Vext)
U8G2_SSD1306_128X64_NONAME_F_HW_I2C oled(U8G2_R0, /* reset=*/ 21,
                                          /* clock=*/ 18, /* data=*/ 17);
#endif

WiFiUDP udp;
WiFiUDP udp_cmd;

volatile bool rx_flag = false;
volatile bool irq_enabled = true;    // false pendant NOS émissions
uint32_t n_recues = 0;
uint32_t n_pong = 0;

// interruption DIO1 : une trame est arrivée
void on_lora_rx() {
  if (irq_enabled) rx_flag = true;
}

// émission LoRa sans se faire réveiller par notre propre TX
void emettre(const char* trame) {
  irq_enabled = false;
  rx_flag = false;
  int st = radio.transmit((uint8_t*)trame, strlen(trame));
  irq_enabled = true;
  if (st != RADIOLIB_ERR_NONE) {
    Serial.print("[TX] echec code ");
    Serial.println(st);
  }
  radio.startReceive();              // toujours revenir en écoute
}

void afficher_oled(const char* trame, int rssi) {
#if USE_OLED
  oled.clearBuffer();
  oled.setFont(u8g2_font_6x10_tr);
  oled.drawStr(0, 10, n_pong > 0 ? "SONDE CONNECTEE" : "SONDE -> STATION");
  oled.setCursor(0, 22);
  oled.printf("recues:%lu pong:%lu", (unsigned long)n_recues, (unsigned long)n_pong);
  oled.setCursor(0, 34);
  oled.printf("RSSI: %d dBm", rssi);
  // trame (tronquée si trop longue)
  size_t tl = strnlen(trame, SONDE_FRAME_MAX);
  char ligne[22];
  for (int l = 0; l < 3; l++) {
    if ((size_t)(l * 21) >= tl) break;
    strncpy(ligne, trame + l * 21, 21);
    ligne[21] = 0;
    oled.drawStr(0, 46 + l * 12, ligne);
  }
  oled.sendBuffer();
#endif
}

void traiter_trame(const char* trame, size_t len) {
  if (!sonde_frame_check(trame, len)) {
    Serial.println("[RX] trame invalide (checksum) — ignoree");
    return;
  }
  n_recues++;
  int rssi = radio.getRSSI();

  // 1) vers le PC par le port série (le bridge peut écouter en --serial)
  Serial.print(trame);
  Serial.print("\r\n");

  // 2) vers le PC en UDP (le bridge écoute en UDP par défaut)
  if (WiFi.status() == WL_CONNECTED) {
    udp.beginPacket(PC_IP, PC_PORT);
    udp.write((const uint8_t*)trame, len);
    udp.endPacket();
  }

  // 3) feedback local
  digitalWrite(PIN_LED, HIGH);
  delay(5);
  digitalWrite(PIN_LED, LOW);
  afficher_oled(trame, rssi);

  // 4) poignée de main : répondre PONG au PING de la sonde (test de comm)
  if (strstr(trame, ",C,PING,") != nullptr) {
    char pong[SONDE_FRAME_MAX];
    sonde_frame_command(pong, sizeof(pong), "PONG", 0);
    Serial.println("[PING] sonde detectee -> reponse PONG");
    n_pong++;
    emettre(pong);
  }
}

// station -> sonde : commandes reçues en UDP, retransmises en LoRa
void relayer_commande() {
  int packetSize = udp_cmd.parsePacket();
  if (packetSize <= 0) return;
  char buf[SONDE_FRAME_MAX];
  int n = udp_cmd.read(buf, sizeof(buf) - 1);
  if (n <= 0) return;
  buf[n] = 0;
  if (!sonde_frame_check(buf, n)) {
    Serial.println("[CMD] trame invalide — ignoree");
    return;
  }
  Serial.print("[CMD] relais LoRa : ");
  Serial.println(buf);
  emettre(buf);
}

void setup() {
  Serial.begin(115200);
  delay(2000);
  Serial.println("\n=== SONDE HYDRA — station de reception v1 ===");

  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_VEXT, OUTPUT);
  digitalWrite(PIN_VEXT, LOW);       // OLED ON (Vext actif bas)

#if USE_OLED
  oled.begin();
#endif
  afficher_oled("init...", 0);

  // --- WiFi + UDP -------------------------------------------------------------
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  uint32_t t0 = millis();
  Serial.print("[WiFi] connexion a ");
  Serial.print(WIFI_SSID);
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 15000) {
    delay(200);
    Serial.print(".");
  }
  if (WiFi.status() == WL_CONNECTED) {
    Serial.print(" OK, IP station : ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("\n[WiFi] echec de connexion — mode serie seul (USB)");
  }
  udp.begin(PC_PORT);
  udp_cmd.begin(CMD_PORT);

  // --- LoRa --------------------------------------------------------------------
  int st = radio.begin(LORA_FREQ, LORA_BW, LORA_SF, LORA_CR,
                      0x12, LORA_PWR, 8, LORA_TCXO);
  if (st != RADIOLIB_ERR_NONE) {
    Serial.print("[LoRa] initialisation echouee, code ");
    Serial.println(st);
    afficher_oled("ERREUR LoRa", 0);
    while (true) { delay(100); }
  }
  radio.setDio1Action(on_lora_rx);
  radio.startReceive();
  Serial.println("[LoRa] en ecoute (915 MHz, SF8, BW125)");
  afficher_oled("en ecoute...", 0);
}

void loop() {
  // --- trame reçue par LoRa ----------------------------------------------------
  if (rx_flag) {
    rx_flag = false;
    char buf[SONDE_FRAME_MAX + 1];
    size_t len = radio.getPacketLength();   // longueur réelle du paquet
    if (len > SONDE_FRAME_MAX) len = SONDE_FRAME_MAX;
    int st = radio.readData((uint8_t*)buf, len);
    if (st == RADIOLIB_ERR_NONE) {
      buf[len] = 0;
      traiter_trame(buf, len);
    } else {
      Serial.print("[RX] erreur lecture, code ");
      Serial.println(st);
    }
    radio.startReceive();          // se remettre en écoute tout de suite
  }

  // --- commandes PC -> sonde ---------------------------------------------------
  relayer_commande();
}
