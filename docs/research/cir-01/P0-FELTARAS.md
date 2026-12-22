# CIR-01 P0 — Feltárás: Merkle DAG vezérelt, újrafelhasználható worker pool alapú CI-végrehajtás

**Státusz:** P0 átadandó, jóváhagyásra vár. Implementáció nem készült. A forrásrepository és a CIR-01 claimek változatlanok.
**Hely:** `CentralInfraResearch/CIC_Relay` kutatási fork, branch `research/cir-01-p0`, kiinduló commit `0854798`.
**Kapcsolódó baseline:** [CIR-01-RELAY-CI-BASELINE-001](https://github.com/CentralInfraResearch/merkle-ci/pull/25) (merkle-ci PR #25, commit `919a8d4`).
A futási idők nyers forrása ott van. Ez a dokumentum nem másolja át, csak hivatkozik rá.

Kulcsszavak: MUST, MUST NOT, SHOULD (RFC 2119).

---

## 1. Forrás- és verzióleltár

| Forrás | Rögzített változat | Megjegyzés |
|---|---|---|
| `CentralInfraResearch/CIC_Relay` (fork) | `main` = `0854798cbb4d72a4a3a91dbe937ccd8d0ac2881a` | Azonos az upstream `main`-nel. Ez a P0 minden Relay-hivatkozásának alapja. |
| `CentralInfraCore/CIC_Relay` | `0854798cbb4d72a4a3a91dbe937ccd8d0ac2881a` | Upstream. Csak olvastuk, és a forkon keresztül. |
| PR #324 (adaptív Go mutation sharding) | head `8428f8f0066b1514e4849dde5b18b088f493b0e8`, merge `0854798` | Branch a forkban: `feature/adaptive-mutation-sharding`. |
| PR #326 (egy PR-pipeline) | head `5f2b24b03aa0c8c25e464bf7aa5c40b0f40a69ba`, nyitott draft | Branch a forkban: `ci/one-pr-pipeline`. A bázisa `f2fcf03`, a #324 előtti. A mutation workflow-kat nem érinti. |
| Run `51003060466` (`mutation-pr`, PR #324 head) | 1. kísérlet, success | A nyers jobrekord a baseline-ban: `raw/jobs/51003060466.json`, sha256 `a76ea401…934fc4`. |
| A modell (package-chunk) mérőbranch | `measure/ab-old-method` = `de2608ca831d14d32d98a35294201a3b49a2437c` | A „never merged” A/B mérés forrása. |
| `CentralInfraCore/cic-primitive-forms` | `main` = `3656153ca44cfeb902a5b3b73a6104e7ba325efe` | Csak olvastuk. A `p1-proof.yml` utolsó változása `e174ec9` (2026-11-21). |
| `CentralInfraResearch/merkle-ci` | `main` = `5eb0a283c24df72f3d2c98053cb64083585ec464` | CIR-01 referencia. A PR #25 (`919a8d4`) adja a baseline evidenciát. |

A mérőeszközök pinjeit a `.measurement-tools.json` tartalmazza (a hivatkozás a `0854798` commitra vonatkozik):

| Eszköz | Verzió |
|---|---|
| Go | `go1.26.12` |
| gremlins | `v0.6.0` |
| cargo-mutants | `27.1.0` |
| rustc | `1.96.1` |

A pineket a `.github/actions/measurement-reference` és a `quality_gate.py check-tools` érvényesíti.

## 2. Képességmátrix

A sorrend a feladatleírás 4. pontjának logikai láncát követi.

**Jelölés:**
- **M**: meglévő
- **R**: részben meglévő
- **A**: adaptálandó
- **Ú**: ténylegesen új

**Hivatkozások:**
- Relay: `útvonal:sor` a `0854798` commiton
- Forms: `forms:` előtag, a `3656153` commiton
- merkle-ci: `mci:` előtag, az `5eb0a28` commiton

| # | Képesség | Áll. | Hivatkozás és evidencia | Megállapítás |
|---|---|---|---|---|
| 1 | Forráskód melletti companion YAML | R | `go.meta.schema.yaml:3-11,103-156`; generátor: `tools/go.meta.gen.py` (`make meta-go`, `Makefile:376`) | 413 Go-, 49 Python- és 0 Rust-companion van. 454 companionban 5147 objektum, ebből 2198 `references`-szel és 2703 `calls`-szal; az utóbbi a sémában nem szerepel. A `related_nodes` mindenhol üres. 8 YAML nem parse-olható. **Semmi nem validálja őket a séma ellen** (`tools/infra.py:198-220` csak a `project.yaml`-t). |
| 2 | Tipizált objektumazonosító | M | `scripts/object_model.py:195-208` (`object-id/1`: `go:<importpath>.<Recv>.<Name>[@build()]`), `tools/objinventory/main.go` (go/ast) | Ez az egyetlen gépileg ellenőrzött objektumidentitás. Független a companion YAML-tól, és jelenleg nincs összekötve vele (ld. D1). |
| 3 | Objektumok közötti kapcsolatok | R | A YAML `references`/`calls` mezői szabad szövegek. `tools/affected/main.go:28-98`: package-szintű fordított import-lezárás (`golang.org/x/tools/go/packages`), használja: `verify.yml:121` | Objektumszintű, ellenőrzött él nincs. Package-szinten a Go toolchain import-gráfja autoritatív, és nem kell tárolni. |
| 4 | Kanonikus bájtok és digest | M | `pkg/canonicaljson.ToJSON`; `scripts/quality_gate.py:136` (`canonical_digest`); `pkg/cidag` profilja (`docs/hu/CI-MERKLE-DAG-CONTRACT.md` §3); forms:`tools/test-evidence/canon.py`; mci:`tools/dc_001.py:73` | A három implementáció a cidag-profilon belül bájtra azonos (mért, a szerződés §3 szerint). Új kanonizálás nem kell. |
| 5 | Objektumszintű Merkle-kulcs | R | forms:`tools/proof-plan/merkle.py:64-92` (SCC-összevont kulcs a typeddeps/scipdeps gráfon); forms:`tools/proof-plan/extractor/typeddeps` | A Formsban létezik Go-deklarációs szinten, a Relayben nem. Átvétele repókon átívelő eszközfüggés (D2). A `pkg/merkle.MerkleRoot` változó hosszú listára alkalmatlan (`merkle.go:66-70`, a cidag-szerződés §2 mérése szerint). |
| 6 | CI Merkle DAG | M, A | `pkg/cidag` (`cidag.go:26-44`, `build.go:105` `Build`, `build.go:214` `Verify`, `template.go:198` `TemplateFromWorkflow`); `tools/cidag`; szerződés: `docs/hu/CI-MERKLE-DAG-CONTRACT.md` | **Ez a Relay meglévő Merkle CI mechanizmusa:** lépésobjektum `cic-ci-step/1`, CI-gyökér, `EVIDENCE_MISSING`/`EVIDENCE_EXTRA`. Workflow nem hívja. A sablon a workflow `jobs/needs`-éből származik. A mátrixot és a dinamikus lépést a §9.7 nyitott kérdésként kezeli. |
| 7 | Git-alapú változásazonosítás | M | `scripts/mutation_plan.py:44` (`changed_files`, `base...head`), `:111` `full_reasons`, `:227` `go_packages`; `verify.yml:121` | A PR-hatókör és a FULL-eszkaláció kész. |
| 8 | Tranzitív hatáselemzés | R | `tools/affected` (package, fordított import); forms:`tools/proof-plan/plan.py`, `evidence.py:150` (`evaluate_reuse`) | Package-szinten megvan, objektumszinten nincs. A mutation hatókörét ma a **közvetlenül** változott package-ek adják (`go_packages`), nem a tranzitív lezárás. Ez szándékos: egy mutáns csak a saját package-ében mutál. |
| 9 | Mérési hatókör és végrehajtási terv | M | `scripts/go_shards.py` `plan` (`mutation-plan/2`, digest, `load_plan` `:418`), mutáns-id `go-mutant-id/1` (`:22,:87`), `units_of` `:279`, `deal` `:327` (LPT); `scripts/shard_budget.json`, `scripts/mutation-costs.json` | A terv lezárt és digestelt. A tulajdonlás shard-szintű. A költség csak a vágást befolyásolja (a doksi szerint: `docs/engineering/mutation-sharding.md` §4). |
| 10 | Dinamikus feladatsor | Ú | — (forms: statikus mátrix; mci: nincs) | Sehol nem létezik. |
| 11 | Képességalapú worker pool, lease | Ú | Csak futásidejű, nem CI-s analógiák vannak: `core/nexus/isolation/coordinator.go:24`, `vault-adapter/src/lib.rs:117` (lease_duration) | CI-ben nincs ilyen. |
| 12 | Feladatonként izolált végrehajtás | R | `go_shards.py:515-552` `run_unit` (dry run → `SELECTION_MISMATCH`, majd mérés); `mutation-pr.yml:187-249` | A mérés izolációja ma a GitHub-job szintje (friss VM shardonként). Egy hosszú életű workeren a workspace-izolációt újonnan kell biztosítani. |
| 13 | Mérési evidencia | M | `mutation-shard-report/2` (`go_shards.py:26`); `quality_gate.py:327` `wrap_shard`; `scripts/object_model.py:688` `build_record` (`object-evidence/2`, L1/L2/L3: `:747`, `:924`, `:1261`); mci:`tools/runtime_evidence.py:45` | A riport a plan digesthez kötött, de shardhoz, nem feladathoz. |
| 14 | Completeness verification | M, A | `go_shards.py:609-679` `verify` (`SHARD_MISSING`, `MUTANT_FOREIGN`, `MUTANT_DUPLICATE`, `MUTANT_MISSING` …); `quality_gate.verify_rust`; forms:`quality_gate.py` `INCOMPLETE_SHARDS` | A tervből indul, ez megfelel a 8. pontnak. A tulajdonlás-ellenőrzés (`MUTANT_FOREIGN`, `:653`) shard→mutáns. Dinamikus elosztásnál feladat→mutáns kell (adaptálandó). Duplikált végrehajtást ma hibaként utasít el. |
| 15 | Végső verdict | M | `go_shards.py:682` `judge` → `scripts/gremlins_gate.py` (`DEFAULT = 90.0` `:47`, baseline ratchet); `scripts/baseline_guard.py`; `mutation-pr.yml:393-416` `gate` | Változatlanul újrahasznosítandó. |
| 16 | Eszközpin és fail-closed eszközellenőrzés | M | `.github/actions/measurement-reference/action.yml`; `quality_gate.py` `pin-reference`, `check-tools` | Változatlan. |
| 17 | Költségmodell | M | `go_shards.py:713` `costs_from_reports`; `mutation-costs.json` provenance: run 50936095561; mci:`tools/cost_measure.py:34` `CostRecorder`, mci:`tools/dc_001.py:832` `summarize_cost` | Egyetlen futásból származik, ezért zajos (−45%..+41%, `mutation-sharding.md` §7). |
| 18 | Ellenőrzött toolchain- és bináris-cache | R | forms:`.github/actions/cached-tool/action.yml:35` (kulcs: kind, spec, compiler, image, arch; használat előtti ellenőrzés), setup-go implicit cache | A Relay shardjai minden jobban forrásból fordítják a gremlinst: shardonként 13–17 s, összesen 178 s (§3.3). |
| 19 | Szándékosan hibás ellenőrzők (negatív kontroll) | M | `scripts/seeded_defects.py`; forms `seeded.py`-minta (a cidag-szerződés §2 szerint); `tests/test_tools/cidag_independent.py` | A minta megvan, a pool-specifikus esetek újak. |
| 20 | Lezárt, egyszer írható döntési csomag | M | mci:`tools/dc_001.py:101` `write_sealed_packet_once` (O_EXCL + fsync) | Átvehető minta. Az atomi igénylés alapja is lehet. |
| 21 | Nightly FULL | M | `nightly.yml`, `scripts/nightly_last_full.py:72` | Megőrzendő. A PR-mérést nem helyettesíti. |

**Egy megállapítás, amely a feladat 2. pontját közvetlenül érinti.** A Relayben ma **két objektum-reprezentáció** él egymás mellett:
- a companion YAML `objects` (leíró jellegű, nem validált);
- az `object-id/1` (mért, go/ast-ből származtatott).

A P1 egyiket sem duplikálhatja, és harmadikat sem vezethet be. A javaslat a D1-ben szerepel.

## 3. A meglévő és a javasolt architektúra

### 3.1 Meglévő (`mutation-pr.yml` a `0854798` commiton)

```
plan ──► go[0..k-1] (mátrix, egy GitHub-job = egy shard, rögzített tulajdonlás) ──► completeness ──► gate (mutation-pr)
  └────► rust[0..m-1] (mátrix) ───────────────────────────────────────────────────┘          ▲
baseline-guard ─────────────────────────────────────────────────────────────────────────────┘
```

A lánc elemei:
- **Hatókör:** `mutation_plan.py`.
- **Terv:** `go_shards.py plan`, `mutation-plan/2`, LPT a költségtábla alapján, shardonként egy GitHub-job.
- **Mérés:** a shard a saját egységeit méri, és az eredményt `mutation-shard-report/2`-ként adja le.
- **Teljesség:** `go_shards.py verify`.
- **Ítélet:** a `judge` (`gremlins_gate`).

### 3.2 Javasolt

```
companion YAML ─┐
object-id/1  ───┼─► (D1: származtatott egyeztetés, nincs új regiszter)
go list -deps ──┘
        │
mutation_plan.py (hatókör, változatlan) ─► go_shards.py plan (mutation-plan/2, változatlan)
        │
        ▼  származtatott nézet, nem tárolt igazság
feladathalmaz T = f(plan): minden unit egy feladat; task_id = H(plan_digest, unit)
        │
eseménynapló E (append-only, egyszer írható rekordok: claim, lease, result, release)
        │                        ▲
READY(T, E, policy) ─► worker W1..Wn (hosszú életű: init → claim → izolált workspace → run_unit → leadás → reset → claim …)
        │
verify'(plan, E) — a tervből indul; feladat→mutáns tulajdonlás; duplikátumok egyeztetése
        │
judge (változatlan) ─► cidag lépésobjektum és CI-gyökér (változatlan szerződés, ld. 5.)
```

**A lényegi különbség:** a fizikai végrehajtó (worker) élettartama elválik a logikai feladattól (unit). A tulajdonlás nem a tervben rögzül, hanem az eseménynaplóban. A verifier továbbra is a tervből indul.

### 3.3 Mért költségek a referenciafutásban (run 51003060466)

Forrás: `p0_step_costs.py` a baseline nyers jobrekordján (1. pont). A 0. időpont az első job létrehozása.

| Mutató | Érték |
|---|---|
| Teljes `mutation-pr` wall | 2807 s |
| `plan` job | queue 612 s, run 167 s. Ebből a „Plan the Go shards” (`gremlins --dry-run` package-enként) 127 s. |
| Go shardok | 14 db; runner 8503 s = **mérés 8100 s + setup 403 s (4,7%)** |
| Setup shardonként (gremlins-fordítás 13–17 s, setup-go, checkout, measurement-reference) | kb. 25–32 s |
| Go shardok indulása | +881 … +1734 s; a 20 párhuzamos jobos szervezeti limit miatt szétszórt (baseline: 903 s telítettség) |
| Leghosszabb shard | 0/14: mérés 1065 s, **az utolsók között indult (+1666 s)**, vége +2759 s (ez a kritikus út) |
| Shardok mérési ideje | 266 … 1065 s; max/átlag = 1,85 |
| Rust shardok | 8 db, mérés 13–121 s, setup kb. 20 s |

**Három következtetés, amelyek a P3 célkitűzéseit közvetlenül korlátozzák:**

1. **Az inicializáció kis tétel.** A worker-inicializációk 70%-os csökkentése elérhető: 14 shard-job helyett például 4 worker. A runner-időből azonban legfeljebb kb. 400 s-ot ad vissza a 8503 s-ból. A redundáns munka nagyobb része **a mérésen belül** van: unitonként két gremlins-futás (dry run és mérés), mindkettő friss builddel és baseline-tesztfutással (`run_unit`, `:529` és `:537`). Egy package több shardon is fizeti ugyanezt a setupot. A `mutation-sharding.md` §7 szerint a B modell emiatt 15–21%-kal több runner-időt használt, mint az A. Ezt meleg `GOCACHE` és package-affinitású igénylés csökkentheti, a mérés szemantikájának változtatása nélkül.
2. **A kritikus utat a kiegyensúlyozatlanság és az indulási sorrend uralja.** Az LPT-terv a leghosszabb shardot elsőként osztja ki, de a GitHub mátrix tetszőleges sorrendben indítja a jobokat. Így a 0. shard +1666 s-kor kezdett, a becslési hiba pedig −45%..+41% (`mutation-sharding.md` §7). Egy pull-alapú sor ezt két úton kezeli: (a) a W worker LPT-sorrendben veszi fel a feladatokat; (b) a gyorsan végző worker a következő feladatot veszi, nem tétlenkedik.
3. **Van alsó korlát.** Fájlszintű egységekkel a Go kritikus út nem lehet rövidebb a leghosszabb oszthatatlan fájlnál: `pkg/m5evidence/delete_verify.go`, CI-n kb. 685–697 s (`mutation-sharding.md` §6). Ez alá csak mutáns-szintű végrehajtó vihet, ami a Relayben HOLD (D5).
   - **A 20%-os kritikus-út cél ezért futásfüggő.** Ennél a futásnál (1065 s) elérhető. Az 50945581554-es futásnál (723 s, a korláthoz közel) fájlszintű egységekkel nem érhető el.
   - **A P3-ban a célt a fájl-alsókorláthoz viszonyított relatív csökkenésként is jelenteni kell.**

A szervezeti torlódást a P3 kontrollálja: a fork egy másik szervezetben (`CentralInfraResearch`) fut, saját párhuzamossági kerettel, így a mérés idejére a terhelés rögzíthető.

## 4. Újrahasznosítandó komponensek (változtatás nélkül)

| Komponens | Szerep a javasolt rendszerben |
|---|---|
| `scripts/mutation_plan.py` | Hatókör és FULL-eszkaláció. |
| `scripts/go_shards.py` `plan`, `load_plan`, `units_of`, `equiv`, `costs_from_reports`, `run_unit`, `judge` | A terv és az egységek forrása. A mérés egy unitra a meglévő `run_unit`. Az ítélet a `judge`. |
| `mutation-plan/2`, `go-mutant-id/1` | Autoritatív terv és mutánsidentitás. |
| `scripts/gremlins_gate.py`, `scripts/baseline_guard.py`, `.mutation-baseline.json`, `.gremlins.yaml` | Küszöbök és ratchet, változatlanul. |
| `.measurement-tools.json`, `measurement-reference` action, `quality_gate.py check-tools`/`pin-reference` | Eszközpin. Minden worker az inicializációkor ellenőrzi; ha nem stimmel, feladatot nem igényel. |
| `scripts/shard_budget.json`, `scripts/mutation-costs.json` | Költségbecslés. Csak a prioritást adja, a hatókört nem. |
| `pkg/cidag`, `tools/cidag` (`cic-ci-step/1`) | A végső verdict Merkle-gyökere, a szerződés módosítása nélkül (5.4). |
| `pkg/canonicaljson`, `quality_gate.canonical_digest` | A feladat-, esemény- és evidenciarekordok digestje (a cidag-profilon belül). |
| `tools/affected` és a Go toolchain import-gráfja | A feladat bemeneti lezárásának package-szintű, származtatott forrása (D1/D2). |
| `scripts/object_model.py` `object-id/1`, `tools/objinventory` | A feladat érintett objektumainak azonosítása (D1). |
| `scripts/seeded_defects.py` mintája | A negatív kontrollok formája. |
| `nightly.yml`, `nightly_last_full.py` | FULL mérés, változatlanul. |

Mintaként, kódfüggés nélkül átvehető: mci:`dc_001.write_sealed_packet_once` (O_EXCL, fsync) és a forms `cached-tool` ellenőrzött bináris-cache.

## 5. Ténylegesen új komponensek (minimális lista)

| # | Komponens | Miért nem helyettesíthető meglévővel |
|---|---|---|
| N1 | **Feladatnézet** (`tasks(plan) → T`): tiszta függvény, nem tárolt állapot | A terv shardokat rögzít. A dinamikus sor egysége a unit. |
| N2 | **Eseménynapló és igénylési primitív** (append-only, egyszer írható rekordok; atomi claim) | Ilyen sehol sincs (2. táblázat, 10–11. sor). |
| N3 | **Worker-ciklus** (init, képesség-azonosítás, claim, izolált workspace, `run_unit`, leadás, reset, leállás) | A meglévő végrehajtó a GitHub-job maga. |
| N4 | **Ütemezési és retry-policy** (`pool-policy/1`, verziózott JSON) | Kifejezetten külső konfigurációnak kell lennie (7. pont). |

Adaptálandó, nem új:
- **A1 — `go_shards.verify`:** a tulajdonlás-ellenőrzés kulcsa feladat (unit) lesz a shard helyett. A duplikált végrehajtások egyeztetése a 6.3 szerint történik. Minden más hibaosztály marad.
- **A2 — `mutation-shard-report/2`:** a riport feladathoz és végrehajtáshoz kötése (task_id, execution_id). Ez új sémaverzió (`mutation-task-report/1`) vagy additív mező. Hatáselemzés szükséges.

A P1 **nem** vezet be:
- új objektumregisztert vagy új függőségi nyilvántartást;
- új kanonizálást, és nem módosítja a cidag-szerződést;
- Kubernetest, üzenetközvetítőt vagy adatbázist.

## 6. Formális invariánsok és bizonyítási határok

### 6.1 Jelölések

- **P:** a lezárt terv (`mutation-plan/2`), `d(P)` a digestje.
- **T(P):** a feladatok halmaza. Minden `t` egy unit, `id(t) = H("CICTASKv1\0" ‖ canon({plan: d(P), unit}))`.
- **M(t):** a feladat tervezett mutánsai a tervből.
- **E:** az eseménynapló. Minden rekord egyszer írható, saját digesttel.
- **R(t):** a feladatra leadott eredmények, `r = (task, execution, worker, lease, input_digest, verdicts, artifacts)`.

### 6.2 Feladat-életciklus

| Állapot | Jelentés | Kilépés |
|---|---|---|
| PENDING | Előfeltétel hiányzik | → READY, ha minden előfeltétel VERIFIED (a mutation feladatoknál csak a terv és az eszközpin) |
| READY | Igényelhető | → CLAIMED (atomi claim) · → CANCELLED (a verdict már nem igényli, pl. a futás megszakadt) |
| CLAIMED | Él a lease | → RUNNING (a worker jelzi az indulást) · → EXPIRED (a lease lejárt) |
| RUNNING | Végrehajtás folyik | → COMPLETED (eredmény leadva) · → FAILED (a worker hibát jelez) · → EXPIRED (nincs heartbeat vagy lejárt a lease) |
| EXPIRED / FAILED | Nincs érvényes eredmény | → READY, ha `attempt < max_attempts` (policy) · különben végleges FAILED, és a verdict piros |
| COMPLETED | Van leadott, még nem ellenőrzött eredmény | → VERIFIED (a verifier elfogadta) · → READY (az eredmény érvénytelen, és van még próbálkozás) |
| VERIFIED | Pontosan egy elfogadott evidencia | végállapot |
| CANCELLED | A terv már nem igényli | végállapot; kötelező feladatnál a verdict nem lehet zöld |

Az állapot **nem tárolt mező**: a `state(t) = fold(P, E, now, policy)` függvény adja. Ez az invariáns megakadályozza, hogy a sor párhuzamos igazságforrássá váljon. **COMPLETED ≠ VERIFIED:** a worker sikeres kilépése önmagában nem evidencia.

### 6.3 Invariánsok (I) és ellenőrzésük

| ID | Invariáns | Hol ellenőrzött |
|---|---|---|
| I1 | `T(P)` kizárólag a tervből származik; a feladatok mutánshalmazai partíciót alkotnak: `⋃ M(t) = ids(P)`, és páronként diszjunktak | N1 egységteszt; `go_shards equiv` mintája |
| I2 | Egy feladathoz egy időben legfeljebb egy élő lease tartozik (atomi claim, epoch-számozott) | N2; P2 versenyteszt |
| I3 | Egy eredmény csak akkor lehet jelölt, ha a `plan_digest` = `d(P)`, a `task_id` ∈ `T(P)`, a verdiktek kulcshalmaza pontosan `M(t)`, és az `input_digest` egyezik a feladat bemeneti digestjével | A1 |
| I4 | **Pontosan egy elfogadott evidencia kötelező feladatonként.** Ha több érvényes jelölt van (duplikált végrehajtás), az elfogadott a legkisebb rekord-digestű. A többi „duplicate” jelölést kap, és a naplóban marad. Ha a jelöltek verdiktjei mutánsonként eltérnek, a feladat `MEASUREMENT_CONFLICT` lesz: a verdict piros, nem választunk. | A1 |
| I5 | A verifier a tervből indul: hiányzó feladat `TASK_MISSING`, ismeretlen `TASK_UNKNOWN`, idegen mutáns `MUTANT_FOREIGN`, hiányzó `MUTANT_MISSING` | A1 (a meglévő hibaosztályok feladatkulccsal) |
| I6 | A késve érkező eredményt (lejárt lease után) a tartalma alapján bíráljuk el, nem a lease alapján. Ha érvényes, jelölt lesz (I4); a késés ténye a naplóban marad. | N2, A1; a policy kapcsolható (D6) |
| I7 | A végső verdict = a meglévő `judge` az elfogadott evidenciák összegén. Mutánsonként egyszer számolunk; a feladatonkénti százalék soha nem kapu. | A1, `judge` változatlan |
| I8 | A policy és a költségmodell csak a sorrendet és a hozzárendelést befolyásolja. A `T(P)`, az `M(t)` és a küszöbök nem függnek tőlük (a verifier a policyt csak digestként rögzíti). | N4; P2 kontroll: két különböző policy ugyanazt a verdictet adja |
| I9 | Workspace-izoláció: minden feladat a terv commitjának tisztán ellenőrzött fáján fut (`git write-tree` egyezik). Futás után a workspace-t eldobjuk vagy visszaállítjuk, és újraellenőrizzük. Eltérésnél a worker kiesik, és a feladat eredménye nem lesz jelölt. | N3; P2 szennyezési kontroll |
| I10 | Megosztott állapot csak tartalomcímzett és ellenőrzött lehet: `GOMODCACHE` a `go mod verify` után, csak olvasható; `GOCACHE` (a Go saját, tartalomcímzett build-cache-e); ellenőrzött eszközbináris (`check-tools`). Más állapot feladatok között nem öröklődik. | N3; D7 |
| I11 | A többszöri végrehajtás ellenőrizhető: minden claim és eredmény a naplóban marad, és az összesítés feladatonként megadja a végrehajtások számát. | N2, riport |
| I12 | Egy elfogadott verdict a nem módosított `gremlins_gate` küszöbeit használja. A hatókör csak a `mutation_plan.py`-ból jöhet; a pool nem szűkítheti. | A1, kódáttekintés; P2 kontroll |

### 6.4 Bizonyítási határok (amit a rendszer nem állít)

- **Nincs exactly-once fizikai végrehajtás.** A garancia az I4: pontosan egy elfogadott evidencia kötelező feladatonként, a többszörös végrehajtás pedig auditálható.
- **A worker hitelességét nem bizonyítja.** Egy kompromittált worker hamis verdiktet adhat. A határ ugyanaz, mint ma a shard-jobnál (a GitHub-hosted runnerben bízunk). A duplikált végrehajtás eltérést kimutathat, de nem bizonyít.
- **A cidag-gyökér belső konzisztencia és integritás, nem a végrehajtás hitelessége** (cidag-szerződés §1).
- **A `GOCACHE` megosztása a Go build-cache helyességére épít.** Ma a setup-go cache-sel ugyanez a bizalom áll fenn; új bizalmi feltételezést nem vezet be, de dokumentálni kell (D7).
- **A becslés nem eredmény:** a 12. pont teljesítménycéljai hipotézisek (3.3).

## 7. Mérési és kontrollterv

### 7.1 P2 kontrollok (kötelező negatív kontrollok, 100% detektálás)

Minden kontroll szándékosan hibás bemenet vagy viselkedés, a `seeded_defects` mintájára. Mindegyiknek meghatározott hibaosztállyal piros verdictet kell adnia, vagy a várt helyreállítással zöldet.

| Kontroll | Elvárt |
|---|---|
| K1: két worker ugyanarra a READY feladatra jelentkezik egyszerre (N párhuzamos claim) | pontosan egy sikeres claim (I2) |
| K2: a worker a RUNNING állapotban kiesik (SIGKILL) | a lease lejár, a feladat EXPIRED → READY, másik worker befejezi; a verdict = a referencia |
| K3: a lejárt lease-ű worker később érvényes eredményt ad | duplicate jelölt; egy elfogadott (I4, I6) |
| K4: a duplikált eredmény eltérő verdikttel | `MEASUREMENT_CONFLICT`, piros |
| K5: idegen mutáns vagy hiányzó mutáns a riportban | `MUTANT_FOREIGN` / `MUTANT_MISSING` |
| K6: a riport más `plan_digest`-re vagy más `input_digest`-re vonatkozik | elutasítva (I3) |
| K7: egy kötelező feladatnak nincs eredménye (elveszett) | `TASK_MISSING` (I5) |
| K8: a scheduler vagy a koordinátor újraindul futás közben | az állapot az eseménynaplóból helyreáll; nincs elveszett és nincs kétszer elszámolt feladat |
| K9: az előző feladat fájlt hagy, vagy módosítja a workspace-t | I9: a worker kiesik, a feladat újrafut |
| K10: hiányzó vagy rossz verziójú eszköz a workeren | `check-tools` → a worker nem igényel |
| K11: részleges riport (a mutánsok egy része) | `MUTANT_MISSING` |
| K12: a naplóírás hálózati vagy I/O-hibával félbeszakad | a félig írt rekord nem érvényes (egyszer írható, digestelt); újrapróbálkozás |
| K13: policy-csere (más sorrend, más lease) ugyanarra a tervre | azonos elfogadott verdict (I8) |
| K14: a verdict-ekvivalencia a B modell ugyanarra a tervre adott mérésével | mutánsonként azonos státusz, vagy magyarázott eltérés (flaky vagy időtúllépés, ismételt mérés igazolja) |

### 7.2 P3 mérési terv

- **Modellek:**
  - **A:** package-chunk (`measure/ab-old-method`, `de2608c`).
  - **B:** fájlszintű statikus sharding (`0854798`, `go_shards`).
  - **C:** feladatsor és worker pool.
- **Azonos feltételek:**
  - ugyanaz a Go-kód és a teljes (`--all`) hatókör;
  - ugyanaz a `mutation-plan/2`, ugyanazok a mutánsok (B és C között bájtra azonos `ids`);
  - ugyanaz az eszközpin, a teszt, a küszöb és a GitHub-hosted runnertípus.
- **Erőforráskeret:**
  - Mindhárom modellnél azonos maximális egyidejű runnerszám.
  - A C workerszáma W ∈ {4, 8, 14}. A W = 14 a B shardszámával azonos keret.
- **Ismétlés:**
  - Modellenként legalább 3 független sorozat, váltakozó sorrendben (ABC, BCA, CAB).
  - A fork szervezetében a mérés idejére más futás nincs; a terhelést a baseline `collect.py` rögzíti.
- **Mutatók** (a 11. pont szerint), és hogy honnan származnak:
  - **Wall-clock, kritikus út, runner-idő, queue time:** a GitHub job-rekordokból.
  - **Worker-inicializációk száma és ideje:** a worker saját naplójából.
  - **Kihasználtság és üresjárat:** a claim és a leadás időbélyegeiből.
  - **Toolchain-telepítések, redundáns buildek:** a `run_unit` két gremlins-hívása, package-enként és workerenként számolva.
  - **Artifact-újrafelhasználás:** cache hit/miss, eszközönként.
  - **Retry/recovery költség:** a K2/K3 típusú események ideje.
  - **Scheduler overhead:** a claim–start különbsége.
  - **Teljesség és evidenciaazonosság:** a K14 szerint.
- **Elfogadás:**
  - A 12. pont táblázata.
  - Minden számhoz nyers rekord, a gyűjtő és az elemző szkript, valamint SHA256SUMS a merkle-ci-ben, a baseline-nal azonos formában.
  - Sikertelen cél esetén a mért korlátot közöljük (3.3).

## 8. A P1 implementáció terve (redundanciamentes)

**Elv:** a P1 a meglévő tervet, mérést és ítéletet változatlanul hívja. Csak a feladatnézet, az eseménynapló, a worker és a policy új. A P1 lokális: egy gépen, folyamatokként futó workerek, közös fájlrendszeren. Kubernetes és üzenetközvetítő nincs.

| Lépés | Tartalom | Kimenet | Kapcsolódó invariáns / kontroll |
|---|---|---|---|
| P1.1 | **Feladatnézet (N1).** `tasks(plan)` a `go_shards` modulban vagy mellette. A `load_plan` után unitonként feladatrekord a 9. pont mezőivel (8.1). | `task-set/1` digest, nem tárolt | I1 |
| P1.2 | **Eseménynapló (N2).** Könyvtár, egy rekord egy fájl: `O_EXCL` + `fsync` + `rename`. A claim egy `claims/<task_id>/<epoch>` fájl létrehozása, ez az atomi primitív. A heartbeat és a lease lejárata időbélyeg és policy alapján számolódik; az állapot `fold`-dal. | `pool-event/1` rekordok | I2, I6, I11; K1, K8, K12 |
| P1.3 | **Policy (N4).** `scripts/pool_policy.json` (`pool-policy/1`): lease, heartbeat, max_attempts, prioritás (LPT a `mutation-costs.json` alapján, package-affinitással), workerszám, leállási feltétel. A digestje a verdict bemenete. | séma, digest | I8; K13 |
| P1.4 | **Worker (N3).** Init: eszközpin (`check-tools`), `go mod download` és `go mod verify`, gremlins egyszer; képességek: go, gremlins, cpu. Ciklus: igénylés → `git worktree` a terv commitjára, `write-tree` ellenőrzés → a meglévő `run_unit` → riport → workspace-ellenőrzés és eldobás → következő igénylés. Leáll, ha nincs READY és nincs élő lease. | worker-napló, `mutation-task-report/1` | I9, I10; K2, K9, K10 |
| P1.5 | **Verifier-adaptáció (A1, A2).** `verify` feladatkulccsal, duplikátum-egyeztetéssel; utána a változatlan `judge`. Hatáselemzés a `go_shards` meglévő hívóira (mutation-pr, mutation, nightly): a shardos út változatlanul marad, az új út külön bemenet. | verdict | I3–I5, I7, I12; K3–K7, K11 |
| P1.6 | **cidag-kötés.** Három lépés a meglévő szerződés szerint: `plan`, `execute`, `verify`. Az `execute` bemenete az elfogadott evidenciák térképének digestje, az eredménye a verdict digestje. A szerződés nem változik; a dinamikus lépések részletezése (§9.7) D3. | CI-gyökér | — |
| P1.7 | **Ekvivalencia lokálisan.** Ugyanarra a tervre a B út (`go_shards run` shardonként) és a P1 pool mutánsonként azonos verdiktet ad. Egy kis package-en és a `pkg/m5evidence`-en futtatva. | K14 riport | K14 |
| P1.8 | **Tesztek.** `tests/test_tools/` alatt, a meglévő konvenció szerint. Python-egységtesztek I1–I12-re és K1–K13-ra; a K1 valódi párhuzamos folyamatokkal. | zöld teszt | — |

### 8.1 A feladatrekord mezői (a 5. pont szerint) és azok forrása

Egyik mező sem új autoritatív adat. Mindegyik a tervből, a meglévő pinekből vagy a toolchainből származik.

| Mező | Forrás |
|---|---|
| task_id | `H(plan_digest, unit)` |
| érintett objektumok | a unit fájljainak `object-id/1` azonosítói (`object_model.py` és `objinventory`), és a companion YAML megfelelő `objects` bejegyzései, ha azok egyeznek (D1) |
| feladattípus | `mutation-go` (a `.measurement-tools.json` surface neve) |
| bemeneti Merkle-hash | a P1-ben a package és a `go list -deps` szerinti modulon belüli import-lezárás forrásfájljainak blob-digestjei, plusz a `go.sum`, cidag-profilú kanonikus objektumként hashelve. Objektumszintű kulcs D2 után. |
| mérési konfiguráció | `.gremlins.yaml` digest, a `run_unit` paraméterei (worker-, timeout-szabály) |
| mérőeszköz és verzió | `.measurement-tools.json` digest és a `check-tools` eredménye |
| előfeltételek | a terv VERIFIED és az eszközpin érvényes |
| szükséges képességek | a surface-ből: `go`, `gremlins` |
| költségbecslés | `mutation-costs.json` (`units_of`) |
| elvárt eredmény- és evidenciaformátum | `mutation-task-report/1` (A2) |
| végrehajtási terv digestje | `d(P)` |

## 9. Döntést igénylő pontok (a jóváhagyás része)

| ID | Kérdés | Javaslat |
|---|---|---|
| D1 | Melyik objektum-reprezentáció legyen a feladatok kulcsa? A companion YAML nem validált, Rustra nincs, és a `related_nodes` üres; az `object-id/1` mért, de független a YAML-tól. | A companion YAML marad az autoritatív leíró réteg. Az `object-id/1` a YAML `package`/`receiver`/`name` mezőiből **származtatható**, és a P1 egy ellenőrzéssel bizonyítja, hogy a kettő egyezik (az eltérés riport, nem javítás). A függőségeket a Go toolchain import-gráfjából számoljuk, nem tároljuk. Így nem keletkezik új regiszter. |
| D2 | Objektumszintű Merkle-kulcs: átvegyük a forms `typeddeps` + `merkle.py` eszközt (pinelt, repókon átívelő függés) a P1 utánra? | A P1 package-szintű lezárással dolgozik, ez a konzervatív irány. Az objektumszintű kulcs külön döntés a P2 után. |
| D3 | A cidag-szerződés kiterjesztése dinamikus feladatlépésekre (§9.7) | A P1-ben nem kell (P1.6). Ha kell, új szerződésverzió, hatáselemzéssel. |
| D4 | Koordinációs közeg a P3-hoz GitHub-runnerek között: (a) git ref compare-and-swap a forkban, (b) külső tár, (c) egy runneren több worker | Ez új infrastruktúra vagy bizalmi feltételezés, külön döntés. Javaslat: (c) az első P3 körre (egy nagyobb runner, több worker), utána az (a). |
| D5 | Mutáns-szintű végrehajtó (a Relayben HOLD) | HOLD marad. A P3 a fájl-alsókorláttal együtt jelent. |
| D6 | A késve érkező érvényes eredmény elfogadható jelölt legyen? (I6) | Igen, a policyban kikapcsolható. A naplóban mindkét esetben megmarad. |
| D7 | `GOCACHE` megosztása feladatok között egy workeren | Igen, a Go tartalomcímzett cache-ére építve, dokumentált bizalommal. Kontroll: a K14 friss cache-sel is. |
| D8 | Az Actions engedélyezése a forkban a P3-hoz | Csak a kutatási terv jóváhagyása után; előtte a három ütemezett workflow egyenkénti letiltásával. |

## 10. Hatókör és HOLD

- **A forrásrepository változatlan.** A Relay #326 nyitott draft; tulajdonosi döntés, a HOLD alatt nem nyúlunk hozzá.
- **Upstream-visszaintegrálás, production, release és claim-státuszemelés: HOLD.** A CIR-01 claimek (`C001`–`C003`) `proposed` állapotúak; ez a munka nem érvel mellettük.
- **A P1 csak e dokumentum és a 9. pont döntéseinek jóváhagyása után indulhat.**
