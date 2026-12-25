# CIR-01 P0 — Feltárás: Merkle DAG vezérelt, újrafelhasználható worker pool alapú CI-végrehajtás

**Státusz:** P0 átadandó, 2. változat, **jóváhagyva** (2026-12-22): D1–D4, D6–D7, D9 GO; D5, D8, D10 HOLD. A jóváhagyás kilenc kötelező pontosítása ebben a dokumentumban javítva (lásd 0.1); a P1A implementációja és eredménye: [`P1A-EREDMENY.md`](P1A-EREDMENY.md). A forrásrepository és a CIR-01 claimek változatlanok.
**Hely:** `CentralInfraResearch/CIC_Relay` kutatási fork, branch `research/cir-01-p0`, kiinduló commit `0854798`.
**Kapcsolódó baseline:** [CIR-01-RELAY-CI-BASELINE-001](https://github.com/CentralInfraResearch/merkle-ci/pull/25) (merkle-ci PR #25, commit `919a8d4`).
A futási idők nyers forrása ott van. Ez a dokumentum nem másolja át, csak hivatkozik rá.

Kulcsszavak: MUST, MUST NOT, SHOULD (RFC 2119).

---

## 0. Változások az 1. változathoz képest

| Téma | 1. változat | 2. változat | Indok |
|---|---|---|---|
| Fázisok | Egy P1 | **P1A** (dinamikus végrehajtás, ekvivalencia) és **P1B** (objektumszintű Merkle DAG, tesztkiválasztás) külön fejlesztési és mérési szakasz | A P1A önmagában még nem objektumszintű Merkle CI; a két állítást külön kell bizonyítani. |
| Verifier | A `go_shards.verify` átírása feladatkulcsra (A1) | **A `verify` változatlan.** Egy adapter az elfogadott feladateredményekből a terv szerinti shardriportokat állítja vissza (5.2). | Egy verifier marad, a régi szemantika a referencia, az ekvivalencia egyszerűbben bizonyítható. |
| Riportséma | Új `mutation-task-report/1` (A2) | **Nincs új riportséma** a verifier felé; a feladateredmény csak a pool belső rekordja. | Kevesebb séma, kevesebb hatáselemzés. |
| Workspace-izoláció | `git write-tree` egyezés | Feladatonként eldobható worktree, `git status --porcelain --ignored` ellenőrzés, saját folyamatcsoport, explicit környezet (I9) | A `write-tree` csak az indexet hasheli: nem látja a nem indexelt, a nem követett és az ignorált fájlokat, a futva maradt folyamatokat és a környezetet. |
| Késve érkező eredmény | Tartalom alapján jelölt lehet (I6, D6 igen) | **Fencing:** csak az aktuális lease-epoch eredménye fogadható el. A késve érkező eredmény audit-evidencia és determinizmus-kontroll (I6). | Az elvesztett végrehajtási jog nem adhat elfogadott evidenciát a lezárt Merkle-gyökérbe. |
| Azonosítók | Egy `task_id` a `plan_digest`-ből | **`task_id`** (egy futtatási terv feladata) és **`input_merkle_hash`** (a mérés bemeneti állapota) szétválik (6.1) | A workerszám, a költségtábla és a kiosztás ne invalidálja a mérési azonosságot. |
| Mért költség | „Inicializáció 403 s” | „Mérési lépésen kívüli idő 403 s”; a mérési lépésen belüli ismételt előkészítés job-szinten nem különíthető el, a P1A worker-naplója méri (3.3) | Pontosabb fogalom. |
| Workerszám | W ∈ {4, 8, 14} | **W ∈ {4, 8, 12, 14}**; az alsó korlát kb. 12 workernél telítődik, de ez a tényleges gyorsulás megszűnését nem bizonyítja (3.4) | Formális alsó korlát, mérendő hipotézis. |
| Elfogadás | K14: „azonos vagy magyarázott eltérés” | Mért zajszint (statikus vs. statikus); `KILLED`/`LIVED`/`NOT COVERED` eltérés 0, `TIMED OUT` eltérés ≤ zajszint (7.3) | A `TIMED OUT` terhelésfüggő; a kód is így kezeli (`run_unit`, `gremlins_gate.timeouts_dominate`). |
| Nyitott upstream PR-ek | Nem szerepeltek | #218 és #226 a mátrixban (2.) | A review jelezte. |

### 0.1 A jóváhagyás kötelező pontosításai (2026-12-22)

| # | Pontosítás | Hol |
|---|---|---|
| 1 | Az alsó korlát telítődése nem bizonyítja a gyorsulás megszűnését; P3: W ∈ {4, 8, 12, 14}; a felső korlát Graham-féle megfogalmazása | 3.4, 7.2 |
| 2 | A claim a teljes lease-átmenet konzisztenciáját adja; heartbeat-, lejárat-, átvétel- és eredmény-versenyhelyzetek tesztelve | I2–I4, 6.2; `P1A-EREDMENY.md` |
| 3 | A lezárt verdict és evidenciacsomag megváltoztathatatlan; a lezárás utáni konfliktus audit-esemény | I6; `check-seal`, `audit` |
| 4 | Elfogadás csak ellenőrzött végrehajtás és sikeres izolációs takarítás után | I3 |
| 5 | CPU-kvóta az affinitásból és a cgroup `cpu.max`-ból; a B/B zaj nem fedhet el determinisztikus regressziót | I13, 7.3 |
| 6 | A költségtábla invariánsa rögzített tervre vonatkozik | I8 |
| 7 | A companion YAML a deklarált objektummodell elsődleges forrása; az AST ellenőriz, nem regiszter | 2. pont rétegtáblája, D1 |
| 8 | Érvénytelen függőségi információból nem következhet tesztkihagyás; nightly FULL változatlan | P1B.4 |
| 9 | A cidag `execute` bemenete a rögzített terv és konfiguráció, az evidencia az eredményoldal | P1A.6 |

### 0.2 Utólag talált feltárási hiány: a Forms mérőeszköz-összevetése (2026-12-22, a P1A után)

A P0 a `cic-primitive-forms`-ból csak az objektumszintű Merkle-eszközt (D2) és a go-mutesting végrehajtót (a review 4. alternatívája) vette számba. **Kimaradt a Forms `docs/FAST-FULL.md` (a `3656153` commiton) mérőeszköz-összevetése, amely a CIR-01 kérdésére közvetlenül hat.**
- A Forms Go-ra két eszközt használ:
  - go-mutesting: `avito-tech`, pinelt pszeudoverzió, saját shard-végrehajtóval és ledgerrel;
  - go-mutants: `P4suta`, pinelt commit.
- Rustra kettőt: cargo-mutants 27.1.0 és cargo-gamma 0.3.0.
- **A Forms saját mérése:** a go-mutants `all` profillal a teljes Go-modult (4603 mutáns) 11 perc alatt méri egy 12 magos gépen. A go-mutants a tesztbinárist egyszer építi; a gremlins mutánsonként újrafordít.
- **Az erősség nem egy szám.** A go-mutants nem végzi el a go-mutesting operandusszintű mutációit: a go-mutesting 33 túlélőjéből 14 ilyen volt 9 korábbi PR-on. A két eszköz túlélői csak részben fedik egymást (19 a 33-ból ugyanazon a soron). A Forms ezért a klasszikus eszközt referenciának tartja meg (a nightly FULL-ban).
- **A Forms-ban már megvannak ezek a mechanizmusok:**
  - shard-végrehajtó és költségtábla (`tools/mutation-costs.json`);
  - diff gate;
  - fast/full szétválasztás;
  - teljességi ellenőrzés (`INCOMPLETE_SHARDS`).

  A P1A pool ebből a végrehajtási részt a Relay `go_shards.py`-ja fölött építette meg. Átfedés vagy szükséges kiegészítés? A P0-ban el kellett volna dönteni; most a D11 része.
- **A Forms mérését elfogadjuk az eszközök tulajdonságaira, és nem mérjük újra:** a sebesség, a mutátorhalmaz, a túlélők átfedése és a fast/full felosztás alapja a Forms `FAST-FULL.md`. A Relay-ben csak az ellenőrizhető, amit a Forms nem tudhatott: hogy az eszköz illeszkedik-e a Relay kódjához és tesztjeihez, és mekkora a mutánshalmaz. Ennek eredménye: [`P1A-EREDMENY.md`](P1A-EREDMENY.md) 8. pont.
- **Következmény:** a CIR-01 sebességkérdésére a mérőeszköz választása nagyobb hatással lehet, mint az ütemezés. A választás D11 döntés.

## 1. Forrás- és verzióleltár

| Forrás | Rögzített változat | Megjegyzés |
|---|---|---|
| `CentralInfraResearch/CIC_Relay` (fork) | `main` = `0854798cbb4d72a4a3a91dbe937ccd8d0ac2881a` | Azonos az upstream `main`-nel. Ez a P0 minden Relay-hivatkozásának alapja. |
| `CentralInfraCore/CIC_Relay` | `0854798cbb4d72a4a3a91dbe937ccd8d0ac2881a` | Upstream. Csak olvastuk, és a forkon keresztül. |
| PR #324 (adaptív Go mutation sharding) | head `8428f8f0066b1514e4849dde5b18b088f493b0e8`, merge `0854798` | Branch a forkban: `feature/adaptive-mutation-sharding`. |
| PR #326 (egy PR-pipeline) | head `5f2b24b03aa0c8c25e464bf7aa5c40b0f40a69ba`, nyitott draft | Branch a forkban: `ci/one-pr-pipeline`. A bázisa `f2fcf03`, a #324 előtti. A mutation workflow-kat nem érinti. |
| PR #226 (CI Merkle DAG) | a fork `feature/ci-merkle-dag` másolata: `bcb7479` | Lásd a 2. pont 6. sorát. |
| PR #218 (Rust companion-generátor) | a fork `feat/rsastdump-companions` másolata: `9a7e970` | Nincs a `main`-ben. Lásd a 2. pont 1. sorát. |
| Run `51003060466` (`mutation-pr`, PR #324 head) | 1. kísérlet, success | A nyers jobrekord a baseline-ban: `raw/jobs/51003060466.json`, sha256 `a76ea401…934fc4`. |
| A modell (package-chunk) mérőbranch | `measure/ab-old-method` = `de2608ca831d14d32d98a35294201a3b49a2437c` | A „never merged” A/B mérés forrása. |
| `CentralInfraCore/cic-primitive-forms` | `main` = `3656153ca44cfeb902a5b3b73a6104e7ba325efe` | Csak olvastuk. A `p1-proof.yml` utolsó változása `e174ec9` (2026-11-21). |
| `CentralInfraResearch/merkle-ci` | `main` = `5eb0a283c24df72f3d2c98053cb64083585ec464` | CIR-01 referencia. A PR #25 (`919a8d4`) adja a baseline evidenciát. |

A branch→PR megfeleltetés a branchnéven alapul; az upstream PR-eket a fork munkaszabálya miatt nem kérdeztük le.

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
- **PR**: csak nyitott upstream PR-ben létezik, a `main` képességeként nem kezelhető

**Hivatkozások:**
- Relay: `útvonal:sor` a `0854798` commiton
- Forms: `forms:` előtag, a `3656153` commiton
- merkle-ci: `mci:` előtag, az `5eb0a28` commiton

| # | Képesség | Áll. | Hivatkozás és evidencia | Megállapítás |
|---|---|---|---|---|
| 1 | Forráskód melletti companion YAML | R; Rust: PR | `go.meta.schema.yaml:3-11,103-156`; generátor: `tools/go.meta.gen.py` (`make meta-go`, `Makefile:376`); Rust: #218 (`feat/rsastdump-companions`, nincs a `main`-ben) | 413 Go-, 49 Python- és 0 Rust-companion van a `main`-en. 454 companionban 5147 objektum, ebből 2198 `references`-szel és 2703 `calls`-szal; az utóbbi a sémában nem szerepel. A `related_nodes` mindenhol üres. 8 YAML nem parse-olható. **Semmi nem validálja őket a séma ellen** (`tools/infra.py:198-220` csak a `project.yaml`-t). |
| 2 | Tipizált objektumazonosító | M | `scripts/object_model.py:195-208` (`object-id/1`: `go:<importpath>.<Recv>.<Name>[@build()]`), `tools/objinventory/main.go` (go/ast) | Az egyetlen gépileg ellenőrzött objektumidentitás. A teljes import-útvonalat és az init-függvények megkülönböztetését igényli; ezek a YAML-ban nincsenek meg. |
| 3 | Objektumok közötti kapcsolatok | R | A YAML `references`/`calls` mezői szabad szövegek. `tools/affected/main.go:28-98`: package-szintű fordított import-lezárás (`golang.org/x/tools/go/packages`), használja: `verify.yml:121`; forms:`tools/proof-plan/extractor/typeddeps` | Objektumszintű, ellenőrzött él a Relayben nincs. A függőségi élek ma kizárólag forrásból (AST, import-gráf) származtathatók, a YAML-ból nem. |
| 4 | Kanonikus bájtok és digest | M | `pkg/canonicaljson.ToJSON`; `scripts/quality_gate.py:136` (`canonical_digest`); `pkg/cidag` profilja (`docs/hu/CI-MERKLE-DAG-CONTRACT.md` §3); forms:`tools/test-evidence/canon.py`; mci:`tools/dc_001.py:73` | A három implementáció a cidag-profilon belül bájtra azonos (mért, a szerződés §3 szerint). Új kanonizálás nem kell. |
| 5 | Objektumszintű bemeneti Merkle-kulcs | R | forms:`tools/proof-plan/merkle.py:64-92` (SCC-összevont kulcs a typeddeps/scipdeps gráfon) | A Formsban létezik Go-deklarációs szinten, a Relayben nem. **Szerepe: a forrásobjektumok bemeneti állapota.** Átvétele repókon átívelő eszközfüggés (D2). A `pkg/merkle.MerkleRoot` változó hosszú listára alkalmatlan (`merkle.go:66-70`, a cidag-szerződés §2 mérése szerint). |
| 6 | CI Merkle DAG | M | `pkg/cidag` (`cidag.go:26-44`, `build.go:105` `Build`, `build.go:214` `Verify`, `template.go:198` `TemplateFromWorkflow`); `tools/cidag`; szerződés: `docs/hu/CI-MERKLE-DAG-CONTRACT.md`; PR #226 | **Szerepe: a CI-lépések és evidenciáik kapcsolata** (`cic-ci-step/1`, CI-gyökér, `EVIDENCE_MISSING`/`EVIDENCE_EXTRA`). Workflow nem hívja. Az 5. sorral együtt két szerep, nem két konkurens implementáció; harmadik nem kell. **#226:** a fork másolatán (`bcb7479`) a `pkg/cidag/cidag.go` bájtra azonos a `main`-ével, a `main`-hez képesti diff csak a `Cargo.lock`: `pin-project-lite` 0.2.17 → 0.2.19 („update yanked”). Tehát a PR tartalma beolvadt, de a `main` továbbra is egy visszavont crate-verziót pinel. Ez upstream-ügy, a HOLD miatt nem nyúlunk hozzá. |
| 7 | Git-alapú változásazonosítás | M | `scripts/mutation_plan.py:44` (`changed_files`, `base...head`), `:111` `full_reasons`, `:227` `go_packages`; `verify.yml:121` | A PR-hatókör és a FULL-eszkaláció kész. |
| 8 | Tranzitív hatáselemzés | R | `tools/affected` (package, fordított import); forms:`tools/proof-plan/plan.py`, `evidence.py:150` (`evaluate_reuse`) | Package-szinten megvan, objektumszinten nincs. A mutation hatókörét ma a **közvetlenül** változott package-ek adják (`go_packages`). Ez szándékos: egy mutáns csak a saját package-ében mutál. A tesztkiválasztás (P1B) más kérdés: ott a tranzitív lezárás számít. |
| 9 | Mérési hatókör és végrehajtási terv | M | `scripts/go_shards.py` `plan` (`mutation-plan/2`, digest, `load_plan` `:418`), mutáns-id `go-mutant-id/1` (`:22,:87`), `units_of` `:279`, `deal` `:327` (LPT), `owner_map` `:459`; `scripts/shard_budget.json`, `scripts/mutation-costs.json` | A terv lezárt és digestelt. A shardszám a költségkeretből jön (`shard_budget.json`), nem a workerszámból. |
| 10 | Dinamikus feladatsor | Ú | — (forms: statikus mátrix; mci: nincs) | Sehol nem létezik. |
| 11 | Képességalapú worker pool, lease | Ú | Csak futásidejű, nem CI-s analógiák vannak: `core/nexus/isolation/coordinator.go:24`, `vault-adapter/src/lib.rs:117` (lease_duration) | CI-ben nincs ilyen. |
| 12 | Feladatonként izolált végrehajtás | R | `go_shards.py:515-552` `run_unit` (dry run → `SELECTION_MISMATCH`, majd mérés; ha a `TIMED OUT` dominál, ismétlés egy gremlins-workerrel); `mutation-pr.yml:187-249` | A mérés izolációja ma a GitHub-job szintje (friss VM shardonként). Egy hosszú életű workeren a workspace-izolációt újonnan kell biztosítani (I9). |
| 13 | Mérési evidencia | M | `mutation-shard-report/2` (`go_shards.py:48`); `quality_gate.py:327` `wrap_shard`; `scripts/object_model.py:688` `build_record` (`object-evidence/2`); mci:`tools/runtime_evidence.py:45` | A riport a plan digesthez és a shardhoz kötött. Változatlanul marad a verifier bemenete (5.2). |
| 14 | Completeness verification | M | `go_shards.py:609-679` `verify` (`PLAN_DIGEST_MISMATCH`, `SHARD_DUPLICATE`, `SHARD_FAILED`, `SHARD_MISSING`, `MUTANT_UNKNOWN`, `MUTANT_FOREIGN`, `MUTANT_DUPLICATE`, `MUTANT_MISSING`); `quality_gate.verify_rust`; forms:`quality_gate.py` `INCOMPLETE_SHARDS` | A tervből indul, ez megfelel a 8. pontnak. **Változatlanul újrahasznosítjuk**, adapteren keresztül (5.2). |
| 15 | Végső verdict | M | `go_shards.py:682` `judge` → `scripts/gremlins_gate.py` (`DEFAULT = 90.0` `:47`, baseline ratchet, `timeouts_dominate` `:109`); `scripts/baseline_guard.py`; `mutation-pr.yml:393-416` `gate` | Változatlanul újrahasznosítandó. |
| 16 | Eszközpin és fail-closed eszközellenőrzés | M | `.github/actions/measurement-reference/action.yml`; `quality_gate.py` `pin-reference`, `check-tools` | Változatlan. |
| 17 | Költségmodell | M | `go_shards.py:713` `costs_from_reports`; `mutation-costs.json` provenance: run 50936095561; mci:`tools/cost_measure.py:34` `CostRecorder`, mci:`tools/dc_001.py:832` `summarize_cost` | Egyetlen futásból származik, ezért zajos (−45%..+41%, `mutation-sharding.md` §7). Dinamikus kiosztásnál a hibája nem a kritikus utat, csak a sorrendet rontja (3.4). |
| 18 | Ellenőrzött toolchain- és bináris-cache | R | forms:`.github/actions/cached-tool/action.yml:35` (kulcs: kind, spec, compiler, image, arch; használat előtti ellenőrzés), setup-go implicit cache | A Relay shardjai minden jobban forrásból fordítják a gremlinst: shardonként 13–17 s, összesen 178 s (3.3). |
| 19 | Szándékosan hibás ellenőrzők (negatív kontroll) | M | `scripts/seeded_defects.py`; forms `seeded.py`-minta (a cidag-szerződés §2 szerint); `tests/test_tools/cidag_independent.py` | A minta megvan, a pool-specifikus esetek újak. |
| 20 | Lezárt, egyszer írható döntési csomag | M | mci:`tools/dc_001.py:101` `write_sealed_packet_once` (O_EXCL + fsync) | Átvehető minta. Az atomi igénylés és a fencing alapja. |
| 21 | Nightly FULL | M | `nightly.yml`, `scripts/nightly_last_full.py:72` | Megőrzendő. A PR-mérést nem helyettesíti. |

**Az objektummodell rétegei nem konkurensei egymásnak, hanem szerepeik vannak:**

| Réteg | Szerep | Mai állapot |
|---|---|---|
| Companion YAML | Az objektum **deklarált** szemantikai leírása; a szemantika elsődleges forrása | Nem validált; 8 fájl nem parse-olható; `related_nodes` üres; Rustra nincs |
| Go AST / `objinventory` | A forrásban **megfigyelt** objektumok; a YAML független ellenőrzője | Mért |
| `object-id/1` | Egyértelmű azonosító a méréshez (import-útvonal, init-megkülönböztetés) | Mért, a YAML-hoz nincs kötve |
| Bemeneti Merkle DAG (forms 5. sor) | Az objektumok bemeneti állapota és függőségei | A Relayben nincs |
| CI Merkle DAG (`pkg/cidag`, 6. sor) | CI-lépések és evidenciák kapcsolata | Megvan, nem hívja workflow |

Új regiszter nem kell. A feladat a **deklarált és a megfigyelt objektumok megfeleltetésének ellenőrzése** (D1, P1B).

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

### 3.2 Javasolt célarchitektúra és a fázisok

```
Git: forrás + companion YAML + tesztek
        │
[P1B]  objektumvalidáció: YAML (deklarált) ↔ AST/object-id/1 (megfigyelt) — riport, nem javítás
        │
[P1B]  bemeneti Merkle DAG: objektumok, függőségek (AST-ből), változások → input_merkle_hash
        │
[P1B]  tesztelési terv: érintett objektumok → szükséges mérések és tesztek
        │
       mutation_plan.py (hatókör) ─► go_shards.py plan (mutation-plan/2)          ← változatlan
        │
[P1A]  feladatnézet T = tasks(plan)  — származtatott, nem tárolt
        │
[P1A]  eseménynapló E: claim(epoch) · heartbeat · result(epoch) — egyszer írható rekordok
        │                                   ▲
[P1A]  worker 1..W: INIT × 1 → [claim → eldobható worktree → run_unit → result → takarítás] × n
        │
[P1A]  adapter: elfogadott eredmények → shardonként mutation-shard-report/2 (owner_map szerint)
        │
       go_shards.verify → judge (gremlins_gate)                                    ← változatlan
        │
       cidag: plan · execute · verify lépésobjektumok, CI-gyökér                   ← változatlan szerződés
```

**A lényegi különbség:** a fizikai végrehajtó (worker) élettartama elválik a logikai feladattól (unit). A végrehajtás sorrendje és helye nem része a mérés eredményének: a verifier ugyanazt a shardriport-halmazt kapja, mint ma.

- **P1A** csak az alsó felet valósítja meg: a meglévő tervből dinamikusan kiosztható feladatok. Ez hasznos, de **még nem objektumszintű Merkle CI**.
- **P1B** a felső fél: objektumvalidáció, bemeneti Merkle DAG, tesztkiválasztás.
- A kettő külön fejleszthető és külön mérhető; a P2–P3 méri őket együtt.

### 3.3 Mért költségek a referenciafutásban (run 51003060466)

Forrás: `p0_step_costs.py` a baseline nyers jobrekordján (1. pont). A 0. időpont az első job létrehozása.

| Mutató | Érték |
|---|---|
| Teljes `mutation-pr` wall | 2807 s |
| `plan` job | queue 612 s, run 167 s. Ebből a „Plan the Go shards” (`gremlins --dry-run` package-enként) 127 s. |
| Go shardok runner-ideje | 14 db; 8503 s = **mérési lépés („Mutation …”) 8100 s (95,3%) + minden más lépés 403 s (4,7%)** |
| A „minden más” shardonként | kb. 25–32 s: job-setup, checkout, setup-go, `go mod download`, gremlins-fordítás (13–17 s), measurement-reference, check-tools, plan letöltése, riport leadása |
| Go shardok indulása | +881 … +1734 s; a 20 párhuzamos jobos szervezeti limit miatt szétszórt (baseline: 903 s telítettség) |
| Leghosszabb shard | 0/14: mérés 1065 s, **az utolsók között indult (+1666 s)**, vége +2759 s (ez a kritikus út) |
| Shardok mérési ideje | 266 … 1065 s; max/átlag = 1,85 |
| Rust shardok | 8 db, mérés 13–121 s, setup kb. 20 s |

**A 403 s nem csak a pod inicializálása**, hanem minden mérési lépésen kívüli idő. A mérési lépésen **belül** is van ismételt előkészítés: unitonként két gremlins-futás (dry run és mérés, `run_unit` `:529` és `:537`), mindkettő saját builddel és baseline-tesztfutással, és egy package több shardon is fizeti ugyanezt. Ez job-szintű időbélyegekből nem különíthető el; a P1A worker-naplója méri meg lépésenként (7.2).

**Következtetések:**

1. **A dinamikus pool elsődleges haszna nem az inicializáció megtakarítása**, hanem:
   - a workerek egyenletesebb terhelése és az üresjárat csökkentése;
   - a hosszú feladatok korábbi indítása;
   - a változó workerszám támogatása;
   - az előkészített futtatókörnyezet (eszköz, modul-cache, build-cache) újrahasznosítása;
   - a statikus shardok megszűnése mint végrehajtási egység (a terv shardjai csak a verifier felé maradnak meg).
2. **A kritikus utat a kiegyensúlyozatlanság és az indulási sorrend uralja.** Az LPT-terv a leghosszabb shardot elsőként osztja ki, de a GitHub mátrix tetszőleges sorrendben indítja a jobokat; a 0. shard +1666 s-kor kezdett. A becslési hiba −45%..+41% (`mutation-sharding.md` §7). Egy pull-alapú sor ezt két úton kezeli: a workerek LPT-sorrendben veszik fel a feladatokat, és a gyorsan végző worker azonnal a következőt veszi.
3. **A workerszám csökkentése önmagában nem gyorsít**, csak kevesebb erőforrást köt le; az alsó korlátot a 3.4 adja.
4. **A wall-clock nagy része várakozás volt** (a `plan` 612 s-ot, a shardok +881 s-tól sorban álltak). Kevesebb, hosszabb életű job kevésbé telíti a 20-as szervezeti limitet; ezt a P3 rögzített terhelés mellett méri, nem feltételezi.

### 3.4 Alsó korlát és optimális workerszám

Jelölés: `ΣC` a mérési munka (8100 s ebben a futásban), `c_max` a leghosszabb oszthatatlan egység (fájlszinten `pkg/m5evidence/delete_verify.go`, CI-n kb. 685–697 s, `mutation-sharding.md` §6; itt 690 s). Azonos workerteljesítményt feltételezve:

`L(W) = max(ΣC / W, c_max)`

| W | ΣC / W | L(W) | |
|---|---|---|---|
| 4 | 2025 s | **2025 s (33,8 perc)** | a munka a korlát |
| 8 | 1013 s | **1013 s (16,9 perc)** | a munka a korlát |
| 12 | 675 s | **690 s (11,5 perc)** | a fájl a korlát |
| 14 | 579 s | **690 s (11,5 perc)** | a fájl a korlát |

- **Az alsó korlát telítődése `W* = ⌈ΣC / c_max⌉ = ⌈8100 / 690⌉ = 12`-nél.** Ennél több workerrel az `L(W)` már nem csökken. Ez **nem** bizonyítja, hogy a tényleges futásidő sem csökken: a ténylegeset az overhead, a sorrend és a becslési hiba is alakítja, és ezek W-től függnek. A P3 ezért a W = 12 és a W = 14 konfigurációt is méri; a „C@12 ≈ C@14” mérendő hipotézis, nem állítás.
- **Felső korlát (Graham-féle list scheduling).** Feltétel: W azonos sebességű worker, nulla ütemezési és indítási overhead, és egy worker sem tétlen, amíg van felvehető feladat. Legyen `j` az a feladat, amely **utoljára fejeződik be**. Indulásakor minden worker foglalt volt, ezért `s_j ≤ (ΣC − c_j) / W`, és így `makespan = s_j + c_j ≤ ΣC / W + (1 − 1/W) · c_j ≤ ΣC / W + (1 − 1/W) · c_max`. Leghosszabb-először sorrendnél (LPT) ismert költségekkel a korlát `(4/3 − 1/(3W)) · OPT`. A valós futás egyik feltételt sem teljesíti pontosan: a mért többletet (indítás, claim, worktree, takarítás) a P1A worker-naplója külön mutatja ki. **A költségbecslés hibája dinamikus kiosztásnál csak a sorrendet rontja, a tulajdonlást nem** — szemben a statikus sharddal, ahol a 600 s-os célra tervezett shard 1065 s lett.
- **A 20%-os kritikus-út cél futásfüggő.** Ennél a futásnál (1065 s) elérhető. Az 50945581554-es futásnál (723 s, a korláthoz közel) fájlszintű egységekkel nem érhető el. A P3-ban a célt a `c_max`-hoz viszonyított relatív csökkenésként is jelenteni kell. A korlát alá csak mutáns-szintű végrehajtó vihet (D5, HOLD).

A szervezeti torlódást a P3 kontrollálja: a fork egy másik szervezetben (`CentralInfraResearch`) fut, saját párhuzamossági kerettel, így a mérés idejére a terhelés rögzíthető.

## 4. Újrahasznosítandó komponensek (változtatás nélkül)

| Komponens | Szerep a javasolt rendszerben |
|---|---|
| `scripts/mutation_plan.py` | Hatókör és FULL-eszkaláció. |
| `scripts/go_shards.py` `plan`, `load_plan`, `units_of`, `unit_expectation`, `owner_map`, `run_unit`, `verify`, `judge`, `costs_from_reports` | A terv, az egységek, a mérés, a teljesség és az ítélet. **A `verify` is változatlan** (5.2). |
| `mutation-plan/2`, `go-mutant-id/1`, `mutation-shard-report/2` | Autoritatív terv, mutánsidentitás és verifier-bemenet. |
| `scripts/gremlins_gate.py`, `scripts/baseline_guard.py`, `.mutation-baseline.json`, `.gremlins.yaml` | Küszöbök, ratchet és timeout-szabály, változatlanul. |
| `.measurement-tools.json`, `measurement-reference` action, `quality_gate.py check-tools`/`pin-reference` | Eszközpin. Minden worker az inicializációkor ellenőrzi; ha nem stimmel, feladatot nem igényel. |
| `scripts/shard_budget.json`, `scripts/mutation-costs.json` | Költségbecslés. Csak a prioritást adja, a hatókört nem. |
| `pkg/cidag`, `tools/cidag` (`cic-ci-step/1`) | A végső verdict CI-gyökere, a szerződés módosítása nélkül. |
| `pkg/canonicaljson`, `quality_gate.canonical_digest` | Az esemény- és eredményrekordok és az `input_merkle_hash` kanonikus bájtjai. |
| `tools/affected` és a Go toolchain import-gráfja | A P1A bemeneti lezárásának package-szintű forrása. |
| `scripts/object_model.py` `object-id/1`, `tools/objinventory` | A megfigyelt objektumok (P1B). |
| `scripts/seeded_defects.py` mintája | A negatív kontrollok formája. |
| `nightly.yml`, `nightly_last_full.py` | FULL mérés, változatlanul. |

Mintaként, kódfüggés nélkül átvehető: mci:`dc_001.write_sealed_packet_once` (O_EXCL, fsync) és a forms `cached-tool` ellenőrzött bináris-cache. Kódfüggésként (D2): forms `typeddeps` + `merkle.py`.

## 5. Ténylegesen új komponensek (minimális lista)

### 5.1 P1A

| # | Komponens | Miért nem helyettesíthető meglévővel |
|---|---|---|
| N1 | **Feladatnézet** (`tasks(plan) → T`): tiszta függvény, nem tárolt állapot | A terv shardokat rögzít, a dinamikus sor egysége a unit. |
| N2 | **Eseménynapló, atomi claim, fencing** (append-only, egyszer írható rekordok; epoch-számozott lease) | Ilyen sehol sincs (2. táblázat, 10–11. sor). |
| N3 | **Worker-ciklus** (egyszeri init, claim, eldobható worktree, `run_unit`, eredmény, takarítás, leállás) | A meglévő végrehajtó a GitHub-job maga. |
| N4 | **Ütemezési és retry-policy** (`pool-policy/1`, verziózott JSON) | Kifejezetten külső konfigurációnak kell lennie (7. pont). |
| N5 | **Shardriport-adapter** (elfogadott eredmények → shardonként `mutation-shard-report/2`) | Kb. néhány tucat sor; ettől marad változatlan a `verify`. |

### 5.2 A verifier-adapter (N5) szerződése

Az adapter az **elfogadott** feladateredményeket (I4) a terv `owner_map`-je szerint csoportosítja, és a terv minden shardjára pontosan egy `mutation-shard-report/2`-t állít elő (`plan_digest`, `shard`, `shards`, `mutants`, és ha a shard bármely feladata végleg FAILED, `error`). A kimenetet a változatlan `go_shards.verify`, majd a változatlan `judge` kapja.

- **A `verify` továbbra is elkapja az adapter hibáit:** kihagyott shard (`SHARD_MISSING`), kétszer kiadott shard (`SHARD_DUPLICATE`), kétszer beszámolt mutáns (`MUTANT_DUPLICATE`), hiányzó mutáns (`MUTANT_MISSING`), rossz terv (`PLAN_DIGEST_MISMATCH`), elveszett feladathiba (`SHARD_FAILED`).
- **A `MUTANT_FOREIGN` ezen az úton szerkezetileg üres ellenőrzés**, mert az adapter éppen a tulajdonos szerint csoportosít. Ez rendben van (a tulajdonlás a végrehajtás helyétől független lett), de dokumentált, és saját negatív kontrollja van (K5b: szándékosan rossz shardba csoportosító adapter → `MUTANT_FOREIGN`).
- **Ekvivalencia-érv:** ha a pool minden unitot pontosan egyszer fogad el, az adapter kimenete mutáns-halmazában azonos azzal, amit a statikus shard-jobok adnának. A verdict ezért csak a mutánsonkénti státuszokon múlik, a végrehajtás sorrendjén és helyén nem.

### 5.3 P1B

| # | Komponens | Miért nem helyettesíthető meglévővel |
|---|---|---|
| N6 | **YAML-validáció** a meglévő `go.meta.schema.yaml` ellen (parse + séma) | Ma semmi nem validál (2. táblázat, 1. sor). |
| N7 | **Megfeleltetés-riport** YAML ↔ `objinventory`/`object-id/1`: `DECLARED_NOT_OBSERVED`, `OBSERVED_NOT_DECLARED`, `AMBIGUOUS`, `MATCH` | Egyik eszköz sem köti össze a kettőt. Riport, nem javítás és nem új regiszter. |
| N8 | **Tesztkiválasztó**: változott objektumok → bemeneti Merkle DAG (forms `merkle.py`, D2) → érintett tesztek | Objektumszintű hatáselemzés a Relayben nincs (8. sor). |

### 5.4 Amit sem a P1A, sem a P1B nem vezet be

- új objektumregisztert vagy tárolt függőségi nyilvántartást;
- új verifiert, új riportsémát a verifier felé, új kanonizálást; a cidag-szerződés nem változik;
- harmadik Merkle-implementációt;
- Kubernetest, üzenetközvetítőt vagy adatbázist.

## 6. Formális invariánsok és bizonyítási határok

### 6.1 Jelölések és a két azonosító

- **P:** a lezárt terv (`mutation-plan/2`), `d(P)` a digestje.
- **T(P):** a feladatok halmaza; minden `t` egy unit.
- **M(t):** a feladat tervezett mutánsai (`unit_expectation`).
- **E:** az eseménynapló. Minden rekord egyszer írható, saját digesttel.
- **epoch(t):** a feladat legutóbbi claimjének sorszáma.

| Azonosító | Képzés | Rendeltetése | Nem függ tőle |
|---|---|---|---|
| `task_id` | `H("CICTASKv1\0" ‖ canon({plan: d(P), unit}))` | Egy adott futtatási terv feladata; a naplórekordok kulcsa | — |
| `input_merkle_hash` | `H("CICINPUTv1\0" ‖ canon({mutants: M(t), sources, tests, go_sum, tools, gremlins_cfg, rules}))`, ahol `sources` a package és a modulon belüli import-lezárás fájljainak blob-digestjei (P1A: `go list -deps`; P1B: objektumszintű kulcs), `tests` a package tesztfájljainak digestjei, `tools` a `.measurement-tools.json` digestje, `gremlins_cfg` a `.gremlins.yaml` digestje, `rules` a `run_unit` timeout-szabályának verziója | A mérés releváns bemeneti állapotának azonossága | workerszám, policy, költségtábla, shardkiosztás, végrehajtási sorrend, worker-identitás |

A scheduler paraméterei így nem invalidálják a mérési azonosságot. **A mérési evidencia futások közötti újrafelhasználása az `input_merkle_hash` alapján** új bizalmi feltételezés (a hash teljességében bízunk), ezért külön döntés (D10); a P1A csak rögzíti és összeveti a hasht, nem használ fel vele korábbi eredményt.

### 6.2 Feladat-életciklus

| Állapot | Jelentés | Kilépés |
|---|---|---|
| READY | Igényelhető (a terv és az eszközpin ellenőrzött) | → CLAIMED (atomi claim, új epoch) · → CANCELLED (a futás megszakadt) |
| CLAIMED | Él a lease (epoch e) | → RUNNING · → EXPIRED (lejárt a lease vagy nincs heartbeat) |
| RUNNING | Végrehajtás folyik | → COMPLETED (eredmény az e epochhoz, a lease érvényességén belül) · → FAILED · → EXPIRED |
| EXPIRED / FAILED | Nincs érvényes eredmény | → READY, ha `attempt < max_attempts` · különben végleges FAILED, a verdict piros |
| COMPLETED | Leadott, még nem ellenőrzött eredmény | → ACCEPTED (I3 teljesül) · → READY (érvénytelen, van még próbálkozás) |
| ACCEPTED | Pontosan egy elfogadott eredmény | végállapot |
| CANCELLED | A terv már nem igényli | végállapot; kötelező feladatnál a verdict nem lehet zöld |

Az állapot **nem tárolt mező**: a `state(t) = fold(P, E, now, policy)` függvény adja. **COMPLETED ≠ ACCEPTED:** a worker sikeres kilépése önmagában nem evidencia.

### 6.3 Invariánsok (I) és ellenőrzésük

| ID | Invariáns | Hol ellenőrzött |
|---|---|---|
| I1 | `T(P)` kizárólag a tervből származik; a mutánshalmazok partíciót alkotnak: `⋃ M(t) = ids(P)`, páronként diszjunktak | N1 egységteszt; `go_shards equiv` mintája |
| I2 | Egy feladathoz egy időben legfeljebb egy élő lease tartozik: a claim a `claims/<task_id>/<epoch>` fájl O_EXCL létrehozása, az epoch szigorúan nő | N2; K1 versenyteszt |
| I3 | Egy eredmény akkor fogadható el, ha: `plan_digest = d(P)`; `task_id ∈ T(P)`; **az epochja a feladat legmagasabb claimelt epochja (fencing)**; a mutánskulcsok halmaza pontosan `M(t)`; az `input_merkle_hash` egyezik a feladatéval; és **ugyanahhoz az epochhoz van sikeres takarítási rekord** (4. jóváhagyási pont). Ha egy lease lejárt, de senki nem vette át, a legmagasabb epoch továbbra is az övé: az egyetlen végrehajtás eredménye elfogadható | N2, N5 |
| I4 | **Feladatonként pontosan egy elfogadott eredmény.** Minden rekord egyszer írható: privát ideiglenes fájl, fsync, majd `link()` a végleges névre (a név vagy a teljes tartalommal jön létre, vagy a hívás meghiúsul). Epochonként legfeljebb egy eredmény, és I3 miatt csak a legmagasabb epoché fogadható el | N2; a `verify` `MUTANT_DUPLICATE`/`SHARD_DUPLICATE` másodlagos védelem |
| I5 | Teljesség: a változatlan `verify` a tervből indul (5.2). Végleg FAILED vagy CANCELLED kötelező feladat → `SHARD_FAILED`/`MUTANT_MISSING` | `verify` |
| I6 | **A régi epoch eredménye (késve érkező eredmény) soha nem fogadható el.** A lezárás **előtt** érkezett, tisztán lezárt régi eredményt összevetjük az elfogadottal: a `KILLED` ↔ `TIMED OUT` eltérés terhelés (riport), minden más eltérés `MEASUREMENT_CONFLICT`, és a verdict piros. A lezárás **után** érkező rekord (claim, eredmény, konfliktus) külön audit-esemény (`POST_SEAL_*`), a lezárt verdictet és evidenciacsomagot nem változtatja (3. jóváhagyási pont) | N2; K3, K4; `audit` |
| I7 | A végső verdict = a változatlan `judge` az adapter kimenetén. Mutánsonként egyszer számolunk; a feladatonkénti százalék soha nem kapu | N5, `judge` |
| I8 | **Rögzített terv mellett** a policy és a költségtábla csak a sorrendet és a hozzárendelést befolyásolja: a `T(P)`, az `M(t)` és az `input_merkle_hash` nem függ tőlük. **Terven átívelően** a költségtábla megváltoztathatja az egységekre bontást (`units_of`), így a `T(P)`-t és az `M(t)`-t is, de a kötelező mutánsok halmazát (`ids(P)`) és a quality gate szemantikáját nem (6. jóváhagyási pont). A pool csak azzal a költségtáblával fogad el tervet, amellyel vágták (`COSTS_STALE`) | N4; K13; teszt: más költségtábla, ugyanaz az `ids` |
| I9 | **Workspace-izoláció.** Feladatonként új, eldobható worktree (`git worktree add --detach <plan commit>`, saját `TMPDIR`, `HOME`, `GOTMPDIR`). Futás előtt: `HEAD` = a terv commitja és `git status --porcelain=v1 --ignored --untracked-files=all` üres. A feladat saját munkamenetben és folyamatcsoportban fut (`setsid`), a környezet explicit allowlist a policyból (`env -i` + engedett változók). Utána: a csoport összes folyamata leállítva és ellenőrizve, hogy nem maradt élő tag; a worktree törölve. Bármely eltérés → a worker kiesik, az eredmény nem lehet elfogadott | N3; K9, K9b, K9c |
| I10 | Megosztott állapot csak tartalomcímzett és ellenőrzött lehet: `GOMODCACHE` a `go mod verify` után, csak olvashatóra állítva (`-mod=readonly`); `GOCACHE` a Go tartalomcímzett build-cache-e (D7); eszközbináris a `check-tools` után. Más állapot feladatok között nem öröklődik | N3; K14 friss cache-sel |
| I11 | A többszöri végrehajtás auditálható: minden claim, eredmény és STALE rekord a naplóban marad; az összesítés feladatonként megadja a végrehajtások számát | N2, riport |
| I12 | Elfogadott verdict csak a nem módosított `gremlins_gate` küszöbeivel. A hatókör csak a `mutation_plan.py`-ból jöhet; a pool nem szűkítheti | N5, kódáttekintés; K13 |
| I13 | **CPU-keret:** egy gépen `worker × gremlins-worker ≤ Q`, ahol `Q` a ténylegesen rendelkezésre álló CPU-kvóta: az affinitási halmaz mérete és a cgroup v2 `cpu.max` útvonalon érvényes legszűkebb kvótája közül a kisebb, lefelé kerekítve (nem az `nproc`). Túllépésnél `CPU_OVERCOMMIT`. A `TIMED OUT` terhelésfüggő (`run_unit` ezért ismétel egy workerrel), túlfoglalás hamis timeoutot termel (5. jóváhagyási pont) | N4; P3 mérés |

### 6.4 Bizonyítási határok (amit a rendszer nem állít)

- **Nincs exactly-once fizikai végrehajtás.** A garancia az I4: feladatonként pontosan egy elfogadott eredmény, a többszörös végrehajtás pedig auditálható.
- **A worker hitelességét nem bizonyítja.** Egy kompromittált worker hamis verdiktet adhat. A határ ugyanaz, mint ma a shard-jobnál (a GitHub-hosted runnerben bízunk). A STALE-összevetés eltérést kimutathat, de nem bizonyít.
- **A cidag-gyökér belső konzisztencia és integritás, nem a végrehajtás hitelessége** (cidag-szerződés §1).
- **A `GOCACHE` megosztása a Go build-cache helyességére épít.** Ma a setup-go cache-sel ugyanez a bizalom áll fenn; dokumentálni kell (D7).
- **Az `input_merkle_hash` teljessége feltételezés**, amíg a P1B kontrollkorpusza nem igazolja; addig evidencia-újrafelhasználásra nem használjuk (D10).
- **Az objektumfüggőségi modell teljességét és a teljesítményjavulást a még el nem végzett kísérletek igazolják vagy cáfolják.** A 3.3–3.4 számai hipotézisek.

## 7. Mérési és kontrollterv

### 7.1 P2 kontrollok (kötelező negatív kontrollok, 100% detektálás)

Minden kontroll szándékosan hibás bemenet vagy viselkedés, a `seeded_defects` mintájára. Mindegyiknek meghatározott hibaosztállyal piros verdictet kell adnia, vagy a várt helyreállítással a referenciával azonos zöldet.

| Kontroll | Elvárt |
|---|---|
| K1: N worker ugyanarra a READY feladatra jelentkezik egyszerre | pontosan egy sikeres claim (I2) |
| K2: a worker RUNNING állapotban kiesik (SIGKILL) | a lease lejár, új epoch, másik worker befejezi; a verdict = a referencia |
| K3: a lejárt lease-ű worker később érvényes eredményt ad | `STALE`, nem elfogadott; az összevetés lefut (I6) |
| K4: a STALE eredmény eltérő `KILLED`/`LIVED` státusszal | `MEASUREMENT_CONFLICT`, piros |
| K5: idegen vagy hiányzó mutáns egy feladateredményben | I3 elutasítás (`M(t)` eltérés) |
| K5b: az adapter szándékosan rossz shardba csoportosít egy mutánst | `MUTANT_FOREIGN` (a változatlan `verify`) |
| K6: az eredmény más `plan_digest`-re, más `input_merkle_hash`-re vagy régi epochra szól | elutasítva (I3) |
| K7: egy kötelező feladatnak nincs eredménye | `SHARD_MISSING` vagy `MUTANT_MISSING` |
| K8: a koordinátor újraindul futás közben | az állapot a naplóból helyreáll; nincs elveszett és nincs kétszer elszámolt feladat |
| K9: az előző feladat nem indexelt módosítást, nem követett vagy ignorált fájlt hagy | I9: a következő feladat előtti ellenőrzés elkapja (az új worktree miatt nem is öröklődhet) |
| K9b: az előző feladat háttérfolyamatot hagy futva | I9: a folyamatcsoport-ellenőrzés elkapja, a worker kiesik |
| K9c: a feladat módosítja a környezetét (pl. `GOFLAGS`) | a következő feladat explicit környezetet kap; a módosítás nem öröklődik |
| K10: hiányzó vagy rossz verziójú eszköz a workeren | `check-tools` → a worker nem igényel |
| K11: részleges eredmény (a mutánsok egy része) | I3 elutasítás |
| K12: a naplóírás I/O-hibával félbeszakad | a félig írt rekord nem érvényes (egyszer írható, digestelt); újrapróbálkozás |
| K13: policy-csere (más sorrend, lease, workerszám) ugyanarra a tervre | azonos `input_merkle_hash`-ek és azonos elfogadott verdict (I8) |
| K14: a C út és a B út (`go_shards run` shardonként) ugyanarra a tervre, friss és meleg `GOCACHE`-sel | a 7.3 ekvivalencia-kritériuma |
| K15 (P1B): ismert függőségű változtatások a kontrollkorpuszon | minden érintett teszt kiválasztva (a teljes tesztfutás az igazság) |
| K16 (P1B): hibás vagy hiányzó companion YAML-objektum | `DECLARED_NOT_OBSERVED` / `OBSERVED_NOT_DECLARED` a riportban |

### 7.2 P3 mérési terv

- **Modellek:**
  - **A:** package-chunk (`measure/ab-old-method`, `de2608c`).
  - **B:** fájlszintű statikus sharding (`0854798`, `go_shards`), 14 shard.
  - **C:** feladatsor és worker pool, W ∈ {4, 8, 12, 14}.
- **Azonos feltételek:** ugyanaz a Go-kód és a teljes (`--all`) hatókör; ugyanaz a `mutation-plan/2` és ugyanazok a mutánsok (B és C között bájtra azonos `ids`); ugyanaz az eszközpin, teszt, küszöb, runnertípus és CPU-keret (I13).
- **Erőforráskeret:** mindhárom modellnél azonos maximális egyidejű runnerszám. A C@12 vs. C@14 és a C@14 vs. B@14 összevetés a 3.4 hipotézisét teszteli.
- **Zajszint:** a B modell kétszer ugyanarra a tervre (B vs. B), ebből a mutánsonkénti eltérés aránya státuszonként. Ez csak **riport**: determinisztikus regressziót nem fedhet el (7.3).
- **Ismétlés:** konfigurációnként legalább 3 összehasonlítható sorozat, váltakozó sorrendben (ABC, BCA, CAB). A fork szervezetében a mérés idejére más futás nincs; a terhelést a baseline `collect.py` rögzíti.
- **Mutatók**, külön-külön kimutatva:
  - **wall-clock, kritikus út, runner-idő, queue time:** a GitHub job-rekordokból;
  - **inicializációs idő** (workerenként egyszer) és **feladatonkénti előkészítés** (dry run, build, baseline-tesztfutás külön): a worker naplójából;
  - **worker-kihasználtság és üresjárat:** a claim és az eredmény időbélyegeiből;
  - **cache hit/miss** eszközönként; **retry/recovery költség** (K2/K3); **scheduler overhead** (claim–start).
- **Evidencia:** minden számhoz nyers rekord, gyűjtő és elemző szkript, valamint SHA256SUMS a merkle-ci-ben, a baseline-nal azonos formában. Sikertelen cél esetén a mért korlátot közöljük (3.4).

### 7.3 Kötelező elfogadási kritériumok

| Kritérium | Küszöb |
|---|---|
| Hiányzó mutáns | 0 |
| Többletmutáns | 0 |
| Eltérő `KILLED` / `LIVED` / `NOT COVERED` / `NOT VIABLE` verdict azonos `input_merkle_hash` mellett | 0 |
| Eltérő `TIMED OUT` verdict (`KILLED` ↔ `TIMED OUT`) | Minden ilyen mutánst tartalmazó egységet mindkét úton (B és C) sorosan, egy gremlins-workerrel újramérünk. Ha a soros B és a soros C verdict eltér, az **determinisztikus különbség: elutasítás**, a zajszinttől függetlenül. A zajszint csak a nem reprodukálható eltéréseket engedi át, és ezek számát is jelentjük |
| Észrevétlenül kihagyott érintett teszt a kontrollkorpuszon (P1B) | 0, a teljes tesztfutás mint igazság ellen |
| Negatív kontrollok (7.1) | 100% észlelés |
| Quality gate és küszöbök | változatlan (`gremlins_gate`, `.mutation-baseline.json`, `.gremlins.yaml` digestje egyezik) |
| Mérések száma | ≥ 3 összehasonlítható sorozat konfigurációnként |
| Riport | külön falióra, runner-idő, inicializációs idő, feladatonkénti előkészítés és worker-kihasználtság |

## 8. Implementációs terv (redundanciamentes)

**Elv:** a meglévő tervet, mérést, verifiert és ítéletet változatlanul hívjuk. A P1A és a P1B lokális: egy gépen, folyamatokként futó workerek, közös fájlrendszeren. Kubernetes és üzenetközvetítő nincs.

### 8.1 P1A — a dinamikus végrehajtás ekvivalens a statikussal

| Lépés | Tartalom | Kimenet | Invariáns / kontroll |
|---|---|---|---|
| P1A.1 | **Feladatnézet (N1).** `tasks(plan)` a `load_plan` és a `units_of` fölött; `task_id` és `input_merkle_hash` (6.1) | `task-set/1` digest, nem tárolt | I1 |
| P1A.2 | **Eseménynapló (N2).** Könyvtár, egy rekord egy fájl: O_EXCL + fsync, a `write_sealed_packet_once` mintájára. `claims/<task>/<epoch>`, `heartbeats/…`, `results/<task>/<epoch>`, `stale/…`; az állapot `fold`-dal | `pool-event/1` rekordok | I2–I4, I6, I11; K1, K3, K4, K6, K8, K12 |
| P1A.3 | **Policy (N4).** `scripts/pool_policy.json` (`pool-policy/1`): lease, heartbeat, max_attempts, workerszám, gremlins-worker/feladat, CPU-keret, környezeti allowlist, prioritás: leghosszabb-először a `mutation-costs.json` alapján, egyenlőségnél package-affinitás (meleg `GOCACHE`) | séma, digest | I8, I13; K13 |
| P1A.4 | **Worker (N3).** Init egyszer: `check-tools`, `go mod download` + `go mod verify`, gremlins egyszer. Ciklus: claim → eldobható worktree + előellenőrzés → `setsid` + explicit környezet → a meglévő `run_unit` → eredmény az epochhoz → folyamatcsoport- és workspace-ellenőrzés, törlés → következő claim. Leáll, ha nincs READY és nincs élő lease | worker-napló lépésidőkkel | I9, I10; K2, K9–K10 |
| P1A.5 | **Adapter (N5).** Elfogadott eredmények → shardonként `mutation-shard-report/2`, majd a változatlan `verify` és `judge` | verdict | I5, I7, I12; K5b, K7, K11 |
| P1A.6 | **cidag-kötés.** Három lépésobjektum a meglévő szerződés szerint: `plan` → `execute` → `verify`. Az `execute` **bemenete** az előzetesen rögzített futtatási terv és konfiguráció (a terv digestje, a terv fájl digestje, a policy digestje); az elfogadott mérési evidencia (a shardriport-halmaz digestje) az **eredményoldalon** van. A `verify` bemenete a terv, a riporthalmaz és a feladatnézet, az eredménye a verdict digestje. A szerződés nem változik (D3; 9. jóváhagyási pont) | CI-gyökér | — |
| P1A.7 | **Ekvivalencia lokálisan.** Ugyanarra a tervre B (`go_shards run` shardonként) kétszer (zajszint) és C (pool); egy kis package-en és a `pkg/m5evidence`-en | K14 riport a 7.3 szerint | K14 |
| P1A.8 | **Tesztek.** `tests/test_tools/` alatt, a meglévő konvenció szerint; Python-egységtesztek I1–I13-ra és K1–K14-re; a K1 valódi párhuzamos folyamatokkal | zöld teszt | — |

### 8.2 P1B — a companion YAML-alapú Merkle DAG helyesen választ

| Lépés | Tartalom | Kimenet | Invariáns / kontroll |
|---|---|---|---|
| P1B.1 | **YAML-validáció (N6)** a meglévő séma ellen; a 8 nem parse-olható fájl és a sémán kívüli `calls` mező riportja | validációs riport | K16 |
| P1B.2 | **Megfeleltetés (N7)** YAML ↔ `objinventory`/`object-id/1`. Az azonosító a megfigyelt oldalon képződik (import-útvonal, init-megkülönböztetés); a YAML-t ehhez illesztjük | megfeleltetés-riport | K16 |
| P1B.3 | **Bemeneti Merkle DAG** a forms `typeddeps` + `merkle.py` pinelt átvételével (D2), objektumszintű `input_merkle_hash`-sel | DAG-gyökér, objektumkulcsok | — |
| P1B.4 | **Tesztkiválasztás (N8)**: változott objektumok → tranzitív lezárás → tesztek. Az AST-ből futáskor származtatott, nem tárolt élek nem alkotnak regisztert: a deklarált modellt ellenőrzik és kiegészítik. **Érvénytelen, hiányzó vagy feloldhatatlan függőségi információból soha nem következik tesztkihagyás**: ilyenkor az érintett package teljes tesztkészlete fut (fail-safe). A nightly FULL változatlan (8. jóváhagyási pont) | tesztterv | K15 |
| P1B.5 | **Kontrollkorpusz:** előre rögzített változtatások ismert hatással; igazság = a teljes tesztfutás | korpusz + eredmény | K15; 7.3 |

## 9. Döntést igénylő pontok (a jóváhagyás része)

A „Review” oszlop a 2026-12-22-i review javaslata; a „Terv” oszlop ennek a változatnak a beépített iránya. **Jóváhagyva (2026-12-22): D1–D4, D6–D7, D9; HOLD: D5, D8, D10.**

| ID | Kérdés | Review | Terv |
|---|---|---|---|
| D1 | Objektumkulcs | Módosítva GO: YAML ↔ AST megfeleltetés | A YAML a deklarált szemantika elsődleges forrása, az AST/`object-id/1` a független ellenőrzője; az eltérés riport (P1B.2). Nincs új regiszter. |
| D2 | A forms `typeddeps` + `merkle.py` átvétele | GO, külön validációval | Pinelt átvétel a P1B-ben, a kontrollkorpusszal validálva (P1B.3, K15). |
| D3 | A cidag kiterjesztése | Feltételes GO, a szerződés megőrzésével | A P1A három meglévő lépéstípusra köt, a szerződés változatlan. Kiterjesztés csak új szerződésverzióként, hatáselemzéssel. |
| D4 | Koordinációs közeg | GO, első körben lokális | P1A és P1B egy gépen, fájlrendszer-alapú napló. GitHub-runnerek közötti koordináció (git ref CAS vagy külső tár) külön döntés a P3 előtt. |
| D5 | Mutáns-szintű végrehajtó | HOLD | HOLD. A P3 a `c_max` korláttal együtt jelent. |
| D6 | Késve érkező eredmény | Áttervezendő | Fencing: csak az aktuális epoch fogadható el; a STALE audit-evidencia és determinizmus-kontroll (I6). |
| D7 | Megosztott `GOCACHE` | Feltételes GO, izolációs kontrollokkal | Workerenként megosztva, I9–I10 izolációval; a K14 friss és meleg cache-sel is fut. |
| D8 | Actions a forkban | HOLD a kontrollált kísérletig | HOLD. A forkban az Actions repó-szinten kikapcsolva marad a P3 indításáig. |
| D9 | **Új:** Go toolchain telepítése a lokális kísérleti gépre | — | A P1A lokális méréséhez szükséges (a gépen ma nincs Go). Javaslat: a pinelt `go1.26.12`, ellenőrzött checksummal, felhasználói könyvtárba. Eszköztelepítés, ezért külön döntés. |
| D10 | **Új:** mérési evidencia újrafelhasználása futások között az `input_merkle_hash` alapján | — | HOLD a P1B kontrollkorpuszáig; új bizalmi feltételezés (6.4). |
| D11 | **Új (a P1A után):** a Relay Go-mérőeszköze | — | Nyitott. **Alap: a Forms mérése (0.2 pont), újramérés nélkül.** Lehetőségek: a gremlins marad; a Forms eszközkészlete (go-mutants a gyors teljes futásra, go-mutesting a diffre és a nightlyra); vegyes. Relay-specifikus előfeltétel: két tesztillesztés (`hostsign` architektúra-teszt, `realizationrel` `TestMain`), ezek a forkban kész vannak (P1A 8.1). A Relay-ben mért eredmény: P1A 8.2 (a `m5evidence` efficacy-je gremlinsszel 92,18%, go-mutantsszal 80,72%). A pool (P1A) a végrehajtási egység szintjén eszközfüggetlen. Mérőeszközváltás, ezért külön döntés. |

**Állapotváltozás (2026-12-22, tulajdonosi döntés):** a forkban az Actions be van kapcsolva a PR-checkekhez (D8). Az ütemezett workflow-k (`mutation`, `nightly`, `renovate`) `disabled_fork` állapotban maradnak.

## 10. Hatókör és HOLD

- **A forrásrepository változatlan.** A Relay #326 nyitott draft; tulajdonosi döntés, a HOLD alatt nem nyúlunk hozzá. A #226 és a `main` yanked `pin-project-lite` pinje upstream-ügy (2. pont, 6. sor).
- **Upstream-visszaintegrálás, production, release és claim-státuszemelés: HOLD.** A CIR-01 claimek (`C001`–`C003`) `proposed` állapotúak; ez a munka nem érvel mellettük.
- **A P1A és a P1B csak e dokumentum és a 9. pont döntéseinek jóváhagyása után indulhat.**
