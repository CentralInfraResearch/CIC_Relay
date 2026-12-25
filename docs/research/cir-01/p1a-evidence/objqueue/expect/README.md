# Az expect-lista prototípusa (`.mutation-expect.json`)

**Csak riport.** Nem hagy ki mérést, nem írja felül a nyers ítéletet, és nem lazítja a meglévő quality gate-et.

**Részei:**
- a séma: `scripts/mutation_expect.schema.json`;
- a validálás és a riport: `scripts/mutation_expect.py`;
- a tesztek a negatív kontrollokkal: `tests/test_tools/test_mutation_expect.py`.

## Mit tartalmaz egy besorolás

| Mező | Jelentés |
|---|---|
| `mutant_id` | a go-mutants mutánsazonosítója |
| `object_id` | a meglévő `object-id/1` azonosító (`object_mutation.attribute`); új objektumregiszter nincs |
| `rule` | a mutációs szabály |
| `input` | `scope: "run"`, a futás `input_merkle_hash`-e és git fája |
| `tool` | a go-mutants pin és az `objmutexec` `go.sum` digestje |
| `category` | `EQUIVALENT`, `CONTRACT_EQUIVALENT`, `ACCEPTED_DIFFERENCE`, `UNSTABLE`, `NON_TERMINATING` vagy `UNRESOLVED` |
| `review` | `PROPOSED` vagy `ACCEPTED`; az `ACCEPTED`-hez `decided_by` kell |
| `reason`, `evidence` | indoklás, és a bizonyítékfájl útvonala a sha256-jával |
| `validity` | a környezet (`linux/amd64`, 64 bites `int`, Go 1.26.12, a futás fája) és azok a feltételek, amelyeken az érvelés áll; a `CONTRACT_EQUIVALENT`-hez kötelező |

## Érvényességi tartomány

**Az `input_merkle_hash` futásszintű, nem objektumszintű.** A 7. kör 150 feladatának egyetlen közös hash-e van.
- Egy besorolás ezért csak arra a futásra érvényes, amelyik pontosan ugyanazzal a bemenettel (fával) és ugyanazokkal az eszközökkel fut.
- Bármilyen változás után minden besorolás `STALE` lesz.
- A szelektív érvényességhez, vagyis hogy egy besorolás máshol történt változás után is érvényes maradjon, a P1B objektumszintű Merkle-mechanizmusa kell. Ez itt nincs meg.

**Nincs automatikus átkötés.** A builder nem ír felül olyan listát, amelynek bejegyzései más futásbemenetre hivatkoznak.
- Új hashre egy besorolás csak úgy kerülhet át, ha az indoklását újra ellenőrizték.
- Addig a régi bejegyzések megmaradnak, és a riport `STALE`-ként mutatja őket.
- A P1B előtt ez azt jelenti, hogy minden új futás után minden bejegyzés `STALE`. A listát kézzel nem építjük újra minden futásra.

**Az érvényességi feltételek:**
- **A 45 elérhetetlen, illetve elérhető, de ekvivalens NOT COVERED besorolás** az érvelésben idézett hívókon és korábbi ellenőrzéseken áll. A `b0cc6e13` ráadásul a 64 bites `int`-en is.
- **Az 5 ütközéses** besorolás a sha256 ütközésállóságára épül. Ezért `CONTRACT_EQUIVALENT`, nem abszolút ekvivalens.
- **Az `eqrev` 7 szerződéses** besorolásából 6 az ütközésállóságra épül, egy (`6aee1e9f`) arra, hogy a publikus API nem állít elő ilyen bemenetet.

## Mit utasít el, és mit jelent

| Eset | Kezelés |
|---|---|
| a séma elutasítja (benne az ismeretlen kategória, az `ACCEPTED` `decided_by` nélkül, a nem `run` scope) | elutasítva, `SCHEMA` |
| duplikált mutáns | elutasítva, `DUPLICATE` |
| a bizonyítékfájl hiányzik, más a digestje, vagy nem nevezi meg a mutánst | elutasítva, `EVIDENCE` |
| idegen mutáns, nincs a futás katalógusában | elutasítva, `FOREIGN` |
| más bemeneten vagy más eszközzel készült besorolás, vagy más objektumhoz tartozó mutáns | jelentve, `STALE` |
| egy listán lévő mutáns nem élte túl a mérést | jelentve, `LISTED_NOT_SURVIVING` (elavult) |
| a kategóriának ellentmond a mért státusz | jelentve, `MISMATCH` |
| túlélő besorolás nélkül | jelentve, `UNRESOLVED` |

**A nyers és az értékelt eredmény mindig külön jelenik meg.** Az értékeltbe csak `ACCEPTED` besorolás számít, és csak egy LIVED mutánst vehet ki ekvivalencia-jellegű kategóriával.

**A `NON_TERMINATING` mutáns mindkét nézetben TIMED OUT marad**, ölésnek soha nem számít. Az `objmutexec` egy időtúllépett futást egyszer, kétszeres időkorláttal megismétel, és mindkét kísérlet nyers adatát megőrzi (`attempts`).

## A 7. kör javasolt besorolása

**A lista:** `.mutation-expect.json`, 337 bejegyzés, mind **PROPOSED**. A `build_expect.py.txt` állítja elő a bizonyítékfájlokból.

A riport a LIVED és a TIMED OUT mellett a NOT COVERED mutánsokat is besorolja. A NOT COVERED egyik efficacyba sem számít bele.

| Kategória | Mutáns | Forrás |
|---|---|---|
| EQUIVALENT | 314 | `equivalents-parseLedger.json` („igazolt”), `eqrev/`, `eqrev2/` (equivalent-verified), `mechanical.json`, `notcovered/` (45) |
| CONTRACT_EQUIVALENT | 12 | `eqrev/B-verdicts.json`, 7 mutáns: csak sha256-ütközéssel vagy belső hívással ölhető. A tulajdonos 2026-12-23-án ekvivalensnek mondta; itt mégis PROPOSED. |
| | | `notcovered/Y-verdicts.json`, 5 mutáns: csak ütközéssel ölhető. |
| ACCEPTED_DIFFERENCE | 4 | `eqrev2/E-verdicts.json`: csak a map-sorrendtől függő részletszöveg más |
| NON_TERMINATING | 7 | `timeouts.json`: mind az 5 teljes körben TIMED OUT, a kódban lefagyás |

**A 7. kör riportja** (`report-r7.md`):
- nyers efficacy: 95,33%;
- értékelt efficacy: 95,33%, mert nincs elfogadott besorolás;
- 6 UNRESOLVED: 2 LIVED és 4 NOT COVERED. Mind a hatot a 7. kör után írt tesztek ölik meg.

**A besorolások nincsenek elfogadva:**
- Az EQUIVALENT bejegyzések egy része ágensi átnézésből jön. Az ágensek kódhelyre vezették vissza az invariánst, de ezt tételesen senki nem auditálta.
- **A NON_TERMINATING besorolásnak még hiányzik a nyers evidenciája:** a két kísérlet (`attempts`). Az újramérés csak a 7. kör után került be, így ezt a következő kör adja.
- **A következő futásra** (új fa, új `input_merkle_hash`) minden bejegyzés `STALE` lesz. A listát az új futásra újra kell építeni és át kell nézni. Ez a futásszintű hash következménye.
