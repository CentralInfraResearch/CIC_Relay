# CIR-01 P1B — Objektumszintű Merkle DAG: feltárás és terv

**Állapot: terv, implementáció nélkül.** A tulajdonos GO-t adott a feltárásra és a tervezésre (2026-12-23). Implementáció csak a terv és a 14. pont döntéseinek jóváhagyása után indulhat.

**HOLD:** D10 (evidencia-újrafelhasználás), upstream integráció, production kapuváltás, kutatási claim státuszemelése.

## 0. Döntések (2026-12-23)

**A tulajdonos elfogadta a tervet.** D12, D13 (a változat), D14 és D15: GO. A P1B.0 és a 16. pont sorrendje indulhat. HOLD továbbra is: D10, upstream integráció, production kapuváltás, claim státuszemelés.

**Kiegészítő követelmények** és hogy mit változtatnak a terven:

| # | Követelmény | A terv változása |
|---|---|---|
| K1 | A companion YAML hosszú távon a **deklarált szemantikai kapcsolatok** elsődleges forrása is legyen. A typeddeps a megfigyelt kapcsolatok forrása és ellenőrzője. A mostani typeddeps-alapú gráf átmeneti prototípusként elfogadható. | Az N7 a kapcsolatokat is összeveti, a deklaráltat a megfigyelttel (`DECLARED_EDGE_NOT_OBSERVED`, `OBSERVED_EDGE_NOT_DECLARED`), riportként. A kulcsképzés a prototípusban a megfigyelt élekre épül; ezt a riport és az `P1B-EREDMENY` „átmeneti” jelöléssel közli. A YAML-séma bővítése a deklarált élekhez a P1B után, külön döntés. |
| K2 | A generált companionok nem tekinthetők visszamenőleg az eredeti mérési fa részének; a rekonstruált régi gráf provenienciáját külön kell dokumentálni. | `p1b-evidence/companion-provenance.json`: generátor-hashek, a generálás commitja, fájlonként a forrás és a YAML sha256-ja. Egy régi fára (pl. `ddcd0a4`) épített gráf rekordja `provenance: RECONSTRUCTED`, és megnevezi, hogy a deklarált oldal mely commitból jön. Az átvitel ok-kódja mellett a riport jelzi, ha a régi oldal rekonstruált. |
| K3 | A forrásszakasz hashénél vizsgálni kell a szemantikailag releváns kommenteket, a fordítói direktívákat, a package-inicializációt és a tranzitív globális állapotot. | Új lépés: **P1B.3a**. A typeddeps `src_sha256`-ja a doc-kommentet kihagyja, így a deklaráció fölötti `//go:noinline`, `//go:linkname`, `//go:nosplit`, `//go:embed` is kimarad, és a `func init()`-re senki nem mutat éllel. A vizsgálat eredménye határozza meg a kiegészítést (lásd 4.3). A `merkle.py`-t nem módosítjuk; a kiegészítés a gráf bemenetén történik, dokumentáltan. |
| K4 | Az extractor és a mérési toolchain maradjon elkülönítve; ellenőrizni kell, hogy a ténylegesen kiválasztott forrásfájlok, build-paraméterek és csomagok egyeznek. | Új ellenőrzés: **P1B.2a**. `go list -json -deps -test` a mért package-ekre mindkét toolchainnel (`go1.26.12` és Go 1.27.2), ugyanazzal a környezettel. Összevetve: a package-halmaz, a `GoFiles`, `CgoFiles`, `TestGoFiles`, `XTestGoFiles`, `EmbedFiles`, `IgnoredGoFiles`, az importok és a build-kontextus. **Bármely eltérés: az extractor kimenete UNVERIFIABLE, és FULL.** |
| K5 | A FULL–DELTA kontrollkorpusz független, előre meghatározott hatású változtatásokat is tartalmazzon; ne legyen önmagát igazoló oracle. | A korpusz minden esetéhez a várt hatást (érintett objektumok, tesztek, besorolások) **a futtatás előtt**, kézzel, a forrás alapján írjuk le és commitoljuk, a typeddeps használata nélkül. Az igazság kettős: az előre rögzített elvárás és a FULL-mérés. Eltérés esetén a FULL dönt, és az eltérést riportoljuk. |
| K6 | A mutáns-lokátor egyértelmű megfeleltetése kötelező az összes attribuálható mutánsra; a nem attribuálható mutánsok külön, hiánytalanul elszámolt UNVERIFIABLE kategóriát kapnak. | A bijekció kritérium: **az összes attribuálható mutánsra 100%**. A nem attribuálható mutánsok `UNVERIFIABLE_UNATTRIBUTED` kategóriát kapnak, okonként (`OUTSIDE_OBJECTS`, `SPAN_CUTS_OBJECT`, `AMBIGUOUS_OBJECT`). Az elszámolás: attribuált + nem attribuált = a teljes katalógus, mutánsonként. |
| K7 | Az elfogadási kritériumok és a bizonyítási határok változatlanok; a szelektivitást is számszerűen kell mérni. | A 13. és a 15. pont nem változik. A szelektivitás mért és közölt mutató lesz, a 12. pont nevezőivel: a kiválasztott tesztek, az átvitt besorolások és az invalidált objektumok aránya esetenként és összesen. |

### 0.1 Második döntéskör (2026-12-23, a P1B.3a után)

**D16: GO.** A Forms `trace.py` pinelt átvétele és a strace használata engedélyezett, a kutatási forkban. Feltételek:
- **A trace.py eredménye megfigyelt evidencia, nem a függőségi modell teljességének bizonyítéka.**
- A strace verzióját és a megfigyelési konfigurációt rögzíteni kell.
- A bizonytalan függőségi információ továbbra is UNVERIFIABLE.
- **A tulajdonos által a `trace.py`-ban talált korlátok:**
  - a repón kívüli elérést csak megszámolja;
  - az `execve`-t és a `chdir`-t nem figyeli;
  - a megnyitást nem választja szét olvasásra és írásra;
  - a megfigyelt út nem minden lehetséges út.

  A gyerekfolyamat (`go list`) munkakönyvtára és külső bemenetei külön kezelendők.

**Kötelező kontrollok** (KT1–KT10):

| # | Kontroll |
|---|---|
| KT1 | gyerekfolyamat által olvasott fájl |
| KT2 | megváltozott munkakönyvtárból relatív fájlelérés |
| KT3 | más package-ben lévő testdata |
| KT4 | repón kívüli, nem pinelt bemenet |
| KT5 | szimbolikus link |
| KT6 | feltételes fájlolvasás |
| KT7 | létrehozott és később visszaolvasott ideiglenes fájl |
| KT8 | sikertelen vagy hiányos trace |
| KT9 | importált package init-függvényének változása |
| KT10 | tesztek közötti megosztott globális állapot |
| KT11 | (saját, a D12 kiegészítéséből) a tesztben átadott függvényérték változása, egy függvény típusú mezőn át hívva |

**D17: HOLD.** Az R3 konzervatív marad. A finomításról a mért szelektivitás és az érvénytelenítési arány alapján döntünk. A tulajdonos megjegyzése: a 337-ből 313 az `m5evidence`-ben van, így egy tesztváltozás a besorolások 92,9%-át érvénytelenítheti.

**D12 kiegészítés: GO.** A hostsign 12 régi companionja a generátor `--merge` módjával frissíthető. Feltételek:
- a kézzel karbantartott szemantikai mezők megőrzését a frissítés előtt és után ellenőrizni kell;
- a generátor nem törölhet észrevétlenül deklarált objektumot vagy szemantikai kapcsolatot;
- az elavult deklarációkat külön kell riportolni.

### 0.2 Harmadik döntéskör (2026-12-23, a P1B.3 után)

- **D18 az eredeti formájában HOLD.** A csak stat-olt fájl típusának és létezésének hash-elése nem elegendő, mert a stat többi metaadata is befolyásolhatja a végrehajtást. **Általános kivétel a stat műveletekre nem vezethető be.**
- **A K-INV6 dokumentált, konzervatív irányú eltérés marad; az elfogadási kritériuma nem módosítható utólag.**
- **Külön vizsgálandó:** a `go list` kimenetének tipizált, megfigyelt állapotobjektumként való reprezentálása (D18b, 4.4).
- **P1B.4 (mutáns-lokátor): GO.** A D18-tól független feladatok folytathatók.
- HOLD: D17, D10, upstream integráció, production kapuváltás, claim státuszemelés.

### 0.3 Negyedik döntéskör (2026-12-23, a P1B.4 és a D18b vizsgálat után)

- **D18b GO, kísérleti, riportáló mechanizmusként**, a vizsgálat öt feltételével és a következő pontosításokkal:
  - csak az azonosított hostsign tesztek konkrét `go list` parancsaira vonatkozik (`arch_test.go`, `depsOf`), nem általános parancskategóriára;
  - a tipizált állapotobjektum tartalma: a parancs identitása, a pontos paraméterek, a munkakönyvtár, a környezeti kulcs, a kilépési állapot és a teszt számára ténylegesen megfigyelhető kimenet;
  - a `CombinedOutput` szemantikája megőrzendő: a stdout és a stderr utólagos összefűzése nem feltétlenül ekvivalens;
  - külön vizsgálandó a go-mutants instrumentált környezetében létrejövő `gomutants_rt` package hatása;
  - a teljes fájlszintű trace audit-evidenciaként megmarad;
  - ismeretlen paraméter, környezeti eltérés, nem determinisztikus kimenet vagy nem ellenőrzött mellékhatás esetén az eredmény UNVERIFIABLE;
  - az eredeti K-INV6 és G-POS2 sikertelen kontrollok evidenciája változatlan; az új mechanizmus eredménye külön kontrollként jelenik meg.
- **P1B.5 GO:** `mutation-expect/2`, szelektív kiértékelés és auditált carry mechanizmus.
- Továbbra sincs tényleges méréskihagyás vagy automatikus evidencia-újrafelhasználás.
- HOLD: D17, D10, upstream integráció, production kapuváltás, claim státuszemelés.

**A D18b megvalósítása** (`scripts/golist_state.py`, `go-list-output/1`; evidencia: `p1b-evidence/golist/`, a README D18b-szakasza):

- Az elsődleges kulcs változatlan, továbbra is a fájlszintű trace adja. A tipizált változat az `object_keys --typed` kimenetében külön, `experimental_typed` bejegyzésként jelenik meg, mellette és nem helyette.
- A kimenetet a trace-ből vesszük: azokat a bájtokat, amelyeket a gyerek folyamatfája a közös stdout/stderr pipe-ra írt, a kernel sorrendjében. Ha a fa két különböző leíróra ír, UNVERIFIABLE. Az újrajátszás egyetlen leíróra köti a stdoutot és a stderrt, ahogy a `CombinedOutput` teszi. Két újrajátszásnak bájtra egyeznie kell egymással és a megfigyelt kimenettel.
- **A `gomutants_rt`:** a go-mutants instrumentált snapshotjában (egy valós `go-mutants run --keep-temp` futásból) mind a négy kimenet pontosan egy `centralrelay/gomutants_rt` sorral bővül, és megjelenik egy ötödik parancs is (`./gomutants_rt`, `isMutationRuntime`). Az állapot ezért kontextusfüggő (CLEAN vagy INSTRUMENTED), és a két kontextus nem helyettesítheti egymást. **A tiszta fán mért tipizált állapot nem írja le a mutáns-futás környezetét.** Ezt a P1B.5-nek riportálnia kell, nem átfednie.
- **Új megfigyelés (`golist/repeat.json`):** friss munkafán az *elsődleges* fájlszintű trace az első megfigyeléskor nemdeterminisztikus. A `go list` gyerekek két futásban eltérő YAML-készletet stat-olnak. A fail-safe (a két futásnak egyeznie kell) ezt megfogja, és UNVERIFIABLE lesz belőle, hibás kulcs nem. A tipizált állapot 8/8 futásban azonos volt. Az okot nem tártam fel.

**A tulajdonos kötelező architekturális elvei**, és hogy a terv hol teljesíti őket:

| # | Elv | Hol |
|---|---|---|
| E1 | A companion YAML marad a deklarált szemantikai objektummodell elsődleges forrása | 3.1, 4.1, 9.1 |
| E2 | Nincs új objektumregiszter és nincs redundáns Merkle-implementáció | 3, 4, 10 |
| E3 | Az objektum saját hashe, a tranzitív bemeneti Merkle-hash és a mérési evidencia hashe külön kezelendő | 4.2 |
| E4 | A függőségi ciklusokra a meglévő Forms-mechanizmust kell vizsgálni | 5.2 |
| E5 | Változásvizsgálatkor a régi és az új gráf is számít, a törölt objektumokkal együtt | 5.3 |
| E6 | A tesztkód, a tesztsegédek, a build-paraméterek, az eszközpinek és a környezet hatása meghatározott | 6 |
| E7 | Érvénytelen vagy hiányos függőségi információ nem alapozhat meg tesztkihagyást | 7 |
| E8 | Az expect-lista és a scheduler paraméterei nem okozhatnak indokolatlan objektumhash-változást | 8 |
| E9 | A 337 besorolás szelektív érvénytelenítésének mechanizmusa bemutatva | 9 |

## 1. Forrásleltár

| Forrás | Változat | Megjegyzés |
|---|---|---|
| `CentralInfraResearch/CIC_Relay` (fork) | `research/cir-01-p1a` = `65d6e3a` | A P1A és a 8. kör (kutatási referencia-baseline) után |
| `CentralInfraCore/cic-primitive-forms` | `main` = `3656153` | Csak olvastuk. Hivatkozás: `forms:` előtaggal. |
| `CentralInfraResearch/merkle-ci` | `main` = `5eb0a28` | Csak olvastuk. Hivatkozás: `mci:` előtaggal. |
| go-mutants | `v0.0.0-20261021125843-e9c9682eed15` | A mutánsazonosító képzése: `internal/mutation/id.go` |

## 2. A felmérés: a meglévő mechanizmusok

### 2.1 Forms (`forms:tools/proof-plan/`)

| Mechanizmus | Hivatkozás | Megállapítás |
|---|---|---|
| Csomópont: egy felső szintű Go-deklaráció (func, method, type, var/const név, `#const-group`) | `extractor/typeddeps/main.go:5-8, 589-709` | Az azonosító `importpath.[Recv.]Name`; `init` és `_`: `pkg.init@file.go:LINE`. Két deklaráció ugyanazzal az azonosítóval fatális hiba (`:262-266`). **Forrásból képzi, companion YAML-t nem használ.** |
| A csomópont saját hashe: `src_sha256` | `typeddeps/main.go:268` | A nyers forrásszakasz sha256-ja (`Pos()`–`End()`, a doc-komment nélkül, a törzs kommentjeivel). Build tag és környezet nincs benne. |
| Élek: `go/types` `Info.Uses` | `:146-549` | Hívások, típushivatkozások, mezőhasználat, interfész-metódushívás → minden implementáló, példányosítás, interfészre konvertálás → a teljes metódushalmaz, const-csoport. |
| Nem követett élek | `:16-17, 317-319, 325-327, 537-538, 596-605, 639-641` | A reflect, az `unsafe`, a `go:linkname` és a `go:embed` „opaque” csomópontot ad. A feloldhatatlan azonosító és a törzs nélküli függvény INCOMPLETE. Külső package metódusait nem követi. |
| Tranzitív kulcs: SCC-kulcs | `merkle.py:62-92` | Iteratív Tarjan, a függőségek előbb. **SCC-nként egy kulcs**: a tagok `node <id> <src_sha256>`, a belső élek `cycle`, a külső komponensek `dep <id> <key>`, a gráfon kívüli ID-k `external <id>`; minden rendezett. Ellenőrizve. |
| Kontrollok | `test_merkle.py:35-91` | Ha bármely csomópont megváltozik, pontosan azok a kulcsok mozdulnak el, amelyekről elérhető. Egy ciklus egy közös kulcsot kap. Nyolc hash-seed mellett a kulcsok azonosak. |
| Mutáns-átvitel, mindkét gráffal | `mutplan.py:85-111` (`decide`) | `NODE_GONE`, `CODE_CHANGED`, `DEPENDENCY_CHANGED`, `NO_TEST_REACHES`, `A_REACHING_TEST_LOST`, `A_REACHING_TEST_CHANGED`, `same_tool`. **Megölt mutánsra (CaughtMutant) és csak Rustra.** |
| Tesztkiválasztás, fail-closed | `select_tests.py:99-112`; `evidence.py:244-282` | Csak a REUSE_ELIGIBLE tesztet hagyja ki, és csak engedélyezett tervvel. Hiányzó, olvashatatlan vagy hibás terv esetén a teljes parancs fut. Az UNVERIFIABLE (12 kód) erősebb a RERUN-nál. |
| Evidencia-rekord | `build_evidence.py:95-104` | Három külön digest: `code_closure_digest`, `data_dependencies_digest`, `environment_digest`. Az extractor identitása a binárisa és a flagjei (`:41-55`, `EXTRACTOR_MISMATCH`). |
| Stabil mutánsazonosító | `docs/C-STABLE-MUTANT-ID-PLAN.md` §3.1 | `go-token-diff/1`: (rule, file, unit, change, ordinal). **Csak terv, nincs implementálva.** |

**A Forms hiányai, amelyek a Relay-ben számítanak:**
- **A Go-tesztkulcs csak a függvénynévből áll** (`plan.py:178`). Több package esetén az azonos nevek felülírják egymást.
- **A TestMain saját belépési pont**, a többi teszt lezárásában nem szerepel.
- **A plan/evidence csak az új gráfot nézi** (`plan.py:243-253`), a régit csak a `mutplan`.
- **A build tagek és a környezet** (GOFLAGS, CGO_ENABLED) nincsenek a kulcsban.
- **A typeddeps Go 1.27.2-t igényel** (`typeddeps/go.mod`), a Relay pinje `go1.26.12`.

### 2.2 merkle-ci (`mci:`)

| Mechanizmus | Hivatkozás | Megállapítás |
|---|---|---|
| Objektumszintű Merkle DAG | — | **Nincs.** A CC-001 egy teljes repóra vonatkozó fa specifikációja (`experiments/protocols/CIR-01-CC-001.md:13-19`), kódként nincs implementálva. |
| Tesztenkénti fingerprint | `tools/dc_001.py:554-569` | Lapos digest: fájlok, dinamikus bemenetek és globális bemenetek. A domain-szeparáció JSON-burok (`{"domain","content"}`). |
| Fail-closed döntés | `dc_001.py:406-416, 549-560, 622-672` | REUSE / RERUN / UNVERIFIABLE. Bemeneti osztályok: PINNED, BLOCKED, OBSERVED, UNKNOWN; az OBSERVED és az UNKNOWN UNVERIFIABLE-t ad. |
| Három hash-fajta szétválasztva | `dc_001.py:214, 569, 611-631, 710-718` | A fájl saját `sha256`-ja; a `fingerprint`; a `result_sha256` és az `evidence.sha256`; a csomaghashek. |
| Lezárt, egyszer írható csomag | `dc_001.py:101-118` | O_EXCL + fsync. Kifejezetten „not an OS-level immutable-storage guarantee”. |
| Kétirányú validáció | `dc_001.py:721-829` | Két tengely: VALID/INVALID/UNVERIFIABLE és AGREEMENT/FALSE_REUSE/UNVERIFIABLE. |
| A claimek | `claims/CIR-01-C00{1,2,3}.json` | Mind `proposed`. A C003: 0 false reuse a rögzített mutáns-populáción, „descriptive evidence, not a causal comparison”. |

**A merkle-ci tanulságai:**
- **A globális bemenet visszahozza a globális érvénytelenítést** (EXP-001-v1.2 F001). A `suite_sha256` minden fingerprintben benne van, így bármely teszt hozzáadása vagy törlése mindent újrafuttat. Ez ugyanaz a hiba, mint a mai futásszintű `input_merkle_hash`.
- **A szülőoldali, már nem létező ID-ket a protokoll szerint rögzíteni kell** (DC-001.md:78), a kód viszont ezt nem teszi meg (`dc_001.py:658-660`). Nálunk a törölt objektum explicit ok-kód lesz.
- **A túlélő nem döntési eredmény** (lab record:131). Túlélő-besorolás és annak érvénytelenítése a merkle-ci-ben nincs.

### 2.3 Relay (a fork, `65d6e3a`)

| Mechanizmus | Hivatkozás | Megállapítás |
|---|---|---|
| Companion YAML | `go.meta.schema.yaml:1-156`; `tools/go.meta.gen.py` | 789 `.go`, 419 companion, 4308 objektum. **Gépileg ellenőrizhető függőségi él nincs**: a `calls` csak exportált nevek, receiver nélkül; a `references` csak importált, nem stdlib selectorok; a `related_nodes` sehol nincs kitöltve. Span és hash sincs benne. A generátor név szerint merge-el, így egy több receiverhez tartozó azonos nevű metódus kétértelmű. 1 fájl nem parse-olható (`pkg/materialization/recompute.yaml:3`). |
| **Companion-lefedettség a mért package-ekben** | | **`pkg/m5evidence`: 48 `.go`, 0 companion.** A 337 bejegyzésből 313 itt van. `pkg/hostsign`: 28/12. `pkg/principal` 2/2, `tools/cidag` 3/3. **A 337 bejegyzés 60 objektumából csak 4 deklarált** a companionokban: `Policy.Validate`, `asciiLine`, `principal.AuthenticatedRecord`, `cidag.runTemplate`. |
| `object-id/1` | `scripts/object_model.py:195-208` | `go:<module>/<dir>.[<Recv>.]<Name>`, az init `#<file>#<ord>`, `@build(...)`. Ütközéskor elutasít (`:278-283`). |
| `objinventory` | `tools/objinventory/main.go` | Függvényszakaszok; `-decls`-szel a GenDecl-ek is, név szerinti `refs`-szel. |
| Attribúció | `object_model.py:216-239`; `object_mutation.py:157-171` | Egy mutáns egy objektumé, ha teljesen benne van. A szakaszt átvágó mutáns UNVERIFIABLE. |
| Futásszintű `input_merkle_hash` | `scripts/object_queue.py:287-304` | `{tree, catalogue, tools, rules}`. **A `tree` miatt bármilyen commit (dokumentáció, maga a `.mutation-expect.json`) mindent elavulttá tesz.** |
| Package-szintű bemeneti hash | `scripts/mutation_pool.py:262-306` | A package és a `go list -deps` lezárás fájljai, go.mod/go.sum, eszközök, `GO*` környezet. |
| Diff → objektumok → tesztek | `scripts/object_diff.py:69-285` | Mindkét fát olvassa. Törölt függvény, init vagy TestMain változása esetén az egész package-re eszkalál. A `tests_reaching` név szerinti, azonos könyvtáron belüli fixpont. |
| `pkg/merkle` | `merkle.go:35-70` | `MerkleRoot` páratlan szinten duplikál, így root([a,b,c]) = root([a,b,c,c]). Változó hosszú listára alkalmatlan (cidag-szerződés §2). |
| `pkg/cidag` | `cidag.go:27-67`; `build.go:105-214`; szerződés §4, §9 | A lépés-DAG ciklust nem enged (`TEMPLATE_CYCLE`). Az ID-profil `[A-Za-z0-9][A-Za-z0-9._:/@+=-]{0,127}`; egy `@build(linux && amd64)` objektumazonosító ezen kívül esik. Az `inputs` általános digestlista. |
| Kanonizálás | `object_mutation.py:48-55` vs. `quality_gate.py:136-139` | **Eltérés:** az egyik `ensure_ascii=True`, a másik `False`, így nem ASCII tartalomra más digest jön ki. |

### 2.4 A go-mutants mutánsazonosítója

**Ezt a feltárás közben találtam, és a szelektív érvényesség alapfeltétele.**

Az `internal/mutation/id.go` `Identity.ID()` a következő mezőket hasheli: útvonal, szabály, szabályverzió, bájt-span, a **teljes forrásfájl digestje** (`internal/discover/walk.go:107`), az eredeti és a csere digestje, modul.

Ebből két dolog következik:
- **Egy fájlban bármilyen bájt változása az összes abban lévő mutánsnak új azonosítót ad.** Ez akkor is így van, ha a mutált objektum maga változatlan.
- A 337 bejegyzésből 336 többfüggvényes fájlban van (a kivétel a `set.go`).

**A mutánsazonosító ezért nem lehet az átvitel kulcsa.** Objektumhoz kötött lokátor kell (9.2), amit a Forms `go-token-diff/1` terve is felvet (`forms:docs/C-STABLE-MUTANT-ID-PLAN.md` §3.1). Az ott leírt megoldás csak terv, nincs implementálva.

## 3. Mit veszünk át, és mi új

### 3.1 Az objektummodell rétegei

| Réteg | Szerep | Változás a P1B-ben |
|---|---|---|
| **Companion YAML** | **A deklarált szemantikai objektummodell, elsődleges forrás** (E1): mely objektumok léteznek, mi a szerepük és a leírásuk | Validáció a meglévő séma ellen (N6). Megfeleltetés a megfigyelt objektumokkal (N7). Hiányzó companion: a meglévő generátorral pótoljuk (D12). Nem bővítjük hashsel vagy éllel. |
| `objinventory` / `object-id/1` | A megfigyelt objektum azonosítója; a YAML független ellenőrzője | Változatlan |
| **typeddeps-gráf** (Forms) | Megfigyelt élek és a csomópont saját hashe (`src_sha256`) | Pinelt átvétel (D2, jóváhagyva). Futáskor származtatott, nem tárolt: nem regiszter. |
| **`merkle.py`** (Forms) | A tranzitív bemeneti kulcs, SCC-kezeléssel | Pinelt átvétel, változtatás nélkül |
| `mutplan.decide` mintája (Forms) | Régi és új gráf összevetése, ok-kódok | A túlélőkre fordított tesztfeltétellel (9.3); a minta, nem a kód |
| `pkg/cidag` | A CI-lépések gyökere | Változatlan szerződés. Az objektumkulcsok dokumentumának digestje egy lépés `inputs`-a; maga az objektumgráf nem kerül a cidag-ba (ciklus, ID-profil). |
| merkle-ci | Fail-closed szabályok, lezárt csomag, kétirányú validáció | Minta, kódfüggés nélkül |

### 3.2 Új komponensek (minimális lista)

| # | Komponens | Miért nincs meglévő |
|---|---|---|
| N6 | YAML-validáció a meglévő `go.meta.schema.yaml` ellen | Ma semmi nem validál (P0 2. pont, 1. sor) |
| N7 | Megfeleltetés-riport: YAML ↔ `object-id/1` ↔ typeddeps ID (`MATCH`, `DECLARED_NOT_OBSERVED`, `OBSERVED_NOT_DECLARED`, `AMBIGUOUS`) | A három azonosító-képzés más formájú: az init `#file#ord` vs. `@file.go:LINE`, és a `@build` |
| N8 | Az objektumkulcs-dokumentum (`object-keys/1`): objektumonként a saját hash, a bemeneti kulcs és a referencia a környezeti kulcsra. Számított, nem nyilvántartás. | A typeddeps és a `merkle.py` kimenete nem `object-id/1`-re kulcsolt |
| N9 | Mutáns-lokátor (`mutant-locator/1`, 9.2) | A go-mutants ID fájlszintű (2.4) |
| N10 | Az expect-lista szelektív érvényességének kiértékelése a `mutation_expect.py` riportjában | Ma a futásszintű hash minden bejegyzést STALE-lé tesz |
| N11 | Tesztkiválasztó, fail-safe (P0 N8) | Objektumszintű hatáselemzés a Relay-ben nincs |

**Nem vezetünk be:**
- új objektumregisztert vagy tárolt függőségi nyilvántartást;
- új Merkle-konstrukciót: a `merkle.py` változtatás nélkül fut, és a `pkg/merkle` nem kap új szerepet;
- új kanonizálást;
- cidag-szerződésváltozást.

## 4. Az objektum és a három hash

### 4.1 Az objektum

**Objektum az, amit a companion YAML deklarál, és a megfigyelt oldal (typeddeps, objinventory) egyértelműen megtalál.**

Ezt az N7 megfeleltetése dönti el:
- csak a `MATCH` objektum kaphat szelektíven átvihető besorolást;
- a `DECLARED_NOT_OBSERVED`, az `OBSERVED_NOT_DECLARED` és az `AMBIGUOUS` objektumok minden besorolása UNVERIFIABLE, és a riportban STALE (7. pont).

A YAML így a deklarált modell forrása marad, és nem kell span- vagy hashmező bele.

### 4.2 A három hash (E3)

| Hash | Jelölés | Képzés | Mitől változik | Mitől nem |
|---|---|---|---|---|
| **Az objektum saját hashe** | `own(o)` | A typeddeps `src_sha256`-ja (a deklaráció nyers forrásszakasza), változtatás nélkül | Az objektum saját forrásbájtjai | A fájl más objektumai, a doc-komment, a sorpozíció |
| **Tranzitív bemeneti Merkle-hash** | `in(o)` | A `merkle.py` SCC-kulcsa a typeddeps-gráfon, változtatás nélkül. Csomópontjai a tesztekkel együtt betöltött gráf (`-tests`). | Bármely objektum `own`-ja a lezárásban; a lezárás alakja (él be vagy ki) | A lezáráson kívüli objektumok; minden, ami a 8. pontban szerepel |
| **Környezeti kulcs** (a bemenet része, de külön) | `env` | `H("CICENVv1\0" ‖ canon({go_version, goos, goarch, build_tags, cgo_enabled, goflags, go_mod, go_sum, tool_pins, extractor}))`, a `canonical_digest` profiljával | Toolchain, platform, build-paraméter, függőségverzió, mérő- és extractor-eszköz | A forrás |
| **A mérési evidencia hashe** | `ev(m)` | `H("CICEVIDv1\0" ‖ canon({mutant, status, attempts, run}))` egy mutáns mért eredményére; az expect-bejegyzés bizonyítékfájljai a meglévő `evidence[].sha256` | A mérés eredménye | Nem bemenet: a döntés nem olvassa, csak az audit |

**Elválasztási szabály:**
- **Az `own` és az `in` csak forrásból képződik.** Az `env` minden olyan tényezőt tartalmaz, ami az egész futásra közös.
- **Az `ev` soha nem bemenete egy kulcsnak.** A merkle-ci `runtime_evidence` szabályát követjük („must not be supplied to predict”, `mci:tools/runtime_evidence.py:4-5`).
- **Egy besorolás érvényességéhez mind a három kell:** az objektum `own` és `in` egyezése, az `env` egyezése, és egy hivatkozott `ev`, illetve evidenciafájl.

### 4.3 A saját hash kiegészítése (K3, a P1B.3a eredménye)

**Az empirikus próba** (`p1b-evidence/k3/`) egy próbamodulon méri, mitől mozdul a typeddeps saját hashe és a `merkle.py` kulcsa. A próbaszkript, a forrás és az eredmény is ott van (`k3-probe.json`).

| Változtatás | Saját hash | A `Reader` kulcsa | Megállapítás |
|---|---|---|---|
| `//go:noinline` → `//go:nosplit`, vagy a direktíva törlése | nem | nem | **Rés.** A deklaráció fölötti direktíva a doc-kommentben van, és a span (`func`-tól a törzs végéig) kihagyja. |
| doc-komment szövege | nem | nem | Helyes: a doc-komment nem szemantikus |
| komment a törzsben | igen | igen | Konzervatív: fölösleges érvénytelenítés, de nem hibás átvitel |
| `init()` törzse, vagy egy új `init`, amely a package-állapotot írja | nem | nem, a teszté sem | **Rés.** A package-változónak nincs éle az őt író `init` felé, és az `init`-re senki nem mutat. |
| egy író függvény (`SetMode`) törzse | nem | nem; az őt hívó teszté igen | A teszt kulcsa elkapja, ha a teszt lezárásában van; egy másik teszt által hagyott állapotot nem |
| a package-változó inicializálója | – | igen | Helyes: a `var` spec spanja az inicializálót is tartalmazza |
| konstans értéke | – | a használóké igen | Helyes |
| `//go:build` hozzáadása | nem | nem | Azonos környezetben ugyanaz a kód fordul. Az `object-id/1` `@build`-je változik: `OBJECT_GONE`, konzervatív. Ha a fájl kiesik, a csomópontok eltűnnek. |
| `go:embed` adatfájl | – | nem | A typeddeps a fájl összes csomópontját opaque-ra állítja, ezért UNVERIFIABLE (7. pont) |

**A Relay valós adatai:**
- A 60 expect-objektum lezárásában 90 package-változó van, objektumonként 0–73.
- Köztük van egy **cserélhető tesztkampó**: a `canonicaljson.ToJSONImpl` (`SetToJSONMock`).
- A lezárásban egy `init` van: `approvalledger.init@ledger.go:697`. TestMain egy van: `realizationrel.TestMain`, de az nem a mért package-ek tesztjeit futtatja.
- **A mért package-ek tesztjeinek futásidejű bemenetei:**
  - fájlolvasás literális útvonalról (`../o1verify/testdata/...`, `../../pkg/cidag/testdata/vectors.json`, `testdata/...`);
  - fájlolvasás a teszt által `t.TempDir()`-be írt fájlból (`dir_test.go:31`, `ledger_delete_test.go:39`);
  - környezeti változó (`M5_DUMP_PACKAGE`, `M5_VECTORS_YAML`);
  - külső parancs (`hostsign/arch_test.go:23`, `go list -deps`, `cmd.Dir = "../.."`);
  - loopback hálózat a teszt saját `httptest` szerveréhez (`hostsign/engine_test.go:587`).

**A szabályok.** A `merkle.py` nem változik; a kiegészítés a gráf bemenetén, dokumentáltan történik:

| # | Szabály | Mit zár le |
|---|---|---|
| R1 | **Direktívák a saját hashben:** ha a deklaráció fölötti kommentcsoportban `//go:` vagy `//export` sor van, a csomópont saját hashe `sha256("CICOWNv1\0" ‖ src_sha256 ‖ "\0" ‖ a direktívasorok)`. Direktíva nélkül a typeddeps értéke változatlan. | a direktíva-rés |
| R2 | **Az init élei:** egy package minden package-szintű `var` csomópontja függ a package minden `init`-jétől (a teszt-variánsban a tesztfájlok `init`-jeitől is). Egy package minden tesztbelépési pontja függ a package `init`-jeitől és a TestMain-jétől. | az init-rés |
| R3 | **A releváns tesztek halmaza a teljes package** (a 9.3 6. feltétele): egy mutáns verdiktje a package teljes teszt-binárisából jön, és egy, az objektumot el nem érő teszt is hagyhat maga után globális állapotot (a `ToJSONImpl`-t). Ezért a 6. feltétel a package összes tesztbelépési pontjának kulcsán áll, nem csak az elérő teszteken. | a tesztek közötti globális állapot |
| R4 | **A futásidejű bemenetek külön, csomagonként** (D16): fájl, környezet, parancs, hálózat. A feloldhatatlan bemenet opaque, és UNVERIFIABLE. | a 6. pont adat- és környezeti sorai |

**Az R3 hangossága a szelektivitás rovására megy:** egy package bármely tesztjének változása a package összes besorolását érvényteleníti.
- A finomítás egy íráselemzés lenne (mely függvény írja a package-változót), és annak alapján csak a közös állapotot érintő tesztek számítanának.
- Ez új megfigyelő komponens; csak akkor javasoljuk (D17), ha a mért szelektivitás ezt indokolja.

**A futásidejű bemenetek (R4) két lehetséges forrása:**
- **a)** statikus: a literális útvonal, a `t.TempDir()`-ből származó útvonal (ehhez adatfolyam-elemzés kell, ez új komponens), a literális környezetiváltozó-név, a literális `go` parancs. Minden más opaque.
- **b)** megfigyelt: a Forms `trace.py` (`forms:tools/proof-plan/trace.py`) pinelt átvétele. Tesztenként strace alatt rögzíti a repón belül megnyitott, stat-olt és olvasott útvonalakat, a gyerekfolyamatokkal (`go list`) együtt. A temp-fájlokat csak megszámolja, a feloldhatatlan olvasás opaque. A környezeti változót és a hálózatot a strace nem látja, ezek statikusan maradnak: a literális név az `env`-be kerül, a nem loopback hálózat opaque.

## 5. A függőségi gráf

### 5.1 Forrás

**Az élek kizárólag a typeddeps-ből származnak, minden futáskor újra** (`-tests` móddal, hogy a tesztfüggvények és a tesztsegédek is csomópontok legyenek).
- A YAML `calls`/`references` mezőit nem használjuk élként, mert hiányosak (2.3).
- A megfeleltetés-riport kimutatja az eltérést a deklarált és a megfigyelt kapcsolatok között. Ez riport, nem javítás.

### 5.2 Ciklusok (E4)

**A Forms `merkle.py` SCC-kondenzációját vesszük át változtatás nélkül.**
- Egy ciklus tagjai közös kulcsot kapnak (`test_merkle.py:50-54`).
- **Következmény:** egy SCC bármely tagjának változása az SCC összes tagjának besorolását érvényteleníti. Ez konzervatív és helyes.
- **A riport SCC-méretet is közöl** (`largest_cycle`), mert egy nagy SCC a szelektivitást rontja, a helyességet nem.
- **A cidag-ba nem kerül objektumgráf**, mert a cidag a ciklust elutasítja. A cidag csak az objektumkulcs-dokumentum digestjét kapja inputként.

### 5.3 A régi és az új gráf (E5)

**Minden összevetés két teljes gráfon fut:** `G_old` a besorolás fáján, `G_new` a mostani fán. A `mutplan.decide` mintáját követi, mindkét indexszel:

| Eset | Felismerés | Eredmény |
|---|---|---|
| Az objektum törlődött | `o ∉ G_new` | `OBJECT_GONE`. A riport külön sorban rögzíti, mert a merkle-ci-ben ez hiányzott. |
| Az objektum saját forrása változott | `own_old ≠ own_new` | `CODE_CHANGED` |
| A lezárásban változott valami, a lezárásból objektum tűnt el vagy jelent meg, vagy egy él módosult | `in_old ≠ in_new` | `DEPENDENCY_CHANGED`. A törölt függőség az él és a kulcs változásán keresztül látszik. |
| Egy elérő teszt törlődött, új teszt éri el, vagy egy elérő teszt kulcsa változott | `R_old(o) ≠ R_new(o)` halmazként, vagy `in` eltér egy elérő teszten | `TEST_SET_CHANGED` (9.3) |
| Átnevezés | új ID | `OBJECT_GONE` és új objektum. Átnevezést nem következtetünk ki (`mci:DC-001.md:78`). |
| Új objektum | `o ∉ G_old` | Nincs besorolása, a túlélője UNRESOLVED |

## 6. Tesztkód, segédek, build-paraméterek, eszközök, környezet (E6)

| Tényező | Hová kerül | Indok / a Relay-ben talált eset |
|---|---|---|
| Tesztfüggvény | Saját csomópont a gráfban, kulccsal | typeddeps `-tests`, `entry` |
| Tesztsegéd (`_test.go` helper, pl. `newRig`, `refPolicy`, `eqWr`) | A lezárásba kerül, mert gráfcsomópont | A Forms-ban is így van (`build_evidence.closure`) |
| A teszt azonosítója | `(package import path, test name)` | **Nem csak a név:** a Forms `plan.py:178` több package esetén ütközne |
| TestMain, a tesztfájl `init()`-je, a package-szintű tesztváltozó | **A package minden tesztjének kulcsába** bekerül, mint package-globális tesztbemenet | Mert a Forms-ban a TestMain saját belépési pont, és a többi teszt lezárásában nem szerepel. A négy mért package-ben ma nincs TestMain; a szabály ettől még kötelező. |
| A package saját `testdata/` | **D16 óta megfigyelt** (R4): a package tesztjei által strace alatt érintett útvonalak állapota a `<pkg>#runtime` kulcsban | `hostsign/testdata/chain-and-interaction-vectors.json` |
| **Más package testdata-ja** (`../o1verify/testdata`, `../../pkg/cidag/testdata`) | **D16 óta megfigyelt**, ugyanígy: a repón belüli útvonal a package-től függetlenül a kulcsba kerül (KT3, KP8b) | `m5evidence`: `fixture_packages_test.go:22,189`, `ledger_bound_test.go:38`; `tools/cidag/main_test.go:27`. A mai `object_diff` és `tools/affected` ezt nem látja. |
| A teszt által futtatott külső parancs (`go list -deps ../..`) | **D16 óta megfigyelt**: a gyerekfolyamat olvasásai a saját munkakönyvtára szerint feloldva a `<pkg>#runtime`-ba kerülnek (KT1, KT2); a toolchainen kívüli program UNVERIFIABLE | `hostsign/arch_test.go:21-25` |
| Környezeti változó, amit a teszt olvas (`M5_DUMP_PACKAGE`) | A tesztfolyamat **teljes** környezete az `env` része (`test_process_environment`), így nincs szükség engedett listára | `m5evidence/dir_test.go:38` |
| Build tag, GOOS/GOARCH, `cic_test_seams` | Az `env`-ben (`build_tags`, `goos`, `goarch`). Az `object-id/1` `@build`-je az objektumot különbözteti meg. | A négy mért package-ben nincs, a repó máshol használja (`ffi_cgo`, `cic_test_seams`, `wasip1`, `linux`) |
| cgo, `go:embed`, reflect, `unsafe`, `go:linkname` | A typeddeps opaque csomópontot ad, a 7. pont szerint | `pkg/cicffi`, `cmd/relay/embedded.go` |
| `go.mod`, `go.sum` | `env` | A külső függőség a kulcsba csak ID-ként kerül be (`merkle.py` `external`) |
| Mérőeszköz-pinek (go-mutants, `objmutexec` go.sum), Go toolchain | `env` | Eszközváltáskor minden besorolás `TOOL_CHANGED` |
| Az extractor identitása (a typeddeps bináris sha256-ja és flagjei, a `merkle.py` sha256-ja) | `env` | A Forms `EXTRACTOR_MISMATCH` szabálya |
| A mutációs szabály és verziója | A mutáns-lokátorban (9.2) | A go-mutants ID-nak is része |

## 7. Hiányos vagy érvénytelen függőségi információ (E7)

**Alapszabály: ami nem ellenőrizhetően teljes, az soha nem ad kihagyást és soha nem visz át besorolást.** Az eredmény UNVERIFIABLE; tesztkiválasztásnál a FULL-ba eszkalál, a riportban STALE.

| Feltétel | Eredmény |
|---|---|
| A typeddeps hibával lép ki (package-hiba) | Nincs gráf, mindenre FULL. A Forms szabálya (`typeddeps/main.go:19-20`), kisebb gráf soha. |
| Egy csomópont INCOMPLETE vagy opaque a lezárásban | Ennek a lezárásnak minden objektuma és tesztje UNVERIFIABLE |
| Az objektum megfeleltetése nem `MATCH` (N7) | UNVERIFIABLE |
| A YAML nem parse-olható, vagy séma szerint hibás (N6) | Az abban a fájlban lévő objektumok UNVERIFIABLE-k |
| A mutáns attribúciója átvágott vagy hiányzik | UNVERIFIABLE (`MUTANT_SPAN_CUTS_OBJECT` mintájára) |
| Hiányzik vagy nem egyezik az `env` valamely mezője, vagy ismeretlen az értéke | UNVERIFIABLE. Az ismeretlen nem egyenlő semmivel (`forms:mutplan.same_tool`). |
| Az objektumkulcs-dokumentum hiányzik, olvashatatlan, vagy más fára szól | FULL (`select_tests.py:99-112` mintája) |
| Változott a `go.mod`/`go.sum`, a `.gremlins.yaml` vagy a kapulogika | FULL (a meglévő `mutation_plan.full_reasons`) |

**A nightly FULL változatlan marad**, és a kiválasztás igazságforrása.

## 8. Ami nem okozhat objektumhash-változást (E8)

Az `own`, az `in` és az `env` **nem** olvassa a következőket:
- `.mutation-expect.json`, az expect-riport és a bizonyítékfájlok;
- a scheduler: worker-szám, `jobs`, költségtábla, min/max feladatidő, a feladatokra bontás, a sorrend, a lease és a policy;
- a `task_id`, a `plan_digest` és a katalógus sorrendje;
- dokumentáció és Markdown; a companion YAML leíró mezői (`description`, `tags`). A YAML csak a megfeleltetésen keresztül hat: egy deklaráció hiánya UNVERIFIABLE-t ad, nem hashváltozást.
- a mérés eredménye (`ev`).

**Ez kontrollal bizonyítandó** (K-INV, 11. pont). A mai futásszintű `input_merkle_hash` a `tree` miatt mindezekre reagál; az objektumkulcs nem fog.

## 9. A 337 besorolás szelektív érvénytelenítése (E9)

### 9.1 A bejegyzés kötése

Az expect-bejegyzés `input` mezője új, verziózott formát kap (`scope: "object"`; a séma `mutation-expect/2`). A régi `scope: "run"` bejegyzések olvashatók maradnak, és továbbra is STALE-ek.

```json
"input": {
  "scope": "object",
  "object_id": "go:centralrelay/pkg/m5evidence.parseLedger",
  "own": "<src_sha256>",
  "in": "<merkle.py kulcs>",
  "env": "sha256:<környezeti kulcs>",
  "tests": {"<pkg>.<TestName>": "<a teszt merkle.py kulcsa>", "...": "..."},
  "locator": {"rule": "return-empty-slice", "rule_version": 1, "rel_start": 812, "rel_end": 830,
              "original": "<sha256>", "replacement": "<sha256>", "ordinal": 1},
  "tree": "<a besorolás fája, csak audit>"
}
```

A `tests` az objektumot elérő tesztek kulcsa, a `G_old` szerint. A `tree` csak audit-célú; a döntés nem olvassa.

### 9.2 A mutáns-lokátor (N9)

**Feladata:** egy régi besorolás mutánsát megtalálni az új katalógusban, a fájlszintű go-mutants ID nélkül.
- **A lokátor mezői:** `(object_id, rule, rule_version, rel_start, rel_end, original, replacement, ordinal)`.
  - A `rel_*` a mutáns bájt-offsetje az objektum szakaszának elejétől.
  - Az `original` és a `replacement` a katalógus szövegeinek sha256-ja.
- **A lokátor csak `own_old = own_new` mellett értelmes.** Ekkor az objektum bájtjai azonosak, így a relatív offset stabil.
- **Ha az új katalógusban nem pontosan egy mutáns illeszkedik:** `MUTANT_NOT_FOUND` vagy `MUTANT_AMBIGUOUS`, és az eredmény UNVERIFIABLE.
- **Ellenőrzés:** a lokátor és a go-mutants ID között az adott katalógusban bijekció van (K2-minta, `forms:C-STABLE-MUTANT-ID-PLAN.md` §5).

### 9.3 A döntés

Egy besorolás akkor **CARRIED** (átvitt), ha az alábbi **mind** teljesül. Az első sérülő feltétel adja az ok-kódot:

| # | Feltétel | Ok-kód, ha sérül |
|---|---|---|
| 1 | Az `env` azonos (eszközpinek, toolchain, platform, build-paraméterek, extractor) | `ENV_CHANGED` / `TOOL_CHANGED` |
| 2 | `o ∈ G_new`, és a megfeleltetés `MATCH` mindkét oldalon | `OBJECT_GONE` / `UNVERIFIABLE_OBJECT` |
| 3 | A lezárásban nincs INCOMPLETE vagy opaque csomópont, egyik oldalon sem | `UNVERIFIABLE_CLOSURE` |
| 4 | `own_old = own_new` | `CODE_CHANGED` |
| 5 | `in_old = in_new` | `DEPENDENCY_CHANGED` |
| 6 | **`R_old(o) = R_new(o)`, és minden teszt kulcsa azonos.** Az R3 (4.3) szerint `R(o)` a package összes tesztbelépési pontja, a TestMain és a tesztfájlok `init`-jei; a futásidejű bemenetek (R4) is ide tartoznak | `TEST_SET_CHANGED` / `RUNTIME_INPUT_CHANGED` |
| 7 | A lokátor pontosan egy új mutánst talál | `MUTANT_NOT_FOUND` / `MUTANT_AMBIGUOUS` |
| 8 | A bejegyzés `validity.conditions` mezői nem hivatkoznak megváltozott tényezőre | `CONDITION_CHANGED` |
| 9 | A bizonyítékfájlok sha256-ja egyezik (a meglévő validáció) | elutasítás, `EVIDENCE` |

**A 6. feltétel a Forms `mutplan`-jének fordítottja.** Megölt mutánsnál elég, ha a régi elérő tesztek megmaradnak (`ta ⊆ tb`). **Túlélőnél egy új vagy megváltozott teszt megölheti a mutánst, ezért egyenlőség kell.**
- Ez a 7. és a 8. kör között ténylegesen előfordult: az új tesztek 6 mutánst öltek meg, és 2 NOT COVERED mutánst LIVED-dé tettek.
- Ezek a 6. feltétel miatt helyesen elesnek.

**Ami átvitt (CARRIED), az csak riport:**
- a besorolás státusza (PROPOSED vagy ACCEPTED) nem változik;
- a nyers verdict és a mérés változatlan;
- a CARRIED bejegyzés ugyanúgy újramérendő, mert a mérés kihagyása D10, és az HOLD.

Az átvitt bejegyzés új `input` mezőt kap az új kulcsokkal, és egy `carried_from` hivatkozást a régire. Ezt csak egy kifejezett, auditált `carry` lépés írhatja, nem a builder; a tulajdonos 2026-12-23-i feltétele szerint ez nem automatikus átkötés. A riport megmutatja, mi vihető át; az átírás külön, ellenőrzött lépés.

### 9.3a Szigorítások (A1–A4, a tulajdonos elfogadta)

A fenti táblázat változatlan; az alábbiak szigorítják, egyik sem lazít rajta.

- **A1 (6. feltétel):** `R(o)` minden olyan package, amelynek teszt-binárisa tartalmazza `pkg(o)`-t (`object-keys/1` `test_binaries`, R5). Az objmutexec egy mutánst minden lefedő package tesztjeivel mér. Ha egy ilyen package kulcsolatlan vagy nem COMPLETE: `TEST_SET_UNKEYED`.
- **A2 (1. feltétel):** a végrehajtó forrása (`tools/objmutexec/*.go`, tesztek nélkül) az `env` része. Ha változik: `TOOL_CHANGED`.
- **A3 (új feltétel a 6. után):** a tranzitív, nem teszt hívók `src_sha256` értékeinek hash-e. Ha változik: `CALLERS_CHANGED`; ha hiányzik: `CALLERS_UNKNOWN`.
- **A4 (8. feltétel):** az indoklás és a `validity` `file.go:N[-M]` hivatkozásai a régi gráf csomópontjaira oldódnak fel.
  - A hivatkozott csomópont `in` kulcsa nem változhat: `CONDITION_CHANGED`.
  - Ha nem COMPLETE: `CITATION_UNVERIFIABLE`.
  - Ha nem oldható fel, és nincs benne sem a lezárásban, sem a hívók között: `CITATION_UNRESOLVED`.
  - Típus nélküli feltétel: `CONDITION_UNTYPED`. Ezt a v2 `validity.factors` mezője tipizálja.
  - A lezárásban vagy a hívók között lévő hivatkozást az 5. feltétel, illetve az A3 már őrzi (`COVERED`).

### 9.4a Helyesbítés (a P1B.5 mérése után)

A 9.4 becslése túl optimista volt; a táblázatot nem írom át. **A mért eredmény a `p1b-evidence/README.md` P1B.5 szakaszában van.** A becslés két okból tévedett:
- már az R3 szerint is a package bármely, tesztből elért változása a package összes bejegyzését érvényteleníti;
- az A1 óta minden olyan package teszt-binárisa számít, amely a `pkg(o)`-t linkeli. A `cmd/relay`, a `cmd/o1verify`, a `core/cabinet` és a `pkg/o1verify` teszt-binárisa szinte minden package-et linkel, ezért ezek kulcsolhatósága minden bejegyzés felső korlátja.

A mérés szerint **változás nélkül is csak 1/337 vihető át**. Ennek oka nem a döntési szabály, hanem a kulcsolhatóság.

### 9.4 Mire számítható a 337 bejegyzésnél

| Változás | A sérülő feltétel | Érintett bejegyzések |
|---|---|---|
| Dokumentáció, expect-lista, scheduler, más package | — | 0. Ma 337. |
| A `ledger.go` egyik, a `parseLedger` lezárásán kívüli függvénye | — | 0. Ma a fájl mind a 122 bejegyzése új ID-t kap. |
| A `parseLedger` törzse | 4 | A `parseLedger` 115 bejegyzése, és mindazoké, akiknek a lezárásában benne van |
| Új vagy megváltozott teszt a package-ben | 6 | Az R3 miatt a package összes bejegyzése (a `pkg/m5evidence`-ben 313). Ez a szelektivitás fő korlátja; a finomítás D17. |
| go-mutants pin vagy Go toolchain | 1 | Mind a 337, helyesen |

A 60 objektumon a szelektivitás a lezárások méretén múlik. **A tényleges arányt a kontrollkorpusz méri (12. pont), nem ez a becslés.** Egy nagy SCC vagy egy széles tesztsegéd az arányt rontja, a helyességet nem.

### 9.5 A P1B.6 vizsgálatai (csak riport)

Az 1/337 szelektivitás és a P1B.5 sikertelen kontrolljai változatlanul megmaradnak. Az alternatív modellek külön kísérletben futottak; az A1–A4 nem lazult.

| Modell | Átvihető (a 337-ből, változás nélkül) | Falszifikátor |
|---|---|---|
| A1–A4 (érvényben) | 1 | — |
| A1 + R (szűkített reflection) + E2 (go:embed tartalom szerint) | 1 | — |
| T (tesztenkénti statikus függés) + R + E2 | 13 | tesztenkénti lefedettség: 0 lefedett pár a statikus lezáráson kívül |
| S (csak a szemantikai állítás tartománya, A4 teljesen) | 243 | FULL `c34274e`: 0 KILLED az átvittek között |

A FULL–DELTA a 6 valós páron: FALSE_SKIP 0, FALSE_CARRY 0. A részletek a `p1b-evidence/README.md` P1B.6 szakaszában vannak.

### 9.6 A P1B.7 kontrollkorpusza (csak riport)

A 20 beültetett esetet CI-ben, saját FULL-lal mértük. Az elvárások a futás előtt rögzítve; a három modellt ugyanazon a nyers evidencián értékeltük.

| Modell | Kihagyható teszt | FALSE_SKIP | Átvitt mutáns | FALSE_CARRY |
|---|---|---|---|---|
| A1–A4 | 793 / 51 221 | 0 | 1416 / 122 020 | 0 |
| T | 30 907 / 51 221 | 0 | 8574 / 122 020 | 0 |
| S (a 337-en) | — | — | átlag 241,6 / 337 | 0 nyers változás |

- **A T nem látja a TestMain-t** (C08), és tesztenként szűkebb, mint az A1–A4.
- **A sorszám-hivatkozás objektumon belüli elcsúszását semmi nem látja** (C18), az object-id/1 tipizálás sem.

Részletek: `p1b-evidence/README.md`, P1B.7.

## 10. A YAML-hiány kezelése

**A 337 bejegyzésből 313 egy companion nélküli package-ben van** (`pkg/m5evidence`). A 60 objektumból csak 4 deklarált.

Az E1 elv miatt ezek objektumai `OBSERVED_NOT_DECLARED`-ek, így a besorolásuk szelektíven nem vihető át.

**Javaslat (D12):** a companionokat a meglévő generátorral (`tools/go.meta.gen.py`) pótoljuk.
- Csak a négy mért package-ben, kizárólag a forkban.
- Tartalmi kézi szerkesztés nélkül, amit a generátor ad.
- Ezt utána az N6 validálja és az N7 megfelelteti.

**A generátor két ismert hibája:**
- a név szerinti merge kétértelmű, ha egy metódusnév több receivernél előfordul;
- a törölt objektumot csendben eldobja.

Mindkettő `AMBIGUOUS` vagy `DECLARED_NOT_OBSERVED` lesz a riportban; a generátort nem javítjuk a P1B-ben.

## 11. Kontrollok

### 11.1 Pozitív kontrollok (a kulcsnak mozdulnia kell, a besorolásnak el kell esnie)

| # | Beavatkozás | Elvárt |
|---|---|---|
| KP1 | Egy besorolt objektum törzsének egy bájtja | `CODE_CHANGED`, pontosan ennél az objektumnál és az őt elérőknél |
| KP2 | Egy függvény a lezárásban (egy hívott függvény) | `DEPENDENCY_CHANGED` a lezárás minden objektumánál |
| KP3 | Egy konstans vagy egy típus mezője a lezárásban | `DEPENDENCY_CHANGED` |
| KP4 | Új teszt, amely eléri az objektumot | `TEST_SET_CHANGED` |
| KP5 | Egy elérő tesztsegéd törzse | `TEST_SET_CHANGED` |
| KP6 | Egy elérő teszt törlése | `TEST_SET_CHANGED` |
| KP7 | TestMain hozzáadása a package-hez | A package minden tesztjének kulcsa mozdul |
| KP8 | Egy olvasott testdata-fájl, a saját és a más package-é | Az olvasó tesztek kulcsa mozdul, vagy opaque → UNVERIFIABLE |
| KP9 | Egy besorolt objektum törlése, átnevezése | `OBJECT_GONE`, külön riportsorban |
| KP10 | go-mutants pin, Go-verzió, build tag, GOOS | `TOOL_CHANGED` / `ENV_CHANGED`, mind |
| KP11 | Egy ciklus egyik tagja | Az SCC minden tagja |
| KP12 | Interfész-implementáció hozzáadása, amelyen keresztül az objektum hív | `DEPENDENCY_CHANGED` (a typeddeps interfész-éle) |

### 11.2 Invariancia-kontrollok (a kulcs nem mozdulhat)

| # | Beavatkozás | Elvárt |
|---|---|---|
| K-INV1 | A `.mutation-expect.json`, egy bizonyítékfájl, egy Markdown | Minden `own`, `in` és `env` byte-azonos |
| K-INV2 | A worker-szám, a `jobs`, a költségtábla, a min/max feladatidő, a policy | Byte-azonos (P0 I8) |
| K-INV3 | Egy, a lezáráson kívüli függvény ugyanabban a fájlban | A többi objektum `own`-ja és `in`-je byte-azonos; a lokátor ugyanazt a mutánst találja, pedig a go-mutants ID változott |
| K-INV4 | Komment vagy üres sor a fájlban az objektumon kívül | Byte-azonos |
| K-INV5 | Nyolc különböző `PYTHONHASHSEED` és két független futás | Byte-azonos (`forms:test_merkle.py:77-91`) |
| K-INV6 | A companion YAML leíró mezője | Byte-azonos |

### 11.3 Negatív kontrollok (a hibás bemenetnek el kell buknia)

| # | Hibás bemenet | Elvárt |
|---|---|---|
| KN1 | A typeddeps package-hibával lép ki | FULL, nincs kihagyás |
| KN2 | Opaque csomópont a lezárásban (reflect vagy `go:embed` beültetve) | UNVERIFIABLE |
| KN3 | Hiányzó vagy séma szerint hibás companion; a meglévő `recompute.yaml` | UNVERIFIABLE az érintett objektumokra |
| KN4 | Kétértelmű megfeleltetés (azonos metódusnév két receiverrel) | `AMBIGUOUS`, UNVERIFIABLE |
| KN5 | Meghamisított `own` vagy `in` a bejegyzésben | Nem CARRIED |
| KN6 | Hiányzó `env`-mező, vagy ismeretlen értékű | UNVERIFIABLE |
| KN7 | Egy lokátor két mutánsra illeszkedik | `MUTANT_AMBIGUOUS` |
| KN8 | Az objektumkulcs-dokumentum más fára szól | FULL |
| KN9 | Beültetett hiba a kiválasztóban: egy élt eldob | A kontrollkorpuszon a FULL-lal való összevetés elkapja (FALSE_SKIP) |
| KN10 | Beültetett hiba: a tesztfeltétel `⊆` az `=` helyett | A KP4 piros |
| KN11 | Beültetett hiba: a TestMain kimarad a package-kulcsból | A KP7 piros |
| KN12 | A régi gráf nélkül futó összevetés | A KP9 és a KP6 piros |

## 12. FULL–DELTA összehasonlítás

- **Igazságforrás:** a FULL, vagyis a teljes tesztfutás és a teljes mutációs mérés (a nightly és a kutatási referencia-baseline mintájára).
- **A DELTA itt csak kiválasztás és riport.** Mérést nem hagy ki, mert az D10, HOLD. A kiválasztást a FULL-lal vetjük össze.
- **A kontrollkorpusz:** legalább 20 előre rögzített változtatás a fork egy ágán, ismert hatással. A 11.1 és a 11.2 esetei, valamint 6 valós commitpár a P1A-ból (pl. `ddcd0a4` → `c34274e`).
- **Minden esetben:**
  1. **FULL:** minden teszt és a négy package teljes mutációs mérése a `G_new` fáján;
  2. **DELTA:** a kiválasztott tesztek és a CARRIED / érvénytelenített besorolások.
- **Összevetés tesztenként:**
  - **FALSE_SKIP:** a teszt kimarad, de a FULL-ban más az eredménye, vagy megváltozott a kulcsa;
  - **UNNECESSARY_RUN:** a teszt lefut, pedig nem kellett volna.
- **Összevetés besorolásonként:**
  - **FALSE_CARRY:** CARRIED a besorolás, de a FULL-ban a mutáns nem a besorolásnak megfelelő státuszú (pl. KILLED);
  - **UNNECESSARY_INVALIDATION:** érvénytelenítettük, de minden feltétel valójában teljesült volna.
- **Mérőszámok külön nevezőkkel**, a `mci:EXP-001-v1.2.md:44-62` mintájára, tesztszám és élszám összevonása nélkül:
  - a kiválasztás aránya;
  - az átvitt besorolások aránya;
  - a döntés költsége (typeddeps és `merkle.py` futásideje).

## 13. Mérhető elfogadási kritériumok

| Kritérium | Küszöb |
|---|---|
| FALSE_SKIP a kontrollkorpuszon | 0 (P1B.7, 20 eset: 0) |
| FALSE_CARRY a kontrollkorpuszon | 0 (P1B.7, 20 eset: 0) |
| Pozitív kontrollok (11.1) | 12/12 a várt ok-kóddal |
| Invariancia-kontrollok (11.2) | 6/6 byte-azonos |
| Negatív kontrollok (11.3) | 12/12 elbukik a várt módon |
| Lokátor ↔ go-mutants ID bijekció egy katalógusban | 100%, a teljes 6101-es katalóguson |
| Megfeleltetés-riport a négy package-re | 100% objektum besorolva (MATCH / DECLARED_NOT_OBSERVED / OBSERVED_NOT_DECLARED / AMBIGUOUS); a MATCH aránya közölve |
| Determinizmus | Két független futás és 8 hash-seed mellett byte-azonos `object-keys/1` (P1B.7: teljesül) |
| A 337 bejegyzés riportja egy valós változáson (`ddcd0a4` → `c34274e`) | Minden bejegyzés pontosan egy ok-kódot vagy CARRIED-et kap; a CARRIED + az érvénytelenített = 337 |
| Production kapuk, küszöbök, `.mutation-baseline.json`, nightly | Byte-azonos (digest) |
| Mérés kihagyása | 0 (a DELTA nem hagy ki mérést) |
| Az expect-lista státusza | Minden bejegyzés PROPOSED marad, vagy az, amit a tulajdonos ACCEPTED-re állított |
| A szelektivitás | Mérve és közölve, nem küszöb: a P1B a helyességet bizonyítja, a megtakarítás P3-kérdés |

## 14. Döntést igénylő pontok

| ID | Kérdés | Javaslat |
|---|---|---|
| D2 (jóváhagyva) | A Forms `typeddeps` és `merkle.py` átvétele | **Pinelt átvétel másolat nélkül.** A Forms `3656153` commitjáról töltjük le, és ellenőrizzük a `merkle.py`, valamint a `typeddeps` forrásának sha256-ját (a merkle-ci `research-core.lock.json` mintájára). A typeddeps-et kétszer építjük, `cmp`-vel (`forms:proof-plan.yml:89-104`). |
| **D12** (új) | Companion YAML a `pkg/m5evidence`-hez (48 fájl) és a `pkg/hostsign` hiányzó fájljaihoz, a meglévő generátorral, a forkban | GO-t javaslok, kézi tartalom nélkül. Nélküle 313 bejegyzés nem vihető át (10. pont). |
| **D13** (új) | **A typeddeps Go 1.27.2-t igényel, a Relay pinje `go1.26.12`.** Új eszközverzió. | **a)** Go 1.27.2 csak az extractornak, ellenőrzött checksummal; a mérés `go1.26.12`-n marad. A gráf a 1.27-es `go/types`-ból jön; az eltérés a kontrollkorpuszon mérendő. **b)** A typeddeps fordítása `go1.26.12`-vel, a `go` direktíva leszállításával, ha a forrás engedi. Ez a Forms-eszköz módosítása, ezért nem javaslom. Az **a)**-t javaslom. |
| **D14** (új) | Az expect-lista sémája `mutation-expect/2` (`scope: "object"`), a `carry` lépés auditált átírással | GO, csak riport, a 9.3 szerint |
| **D15** (új) | Új kontrollkorpusz-ág a forkban (`research/cir-01-p1b-corpus`), a 20+ beültetett változtatással | GO, csak a forkban |
| **D16** (új, a P1B.3a után) | A tesztek futásidejű fájl- és parancsbemeneteinek forrása (R4) | **b)**: a Forms `trace.py` pinelt átvétele, a strace verziója az `env`-ben rögzítve. Ez új eszközfüggés (strace 6.19 a gépen; a GitHub runneren telepítendő), ezért külön döntés. Az **a)** új adatfolyam-elemző komponenst igényelne. |
| **D17** (új, a P1B.3a után) | Az R3 finomítása íráselemzéssel | Most nem. Az R3 konzervatív és helyes; a finomításról a mért szelektivitás alapján döntsünk. |
| **D18** (új, a P1B.3 után) | A csak stat-olt (meg nem nyitott) útvonal kulcsa a megfigyelőben: a tartalma (most), vagy a típusa és a létezése | A K-INV6 mutatta meg: a hostsign `go list`-je 434 YAML-t stat-ol, így egy leírás változása érvényteleníti a hostsign besorolásait. A javaslat: a típus és a létezés, egy KT-kontrollal, amely a stat eredményén ágazó tesztet UNVERIFIABLE-ként vagy mozdulóként mutatja. Új bizalmi feltételezés, ezért külön döntés. A mostani változat konzervatív. |
| **D18b** (a 0.2 kérésére, a vizsgálat után) | A `go list` gyerekfolyamat tipizált, megfigyelt állapotobjektumként (`go-list-output/1`) a fájlszintű trace helyett | A vizsgálat (`p1b-evidence/golist/`) 5 kontrollból 4-et teljesített; a G-POS2 hibás előfeltétel miatt bukott el, ez dokumentálva van. A szabály öt feltétele a `p1b-evidence/README.md`-ben. Bevezetése új bizalmi feltételezés (a teszt csak a kimenetet olvassa), ezért külön döntés. **0.3: GO kísérleti, riportáló mechanizmusként**; az elsődleges kulcs nem változik. |
| D10 (HOLD) | Mérés kihagyása egy CARRIED besorolás vagy egy kiválasztatlan teszt miatt | HOLD marad. A P1B ehhez csak az evidenciát adja. |

## 15. Bizonyítási határok

- **A typeddeps éleinek teljessége csak a vizsgált mechanizmusokra igazolt** (`forms:README.md:40-42`; `qualify.py:31-32`). Nem igazolt: a type setek, az interfészen át hívott generikus metódusok, a package-eken átnyúló példányosítás.
  - Ahol a typeddeps opaque-ot jelez, ott fail-safe a viselkedés.
  - **Ahol nem jelez, de hiányzik egy él, ott a hiba csak a FULL-összevetésben látszik.** Ezért kell a kontrollkorpusz, és ezért marad a D10 HOLD.
- **A 0 FALSE_CARRY és a 0 FALSE_SKIP a kontrollkorpuszra és a négy package-re korlátozott állítás** (a `mci:` dossier határa: „bounded to the recorded mutation/input population”). Nem általános bizonyíték.
- **Futásidejű függőségek:** a tesztek fájl-, hálózat- és környezetolvasását nem követjük futásidőben (nincs strace). A statikusan nem feloldható olvasás opaque. Egy olyan olvasás, amely statikusan feloldhatónak látszik, de futáskor mást olvas, nem bizonyítottan kizárt.
- **A mutáns-lokátor csak változatlan `own` mellett** azonosít. A megváltozott objektumban lévő mutánst soha nem kíséreljük meg újra azonosítani.
- **A besorolás tartalmi helyességét a mechanizmus nem bizonyítja**: azt az átnézés és a tulajdonos elfogadása adja. A mechanizmus csak azt állítja, hogy a besorolás bemenete nem változott.
- **A kanonizálási eltérés** (`ensure_ascii`, 2.3) a régi digesteket nem érinti. Az új kulcsok a `quality_gate.canonical_digest` profilját használják; a régi dokumentumokat nem számoljuk újra.

## 16. Implementációs sorrend (a jóváhagyás után)

| Lépés | Tartalom | Kimenet | Kontroll |
|---|---|---|---|
| P1B.0 | D12: companionok a négy package-re, a generátorral | YAML-ok | — |
| P1B.1 | N6 YAML-validáció; N7 megfeleltetés-riport | riport | KN3, KN4 |
| P1B.2 | A Forms-eszközök pinelt beszerzése és reprodukálható építése (D2, D13) | ellenőrzött bináris | sha256, kettős építés |
| P1B.2a | K4: a kiválasztott fájlok, build-paraméterek és csomagok egyezése a két toolchainnel | egyezési riport | eltérés → FULL |
| P1B.3a | K3: a direktívák, az init és a globális állapot vizsgálata; a 4.3 kitöltése | vizsgálati riport, kontrollok | KP1–KP3, és a 4.3 saját kontrolljai |
| P1B.3 | N8 `object-keys/1`: `own`, `in`, `env`, a tesztkulcsok a TestMain-, testdata- és opaque-szabályokkal | dokumentum | KP1–KP12, K-INV1–6, KN1–2, KN6, KN8 |
| P1B.4 | N9 lokátor és a bijekció-ellenőrzés a teljes katalóguson | riport | K-INV3, KN7 |
| P1B.5 | N10 szelektív kiértékelés a `mutation_expect.py`-ban (`mutation-expect/2`), csak riport; a `carry` lépés külön | riport | KN5, KN10, KN12 |
| P1B.6 | N11 fail-safe tesztkiválasztó, csak riport | tesztterv | KN9, KN11 |
| P1B.7 | Kontrollkorpusz (D15) és a FULL–DELTA összevetés | összevetési riport | 13. pont |
| P1B.8 | `P1B-EREDMENY.md`, a bizonyítási határokkal | dokumentum | — |

**Minden lépés riport.** Egyik sem hagy ki mérést vagy tesztet, egyik sem módosít kaput, küszöböt vagy a nightly-t.
