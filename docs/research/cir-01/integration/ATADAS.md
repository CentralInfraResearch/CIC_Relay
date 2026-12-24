# CIR-01 integráció — átadás: képességmátrix, architektúra, mérések, nyitott problémák, GO/HOLD

**Rögzített források:**
- **Upstream:** `CentralInfraCore/CIC_Relay` `main` = `c629b2b` (a P0 baseline-ja).
- **Kutatási eredmény:** `375a248`.
- **Feltárás és migrációs mátrix:** `P0-UPSTREAM.md` (`5bbc23c`).
- **Mérési nyers adatok:** `measure/`.

Az integráció öt külön, önállóan visszaállítható draft PR-ban történt. Egyik sincs merge-elve. Branch-védelem, kötelező check, küszöb, baseline és Rust-mutáció nem változott.

## 1. Az integrációs PR-ok

| # | PR | Tartalom | Függés | CI |
|---|---|---|---|---|
| 1 | [#332](https://github.com/CentralInfraCore/CIC_Relay/pull/332) | mutációval igazolt tesztek, go-mutants-kompatibilitási javítások, companionok, `companion_check.py` | — | minden check zöld; mutációs igazolás: [komment](https://github.com/CentralInfraCore/CIC_Relay/pull/332#issuecomment-8026436703) |
| 2 | [#334](https://github.com/CentralInfraCore/CIC_Relay/pull/334) | worker pool, git-ref napló, mérő-workflow | — | a 8 kötelező check zöld; a `pool`/`seal` checkek a mérőfutásokéi (4. és 5.1 pont) |
| 3 | [#333](https://github.com/CentralInfraCore/CIC_Relay/pull/333) | `cancel-siblings` (`workflow_run`, írási token nélküli gate-ek) | — | minden check zöld |
| 4 | [#335](https://github.com/CentralInfraCore/CIC_Relay/pull/335) | go-mutants objektumszintű riport | #332, #334 | minden check zöld; riportfutás: [51550526223](https://github.com/CentralInfraCore/CIC_Relay/actions/runs/51550526223), 18/18 |
| 5 | — | objektumszintű Merkle riport | — | **HOLD**, lásd 5.3 |

Termékoldali inkonzisztenciák külön issue-ként: [#329](https://github.com/CentralInfraCore/CIC_Relay/issues/329), [#330](https://github.com/CentralInfraCore/CIC_Relay/issues/330), [#331](https://github.com/CentralInfraCore/CIC_Relay/issues/331). A `known_discrepancy_test.go` ezekre hivatkozik; a jelenlegi viselkedést rögzíti, nem fogadja el.

## 2. Teljes CI-képességmátrix (a P0 mátrix végállapota)

Jelölés: **M** megvolt; **I** integrálva (draft PR); **D** döntést igényel; **N** nem integrálandó; **H** HOLD.

| # | Képesség | Végállapot | Hol | Megjegyzés |
|---|---|---|---|---|
| 1–6 | diff-terv, adaptív sharding, teljesség, pinek, ratchet, nightly | **M** | upstream | változatlan; a pool ezeket hívja |
| 7 | mutációval igazolt tesztek | **I** | #332 | `m5evidence` 92,16% → 97,90%, `hostsign` 97,61% → 98,98%, 0 elveszett detektálás |
| 8 | go-mutants-kompatibilitási tesztjavítások | **I** | #332 | normál futásban változatlan |
| 9 | companionok | **I** | #332 | 82/82 parse-olható és sémavalid; 0 elveszett kézi mező |
| 10 | companion séma- és objektummegfeleltetés | **I** (ellenőrzés) | #332 | `companion_check.py`, a `go.meta.gen.py`-t és a sémát használja; repószintű riport: 312 hiányzó, 31 hiányos, 4 sémainvalid, 8 nem parse-olható |
| 11 | 3 termékoldali inkonzisztencia | **D** | #329–#331 | tulajdonosi döntés |
| 12 | worker pool, lease, fencing, seal | **I** (mérés) | #334 | a Gremlins-kapu helyett nem; lásd 4. és 5.1 |
| 13 | git-ref sor | **I** | #334 | `pool_gitref.py`; egyetlen implementáció a poolhoz és a go-mutants sorhoz |
| 14 | egyszeri init workerenként | **I** | #334, #335 | — |
| 15 | lefedettségi térkép megosztása | **I** | #335 | csak go-mutants |
| 16 | fordított bináris újrahasználata | **H** | — | nincs mérés a biztonságára |
| 17 | `cancel-siblings` | **I** | #333 | `workflow_run`, gate-ek írási token nélkül |
| 18 | közös setup-actionök | **D** | — | lásd 5.4 |
| 19 | go-mutants párhuzamos riport | **I** | #335 | nem kötelező; PR-trigger nélkül |
| 20 | mutáns-lokátor | **H** | — | a P5-tel együtt |
| 21–22 | objektum- és Merkle-kulcsok, szelektív invalidálás | **H** | — | lásd 5.3; D10 HOLD |
| 23 | a 337 expect-besorolás | **N** | — | nem production kivétellista |
| 24–25 | T és S modell, korpusz, kutatási környezet | **N** | — | a CentralInfraResearch alatt marad |
| 26 | objmutexec teszt | **I** | #335 | a riport-workflow-ban, nem a `verify`-ban |

## 3. Előtte–utána architektúra

### 3.1 Előtte (`c629b2b`)

```
PR ──► verify, coverage, python, rust, ffi, manifest, wp4-acceptance, docgate, cross-repo   (párhuzamos, egymástól független)
   └─► mutation-pr: plan (diff → mutation_plan → go_shards plan) ─► N statikus Go-shard (gremlins) + Rust-shardok
                     ─► completeness (quality_gate verify + go_shards verify + gremlins_gate ratchet) ─► gate
nightly: FULL, ha az utolsó sikeres mutation-full más commitot mért (nightly_last_full)
```

- Egy bukott gate a többi futást nem állítja le.
- A shardok előre, költségbecslésből vágódnak; a leghosszabb shard a kritikus út.
- Minden shard külön telepít (setup-go, gremlins `go install`, measurement-reference).

### 3.2 Utána (ha a draft PR-ok merge-elődnek; a production kapu nem változik)

```
PR ──► ugyanazok a gate-ek, ugyanazokkal a nevekkel és küszöbökkel; a python check a #332 companion-ellenőrzésével szigorúbb
   └─► mutation-pr: változatlan (statikus shardok, Gremlins)
   └─► (bukás esetén) cancel-siblings [workflow_run, actions: write csak itt] ─► ugyanazon változás többi gate-futása leáll
push cir01/measure/** ─► mutation-pool-measure: ugyanaz a terv shardokként VAGY poolként (git-ref napló, seal = változatlan verify + judge)
push cir01/go-mutants/** | dispatch ─► go-mutants-report: objektumszintű go-mutants riport (ugyanazon a git-ref naplón)
nightly: változatlan, független FULL
```

- **Egy implementáció:** a git-ref naplóból (`pool_gitref.py`) egy van; a Gremlins-pool és a go-mutants sor is ezt használja.
- **Egy forrás:** a companion YAML marad a szemantikai forrás; a `companion_check.py` a meglévő generátort és sémát hívja, saját modellje nincs.
- **Írási jog:** PR-kód sehol nem kap írási tokent. Írási jog csak:
  - `push` eseményen a mérő- és riport-workflow-kban (`contents: write`, a sor refjeihez);
  - a `workflow_run`-alapú `cancel-siblings`-ben (`actions: write`).

## 4. Mérések

**Beállítás:**
- **Commit:** `75aa12f`. Ez a #334 feje; a Go-kód byte-azonos a `c629b2b`-vel, csak szkriptek és workflow-k változtak.
- **Terv:** FULL (`mutation_plan --all`), 125 egység, 8655 mutáns.
- **Runnerek:** 15 mindkét ágon; a pool runnerenként 1 workert futtat 2 gremlins-workerrel, ami azonos a shard-jobbal.
- **Sorrend:** három sorozat, szekvenciálisan: shards-1, pool-1, shards-2, pool-2, shards-3, pool-3.
- **Zavaró tényező:** a shards-1 alatt a #333–#335 CI-ja is futott, emiatt 422 s volt a sorban állása.
- **Nyers adatok:** `measure/`.

| Mérőszám (medián, 3 futás) | shards | pool | különbség |
|---|---|---|---|
| falióra (run létrehozása → utolsó job vége) | 20,13 perc (18,70–21,78) | 16,40 perc (16,23–18,50) | **−3,7 perc (−18,5%)** |
| kritikus út (plan + leghosszabb mérő job + záró job, várakozás nélkül) | 18,90 perc | 16,08 perc | −2,8 perc (−15%) |
| runner-perc összesen | 145,2 (142,1–146,3) | 185,2 (183,1–191,0) | **+40,0 (+27,5%)** |
| ebből mérő jobok | 143,1 | 182,2 | +39,1 |
| sorban állás (max / összeg) | 18 s / 115 s | 22 s / 141 s | azonos nagyságrend |
| init jobonként (a mérő lépés előtti lépések) | 16,7 s | 16,9 s | azonos |
| a pool worker saját initje (eszközellenőrzés, `go mod download` és `verify`) | — | 0,7 s | — |
| leghosszabb / legrövidebb mérő job | 16,2–19,4 / 5,4–6,4 perc | 13,0–14,9 / 5,7–6,9 perc* | — |
| kihasználtság (a worker task-másodpercei / a mérő lépés hossza) | — | 0,82 átlag (0,74–0,82), min. 0,55–0,74 | — |
| teljesség | 8655/8655 mutáns (100%), 0 hiány, 0 duplikáció | **8573/8655 (99,05%)**, 124/125 task DONE, 0 duplikáció, 0 sérült rekord | lásd 5.1 |
| claim / task | — | 127–129 / 125 | 2–4 újraclaim (a K9 miatt FAILED task próbái) |

\* A pool legrövidebb jobjai a K9 miatt karanténba került workerek: egy karanténba került worker nem vesz fel újabb taskot.

### A falióra és a runner-perc levezetése

- **Falióra:** a shards-ágon a leghosszabb shard (16–19 perc) szabja meg. A becslésből vágott shardok egyenetlenek: a legrövidebb 5–6 perc. A pool a drágább taskokat veszi előre, a runnerek kb. egyszerre végeznek (13–15 perc). A nyereség a kritikus út rövidülése, a sorban állás változatlan.
- **Runner-perc:**
  - **Kiegyenlítés:** a pool minden runnert addig tart, amíg a sor ki nem ürül. A shards-ágon a rövid shard korán felszabadítja a runnerét.
  - **Üresjárat:** a pool-workerek kb. 18%-a üresjárat (a 0,82-es kihasználtság maradéka): várakozás az utolsó taskokra.
  - **Hideg Go build cache:** a pool workerenként saját, kezdetben üres `GOCACHE`-sel dolgozik. A shard-job a setup-go meleg cache-ét használja.
  - **Eredmény:** a pool a faliórát (−18,5%) runner-percért (+27,5%) vette meg. **Ez nem megtakarítás, hanem csere.**
- **Init:** a mért init jobonként mindkét ágon azonos (kb. 17 s). Itt a pool „egyszeri init workerenként” elve nem hoz nyereséget, mert a shards-ágon is egy job egyszer inicializál. Nyereség csak akkor lenne, ha egy runner több tervet vagy több egységet szolgálna ki, mint ma.

### Ítélet-egyezés (mutánsonként)

- **Minden eltérés TIMED OUT↔LIVED,** és a döntő többségük `pkg/o1verify`-ben van. KILLED↔LIVED eltérés nincs.
- **Zajszint:**
  - shards↔shards páronként 0–11 eltérés;
  - pool↔pool 16–25;
  - pool↔shards 6–27.
- **`pkg/o1verify` hatásfoka:**
  - shards: 95,80 / 94,44 / 94,44%;
  - pool: 95,20 / 95,95 / 98,50%;
  - TIMED OUT darabszám: shards 19 / 1 / 1, pool 11 / 20 / 56.
- **Értékelés:** a timeout-érzékenység mindkét ágon megvan (a shards-1 19-e terhelés alatt keletkezett). A pool szórása viszont nagyobb. Mivel a TIMED OUT detektáltnak számít, ez kapuként felfelé torzíthatna. **A pool kapuként nem használható, amíg ez nincs megértve.**

### Mutációs igazolás (#332)
- **Mérés:** a PR saját `mutation-pr` futása (`51538769106`) a nightly FULL-lal (`51276865301`, `c629b2b`) összevetve, azonos mutáns-azonosítókon.
- **Eredmény:** `pkg/m5evidence` 92,16% → 97,90% (+133 detektált), `pkg/hostsign` 97,61% → 98,98% (+4), 0 elveszett detektálás.

### go-mutants riport (#335)
- **Futás:** `51550526223`.
- **Lefedettség:** 6238 mutáns, 152 task, mind az első epochban, mindegyik pontosan egyszer.
- **Kimenet:** 5886 killed, 7 timed out, 292 lived, 53 not covered.

## 5. Nyitott problémák

### 5.1 A pool K9-kontrollja és a `pkg/enginecli`
- **Mi történik:** a processzcsoport-ölést elrontó mutánsok (`TestATimeoutKillsTheWholeProcessGroup`) `sleep 30` árvákat hagynak. Az eredeti tesztek nem hagynak (helyben ellenőrizve).
- **Hatás:** a K9 („ami túléli a taskját, az eredmény nem fogadható el”) a taskot mindhárom próbán elutasítja, ezért a pool a FULL-t nem tudja sealelni. A statikus shard-út ugyanezeket az árvákat csendben tűri.
- **A K9-et nem lazítottam.** Döntési lehetőségek:
  - (a) a megölt és rögzített maradvány elfogadható;
  - (b) minden task saját PID-namespace-ben fut;
  - (c) a mostani szigor marad, és a pool nem lesz teljes.

### 5.2 A poolban talált, javított izolációs hibák (#334)
1. **Heartbeat-maradvány:** a heartbeat `git push`-a a worker gyermeke volt, a teardown task-maradványnak számolta.
2. **A mért repót mozgató mutáns:** a `core/nexus/iac/source_git.go:81` `if dir != ""` → `if dir == ""` mutánsa `git fetch origin && git checkout main`-t futtat a mért repóban.
   - Izoláció nélkül túlél (LIVED), és a fát a `main`-re állítja.
   - A Gremlins a modul másolatában is eléri a repót a másolt `.git` linken át.
   - Javítás: `GIT_CEILING_DIRECTORIES`, és a `.git` elrejtése a task idejére, zárolt worktree-vel.
   - A nightly FULL-ban ez a mutáns TIMED OUT. **A production shard-útra gyakorolt hatása nincs bizonyítva:** nyitott kérdés, hogy a Gremlins munkamásolatában egy PR-futás során a `main`-re váltás a shard további mutánsait érinti-e. Javasolt kísérlet: egy PR, amely a `core/nexus/iac`-ot is tervbe veszi; a shard mutánsainak ítéleteit egy izolált futáséval kell összevetni.
3. **Elnyelt bukás:** a `| tee` pipefail nélkül zöldre fordította a bukott sealt. Javítva: minden lépés `bash -eo pipefail`-lel fut.

### 5.3 P5 (objektumszintű Merkle riport): HOLD
- **Függőség:** az `object_keys.py` a cic-primitive-forms pinelt `merkle.py`-ját tölti be. Az upstream saját Merkle-je a `tools/cidag`.
- **Ütközés a korláttal:** változatlan átvétellel az upstream CI-ban két Merkle-implementáció lenne, ami ellentmond annak, hogy nem készülhet duplikált Merkle-mechanizmus.
- **Döntés kell:**
  - (a) a riport a `cidag` `ci_root`-jára épül át;
  - vagy (b) a Forms `merkle.py` kifejezetten jóváhagyott, pinelt függőség lesz.
- **Továbbra is HOLD:** D10; a T és az S production alkalmazása; az automatikus evidencia-újrafelhasználás és tesztkihagyás. A C05, C08, C18 és K-INV6 dokumentált marad.

### 5.4 Közös setup-actionök (18. sor)
- **A gond:** a Go és gremlins telepítése és az eszközellenőrzés négy workflow-ban ismétlődik.
- **Miért nem csináltam:** az egységesítés a production mutációs workflow-kat (`mutation-pr`, `mutation`, `nightly`) is módosítaná. A mért init jobonként csak kb. 17 s, így a várható nyereség kicsi, a kapu érintése pedig kockázat.
- **Javaslat:** külön, kizárólag refaktor PR, ha a tulajdonos kéri.

### 5.5 Egyéb
- **Repószintű companion-hiány:** 312 Go-fájlnak nincs companionja, 31 hiányos, 4 sémainvalid, 8 nem parse-olható. Csak riport; a #332 csak a négy CIR-01 csomagot kényszeríti ki.
- **A `cancel-siblings` korlátai:** a `workflow_run` csak a teljes futás végén indul, és merge előtt nem próbálható ki élesben.
- **A mérőfutások checkjei a PR-on:** a mérőfutások ugyanazon a commiton futnak, mint a #334 feje, ezért nem kötelező `pool (runner N)` checkként a PR-on is megjelennek.

## 6. GO / HOLD

| Tétel | Javaslat |
|---|---|
| #332 (tesztek, companionok, companion-ellenőrzés) | **GO** merge-re, a tulajdonos jóváhagyásával |
| #329–#331 (termékoldali inkonzisztenciák) | tulajdonosi döntés; addig a rögzítő tesztek maradnak |
| #333 (`cancel-siblings`) | **GO** merge-re, a tulajdonos jóváhagyásával |
| #334 (pool, csak mérésként) | **GO** mérőeszközként; **HOLD** kapuként (K9 / `enginecli`, timeout-szórás, +27,5% runner-perc) |
| #335 (go-mutants riport) | **GO** a #332 és #334 után, nem kötelező riportként |
| P5 Merkle riport | **HOLD** (5.3) |
| production mutation gate cseréje | **HOLD** |
| branch-protection módosítása | **HOLD** (nem változott) |
| automatikus evidencia-újrafelhasználás, tesztkihagyás, T és S production | **HOLD** |
| a 337 expect-besorolás mint production kivétellista | **N** |
| bináris-újrahasználat (16) | **HOLD**, külön mérés kell |
| release | **HOLD** |
