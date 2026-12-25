# CIR-01 integráció, P0 — az upstream állapota és a migrációs mátrix

**Rögzített források:**
- **Upstream:** `CentralInfraCore/CIC_Relay` `main` = `c629b2bbd75c698c608e90adfce354a1e042181b` (2026-12-22, #328).
- **Kutatási fork:** `CentralInfraResearch/CIC_Relay` `research/cir-01-p1a` = `375a2480fab0205ce376903b7283a01eb1396d77` (PR #2).
- **Közös ős:** `0854798cbb4d72a4a3a91dbe937ccd8d0ac2881a` (#324, a P0 baseline-ja).

A hivatkozások ezen a három commiton érvényesek, és ezt a három commitot így rövidítik:
- `U:` az upstream `c629b2b` commitot jelöli;
- `F:` a fork `375a248` commitot.

A mérési nyers adatok a `upstream-p0/` mappában vannak (`timing-*.json`, `nightly-*.json`, `ci_timing.py.txt`).

## 1. Az upstream változása a közös ős óta

- 18 commit (#327, #328), mind termékkód: F-04 dependents evidence (`pkg/resolutionjudge`, `pkg/controlledwrite`, `pkg/m5evidence/delete_verify.go`, `cmd/relay`, `pkg/o1verify`, `pkg/approvalledger`). 74 fájl, +2651/−30.
- **CI-oldali változás nincs:** `.github/`, `scripts/`, `tools/`, `.mutation-baseline.json`, `.gremlins.yaml` a `0854798` óta byte-azonos.
- **Következmény a P1-re:** a fork új `pkg/m5evidence` tesztjei (16 fájl) és companionjai olyan package-re vonatkoznak, amelyet az upstream közben bővített (`delete_verify.go` +155 sor, `facts.go`, `evidence.go`). A mutációs igazolásukat az upstream aktuális forrásán meg kell ismételni. A C05 mutánsai (`delete_verify.go:159-160`) éppen itt vannak.

## 2. Az upstream CI jelenlegi szerkezete (`U:.github/`)

### 2.1 Branch-védelem

- **Klasszikus branch protection nincs** (`GET /branches/main/protection` → 404).
- A védelmet a **`26873807` ruleset** adja („main: required checks”, `~DEFAULT_BRANCH`, bypass-actor nincs):
  - deletion tiltva;
  - non_fast_forward tiltva;
  - kötelező checkek (`integration_id 15368` = GitHub Actions, `strict` nincs): **`verify`, `coverage`, `python`, `rust`, `ffi`, `manifest`, `mutation-pr`, `wp4-acceptance`**.
- Review-követelmény nincs.
- A checkek nevei jobnevek:
  - `verify`, `coverage`, `python`, `rust` és `ffi` a `verify.yml`-ben;
  - `manifest` a `manifest-check.yml`-ben;
  - `mutation-pr` a `mutation-pr.yml` `gate` jobja (`name: mutation-pr`);
  - `wp4-acceptance` a `wp4-acceptance.yml`-ben.
  
  **Bármely job átnevezése a ruleset-szerződést sérti.**

### 2.2 Workflow-k

| Workflow | Esemény | Szerep | Kötelező |
|---|---|---|---|
| `verify.yml` | push main, PR | verify (staticcheck, deadcode, govulncheck), coverage, python, rust (cargo-deny ×3), ffi | igen (5 job) |
| `manifest-check.yml` | PR, push main | manifest | igen |
| `mutation-pr.yml` | PR | plan → go-shardok (`go_shards.py`) + rust-shardok (cargo-mutants `--in-diff`) → completeness → baseline-guard → `gate` | igen (`mutation-pr`) |
| `wp4-acceptance.yml` | push main, PR | WP4 elfogadás (3 checkout, cross-repo) | igen |
| `docgate.yml` | push main, PR | Python/Go/Rust dokumentáltság | nem |
| `object-evidence.yml` | PR, dispatch | objektum-evidencia (Go + Rust coverage) | nem |
| `engine-cross-repo(-v2).yml`, `o1-cross-repo.yml` | push main, PR | cross-repo határtesztek | nem |
| `gate-selftest.yml` | PR (gate-fájlok változása) | a coverage- és mutációs kapu önellenőrzése | nem |
| `nightly.yml` | cron 01:30, push main (gate-fájlok) | security + FULL mutáció (go + rust), `nightly_last_full.py` | nem |
| `mutation.yml` | cron kedd 09:00, dispatch | heti teljes Go- és Rust-mutáció | nem |
| `renovate.yml` | cron hétfő 04:00 | függőségfrissítés | nem |

**Közös composite action:** egy van, a `measurement-reference` (`U:.github/actions/measurement-reference/action.yml`). PR-en a mérőeszköz-pineket, a `quality_gate.py`-t és a jóváhagyókat a base ág csúcsáról veszi, nem a PR saját fájából (#195).

### 2.3 A mutációs kapu meglévő mechanizmusai (`U:scripts/`)

| Képesség | Hol | Lényeg |
|---|---|---|
| Diff-terv, eszkalációval | `mutation_plan.py` | a diffből Go package-ek és Rust-mutánsok; gate-, build- vagy függőségváltozásnál FULL |
| Adaptív fájlszintű sharding | `go_shards.py` (970 sor, #324) | költségtábla (`mutation-costs.json`, `shard_budget.json`), `inventory/plan/run/verify/equiv/costs`; egy shard pontosan a tervezett mutánsokat futtatja |
| Teljesség | `quality_gate.py verify` | a tervezett és a mért halmaz azonos, mutánsonként pontosan egy verdikt (fail-closed) |
| Eszköz-pinek | `quality_gate.py check-tools`, `.measurement-tools.json` | minden mérőeszköz a pinelt verzió; pinváltozáshoz jóváhagyó komment kell, a head és a digest kötésével |
| Ratchet | `gremlins_gate.py`, `.mutation-baseline.json` | package-enként efficacy és mutant coverage ≥ 90, vagy a baseline − 1 mutáns súlya |
| A baseline őre | `baseline_guard.py` | a baseline csak szigorodhat; a BASE commitból fut |
| Nightly FULL ütemezés | `nightly_last_full.py` | FULL csak akkor, ha az utolsó **sikeres** `mutation-full` más commitot mért (a Forms #94 szabálya, szigorítva: a bukott FULL nem referencia) |
| Negatív kontrollok | `seeded_defects.py`, `gate_selftest.py` | szándékosan hibás bemenetek |
| Objektummodell | `object_model.py`, companion `*.yaml` | a deklarált objektummodell (companion YAML) |

### 2.4 Cache és eszköztelepítés

- **Cache:** csak a `setup-go@v5` beépített modul- és build-cache-e (a `docgate`-ben kikapcsolva). `actions/cache` nincs, Rust-cache nincs.
- **A gremlins (`go install …@v0.6.0`) újrafordul** a `plan`-ben és minden Go-shardban (`mutation-pr`, `nightly`, `mutation`).
- **A Rust toolchain (`rustup`) és a cargo-mutants (`taiki-e/install-action`)** jobonként települ.
- **A `measurement-reference`** egy jobon belül többször is lefut (a `nightly.yml` `plan` jobjában kétszer).

### 2.5 Mért kiinduló állapot (előtte)

`ci_timing.py.txt`, a GitHub API job-időbélyegeiből. Falióra = az első job indulásától az utolsó végéig.

| Commit (esemény) | Falióra | Runner-perc | Kritikus út | Max. sorban állás |
|---|---|---|---|---|
| PR #328 head `887e5ab` | 20,3 perc | 94,1 | `mutation-pr` go-shard 0/6 | 19 s |
| PR #327 head `5784943` | 16,4 perc | 114,2 | `mutation-pr` go-shard 6/8 | 22 s |
| PR #324 head `8428f8f` | 46,4 perc | 180,4 | `mutation-pr` go-shard 0/14 | 955 s (telített runnerkeret) |
| main `c629b2b` (push) | 4,9 perc | 20,6 | `verify` rust | 18 s |
| main `deb3025` (push) | 4,6 perc | 18,8 | `verify` rust | 7 s |
| nightly `51276865301` (FULL) | 22,6 perc | 144,3 | go-shardok | — |
| nightly `50752260403` (nincs változás) | 1,6 perc | 1,8 | — | — |

**A PR-pipeline kritikus útja minden mért esetben a `mutation-pr` leghosszabb Go-shardja.** A többi kötelező ellenőrzés legfeljebb 6 perc. A #324-en a sorban állás (runner-telítettség) 15 percet tett hozzá.

## 3. A fork CI-oldali újdonságai (`F:`, a közös ős óta)

- **Workflow és action:**
  - `cancel-siblings` action;
  - `cir01-objqueue.yml`;
  - `cancel-siblings`-lépés 8 workflow-ban, `actions: write` jogosultsággal;
  - `verify.yml`: `tools/objmutexec` teszt.
- **Python (`scripts/`):**
  - `mutation_pool.py` (1883 sor, P1A pool);
  - `object_queue.py` (974, git-ref sor);
  - `mutant_locator.py`, `object_keys.py`, `object_correspondence.py`, `golist_state.py`, `runtime_trace.py`, `object_diff.py`, `object_mutation.py`;
  - `mutation_expect.py` + séma;
  - `companion_merge_check.py`, `py_companion.py`, `extractor_check.py`, `forms_tools.py`, `research_env.py`;
  - policy-fájlok.
- **Go:**
  - `tools/objmutexec` (saját modul, go-mutants pin);
  - `tools/objinventory` bővítése;
  - 21 új és 3 módosított tesztfájl (`pkg/m5evidence` 16, `pkg/hostsign` 4, `tools/cidag`, `pkg/realizationrel`, `tools/objinventory`, `tools/objmutexec`).
- **Companion:** 96 új, 9 módosított `*.yaml`.
- **Kutatási evidencia:** `docs/research/cir-01/` (a 428 ezer sor nagy része). Ez a kutatási repóban marad.

## 4. Képesség- és migrációs mátrix

Jelölés: **M** = már megvan az upstreamben; **Á** = változtatás nélkül átvehető; **A** = adaptálandó; **N** = nem integrálandó; **D** = külön döntést igényel.

| # | Képesség | Upstream (`U:`) | Fork (`F:`) | Besorolás | PR | Indoklás |
|---|---|---|---|---|---|---|
| 1 | Diff-alapú mutációs terv | `mutation_plan.py` | változatlan | **M** | — | — |
| 2 | Adaptív sharding, költségtábla | `go_shards.py`, `mutation-costs.json` | változatlan, a pool újrahasznosítja | **M** | — | a fork egy sort sem változtatott rajta |
| 3 | Teljességi ellenőrzés | `quality_gate.py verify` | változatlan; a pool adaptere ezt hívja | **M** | — | — |
| 4 | Eszköz-pinek, measurement-reference | `quality_gate.py`, action | változatlan | **M** | — | — |
| 5 | Ratchet és baseline-őr | `gremlins_gate.py`, `baseline_guard.py` | változatlan | **M** | — | nem lazítható |
| 6 | Nightly „utolsó sikeres FULL óta” | `nightly_last_full.py` | változatlan | **M** | — | a 9. pont követelményeinek nagy része már teljesül; lásd 6.3 |
| 7 | Új, mutációval igazolt tesztek | — | 21 + 3 tesztfájl | **A** | 1 | az upstream `pkg/m5evidence` közben változott: újrafordítás és újramérés az aktuális forráson |
| 8 | A go-mutants kompatibilitási tesztjavítások | — | `pkg/realizationrel/realizationrel_test.go` (+2 illesztés, P1A 8.1) | **A** | 1 | a Gremlins-kapu viselkedése nem változhat; külön igazolandó |
| 9 | Hiányzó és frissített companion YAML-ok | 1 meglévő minta | 96 új, 9 módosított | **A** | 1 | a kézzel írt mezők megőrzésének igazolása (`companion_merge_check.py`) |
| 10 | Companion séma- és objektummegfeleltetés | `object_model.py` | `companion_merge_check.py`, `py_companion.py`, `object_correspondence.py` | **A** | 1 (ellenőrzés), 5 (megfeleltetés) | riportként; nem új objektumregiszter, a companion marad a forrás |
| 11 | 3 termékoldali inkonzisztencia | — | `pkg/m5evidence/known_discrepancy_test.go`; `eqrev2/README.md` | **D** | 3 issue | `527023b1c6` (üres `expected_relations`), `2dc581d780` (érvénytelen UTF-8 kulcs), `38256233c5` (`/` az azonosítóban); a jelenlegi viselkedést rögzítő teszt nem elfogadás |
| 12 | Worker pool (logikai feladat ≠ fizikai worker), lease, fencing, lezárás | — (statikus shard-mátrix) | `mutation_pool.py` (P1A, helyben igazolt ekvivalencia) | **A** | 2 | a P1A **helyi** fájlrendszer-naplóval igazolt; GitHub-runnereken a Gremlins-úton még nem futott. A git-ref backend az `object_queue.py`-ban van. Egyesítendő, nem duplikálandó |
| 13 | Git-ref sor (atomi claim, create-only push) | — | `object_queue.py`, `cir01-objqueue.yml` | **A + D** | 2, 4 | `contents: write` kell; a jogosultsági határ biztonsági auditot igényel (10. pont) |
| 14 | Egyszeri inicializálás workerenként, eszközfordítás egyszer | jobonként újra | objqueue: session workerenként, a lefedettségi térkép megosztva | **A** | 2, 3 | — |
| 15 | Lefedettségi térkép egyszeri előállítása, integritással átvéve | — | objqueue `PreparedDigest`-tel kulcsolva | **A** | 4 | csak go-mutants-szemantikával igazolt |
| 16 | Fordított bináris újrahasználata feladatok között | — | objmutexec: workerenként egyszer | **D** | — | nincs bizonyíték a mutációs környezetek közötti biztonságára; azonossági feltételeit és megtakarítását külön kell mérni |
| 17 | `cancel-siblings` | — | action + 8 workflow | **A** | 3 | a forkból érkező PR read-only tokent kap, így a leállítás csendben elmarad; a szűrés csak commit-sha szerint történik, így ugyanazon sha egy másik PR-ban is leállna. PR-számra vagy eseményre szűrni, a kötelező checkek ne bukjanak meg cancelled állapotban |
| 18 | Közös setup-actionök (Go, Rust, eszközök, cache) | 1 action | — | **A** (új) | 3 | redundáns telepítés (2.4) |
| 19 | go-mutants párhuzamos riport | — | `cir01-objqueue.yml`, `tools/objmutexec`, `final.json` | **A + D** | 4 | új külső mérőeszköz (go-mutants pin), új bizalmi feltételezés; nem kötelező check |
| 20 | Mutáns-lokátor | — | `mutant_locator.py` (`mutant-locator/1`) | **A** | 4, 5 | — |
| 21 | Objektum- és Merkle-kulcsok, megfeleltetés, golist, runtime | (`tools/cidag` Merkle, `object_model.py`) | `object_keys.py`, `object_correspondence.py`, `golist_state.py`, `runtime_trace.py` | **A** | 5 | a meglévő Merkle-t használja (`merkle.py`), riportként |
| 22 | Szelektív invalidálási javaslat, evidencia-érvényesség | — | `mutation_expect.py select` | **A** | 5 | csak riport; D10 HOLD |
| 23 | A 337 expect-besorolás | — | `.mutation-expect.json` | **N** | — | nem production kivétellista |
| 24 | T és S modell, kontrollkorpusz, P1B evidencia | — | `docs/research/cir-01/p1b-*` | **N** | — | kutatási anyag, a CentralInfraResearch alatt marad |
| 25 | Kutatási környezet | — | `research_env.py`, `forms_tools.py`, `extractor_check.py` | **N** | — | a kutatás reprodukciós eszközei |
| 26 | objmutexec teszt a `verify.yml`-ben | — | `F:.github/workflows/verify.yml` | **A** | 4 | a kötelező `verify` jobba nem kerülhet; a go-mutants workflow-jába |

## 5. Nyitott kérdések, amelyek döntést igényelnek

1. **Új külső mérőeszköz (go-mutants) és a hozzá tartozó bizalmi feltételezés a P4-ben.** A korábbi szabály szerint külön döntés kell. A mostani feladat a P4-et párhuzamos, nem kötelező riportként jóváhagyta. Ezt a pint és a modulellenőrzést (`go.sum`, checksum DB) is lefedő jóváhagyásnak tekintem, és a PR-ban külön jelzem.
2. **`contents: write` a git-ref sorhoz.** Egy forkból érkező PR nem kaphat írási jogot. Javaslat: a pool és a sor csak `push`, `schedule` és `workflow_dispatch` eseményen fusson, valamint belső ágból nyitott PR-en. Forkból érkező PR-en a statikus shard-út maradjon (ez a mai viselkedés). Részletesen a P2 biztonsági auditja.
3. **A fordított bináris újrahasználata (16. sor):** külön mérés nélkül nem kerül bevezetésre.

## 6. Következő lépések

1. **P1 (PR 1):** az új tesztek, companionok és a companion-ellenőrzés átvétele az upstream aktuális forrására, újramérve; a 3 inkonzisztencia issue-ként.
2. **P2:** a pool és a sor egyesítése a Gremlins-úton, a mai shard-szerződés változatlan `verify` és `judge` lépésével, párhuzamos, nem kötelező workflow-ként.
3. **P3:** közös setup-actionök, a `cancel-siblings` javított változata.
4. **P4, P5:** riportüzem.
5. **Mérés:** minden PR után legalább 3 összehasonlítható sorozat ugyanazon az upstream commiton (11. pont).
