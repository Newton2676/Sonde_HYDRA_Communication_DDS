# Format des paquets — Sonde HYDRA

Version 1.0 — rédigé pour le to-do « format des paquets » du CR du 13/12.
Ce format est utilisé sur **tous les liens** de la chaîne :

| Lien | Support | Remarques |
|---|---|---|
| Sonde → Station | LoRa 915 MHz (SX1262) | une trame = un payload LoRa, sans terminaison |
| Station → PC | USB série (115200 bauds) **et/ou** UDP (WiFi, port 7667) | terminaison `\r\n` ajoutée par la station |
| PC → bus DDS | UDP multicast (Cyclone DDS) | la trame brute est copiée dans le champ `raw` |

C'est un format **ASCII lisible** (debuggable à l'œil sur un terminal radio),
**compact**, avec **checksum XOR** — en plus du CRC matériel du modem SX1262.

## 1. Trame générique

``
$<TEAM=,<TYPE>,<champ1>,<champ2>,...*<CS>\r\n
```

- `$` : début de trame
- `TEAM` : numsɲo d'équipe MATE, 2 à 8 caractères `[A-Z0-9]` (ex. `PN07`)
- `TYPE` : `D` (données), `S` (statut), `C` (commande)
- champs séparés par `,`, décimales avec un point, **pas d'espaces**
- `*CS` : checksum = **XOR** des codes ASCII de tous les caractères situ}s
  entre ``(^۝H
H]
؈
^۝JK[ȌȘښYٜٜȚ^H
ʛXZݜ؝[\ʊÂˈ\ۚ[ؚ\ۛȘߛ؈
Hݘ][ۈ	ؚ۝]H۰흰ꈜ𪜚YKՑȜݜȓԘHH؛YCBȈ۞XYوݙJCBÂў[\HH؛ݛHڙXڜݛHݜȘ̍˔ˑTБSՋ͋LK΍KÂ؉ԉ׉Ӊ׉̉׉͉׉ˉ׋ˋȏHј8dȘ	̍˔ˑTБSՋ͋LK΍K
̑BÂȈȌˈ؛YH8%ۛЪY\Ș؜]\܈
ܚXȑȘۛٙT؛\X
CBÂؘBɏPSOˑٜOˏۜϋٜܗڔOˏ\ۏˏ[\؏ˏYڝˏ[ڝʏԏÂؘBÂ߈ژ[\\H[ڝ0ꈋȝ؛]\܈ٛX\ܝYHBߋKK_KK_KK_KK_B߈ٜXZ[݌̈8%ݛpꜛșH؛YK[؜Ъ[Y[ݰꈜ\țHۛٙH0舘ژ\]YH0ꛚ\ܚ[ۈB߈ۜ؈Z[݌̈\ȟ[\ș\Z\țH
ʙ0ꜘ\݈HHZ\ܚ[ۊʈ
ًȰɍJHB߈ٜܗڔXۛ؝ԘHٜܚ[ۈ
ʚYۜݘ]\]YJʈ
̌0舛Hݜ٘XيHB߈\ۘۛ؝Hۙۛٙ]\ˈ0ꙝZ]HȘ\HٜܗڔHȎKΌXH
X]HݘيHB߈[\ؘۛ؝0̐ȟ[\0ꜘ]\و̎̌B߈Yڝۛ؝ٛۈ[ڝ^
ӌ͎LJH݈ۛȊQʈB߈[ڝ[ݛHVȘӓ؈ȘЕ؈[ڝ0ꈙHYڝBÂў[\HȘ	̍ˑˌN͍LNKΎˌN͋͋͋V
̌BÂψۜܙ\ܛۙ0舛	ٞ[\HHԈ
0ʈ̍ȌN͌N͌ȕUȎKΈԘHǨH͈̋0̐Âψ͍ȕȰΊHȚXڈۜ؈ٛ\Xو	ڙ]\وUˈHٜܚ[ۈ\݈Yۜݘ]\]YCBψ
KΈԘH8¢HH	٘]HݘيH]Hݛpꜛș	𪜝Z\Hٜ؈ٛHۛЪ\ȓPUKÂÂȈȌˈ؛YHȸ%ݘ]]HHۛٙH
ܚXȑȘۛٙTݘ]\؊CBÂؘBɏPSO˔ˏՐUOϏڜݛۗܘݏˏ؝ݏˏ\܏ʊДÂؘBÂˈՄitE` ∈ `INIT`, `DESCENT`, `HOLD`, `ASCENT`, `SURFACE`, `FAULT`
- `piston_pct` : position du piston en % de course (0 = repos, 100 = butée)
- `batt_v` : tension batterie en volts
- `err` : bits d'erreur (uint16) — bit0 = capteur, bit1 = moteur, bit2 = radio,
  bit3 = butée magnétique introuvable ; `0` = OK

Envoyée à chaque changement d'état + toutes les 5 s pendant la mission.
Exemple : `$PN07,S,DESCENT,35,11.85,0*3D`

## 4. Trame C — commande station → sonde (topic DDS `SondeCommanda)

```
$<TEAM>,C,<CMD>,<param>*<CS>
```

- `CMD` ∈ `START` (départ de la plongée), `ABORT` (remontée immédiate),
  `REPLAY` (renvoi du journal complet), `PING`
- `param` : entier signé (ex. profondeur cible en cm pour une future commande
  `SET_DEPTH`)

Exemples : `$PN07,C,START,0*06` — `$PN07,C,ABORT,0*0C`

## 5. Convention temps

`t_ms` = temps depuis le départ de la mission (commande `START` ou mise à
l'eau). C'est le temps utilisé pour les graphiques. La trame D est émise
**à chaque mesure** (palier de 2 m, palier de 4 m, puis tous les 50 cm en
remontée) et le journal complet est **rejoué en rafale** une fois la surface
atteinte (`REPLAY` automatique) pour garantir la réception même si des
paquets LoRa ont été perdus en direct.

## 6. Correspondance avec l'IDL DDS

`idl/sonde.idl` est la **source de vérité** : les trames D/S/C sont converties
en `SondeSample / `SondeStatus` / `SondeCommand`  par le bridge
(`python/sonde_comms/bridge.py), publié sur le bus DDS (UDP multicast).

Champs supplémentaires côté DDS (non transportés en radio) :
``raw  (trame brute, traçabilité), et le temps de réception est ajouté par les
consommateurs (logger CSV).
