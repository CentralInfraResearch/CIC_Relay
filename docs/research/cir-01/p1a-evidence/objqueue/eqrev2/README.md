# A maradék 272 túlélő átnézése (6. kör, `f83c8f4`)

**Hatókör:** a 6. kör túlélői, amelyeket az első átnézés (`../eqrev/`) nem vizsgált:
- `pkg/m5evidence`: 168;
- `pkg/hostsign`: 100;
- `tools/cidag`: 3;
- `pkg/principal`: 1.

**Módszer:**
- Öt független ágens (D–H) dolgozott, mutánsonként egy gyilkos tesztet keresve. Ahol nem találtak, kódhelyre vezették vissza az invariánst.
- **Ezután a go-mutants döntött, nem az ágensek kézi mutációja.** A `cafc931`-hez hozzáadtam mind a 8 gyilkos tesztfájlt (`verify.sh.txt`).
  - Mind a 8 együtt is lefordul. A `go vet` tiszta, és az érintett package-ek teljes tesztje zöld az eredeti kódon.
  - Utána egyetlen go-mutants session megmérte mind a 272 mutánst (`measured.json`).

## Eredmény

| Ágens szerint | go-mutants: KILLED | go-mutants: LIVED |
|---|---|---|
| killed | 183 | **1** |
| killed-detail-only | 14 | 4 |
| killed-collision-only | 1 | 0 |
| equivalent-verified | **1** | 68 |

**199 mutánst ölnek meg a gyilkos tesztek; 73 marad túlélő.** A 73 túlélő:
- **68 igazoltan ekvivalens.**
- **4 csak a részletszövegben más:** `hostsign/policy.go:537` (×3) és `:303`. A `Validate` mindegyikben elbukik, csak az jelentett hibaüzenet vagy művelet más, amely gyakran a map-sorrendtől függ. Determinisztikusan nem tesztelhető, ezért ekvivalensként kezelendő.
- **1 nyitott:** `facts.go:138` (`4d95219f90`), and-to-or.
  - **Az ágens tévedése:** a mutációt így alkalmazta: `!creates || (…)`. A go-mutants viszont az AST szerint mutál: `(!creates || outcome==EFFECTED) && !closed`.
  - **Emiatt a teszt nem öli meg:** lezárt update-en ez is hamis.
  - **Mivel ölhető meg:** egy nem lezárt, NOT_EFFECTED update-tel, amelyen a mutáns `Held=true`-t ad. Erre még nincs teszt.

**1 ekvivalensnek mondott mutánst** (`evidence.go:571`, `216b73364c`) a go-mutants KILLED-nek mér. Az ágens ekvivalencia-állítása tehát téves volt; a mutánst a gyilkos tesztek közül valamelyik megöli.

## Az ellenőrző eltérései: nem teszthiányok, hanem viselkedésbeli kérdések

| Mutáns | Hely | Mit mutat |
|---|---|---|
| `527023b1c6` | `m5evidence/evidence.go` | Egy `"expected_relations":{}`-t tartalmazó adoption Decision-t az ellenőrző mindig elutasítja (VERIFIER_SELF_CHECK_FAILED). Ennek oka, hogy a `ParseAdopt` az aláírt kanonikus bájtokból kihagyja az üres mapet. |
| `2dc581d780` | `m5evidence/evidence.go` | Az approval parser és a controller aláír egy érvénytelen UTF-8 kulcsot, amit az ellenőrző DECISION_MALFORMED-del utasít el. |
| `38256233c5` | `m5evidence/delete_verify.go` | A `resourceRE` megengedi a `/`-t, de a `DeleteRequestJudge` a target utolsó `/` utáni szakaszát veszi objektumnak. Egy `/`-t tartalmazó azonosítójú objektum UNCERTAIN törlése soha nem oldható fel. |

**Pánikok, amelyekre eddig egy teszt sem figyelt** (csak a mutánsban pánikol, az eredeti helyes): `hostsign`:
- a `RelatedPathID` suffixes sablonnal;
- az `Engine.Handle` nil `Config.Held` mellett;
- egy építhetetlen URL esetén.

Az `m5evidence`-ben:
- a `bindings` index out of range;
- a `resolution_v1`;
- az `evidence.go` nil pointer;
- a `set.go`.

**Az instabil `hostsign/policy.go:237` (`41bac253`):** csak egy meglévő teszt öli meg, és csak akkor, ha a map-bejárás az `observe-boot-attachments`-et az `observe-boot-volume` előtt éri el. Ez 40 futásból 6-szor történt meg. Az E ágens tesztje determinisztikusan megöli.

**Exportált API-n mérhető, hívóoldalról ekvivalens mutánsok:** ezek ugyanabba a kategóriába esnek, mint az előző körben az ütközéses és a belső mutánsok.
- F ágens: 5 `SelectUnique` nil vagy üres szelet, és 7 csak közvetlen exportált hívással elérhető mutáns.
- E ágens: 4 `ExpectedQuery` nil vagy üres map.

## Döntés (a tulajdonos, 2026-12-23)

**A gyilkos tesztek bekerültek a package-ekbe.** A nevükből az `Eq…` előtag lekerült.

| Package | Fájl |
|---|---|
| `pkg/m5evidence` | `evidence_reachable_internal_test.go`, `resolution_reachable_test.go`, `set_ledger_reachable_internal_test.go`, `verify_reachable_more_test.go` |
| `pkg/hostsign` | `policy_reachable_test.go`, `engine_reachable_test.go` |
| `tools/cidag` | `main_reachable_test.go` |

**A 3 ellenőrző-oldali eltérés reprodukáló tesztet kapott:** `pkg/m5evidence/known_discrepancy_test.go`, `TestKnownDiscrepancy…`.
- A tesztek a **jelenlegi** viselkedést rögzítik, hogy egy változása látszódjon.
- Hogy a viselkedés helyes-e, az a tulajdonos döntése (D11, HOLD), nem a teszteké.

**A 7. kör után nyitott 2 mutáns lezárva.** Mindkettőt az eredeti kódon átmenő, a kézzel, az AST szerint alkalmazott mutánson elbukó teszt öli meg:
- `facts.go:138` (`4d95219f90`): `TestARefusedUnclosedUpdateIsNotHeld`. Egy elutasított (412), NOT_EFFECTED, nem lezárt update ellenőrzött, és `Held == false`. A mutáns `(!creates || EFFECTED) && !closed` mellett `Held == true`.
- `hostsign/engine.go:533` (`5b5d91ce`): `TestABodyReadPastTheDeadlineIsATimeout`. A válasz olvasása a határidőn túl TIMEOUT, nem TRANSPORT_ERROR.
