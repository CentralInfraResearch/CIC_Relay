# CIR-01 P1A — Dinamikus worker pool a változatlan Go mutation terv fölött: implementáció és eredmény

**Státusz:** P1A átadandó, jóváhagyásra vár. Kutatási fork, branch `research/cir-01-p1a`. A forrásrepository, a workflow-k, a fork Actions (kikapcsolva) és a CIR-01 claimek változatlanok. Upstream módosítás, merge, release és claim-státuszemelés: HOLD.
**Alap:** [`P0-FELTARAS.md`](P0-FELTARAS.md) (2. változat, jóváhagyva 2026-12-22; a jóváhagyás kilenc pontosítása a 0.1 szakaszban).
**Mért kód:** `CentralInfraCore/CIC_Relay` `main` = `0854798cbb4d72a4a3a91dbe937ccd8d0ac2881a` (a P0 baseline commitja).

## 1. Mit bizonyít ez az átadandó, és mit nem

**Bizonyítani akarja (P1A):** a dinamikus worker pool szemantikailag ekvivalens a statikus shard-végrehajtással. Ugyanarra a tervre ugyanazokat a mutánsokat méri, ugyanazzal a verdikttel, a változatlan verifierrel és quality gate-tel. A hibás végrehajtást és a sérült evidenciát elutasítja.

**Nem bizonyítja:**
- teljesítményjavulást: a helyi mérés egyetlen gépen futott, nem GitHub-runnereken, ez a P3 feladata;
- objektumszintű tesztkiválasztást: ez a P1B;
- a worker hitelességét (P0 6.4).

## 2. Implementáció

| Elem | Hol | Mit csinál |
|---|---|---|
| N1 feladatnézet | `scripts/mutation_pool.py` `task_view` | A terv minden unitjából egy feladat (`pool-task-set/1`). A `task_id` = H(`CICTASKv1`, terv, unit). Az `input_merkle_hash` = H(`CICINPUTv1`, mutánsok, a package és a `go list -deps -test` szerinti modulon belüli lezárás git-blobjai, `go.mod`, `go.sum`, eszközpinek, `.gremlins.yaml`, timeout-szabály, `GO*` build-környezet). Partíció-ellenőrzés (I1). Más költségtábla esetén `COSTS_STALE`. |
| N2 eseménynapló | `Log`, `task_state`, `fold`, `claim` | Egyszer írható, önmagát digestelő rekordok: privát ideiglenes fájl, fsync, majd `link()`. Az állapot `fold(P, E, now, policy)`, nem tárolt mező. Claim: `claims/<task>/<epoch+1>` létrehozása. Fencing: a legmagasabb epoch dönt. |
| N3 worker | `worker_loop`, `make_workspace`, `exec_unit`, `teardown` | Egyszeri init: a változatlan `check-tools`, valamint `go mod download` és `go mod verify`. Ciklus: claim, eldobható worktree az ellenőrzött commitra, `exec-unit` saját munkamenetben és explicit környezettel, eredmény, majd takarítás: folyamatfa (subreaper), `git status --porcelain --ignored`, HEAD, a worktree törlése. Hibás takarítás esetén karantén. |
| N4 policy | `scripts/pool_policy.json` (`pool-policy/1`) | Lease, heartbeat, próbálkozások, workerszám, gremlins-worker, környezeti allowlist, `gocache_max_mb`. CPU-kvóta: affinitás és cgroup `cpu.max`, túllépésnél `CPU_OVERCOMMIT`. |
| N5 adapter | `adapter_reports` | Az elfogadott eredményekből shardonként `mutation-shard-report/2`, ezt a **változatlan** `go_shards.verify` és `judge` kapja. |
| Lezárás | `seal`, `check-seal`, `audit` | Egyszer írható `seal.json`, írásvédett evidenciafájlok digesttel, cidag-kötés (a Go `tools/cidag` épít és ellenőriz). A lezárás utáni rekord `POST_SEAL_*` audit-esemény. |
| Összevetés | `compare`, `remeasure` | Mutánsonkénti összevetés: SAME, DETECTED_SPLIT (KILLED ↔ TIMED OUT) vagy CONFLICT. A TIMED OUT-ot érintő eltérést soros újramérés dönti el mindkét úton (7.3). |

Újrahasznosítva, változtatás nélkül: `go_shards.py` (`plan`, `load_plan`, `unit_expectation`, `owner_map`, `run_unit`, `measure`, `verify`, `judge`), `gremlins_gate.py`, `quality_gate.py check-tools`, `.measurement-tools.json`, `pkg/cidag` és `tools/cidag`. A `go_shards.py`-ban egy sor sem változott.

A companion YAML-ok (`scripts/mutation_pool.yaml`, `tests/test_tools/test_mutation_pool.yaml`) a repó Python-companion formájában, az AST-ből származtatva készültek.

## 3. Kontrollok (ténylegesen futtatva)

`tests/test_tools/test_mutation_pool.py`: 44 teszt. A gremlins és a go helyén hamis szkriptek futnak hibabefecskendezéssel, minden más valódi: worker-folyamatok, napló, git worktree-k, a változatlan verify és judge. A versenyhelyzetek valódi párhuzamos folyamatokkal futnak, a lease-átmenetek befecskendezett órával is. A teljes készlet háromszor egymás után zöld volt.

| Kontroll | Teszt | Eredmény |
|---|---|---|
| I1 partíció, determinisztikus nézet | `test_task_view_partitions_the_plan_and_binds_identities` | zöld |
| 6.1 `input_merkle_hash`: az ütemezés nem, a mért tartalom igen | `test_input_hash_ignores_scheduling_but_not_what_is_measured` | zöld |
| 6. pont: költségtábla-kötés; más tábla más vágást ad, de ugyanazt az `ids`-t | `test_task_view_refuses_a_cost_table_…`, `test_a_different_cost_table_changes_the_cut_…` | zöld |
| K12 egyszer írható rekord, félbeírt rekord nem látszik, tartós I/O-hiba → `LOG_IO` | `test_write_once_…`, `test_k12_…` | zöld |
| 2. pont: claim, heartbeat, lejárat, átvétel | `test_claim_heartbeat_expiry_reclaim` (befecskendezett óra, 0,1 s pontossággal a határon) | zöld |
| 2. pont: a fencelt epoch eredménye, teardownja és heartbeatje sem él fel | `test_a_result_of_a_fenced_epoch_is_never_accepted` | zöld |
| 4. pont: teardown nélkül nincs elfogadás; hibás teardown esetén újra READY | `test_a_result_is_accepted_only_after_a_clean_teardown` | zöld |
| Korlátos próbálkozás → FAILED | `test_attempts_are_bounded` | zöld |
| K6 más terv, input, epoch vagy hibát jelző eredmény | `test_k6_…` (4 eset) | zöld |
| K5, K11 idegen, hiányzó, részleges vagy duplikált mutáns, ismeretlen státusz | `test_k5_k11_…` | zöld |
| K1 16 folyamat egyszerre claimel → pontosan 1 nyer | `test_k1_…` | zöld |
| Átvételi verseny: 16 folyamat a lejárt lease-ért → pontosan egy e+1, nincs e+2 | `test_concurrent_reclaims_…` | zöld |
| Stresszteszt: 8 folyamat, véletlen halál az eredmény előtt, a teardown előtt, hibás teardown | `test_stress_…` | minden feladat DONE a legmagasabb epochban; a változatlan verify átmegy |
| Pozitív: seal → verify és judge zöld, `check-seal` sértetlen | `test_seal_passes_…` | zöld |
| K5b hibásan csoportosító adapter → `MUTANT_FOREIGN` a változatlan verifiertől | `test_k5b_…` | zöld |
| K7 végleg FAILED feladat → `SHARD_FAILED`, a verdict piros | `test_k7_…` | zöld |
| Nyitott naplóra nincs seal | `test_the_seal_refuses_an_unfinished_log` | zöld |
| K3 késve érkező azonos eredmény: STALE, nem elfogadott | `test_k3_…` | zöld |
| K4 késve érkező eltérő eredmény (LIVED vs KILLED) → `MEASUREMENT_CONFLICT`, piros | `test_k4_…` | zöld |
| KILLED ↔ TIMED OUT két végrehajtás között: split, nem konfliktus | `test_a_killed_timed_out_split_…` | zöld |
| 3. pont: második seal → `SEALED`; késve érkező konfliktus → `POST_SEAL_CONFLICT`; a seal bájtra azonos; módosított evidencia → `SEAL_INVALID` | `test_point3_…` | zöld |
| 9. pont: az `execute` bemenete a terv, a policy és a terv fájl; az evidencia az eredmény; a független Python cidag épít és ellenőriz | `test_point9_…` | zöld |
| 5. pont: CPU-kvóta a cgroup-útvonal legszűkebb `cpu.max`-ából; túlfoglalás → `CPU_OVERCOMMIT` | `test_point5_…` | zöld |
| Policy-alak, foglalt környezeti nevek | `test_policy_shape_is_checked` | zöld |
| Összevetési osztályok; a konfliktus soha nem menthető | `test_compare_…`, `test_only_differences_with_a_timeout_…` | zöld |
| K14 alak: valódi worker-folyamatok, a pool mutánsonként = B | `test_e2e_…` | zöld; init workerenként egyszer, minden worktree törölve |
| K13 más policy (1 worker, nincs affinitás, más lease): ugyanaz a task set és verdict | `test_k13_…` | zöld |
| K9 nem követett, ignorált vagy módosított fájl; K9b daemon saját munkamenetben | `test_k9_…` (4 eset) | a teardown megtalálja, az epoch eredménye nem fogadható el, a worker karanténba kerül, a feladat újramérve, a végeredmény = B |
| K9c környezet: csak az allowlist; a worker titka nem jut el a feladathoz | `test_k9c_…` | zöld |
| K10 rossz Go-verzió → a változatlan `check-tools` elutasítja, nincs claim, nincs seal | `test_k10_…` | zöld |
| K2 SIGKILL a worker mérése közben → a lease lejár, a feladat újramérve, verdict = B | `test_k2_…` | zöld |
| K8 a koordinátor és minden worker megölve, új futás a naplóból → teljes és helyes | `test_k8_…` | zöld |
| 5. pont: a C út determinisztikusan TIMED OUT-ot ad → split, de a soros újramérés `deterministic` → exit 1; hiba nélkül exit 0 | `test_remeasure_…` | zöld |
| Build-cache korlát | `test_the_build_cache_is_kept_under_its_cap` | zöld |
| Az újramérés fail-closed (kétszer elbukott út → feloldatlan → eltérés) és folytatható (kész egység nem fut újra) | `test_remeasure_is_fail_closed_on_a_dead_path_and_resumable` | zöld |

**Nem tervezett negatív kontroll (valódi futás).** Az első valódi C-futás alatt betelt a 16 GiB-os tmpfs: a korlát nélküli `GOCACHE` töltötte meg, mert a gremlins minden mutánst külön fordít. Ami történt:
- Három feladat `TASK_FAILED` (EDQUOT) lett.
- Az I/O-hibán elhaló workerek három worktree-t hagytak hátra.
- **Seal nem keletkezett**, tehát hamis verdict sem.

Javítások ennek alapján:
- a `write_once` korlátozottan újrapróbál, utána `LOG_IO`;
- a teardown `finally`-ben fut;
- új policy-mező: `gocache_max_mb` (a worker két feladat között `go clean -cache`-t futtat).

A hibás futás naplója az evidenciában van (`c-log-failed-enospc/`).

## 4. Valódi B/C összehasonlítás

### 4.1 Beállítás

- **Terv:** a változatlan `go_shards.py plan` a `0854798` commiton, `--pkgs ./pkg/m5evidence ./pkg/hostsign ./tools/cidag ./pkg/principal`, a repó saját költségtáblájával és keretével. Eredmény: 1354 mutáns, 6 shard, 17 unit, terv-digest `sha256:2a0d5016…dacc2f`.
- **Eszközök:**
  - go1.26.12: a go.dev sha256 ellenőrzése után, felhasználói könyvtárba;
  - gremlins v0.6.0: `go install`, sum.golang.org;
  - mindkettőt a változatlan `check-tools` fogadta el (`mutation-go`).
- **Gép:** 12 CPU, cgroup-korlát nélkül (`cpu_quota` = 12), kb. 6–7 GB szabad memória. Az ideiglenes könyvtár RAM-alapú tmpfs.
- **B** (statikus shardok): `go_shards.py run` shardonként, saját worktree-ben, 4 párhuzamos shard, egyenként 2 gremlins-worker.
  - Megjegyzés: a 6 shard 4 helyre `xargs -P4`-gyel érkezik. Ez helyben maga is egy húzásos sor, a CI mátrixánál kedvezőbb sorrenddel.
  - B1: egy közös `GOCACHE`. B2: shardonként saját, utána törölt `GOCACHE`.
- **C** (pool): `scripts/pool_policy.json`: 4 worker × 2 gremlins-worker = 8 ≤ 12, lease 120 s, heartbeat 15 s, `gocache_max_mb` 1024.
- **Sorrend:** B1, C, B2, felváltva.

### 4.2 Mutánsszintű eredmény

| Összevetés | Azonos | KILLED ↔ TIMED OUT | Konfliktus |
|---|---|---|---|
| **B2 vs C** | **1354 / 1354** | **0** | **0** |
| B1 vs B2 | 1321 | 29 | 4 (TIMED OUT ↔ LIVED) |
| B1 vs C | 1321 | 29 | 4 (TIMED OUT ↔ LIVED) |

- **A pool (C) a B2-vel mutánsra azonos.** A seal: verify OK, judge mind a 4 package-re zöld. Számok: `m5evidence` killed 861, lived 73, not covered 84 (efficacy 92,18%); `hostsign` killed 286, lived 7, not covered 11 (97,61%); `principal` 7/7, `cidag` 25/25.
- Ugyanez a változatlan `go_shards verify` + `judge` a B2-riportokon: ugyanezek a számok.
- A seal sértetlen (`check-seal`), 0 STALE, 0 konfliktus, 0 sérült rekord, minden feladat 1 próbálkozással. A CI-gyökeret a Go `tools/cidag` számolta: `sha256:485053c4…751096`.
- 0 audit-esemény.
- **A B1 a kilógó.** Mind a 33 eltérése TIMED OUT a B1 oldalán (19 a `hostsign/policy.go`-ban, 13 az `m5evidence` két fájljában, 1 a `record.go`-ban), ott, ahol a B2 és a C KILLED-et vagy LIVED-et mért. A B1 alatt a közös `GOCACHE` korlát nélkül nőtt a RAM-alapú tmpfs-en, ami a C-futás közben be is telt. Ez a valószínű ok: memórianyomás és lassulás.
- **Ebből lett a mérés legfontosabb megfigyelése.** A B1 négy LIVED mutánst TIMED OUT-ként mért. Mivel a gate a TIMED OUT-ot észlelésnek számolja, a B1 efficacy-je **magasabb** lett: `hostsign` 97,95%, `m5evidence` 92,51%. Egy túlterhelt referenciafutás tehát túlélő mutánsokat észleltnek mutathat. Ezért a TIMED OUT ↔ LIVED eltérés konfliktus, nem zaj, és csak a soros újramérés oldhatja fel (5. jóváhagyási pont).

### 4.3 Soros újramérés (B1 vs C)

**Eredmény: 33 mutáns, 0 determinisztikus különbség, 0 feloldatlan (`remeasure` exit 0).** A B1 vs C mind a 33 eltérését tartalmazó 3 egységet újramértük (`delete_verify.go`, `write_resolution_verify.go`, a teljes `pkg/hostsign`). Mindkét úton (B: shard-job környezet, C: pool-feladat környezet) egy-egy gremlins-worker futott, egymás mellett, alacsony terhelésen.

| Csomag | B1 (terhelt) | B2 és C (eredeti) | Soros B | Soros C | Mutáns |
|---|---|---|---|---|---|
| `hostsign` | TIMED OUT | KILLED | KILLED | KILLED | 19 |
| `hostsign` | TIMED OUT | LIVED | LIVED | LIVED | 1 |
| `m5evidence` | TIMED OUT | KILLED | KILLED | KILLED | 10 |
| `m5evidence` | TIMED OUT | LIVED | LIVED | LIVED | 3 |

- **A soros B és a soros C mind a 33 mutánson egyezik, és mindkettő a B2/C eredeti verdiktjét adja.** A B1 33 TIMED OUT-ja tehát a terhelésből jött, nem a végrehajtási útból. A pool és a statikus shard között nincs determinisztikus különbség.
- **A 4 konfliktusos mutáns soros méréssel LIVED.** A B1 TIMED OUT-ja tehát valóban túlélő mutánsokat rejtett el. A helyes efficacy a B2/C-é (`hostsign` 97,61%, `m5evidence` 92,18%), nem a B1 magasabb értéke.
- Futásidő: 1029 s (`times.log`, `remeasure2`). A `delete_verify.go` eredményét a megszakított második kísérletből vette át a folytatás (`units/`).

**Az első két újramérési kísérlet nem adott eredményt, és ez a saját hibám volt.** A két út ugyanabban a folyamatban, két szálon futott. Amikor az egyik út végzett, a takarítása (I9) a másik út még futó folyamatait hátramaradt folyamatnak látta, és SIGKILL-lel leállította (`remeasure-first-attempt.log`: `exec-unit exit -9`). Javítás:
- mindkét út saját folyamatban fut (`measure-path`), így a takarítás csak a saját folyamatfáját látja;
- a kétszer elbukott út feloldatlan, ami eltérésnek számít (fail-closed);
- a kész egységek megmaradnak, és újraindításkor nem futnak újra.

A harmadik kísérletben a `write_resolution_verify.go` első próbálkozása mindkét úton kilépett (exit 1). Ok: az általam leállított második kísérlet ugyanilyen nevű próbálkozás-könyvtárai bent maradtak. A második próbálkozás tisztán lefutott. Mivel a kimenetet a kód akkor eldobta, ezt a könyvtárakból következtettem ki. Azóta minden út kimenete naplófájlba megy.

Maga a pool ebben nem érintett: egy worker egyszerre egy feladatot futtat.

### 4.4 Költségek (helyi, tájékoztató; nem P3-eredmény)

| | B1 | B2 | C |
|---|---|---|---|
| Falióra | 1511 s | 1433 s | 1407 s |
| Leghosszabb shard / feladat | 1267 s | 1193 s | 1288 s (`delete_verify.go`) |
| Mérési idő összesen (unitok) | 5287 s | 4976 s | 5544 s (ebből dry run 293 s) |
| Eszköz-init | 6 × (shardonként) | 6 × | 4 × 0,7 s (workerenként egyszer) |
| Worktree és indítás, takarítás | — | — | 9 s + 6 s összesen (17 feladat) |
| Worker-kihasználtság | — | — | 98,2–99,9%, üresjárat 1–25 s workerenként |

- **A C falióra az alsó korlát közelében van.** `L(4) = max(ΣC/4, c_max) = max(5544/4, 1288) = 1386 s`, a mért 1407 s ennek 101,5%-a. A leghosszabb feladatot (`delete_verify.go`) a pool elsőként vette fel.
- **A C mérési ideje +5% a B1-hez és +11% a B2-höz képest.** A két B-futás egymás között is 6%-kal tér el, ezért ezt nem tekintjük sem gyorsulásnak, sem lassulásnak. Lehetséges okok (nem bizonyítottak):
  - a C végig 8 gremlins-workert tartott terhelés alatt, míg a B a végén kevesebbet;
  - a négy cache-ürítés.
- A helyi B maga is húzásos sor (`xargs -P4`), és a helyi init a CI 403 s-os setupjának csak töredéke. Ezért a falióra-összevetés itt nem méri azt, amit a P3 fog: a CI mátrix szétszórt indulását és a jobonkénti setupot.

## 5. A jóváhagyás kötelező pontjai a P1A-ban

| # | Hogyan teljesül | Evidencia |
|---|---|---|
| 1 | A P0 3.4 javítva (Graham-korlát, a telítődés nem bizonyít), P3: W ∈ {4, 8, 12, 14} | P0 3.4, 7.2 |
| 2 | Lease-átmenet: rekordok + fold, fencing a legmagasabb epochra; versenytesztek (claim, átvétel, stressz) és befecskendezett órás átmenetek | 3. pont |
| 3 | Egyszer írható seal, írásvédett evidencia, `check-seal`, `POST_SEAL_*` audit | `test_point3_…`; valódi: `check-seal` OK, 0 audit-esemény |
| 4 | DONE csak eredmény + sikeres teardown rekorddal | `test_a_result_is_accepted_only_after_a_clean_teardown`, K9 |
| 5 | `cpu_quota` (affinitás + cgroup), `CPU_OVERCOMMIT`; soros újramérés mindkét úton; a TIMED OUT ↔ LIVED eltérés nem zaj | `test_point5_…`, `test_remeasure_…`, 4.2–4.3 |
| 6 | `COSTS_STALE`; a terv költségtábla-kötése; más tábla más vágást ad, de ugyanazt az `ids`-t | 3. pont |
| 7 | A companion YAML-ok elkészültek, nincs új objektumregiszter (a P1A objektummodellt nem érint) | 2. pont |
| 8 | A P1A-ban tesztkiválasztás nincs; P1B-szabály a P0 P1B.4-ben; a nightly változatlan | P0 8.2 |
| 9 | `cidag_evidence`: az `execute` bemenete a terv, a terv fájl és a policy; az eredménye a riporthalmaz | `test_point9_…`; valódi CI-gyökér a sealben |

## 6. Ismert korlátok és nyitott kérdések

- **Egy gép, egy sorozat.** Konfigurációnként egy C és két B futott, nem a P3-ban előírt három sorozat. Ez ekvivalencia-bizonyíték, nem teljesítményállítás.
- **A B/B zajszint ezen a gépen nem stabil:** a B1 terhelés alatt 33 eltérést adott, a B2 vs C nullát. A P3-ban a futtatókörnyezet memóriáját és cache-ét is rögzíteni kell.
- **A `GOCACHE` megosztása** (D7) a cache-korláttal együtt is ad munkát: workerenként egy ürítés 1,1–1,8 GB-nál. A korlát értéke policy-kérdés.
- **Koordináció csak helyben** (D4). GitHub-runnerek közötti koordináció külön döntés a P3 előtt.
- **A worker hitelessége** a P0 6.4 szerint nem bizonyított.

## 7. Evidencia

`docs/research/cir-01/p1a-evidence/` (SHA256SUMS-szal):
- **Bemenetek:** `plan.json`, `tasks.json`, `policy.json`.
- **C futás:** `c-log/`, a teljes pool-napló: claim, heartbeat, eredmény, takarítás, worker-init, `seal.json`, `evidence/` (6 shardriport és cidag-bundle).
- **B futások:** `b1/`, `b2/` (shardriportok és naplók), `verify-b.log` (a változatlan verify + judge a B-riportokon).
- **Összevetés:** `cmp-*.json`, `re-*.json`, `remeasure.log`.
- **Időzítés:** `times.log`, `disk.log`, `times-first-attempt.log`.
- **A hibás első futás:** `c-log-failed-enospc/`.
- **Mérőeszköz-ellenőrzés (8. pont):** `toolcheck/`:
  - a go-mutants futásainak kimenete; a sikeres futáshoz a JSON-riport és a mutánsonkénti kivonat (a 92 MB-os teljes futási riport sha256-ja a kivonatban);
  - az összevetés (`compare.txt`, `toolcheck_compare.py`);
  - az eszközök verziója és modul-hash-e, a Forms végrehajtójának hash-e és a Forms commit.
- **Összesítés:** `summary.json`, a `docs/research/cir-01/p1a_summary.py` kimenete. A szkript csak olvas, determinisztikus.

Ellenőrzés: `python3 scripts/mutation_pool.py check-seal --plan docs/research/cir-01/p1a-evidence/plan.json --log docs/research/cir-01/p1a-evidence/c-log`.

## 8. Mérőeszköz: a Forms mérése és a Relay-specifikus ellenőrzés

**Alap: a Forms mérése** (`cic-primitive-forms` `docs/FAST-FULL.md`, a `3656153` commiton; P0 0.2). Ezt az eszközök tulajdonságaira elfogadjuk, és nem mérjük újra:
- a go-mutants gyors, mert a tesztbinárist egyszer építi;
- a go-mutesting operandusszintű mutációit a go-mutants nem végzi el;
- a két eszköz túlélői csak részben fedik egymást;
- a klasszikus eszköz referenciaként marad.

A Relay-ben azt ellenőriztük, amit a Forms nem tudhatott: illeszkedik-e a go-mutants a Relay tesztjeihez, és mit mér ugyanazon a kódon, mint a gremlins.

**Eszközök** a Forms pinje szerint, ellenőrzött telepítéssel (`toolcheck/tools.txt`):
- go-mutants: `github.com/P4suta/go-mutants` `v0.0.0-20261021125843-e9c9682eed15`;
- go-mutesting: `avito-tech` `v0.0.0-20261002081621-9ce5f731e321`, a go1.27.2 fordítja.

A Relay tesztjei a Relay pinjével (go1.26.12) futottak. A 4 mutált package ugyanaz, mint a P1A-ban.

### 8.1 Két illesztés a Relay tesztjeiben (csak a kutatási forkban)

| Akadály | Ok | Javítás (commit) | Kontroll |
|---|---|---|---|
| `GOM4013`: az instrumentált snapshot mutáns nélkül sem megy át | A go-mutants a modul gyökerébe `gomutants_rt` runtime-csomagot ír, és minden mutált package importálja. A `pkg/hostsign` `TestAC_SS07_ProviderProfileDoesNotImportCore` tesztje ezt tiltott függőségnek látja. | `573c7ac`: a teszt csak a fenntartott nevű, a seamen át érkező, csak stdlib-függésű runtime-ot menti fel | átmegy: a seamen át, csak stdlib-függéssel; bukik: ha csak az `ociprofile` importálja; bukik: ha a seamen át érkezik, de modulbelső függése van |
| `GOM7531` / `GOM7602`: a lefedettség-alapú tesztválasztás kikapcsol (mutánsonként kb. 20 s, a teljes futás kb. 4 óra) | A `pkg/realizationrel` `TestMain`-je a futás után ellenőrzi a refusal kódok elérését. `-test.list` esetén nem fut teszt, így a listázás exit 1-gyel bukik. | `d7534ce`: a guard `-test.list` esetén is kimarad, ahogy `-test.run` esetén eddig is | a teljes futás zöld; `-test.list` rc 0; egy elérhetetlen kód (`CONTROL_UNREACHED`) továbbra is bebuktatja a futást |

A másik 8 `TestMain`-es package-ben a `-test.list` már eddig is működött.

### 8.2 Eredmény: go-mutants a beépített tesztparanccsal

A beállítás: `--profile all`, `--jobs 8`, `--cache off`, tesztparancs `go test ./...` lefedettség-alapú választással, a `d7534ce` commiton (`toolcheck/gomutants-builtin.out`).
- Egy futás: **2993 s**.
- 6321 jelölt, 382 kihagyás, **6101 mutáns**, 0 elutasítás.
- Lefedettség: 73 tesztbináris 2364 tesztje, **5679 lefedett, 422 nem lefedett** mutáns.
- Eredmény: 4782 killed, 10 timeout, 1309 survived (ebből 422 nem lefedett).

Mindkét eszköznél efficacy = (killed + timeout) / (killed + timeout + túlélő). A nem lefedett mutáns egyik eszköznél sem számít túlélőnek (`toolcheck/compare.txt`, `docs/research/cir-01/toolcheck_compare.py`).

| Package | gremlins: mutáns | LIVED | nem lefedett | efficacy | go-mutants: mutáns | túlélő | nem lefedett | efficacy |
|---|---|---|---|---|---|---|---|---|
| `pkg/hostsign` | 304 | 7 | 11 | 97,61% | 1504 | 99 | 34 | 93,27% |
| `pkg/m5evidence` | 1018 | 73 | 84 | 92,18% | 4454 | 784 | 388 | **80,72%** |
| `pkg/principal` | 7 | 0 | 0 | 100% | 25 | 1 | 0 | 96,00% |
| `tools/cidag` | 25 | 0 | 0 | 100% | 118 | 3 | 0 | 97,46% |

**Soronkénti átfedés:**
- **A gremlins 58 LIVED sorából 53-on a go-mutants is talál túlélőt.** A maradék 5 soron a go-mutants minden mutánsát megölték.
- **A go-mutants 602 túlélő sorából:**
  - 279 sort a gremlins egyáltalán nem mutál;
  - 244 soron a gremlins minden mutánsát megölték, a go-mutants mégis talált túlélőt.

**Túlélők mutátorcsaládonként** (go-mutants):

| Család | Túlélő |
|---|---|
| `branch-replacement` | 316 |
| `return-replacement` | 276 |
| `boolean-connective` | 207 |
| `neutral-value` | 137 |
| `error-swallowing` | 135 |

Ezek többségét a gremlins 5 operátortípusa nem állítja elő.

**Mit jelent ez, és mit nem:**
- **Ugyanazon a kódon a gremlins zöld képet ad, a go-mutants nem.** A `pkg/m5evidence` a gremlinsszel 92,18%, a go-mutantsszal 80,72%; a Relay 90%-os küszöbét ezzel nem érné el. A gremlins túlélőit a go-mutants nagyrészt (53/58 sor) maga is megtalálja, és ezen felül sokkal többet.
- **A túlélőket nem vizsgáltuk egyenként.** Lehetnek köztük ekvivalens mutánsok, ezért a 80,72% a gyengeség felső becslése, nem pontos érték.
- **A go-mutants a teljes modul tesztjeivel mér**, nem csak a package sajátjaival, mint a gremlins. A megölt mutánsok első ölője a `m5evidence`-ben 3274-ből 795 esetben a saját package, a `hostsign`-ban 1369-ből 687-ben. A go-mutants így megenged olyan ölést is, amit a gremlins nem lát, a túlélőszám tehát nem a szigorúbb mérés miatt nagyobb.
- **Idő (egy gép, egy futás, tájékoztató):**

  | Eszköz | Mutáns | Falióra | Mutánsonként | Párhuzamosság |
  |---|---|---|---|---|
  | go-mutants | 6101 | 2993 s | 0,49 s | 8 job |
  | gremlins (C futás) | 1354 | 1407 s | 1,04 s | 8 worker |

  Ez nem P3-eredmény.
- **A go-mutesting helyi futása nem készült**: a tulajdonságait a Forms mérése adja.

**Következtetés a D11-hez:**
- A Relay mai mutációs kapuja (gremlins) a vizsgált kódon jelentősen gyengébb mérést ad, mint a Forms eszköze.
- A go-mutants két kis tesztillesztéssel a Relay-ben is a gyors, lefedettség-alapú módban fut.
- Az eszközváltás és a két illesztés upstreambe vitele tulajdonosi döntés (HOLD).

## 9. Objektumszintű mérés dinamikus veremmel GitHub-runnereken (D4 + D5)

**Döntés:** D4 (a GitHub-runnerek közös verme a fork git refjein) és D5 (a go-mutants könyvtári API-jára épülő végrehajtó) engedélyezve. A fájlalapú statikus shardolás helyett:

- **A végrehajtó (`tools/objmutexec`):** workerenként egyetlen go-mutants munkamenet. Az instrumentált fa minden mutánst tartalmaz, a tesztbinárisok egyszer fordulnak, utána bármely mutánshalmaz újrafordítás nélkül mérhető. A mutálás, a fordítás és a futtatás a go-mutantsé.
  - A végrehajtó csak azt dönti el, mit futtat: NOT VIABLE és NOT COVERED futtatás nélkül; a lefedő tesztek csomagonként, amíg egy meg nem öli.
  - A túlélőt a saját és a lefedő csomagok **teljes** binárisa is ellenőrzi.
  - A timeout `max(10 s, 5 × a leglassabb kontrollfutás)`, a go-mutants saját szabálya.
- **A verem (`scripts/object_queue.py`):** a P1A pool naplója, foldja, claimje, fencingje, eredményellenőrzése és heartbeatje **változatlanul**, git refeken (`refs/objq/<run>/…`).
  - Egy rekord create-only push. A forkon mérve 6 párhuzamos létrehozásból pontosan 1 nyert.
  - A feladat egész objektum (`object-id/1`); a drága objektum forrássorrendben részekre bomlik, az eredmény az objektumé marad.
  - A lezárás elutasít, ha nem minden feladat DONE, vagy ha nem minden katalógusbeli mutánsnak van pontosan egy eredménye.

### 9.1 Helyi kontroll a CLI-vel szemben

`pkg/principal` + `pkg/hostsign`, 1529 mutáns, két worker, egy helyi bare remote:

- 1526 mutáns egyezik a CLI teljes futásával.
- 3 eltérés volt, mind CLI KILLED / verem LIVED, mind a teljes `hostsign` bináris ölte meg, nem nevesített teszt:
  - kettőt a teljes binárisos megerősítés óta a verem is megöl, ahogy a CLI egyenkénti újrafuttatása;
  - egy (`policy.go:237`) a CLI egyenkénti újrafuttatásában is túlél: a teljes futásbeli ölése nem ismételhető meg.

Evidencia: `p1a-evidence/objqueue/`.

### 9.2 Első GitHub-futás (run 51191619388, 16 worker, 98 feladat)

- **Indulás workerenként:** előkészítés 77 s, lefedettségi kör 62 s, kontrollfutások 44 s.
- **97 feladat** első próbálkozásra (epoch 1) kész kb. 7 perc mérés alatt.
- **A `parseLedger`** (egyetlen objektum, 673 mutáns) egy workert 16,6 percig foglalt, a többi 15 tétlenül várt. A tervbecslés rá 1488 s volt.
- **A futást leállították.** A lezárás helyesen elutasította (`NOT_DONE: 1 RUNNING`), a napló artifact lett, a 370 ref törlődött.
- **A második kör erre épül:**
  - a lefedettségi térképet egy worker számolja, a többi a `PreparedDigest` egyezése esetén átveszi (a go-mutants kulcsa a bizonyíték újrahasznosítására);
  - a drága objektum részekre bomlik;
  - kiürült veremnél 2 tartalék marad, a többi kilép;
  - a költségtábla az első kör mért idejéből készül.

### 9.2a A második–negyedik GitHub-kör (150 feladat, 6102 mutáns)

| Kör (run) | Commit | Dolgozó worker | `PreparedDigest` | Mérés | Falióra | Lezárás |
|---|---|---|---|---|---|---|
| 2. (51195607989) | `12aaa60` | 16 | 7 | 8,2 perc | 11 perc | elfogadva, mind epoch 1 |
| 3. (51198024393) | `e4125af` | 14 | 1 | 9,4 perc | 12 perc | elfogadva, mind epoch 1 |
| 4. (51200959221) | `e972017` | 16 | 1 | 7,3 perc | 10,5 perc | elfogadva, mind epoch 1 |
| 5. (51331443312, PR-forgalom nélkül) | `69e1bfc` | 16 | 1 | 8,5 perc | 12,5 perc | elfogadva, mind epoch 1 |
| 6. (51361824688) | `f83c8f4` | 15 (w8 kiesett) | 1 | 8,9 perc | 12,8 perc | elfogadva, mind epoch 1 |
| 7. (51378580444) | `ddcd0a4` | 16 | 1 | 6,9 perc | 10,6 perc | elfogadva, mind epoch 1 |
| 8. (51389853450) | `c34274e` | 16 | 1 | – | 11,5 perc | elfogadva, mind epoch 1; kutatási referencia-baseline |

- **Egyezés a CLI-vel a teljes katalóguson:** a változatlan package-ek (`hostsign`, `principal`, `cidag`) számai pontosan egyeznek a CLI 8 shardos GitHub-futásáéval. Az `m5evidence` 80,72%-ról 91,31%-ra nőtt (nyers, ekvivalens-kizárás nélkül), az ágensek tesztjeiből.
- **Megismételhetőség:** a 2. és a 4. kör mutánsonként azonos. A 3. egy mutánsban tér el, az 5. háromban:
  - **két TIMED OUT a LIVED helyett** (`evidence.go:167`, `:455`). Mindkettő ugyanazon a lassú runneren (w1) futott, és a mérési idejük a korlát közelében van: 30–49 s helyett 57 s.
  - **`hostsign/policy.go:237` (`41bac253`) egyszer KILLED, máskor LIVED.** Ugyanez a mutáns a helyi CLI-összevetésben is így viselkedett (9.1): egy teszt csak időnként öli meg. Ez instabil teszt, nem mérési hiba; a kapuban ekvivalens-listára vagy célzott tesztre van szükség.
- **A 6. kör az 5 új teszt (`f83c8f4`) próbája:** mind az 5 mutánsukat megölte a go-mutants alatt is (`042e6c73`, `258ea896`, `a942f9a9`, `c58198c0`, `fdce2316`). Egy hatodikat is: a `delete_verify.go:716` `return-nil` mutánsa (`fec9a19d`) eddig NOT COVERED volt, most KILLED.
  - Az 5. kör 3 eltérése visszafordult: a két TIMED OUT LIVED lett, a `hostsign/policy.go:237` pedig ismét LIVED. Ez megerősíti, hogy időkorlátról és instabil tesztről van szó.
  - **A w8 kiesésének oka most látszott először** (a `4655a77` diagnosztikája): az előkészítés instrumentált ellenőrzése a modul összes tesztjét futtatja, és a `core/nexus/operator` `TestPollingWatcher_StateDiff_Create` 200 ms-os határideje egy terhelt runneren elbukott. A teszt nem tartozik a mért package-ekhez. Valószínűleg a 3. kör w2-je is ez volt.
  - Javítás: `7c8d8e0`, az `objmutexec` egyszer újra előkészít. A teszt determinisztikussá tétele upstream javaslat (HOLD).
- **A 7. kör a túlélő-átnézés tesztjeinek próbája (`ddcd0a4`):**
  - **Túlélők:** 480 helyett 282. Mind a 199, helyben előre megmért mutáns KILLED lett, és 47 NOT COVERED mutáns is KILLED lett.
  - **Efficacy** (KILLED / (KILLED + LIVED)): 91,99% → **95,33%**. Package-enként a túlélők: `m5evidence` 376 → 263, `hostsign` 100 → 17, `cidag` 3 → 1.
  - **A 282 túlélőből 280 ekvivalensként van besorolva**, 2 nyitott:
    - `facts.go:138` (`4d95219f90`): egy nem lezárt, NOT_EFFECTED update öli meg;
    - `hostsign/engine.go:533` (`5b5d91ce`): eddig NOT COVERED volt, az új tesztek lefedik, de nem ölik meg.
  - Egyik worker sem kellett újrapróbálásra (`prepare_retried`); a kör minden jobja zöld.
- **A 8. kör a kutatási referencia-baseline (`c34274e`, elfogadva 2026-12-23, `p1a-evidence/objqueue/round8/README.md`):**
  - Mind a 7 elfogadási feltétel teljesül. A 6 újonnan tesztelt mutáns KILLED, regresszió nincs.
  - A 7 TIMED OUT mindkét kísérlete megvan (38,5 s, majd 77 s).
  - Az expect-lista 337 bejegyzése STALE; nincs automatikus átkötés.
  - Efficacy (nyers): 95,34%.
- **Az 5. kör nem lett gyorsabb a PR-forgalom nélkül sem:**
  - a runnerek sebessége körönként szór (a mérés 7,3–9,4 perc);
  - a workerek a diff-mód óta a plan után indulnak, ez kb. 35 s.
- **7 digest a 2. körben:** a checkoutban keletkező `__pycache__` miatt a futások fája eltért; a térképet a verem helyesen nem vette át más digest alól. Javítás: `PYTHONDONTWRITEBYTECODE`; azóta 1 digest, egy worker számol, a többi átveszi.
- **3. kör, w2:** az instrumentált ellenőrzés elbukott az előkészítésnél (feladatot nem vitt el). A go-mutants hibaüzenete csak a kimenet első sorát tartja meg, ezért az ok nem azonosítható; az `objmutexec` azóta kiírja a bukott tesztek sorait. A worker kiesése azóta nem színezi pirosra a futást: a döntés a lezárásé.
- **Későn induló workerek:** a fiók egyidejű job-kerete osztozik a PR-ellenőrzésekkel. Azóta a worker előkészítés előtt kilép, ha nincs claimelhető feladat és szabad tartalékhely.
- **A `cir01-gomutants` workflow (a CLI 8 fix shardos referenciája) törölve:** a szerepét (GitHubon mért referencia, költségtábla) betöltötte; az evidenciája a `p1a-evidence/` alatt marad.

### 9.3 Megállapítás: a `parseLedger` mérete és a túlélők helye

| Objektum | Mutáns |
|---|---|
| `m5evidence.parseLedger` | **673** |
| `hostsign.Engine.handle` | 289 |
| `hostsign.Policy.Validate` | 256 |
| `m5evidence.run.stepDeleteLedger` | 189 |

- **Méret:** a `parseLedger` egyetlen, 318 soros függvény (`ledger.go` 69–386.). A következő objektumnál 2,3-szor több mutánst ad.
- **Ár:** a ledger tesztjei a legdrágábbak, kb. 10 s mutánsonként egy jobon, a többi objektumnál 1–3 s.
- **A túlélők régiónként** (`objinventory -regions`, `object_mutation.py regions`; a ledger-ágens package-szintű futása a mostani tesztekkel; részletek: `p1a-evidence/objqueue/regions-parseLedger.md`):
  - 673 mutáns: 556 megölt, 117 túlélő.
  - **102 túlélő `return-empty-slice`.** A függvény `(entries, heads, refusal)` hármast ad vissza, és minden elutasító ág `return nil, nil, refusal`. A `nil` szelet üresre cserélése nem figyelhető meg, mert a hívók elutasításnál eldobják a szeleteket.
  - **A maradék 15 túlélő egyenletesen oszlik el:** `case` ágonként legfeljebb 4 (`RESERVED` 3, `BOUND` 2, `ADOPTED` 1, `COMPLETED/UNCERTAIN/REQUESTED` 2, `REFUSED` 1, `RELEASED` 4, `RESOLVED` 1), a bejegyzésellenőrzésekben 0–1.

**Következtetés:**
- **Nincs gyenge ág.** A tesztek bejegyzéstípusonként hasonlóan erősek; az ágakra bontás önmagában nem javítaná a mérést.
- **A túlélők túlnyomó részét a visszatérési alak adja, nem a tesztek hiánya.** Egy olyan alak, amelyben elutasításnál nincs visszaadott szelet (például `(ledger, *refusal)`), 102 ekvivalens mutánst szüntetne meg.
- **Ez éles kódmódosítás egy biztonságkritikus ellenőrzőben**, ezért nem ebben a forkban történik. A gazdának szóló javaslat, a fenti számokkal (HOLD).
- **Az ekvivalens-lista** (`[[mutation.expect]]`) nincs felvéve. A 117 tétel egyenkénti átnézése nyitott.

### 9.4 Diff-mód (prototípus): objektumok a diffből, a `mutation-pr` mellett

**Felépítés:**
- **`scripts/object_diff.py`** a `mutation_plan.py` kiválasztását szűkíti, a szabályait változatlanul hagyja (változott fájlok, eszkaláció, a tesztváltozás package-e):
  - egy függvényen belüli változás csak azt az objektumot jelöli ki;
  - egy változott tesztfüggvény a munkamenet lefedettségi térképe alapján azokat az objektumokat jelöli ki, amelyeket a saját package-ében lefed;
  - a teljes package-re visszalép:
    - testdata vagy törölt fájl esetén;
    - ha egy tesztsegéd változott;
    - ha egy függvény eltűnt;
    - ha egy függvényen kívüli sor módosult vagy törlődött (az import és a sima komment kivétel, a `//go:` direktíva nem).

    Tiszta hozzáadás (új fájl, új deklaráció, új mező) nem lép vissza.
- **A plan job** egyszer számolja a térképet, és megosztja; a workerek átveszik. A workerek száma a becsült időből adódik.

**Offline, valódi upstream commitokon** (go-mutants mindkét oldalon, csak a kiválasztás finomsága különbözik):

| Commit | Package | Package-mód | Objektum-mód | Arány |
|---|---|---|---|---|
| 949818f | `pkg/controlledwrite` | 1369 | 771 (20 objektum) | 56% |
| 6168dbd | `pkg/approvalledger` | 1589 | 1290 (35 objektum) | 81% |
| 1ff1155 | `pkg/o1verify` | 3256 | 222 (6 objektum) | 7% |
| e99eb60 | `cmd/relay` | 7521 | 1 | ~0% |
| 6428db5 | `cmd/relay` | 7521 | 3761 (130 objektum) | 50% |
| 2494a2d | 3 package | – | – | a commit saját tesztjei pirosak, egyik mód sem mér |

- **6428db5:** egy tesztsegéd változott (`0a252a9` óta a segédre név szerint, tranzitívan hivatkozó 166 tesztfüggvényt jelenti, nem a teljes package-et). Előtte ez 7521 mutáns lett volna.

- **Az utolsó 7 upstream Go-commit mindegyike tesztet is változtatott.** A „tesztváltozás esetén a teljes package” szabály ezért semmit nem nyerne; a nyereség a tesztfüggvény-szintű vetítésből jön.
- **`e99eb60`:** a változott e2e teszt `CIC_ORACLE_MODULE` nélkül kihagyja magát, így a mérési környezetben semmit nem fed le, a `mutation-pr` package-módjában sem. A diff-mód ezt kiírja (`tests_covering_nothing`, „NOT MEASURABLE HERE”), nem nyeli el.

**GitHub-összevetés ugyanazon a valódi változáson** (demo PR #3: az upstream `1ff1155` visszajátszva, azonos patch-id):

| | `mutation-pr` (gremlins, package) | `cir01-objqueue` diff-mód (go-mutants, objektum) |
|---|---|---|
| Mért mutáns | 701 (a teljes `pkg/o1verify`, gremlins-katalógus) | 222 a 3256-ból (7 objektum, 6 feladat) |
| Eredmény | efficacy 94,39% | efficacy 93,07%, mind epoch 1 |
| Falióra | 10,7 perc | 7,6 perc |
| Runner-idő | kb. 9,2 perc (egy gremlins-shard 8 perc) | kb. 6,9 perc (plan 3,6 + 1 worker 3,0 + finalize) |

- **A diff-módban a fix költség dominál.** A plan előkészítése és a térkép kb. 2,5 perc, a worker előkészítése 84 s; maga a mérés kb. 1,5 perc. A package-módú go-mutants ugyanerre 3256 mutánst mérne.
- **A két efficacy nem vethető össze közvetlenül:** más eszköz, más mutánshalmaz.

**A plan maga mér, ha egy worker elég** (`7491195`; demo PR #3, run 51318154688):

| | plan + 1 worker | a plan maga mér |
|---|---|---|
| Falióra | 7,6 perc | 5,0 perc |
| Runner-idő | kb. 6,9 perc | kb. 4,6 perc |
| Eredmény | 188 / 14 / 20 | 188 / 14 / 20 (azonos), mind epoch 1 |

A mérés maga 48,6 s volt; a többi előkészítés (57 s), lefedettségi térkép (56 s) és kontrollfutás (24 s).

**Mellékhatás a leállító lépésen:**
- **Mi történt:** a demo ágak újraírása két PR-eseményt indított ugyanarra a commitra. Az első esemény `mutation-pr`-jét a saját `concurrency` csoportja leállította. A `completeness` jobja ezért elbukott, és a `!cancelled()` feltétel ott nem lett igaz, így leállította a második esemény összes ellenőrzését.
- **A javítás (`e80e470`):** az akció előbb a saját futását kérdezi meg. Ha ott van leállított job, a bukás a leállítás következménye, és nem állít le semmit.

**Nyitott:**
- **A szelekció helyessége a lefedettségen múlik.** Egy kihagyott vagy hibásan futó teszt itt ugyanúgy láthatatlan, mint a mérésben.
- **Eszközváltás (D11) és upstream-bevezetés:** HOLD.
