# P1B evidencia

A terv: [`../P1B-TERV.md`](../P1B-TERV.md). Minden lépés csak riport: nem hagy ki mérést vagy tesztet, és nem módosít kaput.

## P1B.0 — companionok (D12)

`companion-provenance.json`: 64 generált companion (`pkg/m5evidence` 48, `pkg/hostsign` 16).
- A meglévő generátorral készültek (`tools/go.meta.gen.py --parser ast`), kézi tartalom nélkül. A meglévő companionokhoz nem nyúltunk.
- A proveniencia rögzíti a generátor fájljainak sha256-ját, a generálás commitját (`23751a0`), valamint fájlonként a forrás és a YAML sha256-ját.

**K2:** ezek a companionok egyik korábbi mérési fának sem részei (1–8. kör). Egy régi fára épített gráf deklarált oldala ezért mindig `RECONSTRUCTED`. A riport ezt külön jelzi, és megnevezi, melyik commitból jön a deklarált oldal.

## P1B.2 — a Forms-eszközök (D2, D13a)

**A lock:** `scripts/forms_tools.lock.json`.
- A Forms `3656153` commitjából 5 fájl sha256-ja.
- Az extractor toolchainje: `golang.org/toolchain@v0.0.1-go1.27.2.linux-amd64`, `h1:N6Xv/1OL…`. Ez egyezik a sum.golang.org bejegyzésével, és a lokális zip dirhash-ével.

**A beszerzés** (`scripts/forms_tools.py fetch`) a git objektumokból olvas, nem a munkafából. Minden fájlt a lockhoz mér.

**Az építés** (`build`):
- Kétszer építünk, két külön útvonalra, `CGO_ENABLED=0 -trimpath -buildvcs=false`, `GOFLAGS=-mod=readonly`; a két bináris byte-azonos.
- A typeddeps függőségei a typeddeps go.sum-ja szerint ellenőrzöttek (`go mod verify`: all modules verified).
- Az eredmény: `extractor-identity.json`, a typeddeps sha256-ja `cd9ff8d2…`.

**Az elkülönítés (K4):** az extractornak saját Go-ja (go1.27.2), modul-cache-e és build-cache-e van. A mérés `go1.26.12`-vel és a saját környezetével fut. A szkriptek a két környezetet `env -i`-vel, egymástól függetlenül töltik be.

## P1B.2a — a két toolchain ugyanazt választja-e ki (K4)

**A mért package-ek lezárása** (`extractor-check.json`), `go list -json -deps -test ./pkg/m5evidence ./pkg/hostsign ./pkg/principal ./tools/cidag`:
- **EQUAL, 35 package, 0 eltérés**, a külső függőségekkel (testify, yaml) együtt.
- Összevetve: a `GoFiles`, `CgoFiles`, `TestGoFiles`, `XTestGoFiles`, `EmbedFiles`, `IgnoredGoFiles`, a három import-lista, az embed-minták, a build-kontextus (GOOS, GOARCH, CGO_ENABLED, GOFLAGS, GOEXPERIMENT, GOAMD64) és a build tagek.
- **A cache-útvonalak** a környezet saját cache-gyökeréhez képest szerepelnek. A generált testmain tartalomcímzett neve megmarad, tehát egy más tartalmú fájl továbbra is eltérés.

**A standard könyvtár tranzitív lezárása eltér**: a mérésben 2 package van, ami az extractorban nincs, az extractorban 13, ami a mérésben nincs (például az `encoding/json/v2` belsői).
- Ez a Go-verzióból következik.
- A standard library nincs a gráfban: a kulcsba egy standard package csak az azonosítójával kerül.
- Külön jelentjük, és bizonyítási határ.

**A teljes modulra** (`extractor-check-all.json`, `./...`) 14 eltérés van, mind 4 külső package-ben, go-verzióhoz kötött build-feltétellel: `golang.org/x/net/http2`, `golang.org/x/net/idna`, `golang.org/x/text/unicode/bidi`, `golang.org/x/text/unicode/norm`. A modul saját package-einél nincs eltérés.

**Következmény:** a typeddeps-et pontosan a mért package-ek lezárásában lévő 18 modul-package-re futtatjuk (`closure-packages.txt`), mert erre az egyezés teljes. A szabály: ha eltérés van, az extractor kimenete UNVERIFIABLE, és FULL fut.

**A typeddeps a 18 package-en** (`-tests`):
- 2605 csomópont, mind COMPLETE, egyik sem opaque;
- 1309 tesztcsomópont, ebből 667 belépési pont (`Test…`, `Fuzz…`).

## P1B.1 — a deklarált és a megfigyelt modell (N6, N7, K1)

A riport: `correspondence.json`, a négy mért package.

| | Eredmény |
|---|---|
| Companion-validáció (`go.meta.schema.yaml`) | 81/81 OK |
| MATCH | 1083 |
| OBSERVED_NOT_DECLARED | 41, mind a `pkg/hostsign` korábbi, nem generált companionjaiban (pl. `Engine.handle`, `Policy.withHeld`, `bindValue`) |
| DECLARED_NOT_OBSERVED / AMBIGUOUS | 0 / 0 |
| Deklarált kapcsolat, ami nem figyelhető meg | 26, mind a régi hostsign companionokban; pl. az `Engine.Handle` a refaktor előtti hívásait deklarálja |
| Megfigyelt, nem deklarált kapcsolat | 6594 (a companion csak a package-en kívüli, exportált hívottakat rögzíti) |

**A 337 expect-bejegyzés:**
- 326 MATCH objektumban van (56 objektum);
- 11 négy OBSERVED_NOT_DECLARED hostsign objektumban; ezek UNVERIFIABLE-ek maradnak.

**A kapcsolatok összevetésének formátumszabályai** (nem lazítás):
- a pont nélküli név (a generátor a metódushívást receiver nélkül írja) akkor egyezik, ha egy megfigyelt él utolsó tagja pontosan ez a név;
- a package neve az import-útvonal utolsó tagja, a `gopkg.in` `.vN` utótagja és a `/vN` elem nélkül.

**A kulcsképzés átmeneti prototípus (K1).** A kulcs a megfigyelt éleken áll. A companion kapcsolatai ma ehhez kevesek: csak exportált, package-en kívüli hívottakat tartalmaznak, és nincs bennük gépileg ellenőrizhető él. A deklarált kapcsolatok elsődlegessége a YAML-séma bővítését kívánja, ez külön döntés.

## A D12 kiegészítése — a hostsign régi companionjainak frissítése

**Eszköz:** `scripts/companion_merge_check.py`.
- A frissítést a meglévő generátor `--merge` módja végzi, és a szkript minden companiont összevet a frissítés előtt és után.
- **Elutasítás** (a companion visszaáll a korábbi bájtjaira):
  - egy kézi mező megváltozása (`tags`, `category`, `used_in`, `related_nodes`, `implements`);
  - két azonos nevű objektum (a generátor név szerint párosít, így az egyik kézi mezői a másikra kerülhetnének);
  - parse-hiba.
- **Riportolva, megtartva:**
  - a forrásból eltűnt, eldobott deklaráció (`STALE_DECLARATION`);
  - eldobott kapcsolat (`RELATION_REMOVED`);
  - leírás, amelyet a doc-komment felülírt;
  - új objektum.

**Eredmény** (`companion-merge.json`), a 12 régi companionra:
- 7 frissült, 4 nem változott, 1 elutasítva (`engine_reachable_test.yaml`: két `Read` metódus, `errReader` és `deadlineReader`). Ez generátor-korlát; a companion változatlan maradt.
- Kézi mező nem változott; `STALE_DECLARATION`: 0.
- 41 új objektum; ez pontosan a korábbi 41 OBSERVED_NOT_DECLARED.
- 4 eldobott kapcsolat: például az `Engine.Handle` 20 hívása, amelyek a refaktor óta a `handle`-ben vannak.
- 4 leírás a forrás jelenlegi doc-kommentjére frissült.

**A megfeleltetés a frissítés után** (`correspondence.json`; a korábbi: `correspondence-before-merge.json`):
- **1124/1124 MATCH**, a **337 expect-bejegyzésből 337** MATCH-objektumban van;
- a deklarált, de nem megfigyelt kapcsolatok száma 26-ról 7-re csökkent.

**A maradék 7 egyetlen ok következménye:** mind függvény típusú struct-mezőn át hívódik: `Marker.Take`, `Marker.Seal`, `Config.Keys`, `Config.Egress`, `Config.Now`, `Config.Evidence`, `Prepared.Authorize`.
- A generátor ezeket hívásnak írja. A typeddeps csak a struct típusára mutató élt látja (`hostsign.Marker`, `hostsign.Config`), mert a cél futás közben dől el.
- **Bizonyítási határ:** a hívott függvény implementációja nincs a hívó lezárásában. Azé a lezárásában van, aki a mezőt beállítja: a tesztben a teszt, a `New`-ban a `New`.
- Ezért egy mutáns túlélőbesorolását ilyenkor a tesztek kulcsai fedik le, nem az objektum saját kulcsa. Az R3 szerint ezek a package összes tesztjére kiterjednek.
- A P1B.3 kontrolljai közé felvettük: KT11, a tesztben átadott függvényérték változása.

**Formátumbeli megfigyelés:** a beépített `error` interfész `Error()` metódusa a typeddeps-ben üres azonosítóként szerepel (16 csomópont). Ez a univerzum-hatókör, változatlan, a kulcsot nem érinti.

## P1B.3 — `object-keys/1` és a futásidejű megfigyelő (N8, D16, K-INV, KT)

**Eszközök:**
- `scripts/runtime_trace.py` (`runtime-inputs/1`): a mért package-ek teszt-binárisát egészben, kétszer futtatja strace alatt. Mindkét futás saját, friss `TMPDIR`/`GOTMPDIR`-t kap.
- `scripts/object_keys.py` (`object-keys/1`).
- **A Forms `trace.py` pinelt** (`scripts/forms_tools.lock.json`, sha256 `2a488ae7…`). Csak a `parse()` függvényét használjuk, változatlanul, a repón belüli útvonalakra.
- **A strace saját futtatású:** `strace 6.19`, `-f -qq -y`. A `trace.py` rendszerhívásai mellett ezeket is figyeli: `execve`, `chdir`/`fchdir`, `clone*`/`fork`, `connect`/`sendto`, és a repóba író hívások. Ezek a tulajdonos által talált korlátokra válaszolnak.
- **D16: a megfigyelés evidencia, nem a teljesség bizonyítéka.** Egy útvonal, amelyet a megfigyelt futás nem érintett, nem bizonyítottan irreleváns.

**A megfigyelő szabályai:**

| Megfigyelés | Kezelés |
|---|---|
| Relatív útvonal egy gyerekfolyamatban, amely munkakönyvtárat váltott | A saját könyvtára szerint oldjuk fel. Két menet, mert a strace a gyereket a `clone` visszatérése előtt is kiírhatja. A `trace.parse` a feloldott sort kapja. |
| Ismeretlen munkakönyvtár, feloldatlan dirfd | UNVERIFIABLE |
| A toolchainen és a teszt-binárison kívüli program (`execve`) | UNVERIFIABLE |
| Nem loopback hálózat | UNVERIFIABLE (a hostsign egy loopback kapcsolatot használ) |
| Írás a repóba | UNVERIFIABLE |
| A repón kívüli útvonal | Osztályozva: TOOLCHAIN (GOROOT), MODCACHE, BUILDCACHE, a futás saját könyvtára, a teszt-bináris, RUNTIME (rögzített lista: `/proc/self`, `/dev/null`, cgroup stb.), TOOL_STATE (a `go` saját telemetria-számlálói). **A többi a megfigyelt állapotával kerül a kulcsba** (tartalom, könyvtárlista, hiány; szimbolikus linknél a link és a cél). Ha az állapot nem rögzíthető (eszközfájl, olvashatatlan), UNVERIFIABLE. |
| Bukott teszt, megölt folyamat, befejezetlen hívás, `execve` nélküli trace | UNVERIFIABLE |
| A két futás mást figyel meg, vagy egy bemenet a futás alatt változik | UNVERIFIABLE |

**Eredmény a `9813487` fáján** (`runtime-inputs.json`), mind a négy package OBSERVED:

| Package | Repón belüli bemenet | Külső, állapottal rögzítve | Megjegyzés |
|---|---|---|---|
| `pkg/hostsign` | 1301 | 32 | A `go list` gyerekfolyamat 723 Go-fájlt olvas, és 434 YAML-t stat-ol. Egy loopback kapcsolat. |
| `pkg/m5evidence` | 77 | 3 | `pkg/o1verify/testdata/{e1-run,e3-bind,e5-adopt}` |
| `pkg/principal` | 0 | 3 | |
| `tools/cidag` | 1 | 2 | `pkg/cidag/testdata/vectors.json` |

A három közös külső bemenet a dinamikus betöltőé (`/etc/ld.so.cache`, `/etc/ld.so.preload`, libc), mert a teszt-binárisok `CGO_ENABLED=1`-gyel épülnek.

**A kulcsok** (`object-keys.json`, `provenance.tree = 9813487`, MEASURED):
- 805 objektum (209 nem teszt, 596 teszt), mind COMPLETE. **Mind a 337 expect-bejegyzés objektuma COMPLETE.**
- **Az `env` COMPLETE.** Komponensei:
  - a go env (go1.26.12, linux/amd64, `CGO_ENABLED=1`, `-mod=readonly`);
  - a tesztfolyamat teljes környezete;
  - a `go.mod`/`go.sum`, a `.measurement-tools.json` és az objmutexec go.mod/go.sum;
  - a typeddeps, a `merkle.py`, a `trace.py`, a strace, a két szkript sha256-ja és a szabályverzió.
- **R1:** 613 csomópont saját hashe bővült, mind const/var csoport (`group_sha256`). A mért objektumok fölött nincs direktíva.
- **R3:** a test set kulcsa package-enként:
  - hostsign: 118 belépési pont, 4 package a teszt-binárisban;
  - m5evidence: 227 belépési pont, 16 package;
  - principal: 2 belépési pont;
  - cidag: 9 belépési pont.
- **Determinizmus (K-INV5):** két független trace és 8 különböző `PYTHONHASHSEED` mellett mind a 16 dokumentum byte-azonos.

**Javítás a P1B.2 hatókörén:** a 18 package-es lezárásból hiányzott a `pkg/m5evidence/pkgwriter`.
- A `closure-packages.txt` levezetésekor kiszűrtem a zárójeles teszt-variánsokat (`pkgwriter [m5evidence.test]`). Az `extractor_check` összevetésében viszont szerepelt, ott EQUAL.
- **A kulcsképző fail-safe-je fogta meg:** a teszt-bináris egy package-e nincs a gráfban, ezért a test set UNVERIFIABLE.
- **Ha nem fogja meg:** az m5evidence külső tesztjeinek kulcsa a pkgwriter kódját csak azonosítóként tartalmazta volna, így annak változása nem mozdította volna a kulcsot.
- A hatókör most 19 package, 2759 csomópont, mind COMPLETE; a korábbi 2605 csomópont saját hashe változatlan.

### A kontrollok (`keys-controls/`)

A `controls.py.txt` minden kontroll várt eredményét a futtatás előtt rögzíti (K5). Mindegyik a teljes láncot futtatja a saját fáján, és a változatlan fa alapállapotához mér:
- a KT1–KT11 egy próbamodulon fut;
- a KP-, K-INV- és KN-kontrollok a Relay egy munkafa-másolatán.

**Eredmény: 37 kontrollból 36 átment.**

| # | Beavatkozás | Eredmény |
|---|---|---|
| KT1 | a file read by a child process | átment |
| KT10 | a test that leaves shared state for another (TestKT10ASets changed) | átment |
| KT11 | the function value a test passes through a func-typed parameter (helperValue) | átment |
| KT2 | a relative read from a child whose working directory changed (../data/rel.txt) | átment |
| KT3 | testdata of another package | átment |
| KT4a | an input outside the repository, changed | átment |
| KT4b | an input outside the repository whose state cannot be pinned (a device, /dev/zero) | átment |
| KT5a | the target of a symlink in the repository | átment |
| KT5b | a symlink pointing out of the repository | átment |
| KT6a | the condition of a conditional read becomes true (testdata/flag created) | átment |
| KT6b | the file of an untaken conditional read changes (flag absent: cond.txt is not read) | átment |
| KT7 | a temporary file created and read back (no change) | átment |
| KT8a | a failed trace: a test fails under the trace | átment |
| KT8b | an incomplete trace: a child process killed by a signal | átment |
| KT9 | the init of an imported package (b, imported for its side effect) | átment |
| K-INV1 | the expect list, an evidence file, a Markdown file | átment |
| K-INV2 | the scheduler: workers, policy, cost table | átment |
| K-INV3 | a function outside every closure, in the same file as parseLedger | átment |
| K-INV4 | a comment and a blank line outside the objects | átment |
| K-INV6 | a descriptive field of a companion YAML | **ELBUKOTT** |
| KN1 | typeddeps fails on a package error | átment |
| KN2 | an opaque node in a closure (go:embed in ledger.go) | átment |
| KN6 | a missing environment component (tools/objmutexec/go.sum) | átment |
| KP1 | one byte in the body of a classified object (parseLedger) | átment |
| KP10a | the build flags of the measurement environment (GOFLAGS -tags) | átment |
| KP10b | the go-mutants pin (.measurement-tools.json) | átment |
| KP11 | one member of a cycle (hostsign Policy.Bytes, SCC with Policy.Digest) | átment |
| KP12 | a new implementation of the Signer interface the engine calls | átment |
| KP2 | the body of a function in the closure (validLedgerRefs) | átment |
| KP3 | a field of a type in the closure (ledgerEntry) | átment |
| KP4 | a new test reaching parseLedger | átment |
| KP5 | the body of a test helper (replay) used by the tests reaching parseLedger | átment |
| KP6 | a test reaching parseLedger deleted | átment |
| KP7 | a TestMain added to tools/cidag | átment |
| KP8a | a read testdata file of the package itself (hostsign vectors, one trailing newline) | átment |
| KP8b | a read testdata file of ANOTHER package (pkg/cidag/testdata/vectors.json, read by tools/cidag) | átment |
| KP9 | a classified object renamed (parseLedger -> parseLedgerCtl everywhere) | átment |

**A K-INV6 elbukott, és a várt eredményt nem írjuk át** (K5).
- **Mi történt:** egy companion YAML leíró mezőjének változása mozdította a hostsign runtime-kulcsát és test setjét. Objektumkulcs nem mozdult.
- **Az ok:** a hostsign `arch_test` által indított `go list` a modul package-könyvtáraiban minden fájlt stat-ol, a YAML-okat is. A `trace.py` a stat-ot és az olvasást nem választja szét, és mi minden érintett fájl tartalmát a kulcsba tesszük.
- **A hatás konzervatív:** túlzott érvénytelenítés, hibás átvitel nem lehet belőle.
- **A finomítás lehetősége:** a csak stat-olt fájl a típusával és a létezésével kerüljön a kulcsba, ne a tartalmával. Ez új bizalmi feltételezés, mert egy program a stat eredményéből (méret, mtime) is ágazhat. Ezért ez a **D18 döntés**.

**A kontrollok bizonyítási határai:**
- **KT9 (egy importált package `init`-je):** csak a test set kulcsa mozdul. Az objektum saját kulcsa nem, mert a `_` import nem él. Ezt az R2 `#binary-init` csomópontja fedi.
- **KT10 és KT11:** ugyanígy, a teszt és a test set kulcsán át.
- **KT6b:** egy nem bejárt feltételes olvasás fájlja nem mozdít semmit. Ez helyes, mert a feltétel (a `flag` hiánya) rögzítve van.
- **Ami ebből nem következik:** az, hogy minden lehetséges út meg van figyelve.
- **KN8** (más fára szóló dokumentum) egységteszt (`for_tree`). A felhasználó oldalon a P1B.5 köti be.

## P1B.4 — a mutáns-lokátor (N9, K6)

**Eszköz:** `scripts/mutant_locator.py` (`mutant-locator/1`, a kereséshez `mutant-locate/1`).

**A lokátor mezői:** `(object_id, object_src_sha256, rule, rule_version, rel_start, rel_end, sha256(original), sha256(replacement), ordinal)`.
- **A `rel_*` mezők** a mutáns bájt-offsetjei az objektum deklarációjának elejétől, az objinventory spanja szerint.
- **A span ellenőrzött:** mind a 209 objektumnál bájtra azonos azzal a szakasszal, amelynek sha256-ját a typeddeps `src_sha256`-ként adja. Ha nem egyezik, az eredmény `OBJECT_SPAN_MISMATCH`.
- **Az `object_src_sha256` mező** gépileg köti a lokátort a „csak változatlan `own` mellett” előfeltételhez. A `locate` megváltozott objektumban soha nem keres (`OBJECT_CHANGED`).

**Eredmény az `1901aff` fáján** (`locator/table.json.gz`; a Go-forrás azonos a `9813487`-ével):

| | |
|---|---|
| Katalógus (go-mutants `e9c9682eed15`, `--profile all`, a 4 package) | 6101 mutáns |
| ATTRIBUTED | 6101 |
| UNVERIFIABLE_UNATTRIBUTED (`OUTSIDE_OBJECTS` / `SPAN_CUTS_OBJECT` / `AMBIGUOUS_OBJECT` / `OBJECT_SPAN_MISMATCH`) | 0 / 0 / 0 / 0 |
| Elszámolás (attribuált + nem attribuált = katalógus) | teljes |
| Bijekció a go-mutants ID-kkel | teljesül: 6101 lokátor 6101 mutánsra, 1-nél nagyobb ordinal nincs |
| Egyezés a meglévő attribúcióval (`object_mutation.attribute`) | 6101/6101 |
| A 337 expect-bejegyzés | mind ATTRIBUTED, és mind a bejegyzésben rögzített objektumba esik |

**A katalógus kihagyásai nem mutánsok.** A go-mutants a package-változók inicializálóit és a konstans-deklarációkat nem katalogizálja (`skips`: `package-var-init`, `const-decl`). Ezek nem kerülnek mérésre, ezért elszámolni sem kell őket. A riport közli őket.

**A kontrollok** (`locator/controls.py.txt`, a várt eredmény a futtatás előtt rögzítve; 4/4 átment):

| # | Beavatkozás | Eredmény |
|---|---|---|
| L-OLD | Az expect-bejegyzések fája (`629d49c`, egy git tree-objektum; `git archive`-val visszaépítve, RECONSTRUCTED). A lokátorait a mostani fában keressük. | mind a 337 FOUND |
| K-INV3 | Egy, minden objektumon kívüli függvény a `ledger.go`-ban | mind a 6101 régi mutáns FOUND; a `ledger.go` 780 mutánsa **új go-mutants ID-val**; minden más ID változatlan |
| L-CHG | Egy bájt a `parseLedger` törzsében | a `parseLedger` 673 mutánsa OBJECT_CHANGED (nem keressük); a `ledger.go` többi 107 mutánsa FOUND új ID-val; más nem változik |
| L-GONE | A `parseLedger` átnevezése | 673 OBJECT_GONE; 64 OBJECT_CHANGED (a hívók törzse változott) |

A KN7 (egy lokátor két mutánsra illeszkedik: `MUTANT_AMBIGUOUS`) egységteszt. A `table()` maga elutasítja a nem bijektív táblát, így ilyen eset csak hibás bemenetből jöhet (`tests/test_tools/test_p1b_locator.py`).

## D18b vizsgálat — a `go list` kimenete tipizált, megfigyelt állapotobjektumként (csak riport)

A tulajdonos kérésére külön vizsgálat, általános stat-kivétel nélkül. **Az `object_keys`-ben nem változott semmi** (`golist/study.py.txt`, `golist/study.json`).

**A hostsign tesztjei négy `go` gyereket indítanak**, mind a repó gyökerében (`cmd.Dir = "../.."`): `go list -buildvcs=false -deps -f {{.ImportPath}}` a `./cmd/relay`, a `./core/...`, a `./pkg/hostsign` és a `./pkg/hostsign/ociprofile` mintára. A teszt a gyerektől pontosan a kombinált kimenetet és a kilépési kódot olvassa (`arch_test.go:21-28`, `CombinedOutput`).

**Az állapotobjektum** (`go-list-output/1`): `{argv, cwd a repóhoz képest, exit, sha256(kombinált kimenet)}`. Úgy kapjuk, hogy a megfigyelt parancsot **a kulcsolt fán újrafuttatjuk**, a mérési környezettel.

| # | Beavatkozás | Várt | Eredmény |
|---|---|---|---|
| K-INV6 | egy companion YAML leírása | nem változik | nem változik (a mai `runtime_trace` szerint mozdul) |
| K-INV4 | komment a `ledger.go`-ban | nem változik | nem változik |
| G-POS1 | a `pkg/hostsign` eggyel több package-et importál | változik | változik: `./pkg/hostsign`, `./pkg/hostsign/ociprofile` |
| G-POS2 | `//go:build ignore` a `core/cabinet/profile_gate.go`-n | változik | **ELBUKOTT, és így marad.** A kontroll előfeltétele hamis volt: a `core/...` a hostsignt a `pkg/evalhost`-on át is eléri, így a változatlan kimenet helyes. |
| G-POS2b | (az első futás után felvéve; az előfeltétel kézzel ellenőrizve) `//go:build ignore` mindkét importálón (`core/cabinet`, `pkg/evalhost`) | változik | változik: `./core/...`, `./cmd/relay` |

**Amit a vizsgálat mutat:** a tipizált állapot azokra a változásokra mozdul, amelyek a teszt szempontjából számítanak, a K-INV6 és a K-INV4 esetén pedig nem mozdul.

**A javasolt szabály (D18b) feltételei** — döntésre vár, nincs bevezetve:
1. **Csak tipizált parancsformára vonatkozik:** `go list`, és csak az engedett, olvasó flagekkel (`-buildvcs=false`, `-deps`, `-f`, `-json`). Minden más gyerekfolyamat a mai módon, fájlszinten marad megfigyelve.
2. **Az állapotot a kulcsolt fán újrafuttatással állítjuk elő, kétszer;** ha a két futás eltér, UNVERIFIABLE. A toolchain és a környezet az `env` része.
3. **A gyerek részfájának megfigyelése továbbra is fut,** és ezt követeli meg:
   - ne írjon a repóba;
   - ne indítson a toolchainen kívüli programot;
   - ne legyen hálózata.
   
   Csak az olvasásai cserélődnek az állapotobjektumra.
4. **A tesztfolyamat saját olvasásai változatlanul fájlszinten kerülnek a kulcsba.**
5. **Bizonyítási határ:** a szabály azon a strukturális feltételen áll, hogy a teszt a gyerekből csak a kimenetet és a kilépési kódot olvassa. Ezt a megfigyelés támasztja alá: a gyerek nem ír semmit, amit a szülő olvas. Bizonyítani nem bizonyítja.

**A várható hatás:** a hostsign runtime-kulcsa a gyerek 1301 útvonala helyett 4 állapotobjektumból és a szülő saját olvasásaiból állna. Ezt a szelektivitás P1B.7-es mérése számszerűsítené.

## D18b kísérleti mechanizmus — `go-list-output/1` (0.3, csak riport)

**Szkript:** `scripts/golist_state.py`. Az `object_keys --typed` a hostsign package-hez `experimental_typed` bejegyzést ad, az elsődleges kulcs **mellett**. **Az elsődleges kulcs, a K-INV6 és a G-POS2 evidenciája nem változott.**

**A hatókör:** pontosan az `arch_test.go` `depsOf` parancsai (`IDENTIFIED`, öt argv). Ezek a `cmd/relay`, a `core/...`, a `pkg/hostsign` és a `pkg/hostsign/ociprofile` mintára futnak, az instrumentált környezetben pedig a `./gomutants_rt`-re is, a cwd mindegyiknél `.`. Ehhez képest minden eltérő argv vagy cwd ismeretlen, és UNVERIFIABLE. A vizsgálatbeli 1. feltétel (engedett flagek egy listája) ezzel szűkebb lett: csak pontos egyezés számít.

**Az állapotobjektum mezői:**
- `id`;
- `program` és `program_sha256`;
- `argv`, `cwd`;
- `env_key`: a gyerek teljes execve-környezetének hashe; a futásonkénti `TMPDIR`/`GOTMPDIR` és a `PWD` kimarad, a `PWD`-t külön a cwd-hez vetjük;
- `exit`;
- `output_sha256` és `output_bytes`: a gyerek folyamatfájának írásai az 1/2-es leíróra, ugyanarra a pipe-ra, a kernel sorrendjében; ez a `CombinedOutput` által látott bájtfolyam.

**Mikor UNVERIFIABLE az eredmény:**
- két különböző leíró;
- a gyerek környezete eltér a tesztfolyamatétól;
- a gyerek fájának bármely mellékhatása (repóba írás, toolchainen kívüli program, nem loopback hálózat, a `runtime_trace` saját ellenőrzései szerint);
- két újrajátszás eltér (nem determinisztikus);
- az újrajátszás nem a megfigyelt kimenet;
- elbukó teszt;
- az audit trace nem OBSERVED.

Az újrajátszás egyetlen leírót ad a stdoutnak és a stderrnek (`stderr=STDOUT`), utólagos összefűzés nincs. Egy teszt (`test_replay_is_combined_output_not_concatenation`) mutatja, hogy a sorrend megmarad.

**A tipizált runtime-digest:** a gyerekek fáin *kívüli* folyamatok fájlszintű bemenetei (a hostsignnál 2 repón belüli és 5 külső), a `runtime_trace.runtime_digest` szerint, plusz az állapotobjektumok digestje. Az audit trace 1301 repón belüli bemenetet lát; az audit evidenciája megmarad.

**A `gomutants_rt`:** forrása egy valós, egymutánsos futás, `go-mutants run --mutant 603b1f5a --keep-temp` (`golist-state.instrumented.json`).
- Az instrumentált snapshot `go list` kimenetei egyenként pontosan 26 bájttal hosszabbak, ez a `centralrelay/gomutants_rt\n` sor.
- Az ötödik parancs (`./gomutants_rt`) csak itt fut.
- A program és a környezeti kulcs ugyanaz, mint a tiszta fán.
- **Következmény:** a tiszta fán mért tipizált állapot a mutáns-futás környezetét nem írja le. A kontextus (CLEAN vagy INSTRUMENTED) az objektum része, és a kettő nem helyettesítheti egymást.
- Megjegyzés: a snapshotban a `go vet` elbukik a mutált kódon, ezért a teszt-bináris mindkét kontextusban `-vet=off`-fal készül. A tiszta fán ez nem változtat a kimeneten.

**A kontrollok** (`golist/typed-controls.py.txt`; a várt eredmények a futás előtt rögzítve). Két futás történt, **mindkettő megőrizve, egyiket sem futtattam újra „zöldre”:**

| # | Beavatkozás | Várt | 1. futás | 2. futás |
|---|---|---|---|---|
| T-KINV6 | egy companion YAML leírása (ugyanaz, mint a K-INV6) | a tipizált kulcs nem mozdul; az elsődleges mozdul | átment | **ELBUKOTT** |
| T-KINV4 | komment a `ledger.go`-ban | a tipizált kulcs nem mozdul | átment | **ELBUKOTT** |
| T-POS | a `pkg/hostsign` egy modulon belüli package-et importál (`pkg/strictjson`) | a tipizált kulcs mozdul | **ELBUKOTT** | **ELBUKOTT** |
| T-POS2 | (az 1. futás után felvéve) a `pkg/hostsign` egy, még egyetlen lezárásban sem szereplő stdlib package-et importál (`container/ring`) | a tipizált kulcs mozdul | — | átment |
| T-UNK | az arch teszt `go list`-je egy paraméterrel többet kap (`-e`) | UNVERIFIABLE, ismeretlen paraméter | átment | átment |
| T-ENV | az arch teszt `go list`-je eggyel több környezeti változót kap | UNVERIFIABLE, környezeti eltérés | átment | átment |
| T-INSTR | egy valós go-mutants futás instrumentált snapshotja | INSTRUMENTED kontextus, plusz `./gomutants_rt` parancs, minden állapot eltér a CLEAN-től | átment | átment |

- **T-POS (mindkét futásban elbukott, és így marad):** a kontroll előfeltétele hamis volt. Az arch teszt allowlistje (`TestAC_SS07_ProviderProfileDoesNotImportCore`) a `pkg/hostsign` minden új, modulon belüli importját elutasítja, ezért a tesztek elbuknak, és az állapot helyesen UNVERIFIABLE. A T-POS2 helyes előfeltétellel ismétli meg a kérdést, és átmegy.
- **T-KINV6 és T-KINV4 a 2. futásban (elbukott, és így marad):** a friss munkafán az *elsődleges*, fájlszintű audit trace két futása eltérő YAML-stat-készletet látott (`the 2 runs observed different inputs`). A tipizált digest előfeltétele az OBSERVED audit, így mindkét kulcs helyesen UNVERIFIABLE lett. Ez konzervatív irány, hibás kulcs nem keletkezett.
- **`golist/repeat.json` (8 ismételt megfigyelés egy friss munkafán):**
  - az audit trace az 1. megfigyeléskor UNVERIFIABLE volt, a 2–8. megfigyelésben OBSERVED és azonos;
  - a tipizált állapot digestje 8/8 azonos;
  - egy másik friss munkafán ugyanez: a második trace két `core/nexus/sync/*.yaml` fájllal többet stat-olt.
  - **Ez az elsődleges mechanizmusról szóló új megfigyelés.** Az okot nem tártam fel. A korábbi 16/16 byte-azonos eredmény (`keys-controls`) nem friss fán született.
- **Nyitott, döntést igényel:** a mérési eljárás bővítése egy bemelegítő megfigyeléssel, vagy az ok feltárása. Ez a mérési eljárás módosítása, ezért nem vezettem be.

## P1B.5 — `mutation-expect/2`, szelektív kiértékelés, auditált carry (E9, 9.3a)

**Csak riport. Nincs méréskihagyás, nincs automatikus átkötés, a nyers verdict és a quality gate változatlan.** A D17, a D10, az upstream, a production kapu és a claim HOLD.

### Környezet

A kulcsolás az újraépített, verifikált környezetben futott. Ennek leírása: `../KORNYEZET.md`, `scripts/research_env.py` és `scripts/research_env.lock.json`. A mérési `go` bináris bájtra azonos a korábbival, a go-mutants modulverziója és h1-e is azonos. A kód WIP állapota a `84d42dc` commitban van (NOT VALIDATED); a validált állapot az ezt követő commit.

### Fák (`select/trees/`, gz)

A kulcsolást a `select/tree.py.txt` végzi (verify → typeddeps → megfeleltetés → runtime_trace → object_keys → lokátor-tábla).

| Fa | Mód | Kulcsolt test_set | COMPLETE test_set |
|---|---|---|---|
| `head` (d5ac586) | MEASURED | 21 | 5 |
| `ddcd0a4` (a besorolás fája, tree `629d49c…`) | RECONSTRUCTED | 21 | 5 |
| `c34274e` (tree `39709cb…`) | RECONSTRUCTED | 21 | 5 |

### Kontrollok (`select/controls/`)

**Első futás (`controls.run1.json`, `controls.run1.log`): 13 kontrollból 12 PASS, a CARRY FAIL.** A várt eredmények a `controls.py.txt` docstringjében, a futás előtt rögzítve.

- **PASS:**
  - K-INV1, KP1, KP4, KP6, KP9, KP10 és A3: valós fa-forgatókönyvek a `tools/cidag`-on;
  - KN5, KN8 és A1: dokumentumszinten;
  - KN10 és KN12: beültetett hibák.
- **CARRY FAIL:** a „refuses its own input as output” ellenőrzés bukott el.
  - **Ok:** a `carry` CLI-ből hiányzott a `--bound` argumentum, ezért a lépés a CLI-n át nem futott. A könyvtári függvény helyesen működött; a többi 7 ellenőrzés PASS.
  - **A CARRY elbukott kontroll marad.**
  - **Javítás:** `--bound` a `carry` alparancson, valamint egy CLI-teszt (`test_cli_bind_select_carry`).
  - **Külön kontroll, CARRY-CLI** (`carry_cli.py.txt`, `carry-cli.json`, a várt eredmény a futás előtt rögzítve): **3/3 PASS.**
    - A CLI-s bind és select a valós A3-dokumentumokon soronként reprodukálja az első futás verdiktjeit.
    - A saját bemenetére írást elutasítja, és semmit nem ír.
    - Az új dokumentum validál, és pontosan a CARRIED bejegyzéseket viszi át (110/118).

### A 337 besorolás (`select/report337/`)

Mind a 337 bejegyzés a `ddcd0a4` kulcsaihoz van kötve (`bound.json.gz`). 9 bejegyzés nem köthető (`pkg/hostsign.Engine.handle` és `pkg/m5evidence.VerifyFacts`: OBJECT_UNVERIFIABLE). Ezeket a select UNVERIFIABLE_OBJECT-ként adja, nem hagyja ki őket. Az elszámolás mindkét kiértékelésben teljes (`accounting: true`).

**Változás `ddcd0a4` → `c34274e`: 0 átvitt, 337 érvénytelenített.**

| Kód | Bejegyzés (bármely sértés) |
|---|---|
| `TOOL_CHANGED` (első kód mind a 337-nél; a `c34274e` módosítja a `tools/objmutexec/main.go`-t, A2) | 337 |
| `TEST_SET_UNKEYED` (A1) | 336 |
| `CONDITION_UNTYPED` | 57 |
| `CITATION_UNRESOLVED` | 40 |
| `CITATION_UNVERIFIABLE` | 22 |
| `UNVERIFIABLE_OBJECT` / `UNVERIFIABLE_CLOSURE` | 9 / 9 |

**Önmagával összevetve (`ddcd0a4` → `ddcd0a4`, változás nélkül): 1 átvitt (`tools/cidag.runTemplate`), 336 érvénytelenített.** Első kód: `TEST_SET_UNKEYED` 327, `UNVERIFIABLE_OBJECT` 9. Ez a felső korlát: **a mai kulcsolhatóság mellett változás nélkül sem vihető át több.**

**Az érvénytelenítés okai a kért kategóriákban** (bejegyzésszám; egy bejegyzés több kategóriában is szerepelhet):

| Kategória | Változás, első ok | Változás, bármely | Önmaga, első ok | Önmaga, bármely |
|---|---|---|---|---|
| Opaque objektum (maga az objektum opaque) | 0 | 0 | 0 | 0 |
| Túl széles függőségi lezárás (opaque csomópont egy elérő test_set lezárásában) | 0 | 336 | 336 | 336 |
| Futásidejű bemenet (hálózat: nscd, resolved, loopback-on kívül; kilőtt folyamat) | 0 | 336 | 0 | 336 |
| Külső parancs (git, sh) | 0 | 336 | 0 | 336 |
| Változott teszt | 0 | 0 (rejtve: 335) | 0 | 0 |
| Változott objektum | 0 | 0 | 0 | 0 |
| Egyéb (`TOOL_CHANGED`, citáció, típus nélküli feltétel) | 337 | 337 | 0 | 93 |

- **Rejtett okok:** a `pkg/hostsign` és a `pkg/m5evidence` teszthalmaza a két fa között ténylegesen megváltozott, új tesztek kerültek bele. Ez 335 bejegyzést érint. Mivel e test_set-ek UNVERIFIABLE-ek, a kód `TEST_SET_UNKEYED`, nem `TEST_SET_CHANGED`; a kimenetben `test_set_moved_any_status: 335`. **A változás nélküli kulcsolás is elejtené ezeket, helyesen.** Egy objektum `in` kulcsa változott.
- **A fő okok** (`top_causes`):
  - a lezárások `pkg/bindmodule` (`go:embed`-es fájl) csomópontjai, ezt 6374 elérő-sértés hivatkozza;
  - a `cmd/relay`, a `core/nexus/iac` és a `core/nexus/recorder` runtime-ja.
- **Citációk:** az A4 első implementációja minden nem kulcsolt csomópontra mutató hivatkozást `CITATION_UNRESOLVED`-nek adott (227 sértés). A javított változat a lezárásban vagy a hívók között lévő hivatkozást lefedettnek veszi (`COVERED`), mert az 5. feltétel vagy az A3 már őrzi. A COMPLETE-nek nem kulcsolt csomópontokat külön kód jelöli (`CITATION_UNVERIFIABLE`). Ez a sértéseket 101-re, illetve 34-re csökkentette. Ami marad, az valódi: kétértelmű fájlnév (`verify.go`, `delete.go`, `create.go` két package-ben) és a hatókörön kívüli package-ek (`pkg/approval`, `pkg/realizationrel`, `pkg/canonicaljson`).

### Vizsgálatok (`studies/`, csak riport, implementáció nélkül)

**Kontrafaktuális kulcsolás** (`counterfactual.py.txt`, `counterfactual.json`, `keys-*.json.gz`). A `ddcd0a4` gráfjának és runtime-megfigyelésének változatait a változatlan `object_keys.py` kulcsolja, majd a 337 bejegyzést önmagával veti össze:

| Változat | COMPLETE objektum (798-ból) | COMPLETE test_set (21-ből) | Átvitt |
|---|---|---|---|
| base | 474 | 5 | 1 |
| E1: go:embed csak az embed-változón | 798 | 12 | 1 |
| E2: go:embed tartalomalapon, a változó nem opaque | 798 | 15 | 1 |
| I: csak dinamikusan elérhető interfész-élek nélkül | 798 | 11 | 1 |
| X: a git/sh külső parancs tipizált állapotnak tekintve | 474 | 5 | 1 |
| E2+X | 798 | 16 | 1 |
| E2+I | 798 | 15 | 1 |
| E2+I+X | 798 | 16 | 1 |

**(a) go:embed tartalomalapú modellezése.**
- A három `//go:embed`:
  - `pkg/bindmodule/bindmodule.go` → `rulesFile []byte`, 1 fájl, 6649 B;
  - `cmd/relay/embedded.go` → `embeddedFS embed.FS`, 8 fájl;
  - `cmd/relay/bootstrap_test.go` → `embeddedTestdata`, 185 fájl, 274 KB.
- A typeddeps a fájl **minden** csomópontját opaque-nak jelöli (70 csomópont). Így lesz a `bindmodule.Error.Error`-on át 324 objektum UNVERIFIABLE.
- A változószintű opacity (E1) vagy a tartalom hash-e az embed-változó saját kulcsában (E2) mind a 798 objektumot COMPLETE-té teszi. A test_set-ek közül 12, illetve 15 lesz COMPLETE.
- **A bejegyzéseken ez önmagában nem segít**, mert az A1 alatt a reflect-opaque test_set-ek maradnak.
- E2 akkor helyes, ha a tartalom-hash a pattern szerinti összes fájlt (`all:` és könyvtárak) lefedi, és a pattern maga is a kulcs része.

**(b) Az interfészhívások túlbecslése.**
- A gráf 3605 élt tartalmaz olyan metódusokhoz (120 célpont), amelyek package-ét a hívó package statikusan nem éri el. A typeddeps ezeket az interfészhívás (például `err.Error()`) minden implementációjához felveszi. A legtöbb élt kapó célpontok:
  - `cmd/relay.admissionError.Error`: 170;
  - `cmd/relay.kindError.Error`: 170;
  - `core/nexus/ois.Denied.Error`: 148;
  - `pkg/bindmodule.Error.Error`: 109.
- Ezek elhagyása (I) is 798 COMPLETE objektumot ad, 11 test_set-tel.
- **Szabályként nem helyes:** egy implementáció interfészértékként a statikus import nélkül is beáramolhat. Ez csak annak a felső korlátja, amit egy pontos típusfolyam-elemzés adhatna.
- A helyes szűkítés a teszt-bináris tényleges linkelése (R5), tehát az, hogy a célpont package-e szerepel-e a `test_binaries`-ban. Ennek nyeresége kisebb.

**(c) git-parancsok tipizált állapotként** (`git_state.py.txt`, `git-state.json`, két strace-futás package-enként, a `head` fán):

| Package | Parancsok | Repo helye | Két futás azonos |
|---|---|---|---|
| `cmd/relay` | `git maintenance run --auto` ×24 (minden commit után) | a teszt tmp-je | igen |
| `core/nexus/iac` | `git maintenance` ×4, `git rev-list --objects`, `sh -c git-upload-pack <repo>` ×4 (egy `/nonexistent/path` is) | tmp; az `sh` cwd-je a mért fa | igen |
| `core/nexus/recorder` | `git add .`, `git show`, `git maintenance` ×60 | tmp | **nem** (a `maintenance` száma ingadozik) |

**Megfigyelések:**
- Minden git-parancs a teszt saját ideiglenes repóján fut. A vezérlő változók rögzítettek: `GIT_AUTHOR_*` rögzített dátummal, `GIT_CONFIG_NOSYSTEM`, `core.hooksPath=/dev/null`, `GIT_ASKPASS=/bin/false`, `GIT_TERMINAL_PROMPT=0`.
- **A `HOME` viszont a felhasználóé**, így a `~/.gitconfig` bemenet. A `cmd/relay` és a `core/nexus/recorder` nem tiltja a globális konfigurációt.
- A `git maintenance run --auto --detach` háttérfolyamat; a darabszáma időzítésfüggő. Ez adja a recorder nemdeterminizmusát.
- **Reprezentálhatóság:** a D18b mintájára egy `git-command/1` állapot (argv a tmp-útvonalak normalizálásával, cwd-osztály, rögzített env, a git bináris és verzió, a `~/.gitconfig` hash-e vagy annak tiltott volta) a determinisztikus parancsokra megadható. A `maintenance --detach` és a HOME-függés miatt azonban ma csak UNVERIFIABLE lehet; ehhez a tesztek oldalán `GIT_CONFIG_GLOBAL=/dev/null` és `maintenance.auto=false` kellene. **Ez kódváltozás a relay-ben, nem a kutatási mechanizmusban.**
- Az X változat szerint a külső parancs tipizálása egyedül csak a `core/nexus/recorder` runtime-ját emelné OBSERVED-re. A `cmd/relay` futásidejű bemenete hálózati is (nscd, systemd-resolved AF_UNIX), a `core/nexus/iac`-é kilőtt folyamat is (a git-upload-pack lezárása); ezek külön okok.

**A fő maradék korlát (nem kért, de mért).** Az E2+I+X változatban 336 bejegyzésből 313-at a `cmd/o1verify`, a `cmd/relay`, a `core/cabinet` és a `pkg/o1verify` test_set-je tart vissza, 23-at ezek és a `core/nexus/iac`. Ezek teszt-binárisa (A1) szinte minden package-et linkel, és **reflect-opaque** csomópontokat tartalmaz (`reflect.NumField` ×21, `reflect.Call`/`ValueOf` stb., a `core/cabinet`-ben 20 csomópont). **A szelektivitás ma a reflect-opacity és az A1 együttesén múlik**, nem a go:embed, az interfészélek vagy a git modellezésén. Ennek vizsgálata külön döntés.

## P1B.6 — a reflection-érintett package-ek feltárása, bizonyítási tartomány, hivatkozások, integritás, FULL–DELTA (csak vizsgálat)

**Csak riport.**
- Az A1–A4 nem lazult.
- Az `object_keys.py` és a kiválasztás változatlan.
- Az alternatív modelleket külön, ellenőrzött kísérlet hasonlítja össze; egyiket sem vezettük be.
- A megfigyelt lefedettség csak falszifikátor, **tesztkihagyást nem alapoz meg**.
- Az 1/337 szelektivitás és a P1B.5 sikertelen kontrolljai (CARRY) változatlanul megmaradnak.
- A D17, a D10, az upstream, a production kapu és a claim HOLD.

A vizsgálat a besorolás fáján (`ddcd0a4`) futott, az újraépített környezetben.

### 1. Tesztbinárisba kerülés, lefedettség és szemantikai függés (`reflection/`)

Három relációt vetettem össze a négy package tesztjei (t) és a 337 bejegyzés 60 objektuma (o) között:
- **INCLUDED:** a pkg(o) belekerül t teszt-binárisába (A1);
- **STATIC:** az o benne van t tipizált lezárásában;
- **COVERED:** az o egy blokkja lefutott, amikor t egyedül futott. Tesztenkénti lefedettség (`-coverpkg`), 1111 teszt, mind 0-s kilépéssel.

| Package | Teszt | (t, o) pár: INCLUDED | STATIC | COVERED | COVERED, de nem STATIC | Lefedett objektum |
|---|---|---|---|---|---|---|
| `cmd/o1verify` | 22 | 1298 | 1045 | 16 | 0 | 5 |
| `cmd/relay` | 715 | 42185 | 15182 | 2714 | 0 | 55 |
| `core/cabinet` | 254 | 14986 | 417 | **0** | 0 | **0** |
| `pkg/o1verify` | 120 | 7080 | 2692 | 168 | 0 | 49 |

- **A falszifikátor nem talált sértést.** Egyetlen lefedett pár sincs a statikus lezáráson kívül, vagyis a tesztenkénti statikus modell a megfigyeléssel összefér.
- **A bekerülés messze túlbecsli a függést.** A `core/cabinet` 254 tesztje mind az 59 objektum package-ét linkeli, de egyet sem futtat. A `cmd/relay`-ben a linkelt párok 6,4%-a fut le, a statikusan elért párok 18%-a.
- **A statikus elérés is túlbecsül, és ez néha kulcsfontosságú.** A `TestGitHostModule_EndToEnd` közvetlenül hivatkozik a `hostsign.Engine.handle`-re, mégsem futtatja. Ugyanez a teszt a futásidejű megfigyelés szerint git-et indít.

### 2. A reflectionhasználat objektumai, céljai és bemeneti tartománya

A gráfban 23 reflect-opaque csomópont van, mind a négy package lezárásában.

| Osztály | Csomópont | Cél | Bemeneti tartomány |
|---|---|---|---|
| TYPE_INSPECTION | 20 shape-teszt (`core/cabinet`, `TestX_Shape`, `TestX_API_Shape`) | egy rögzített struktúra mezőszámát ellenőrzi (`reflect.TypeOf(T{}).NumField()`) | egyetlen, a tesztben megnevezett típus, ez a lezárás része |
| TYPE_INSPECTION | `cmd/relay.decodeClientBody` | a kliens JSON-jában a csak kis- és nagybetűben eltérő tagnevek elutasítása (`Field(i).Tag.Get("json")`) | a hívók által átadott struktúratípusok: 22 hívó, ebből 21 éles kódban; mindegyik típust a hívó hivatkozza |
| IDENTITY | `pkg/o1verify.relatedChainValue` | rekordazonosság `reflect.ValueOf(r).Pointer()` alapján | kódot nem futtat, és nem függ típusstruktúrától |
| VALUE_CALL | `core/cabinet.cabinetService.setxRun` | natív modulfüggvény hívása `reflect.Value.Call`-lal, aláírás-ellenőrzés után | a `cabinet.NativeFunctions` térképbe írt függvényértékek. Ezeket 23 csomópont írja, 2 éles kódban (`registerNativeComponents`, `registerHTTPCapability`), 21 tesztben |
| BY_NAME (`Method`, `MethodByName`, `MakeFunc`, …) | **nincs** a gráfban | — | — |

- **Egyik reflect-használat sem futtat névvel kiválasztott kódot.** A gráf a függvényérték-hivatkozásokat élként rögzíti (például `registerNativeComponents` → `schemacompile.BuildSchema`), ezért a `reflect.Call` csak olyan függvényt hívhat, amelyre a lezárásban már van él.
- **Szűkebb tartomány tehát meghatározható.** Ha a gráfban sehol nincs név szerinti reflect, a TYPE_INSPECTION, az IDENTITY és a VALUE_CALL nem szükségképpen opaque. Ez a feltételezés ma csak a modulkódra igaz. A stdlib reflectionje (`encoding/json` → `MarshalJSON`/`UnmarshalJSON`) modulmetódusokat hív; ezeket a typeddeps részben élként felveszi (`hostsign.Item.MarshalJSON`: 37 bejövő él), a tesztenkénti lefedettség pedig ezen a fán nem mutatott hiányt.
- **Ez riport, nem szabály.** Az opacity szűkítése új bizalmi feltételezés, ezért külön döntés kell hozzá.

**Az alternatív modellek külön kísérletben** (változatlan `object_keys.py`; a 337 bejegyzés önmagával összevetve; `reflection.json`, `t_model.json`):

| Modell | A négy package teszthalmaza | COMPLETE objektum | Átvihető bejegyzés |
|---|---|---|---|
| A1, alap (érvényben) | mind UNVERIFIABLE | 474/798 | 1 |
| A1 + R (szűkített reflection) | mind UNVERIFIABLE (a go:embed marad) | 474 | 1 |
| A1 + R + E2 (go:embed tartalom szerint) | 3 COMPLETE, a `cmd/relay` UNVERIFIABLE (runtime) | 798 | 1 |
| A1 + R + E2 + X (tipizált git) | ugyanaz | 798 | 1 |
| T (tesztenkénti statikus függés) + R + E2 | tesztenként: 1717 ép teszt | — | **13** |

- **A T modellben** R(o) azon tesztek halmaza, amelyek tipizált lezárásában o szerepel. Ezeknek a teszteknek nem lehet opaque csomópont a lezárásukban, és a saját, tesztenkénti futásidejű megfigyelésüknek tisztának kell lennie.
- **A tesztenkénti futásidejű megfigyelés** (`pertest_runtime.py.txt`, ugyanazzal az `observe()`-val): a `cmd/relay` 715 tesztjéből 8, a `core/nexus/iac` 101 tesztjéből 4 UNVERIFIABLE. Az okok: git indítása, névfeloldás (nscd, resolved), kilőtt folyamat. A package-szintű megfigyelés miatt ezek az egész package-et UNVERIFIABLE-lé teszik.
- **A T + R + E2 mellett már csak ez a 4 `cmd/relay` git-teszt tart vissza**, mert statikusan elérik az objektumokat (14, illetve 53 objektumot). A tesztenkénti lefedettség szerint **egyiket sem futtatják**, de ez a szabály szerint nem ok a kihagyásra.

### 3. A nyers mérés és a szemantikai állítás bizonyítási tartománya (`domain/`)

Egy bejegyzés mögött két állítás áll:
- **RAW:** „m státusza S volt a fa és az eszközök teljes futásában”. Ez minden olyan dologtól függ, amitől a futás függ; ezt őrzi a 9.3 és az A1–A4.
- **CLAIM:** „m ekvivalens / szerződés szerint ekvivalens / elfogadott eltérés / végtelen ciklus”. Ez a programról szól, nem a tesztekről; egy teszt csak cáfolhatja. Tartománya: platform és toolchain, a mutáns azonossága (go-mutants pin, lokátor), own, in, a hívók (A3), ha az érv rájuk épül, és a hivatkozott objektumok, illetve a tipizált feltételek (A4).

**Az érvek fajtái kategóriánként** (bejegyzésszám; egy bejegyzés több fajtába is eshet; az osztályozás az indoklás és az evidenciarekord szövegén alapuló heurisztika):

| Kategória | LOCAL | CALLERS | CITED | CRYPTO | PLATFORM | TEST_SEAM | MAP_ORDER | HANG | OWNER |
|---|---|---|---|---|---|---|---|---|---|
| EQUIVALENT (314) | 67 | 174 | 131 | 7 | 3 | 0 | 0 | 1 | 0 |
| CONTRACT_EQUIVALENT (12) | 0 | 5 | 6 | 12 | 0 | 12 | 0 | 0 | 7 |
| ACCEPTED_DIFFERENCE (4) | 2 | 0 | 0 | 0 | 0 | 0 | 2 | 0 | 0 |
| NON_TERMINATING (7) | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 7 | 0 |

Mit jelent ez a tartományra nézve:
- **LOCAL** (67 + 2): own és in elég.
- **CALLERS** (179): az A3 hívóállapota kell.
- **CITED** (137): az A4 citációi.
- **CRYPTO, PLATFORM:** állandó feltevés, illetve az env.
- **TEST_SEAM:** a nyilvános API felülete (a hívók).
- **MAP_ORDER:** a futásidő nemdeterminizmusa; az állítás ettől független.
- **HANG:** own és in. A nyers TIMED OUT ezen felül az időkorláttól is függ.
- **OWNER:** tulajdonosi döntés; a kulcs nem változtat rajta.
- **A tesztkészlet egyik fajta állításának sem része a tartományában.**

**A nyers státusz a besorolás fáján (7. kör):** az EQUIVALENT bejegyzések közül 269 LIVED és 45 NOT COVERED; a CONTRACT_EQUIVALENT-ek közül 7 LIVED és 5 NOT COVERED; a 4 ACCEPTED_DIFFERENCE LIVED; a 7 NON_TERMINATING TIMED OUT. A 8. körben 2 NOT COVERED → LIVED átmenet volt, az új belső teszt miatt.

**Az S modell** (csak a CLAIM-tartomány sértése akadályoz; az A4 teljes egészében marad; a TEST_SET_*, a RUNTIME_INPUT és a végrehajtó fájljainak TOOL_CHANGED-je nem akadályoz):

| Összevetés | A1–A4 (érvényben) | S |
|---|---|---|
| `ddcd0a4` → `c34274e` | 0 | **243** (EQUIVALENT 232, ACCEPTED_DIFFERENCE 4, NON_TERMINATING 7) |
| `ddcd0a4` önmagával | 1 | 243 |

- **Mi tartja vissza a maradékot S alatt:** `CONDITION_UNTYPED` 55, `CITATION_UNRESOLVED` 19, `CITATION_UNVERIFIABLE` 11, `UNVERIFIABLE_OBJECT` 9. Mind az A4-ből vagy a kulcsolhatóságból jön.
- **A falszifikátor** az S által átvitt 243 bejegyzés mutánsának státusza a FULL `c34274e` futásban: 236 LIVED és 7 TIMED OUT. **Egy sem KILLED, hamis átvitel nincs.**
- **Az S csak az állítás érvényességi tartományát méri.** A nyers státuszt nem viszi át, az újramérés változatlanul kell.
- **Eltérés a bejegyzés és az evidenciarekord között:** 3 EQUIVALENT bejegyzés evidenciarekordjának verdiktje `unverified` (az elérhetetlenség nem igazolt), miközben a bejegyzés más érvvel ekvivalenciát állít. 7 CONTRACT_EQUIVALENT bejegyzés rekordja `killed`, mert egy mockolt teszt megöli. A fájl- és sha-kötés egyiket sem látja.

### 4. Az evidenciahivatkozások tipizálása object-id/1 alapon (`refs/`)

A 337 bejegyzés szövegéből (indoklás, evidenciarekord, `validity`) 1842 hivatkozást nyertem ki, és ezeket a besorolás fáján oldottam fel. A függvények spanjait az objinventory adta, az azonosítókat az `object_model.go_object_id`.

| Fajta | Darab | Feloldás |
|---|---|---|
| `fájl.go:N[-M]` | 1203 | 1000 egy objektumra; **154 kétértelmű fájlnév** (`verify.go`, `delete.go`, `create.go`, `update_close.go`: több package-ben is van); 33 deklaráción belül; 16 nincs a fában (például stdlib `runtime/map.go`) |
| `:N` folytatás | 154 | 142 egy objektumra, 12 függvényen kívül |
| `line N` (a saját fájl) | 271 | 271 egy objektumra |
| `TestX` | 22 | **mind a 22 hiányzik a fából** (a javasolt, be nem olvasztott tesztek az evidencia `.txt` fájljaiban vannak) |
| mutáns-azonosító előtag | 56 | 56 lokátorra (object-id + szabály + ordinal) |
| általános állítás („no other caller”, „(grep)”) | 136 | csak a hívóállapot (A3) tipizálhatja |

- **Teljesen tipizálható 285 bejegyzés**, 15-ben nincs hivatkozás. A hivatkozások 133 különböző objektumot neveznek meg.
- **Ellenőrzött kísérlet a sorszám-kötésre:**
  - **valós váltások** (`12aaa60` → `ddcd0a4` → `c34274e`): a hivatkozott forráskód nem változott, mind az 1413 sorhivatkozás ugyanarra a szövegre mutat;
  - **szintetikus egysoros beszúrás** a hivatkozott package-ek fájljainak elején: **1411/1413 sorhivatkozás más szövegre mutat**, 213 egy másik függvényre is, miközben az object-id/1 változatlan.
- **Az evidenciafájl kötése durva.** A bejegyzés a teljes fájl sha-jához kötődik (például az `eqrev2/E-verdicts.json` 55 rekordjából 8 bejegyzéshez), így bármely másik rekord módosítása is elmozdítja.
- **Javasolt típus (csak vizsgálat):** `evidence-ref/1`.
  - `{"object": <object-id/1>, "src_sha256": <az objektum kulcsa>, "at": [a függvény elejéhez viszonyított sorok]}`;
  - `{"mutant": <lokátor>}`;
  - `{"test": <object-id/1>}`;
  - `{"callers_of": <object-id/1>}` (A3);
  - `{"record": {"path", "sha256", "mutant_id", "verdict_kind"}}`, ahol a `verdict_kind`-nak illenie kell a kategóriához.
  
  A sorszám és a fájlnév csak megjelenítés, nem kötés.

### 5. A gráf, a kulcsdokumentum és a katalógus azonos forrásfája (`integrity/`)

Tartalmi ellenőrzés a fa ellen, a dokumentumok saját címkéitől függetlenül:
- **TREE:** a könyvtár .go fájljai egyeznek a git-fával.
- **G1:** a gráfcsomópontok `src_sha256`-ja egyezik a fa tartalmával.
- **K1:** a kulcsdokumentum `provenance.tree`-je megfelel, és a csomópontjai léteznek.
- **K2:** a kulcsok egyeznek a gráffal.
- **C1:** minden katalógusmutáns eredeti szövege megvan a fa megadott bájtjain.
- **T1:** a lokátor `object_src_sha256`-ja és `original`-ja egyezik.
- **T2:** a tábla és a katalógus között bijekció van.

A várt eredmények a futás előtt rögzítve: `expected.json`.

- **1. futás (`integrity.run1.json`): mind a 3 pozitív kontroll elbukott**, G1: 2668 csomópont. Ok: az ellenőrzés a teljes sorokat hash-elte, a typeddeps viszont a típusoknál, változóknál és konstansoknál a spec pontos bájttartományát. **Az ellenőrzés hibája volt; az 1. futás elbukott futásként megmarad.**
- **2. futás (`integrity.run2.json`):** a G1 ezt a bájttartományt keresi a sortartományon belül.

| Eset | Elvárt | Eredmény |
|---|---|---|
| P: `ddcd0a4`, `c34274e`, `head` | SAME_TREE | SAME_TREE ×3 |
| N1: `c34274e` gráf a `ddcd0a4` fával | NOT_SAME_TREE (G1) | NOT_SAME_TREE, G1 47 |
| N2: `ddcd0a4` dokumentumok egysoros beszúrással módosított fán | NOT_SAME_TREE (TREE, G1, C1) | NOT_SAME_TREE: TREE, G1 870, C1 5983 |
| N3: `c34274e` kulcsok a `ddcd0a4` gráffal | NOT_SAME_TREE (K1) | NOT_SAME_TREE: K1 |
| N4: `c34274e` katalógus és tábla a `ddcd0a4` gráffal | NOT_SAME_TREE, ha a katalógus nem bájtazonos | **SAME_TREE: eltér az elvárttól** |

- **N4:** a két katalógus mind a 6101 mutánsrekordja azonos, csak a go-mutants saját `workspace_digest`-je más, mert az a teljes modulra számolódik, a tesztekkel együtt. A tartalmi ellenőrzés helyesen talál azonosságot; az előre rögzített elvárás a bájtazonosságot vette kritériumnak. **Az eltérés megmarad.**
- **Rés:** a `workspace_digest` címkét senki nem ellenőrzi. A kulcsdokumentum nem nevezi meg a gráf digestjét, a tábla nem nevezi meg a katalógus digestjét és a fát. A kötés ma a tartalom (G1, C1) és egyetlen címke (K1).
- **Javaslat (vizsgálat):** a kulcsdokumentum rögzítse a gráf és a katalógus sha256-ját, a tábla a katalógusét és a fát.

### 6. FULL–DELTA a P1A 6 valós commitpárján (`fulldelta/`, 12. pont)

**A várt eredmények a futás előtt rögzítve** (`expected.json`).
- **FULL:** a körök CI-s `objqueue-final` eredménye. Ez mind a 6101 mutáns, 16 workerrel mérve; az artefaktumok digestje az `artifacts.txt`-ben, a `final.json` fájlok tömörítve a `full/` alatt. A 8. kör sha256-ja egyezik a research-baseline-ban rögzítettel. Mellé fánként egy helyi `go test -count=1 -json ./...` futás.
- **DELTA:** az érvényben lévő szabály (9.3 + A1–A4). A tesztszintű kiválasztás akkor hagy ki egy tesztet, ha az env kulcs egyezik, a teszt package-e mindkét oldalon COMPLETE, és a teszt kulcsa egyezik. Mutánsszinten minden attribuált mutáns szintetikus bejegyzésként kötődik a régi oldalhoz, és az új oldal ellen értékelődik ki.
- **Semmit nem hagytunk ki;** ez csak kiválasztás és riport.

| Pár | Teszt | Kihagyható | FALSE_SKIP | UNNECESSARY_RUN | FULL eredményváltás (teszt) | Mutáns átvitt | FALSE_CARRY | UNNECESSARY_INVALIDATION (felső korlát) | FULL státuszváltás (mutáns) |
|---|---|---|---|---|---|---|---|---|---|
| 12aaa60 → e4125af | 2441 | 40 | 0 | 1600 | 0 | 118 | 0 | 5982 | 1 |
| e4125af → e972017 | 2441 | 0 (az env változott) | 0 | 1640 | 0 | 0 | 0 | 6100 | 1 |
| e972017 → 69e1bfc | 2441 | 40 | 0 | 1600 | 0 | 118 | 0 | 5980 | 3 |
| 69e1bfc → f83c8f4 | 2446 | 40 | 0 | 1600 | 5 (új) | 118 | 0 | 5974 | 9 |
| f83c8f4 → ddcd0a4 | 2556 | 0 (env) | 0 | 1142 | 110 (új) | 0 | 0 | 5854 | 247 |
| ddcd0a4 → c34274e | 2561 | 0 (env) | 0 | 1754 | 5 (új) | 0 | 0 | 6093 | 8 |
| **Összesen** | 14886 | 120 | **0** | | | 354 / 36606 | **0** | | |

- **Az elfogadási kritérium ezen a korpuszon teljesül:** FALSE_SKIP = 0 és FALSE_CARRY = 0.
- **A szelektivitás:**
  - tesztek: 99,19% fut, a kihagyható 120 teszt mind a `tools/cidag` és a `pkg/principal` package-é;
  - mutánsok: 0,97% vihető át, ez a két COMPLETE package 118 mutánsa a három pár mindegyikén.
- **Az env kulcs három párban mozdult:** a végrehajtó forrása változott (A2). A végrehajtó nélküli env mind a hat párban azonos.
- **Egyetlen teszt eredménye sem változott:** a FULL-ban csak új tesztek jelentek meg (5, 110, 5), elveszett teszt nincs.
- **A döntés költsége:** fánként kb. 110 s kulcsolás (gráf 11 s, futásidejű megfigyelés kb. 92 s, kulcsok 8 s), páronként kb. 270 s a 6101 bejegyzés kiértékelése (riportkód, nem optimalizált).
- **Összehasonlító modell, KEYS_EQUAL** (own, in, minden elérő teszthalmaz kulcsa és a végrehajtó nélküli env egyezik, a státuszoktól függetlenül): 18 589 mutáns-párból 5 státusza mégis változott:
  - 4 LIVED ↔ TIMED OUT (`hostsign.Engine.handle` oda-vissza, `m5evidence.recordTime`, `m5evidence.stringList`): időzítés a rögzített időkorlát határán;
  - a már ismert instabil `41bac253` (`hostsign/policy.go:237`, LIVED → KILLED változatlan kód mellett).
  
  **Mind az 5 a mérés instabilitása, nem a kulcs hiányossága.** Az érvényben lévő szabály egyiket sem vitte át. Egy olyan modell viszont, amely a kulcsoknak UNVERIFIABLE állapot mellett is hinne, mind az 5-öt hamisan vinné át. A nyers státusz átviteléhez tehát a kulcsokon felül az instabilitás kezelése is kell; ez D10-kérdés.

**A 13. pont nyitott sorai:**
- a legalább 20 esetes, beültetett változtatásokat tartalmazó kontrollkorpusz, saját FULL-lal: a 11.1 és 11.2 esetei közül a P1B.5 kontrolljai fedik a K-INV1, KP1, KP4, KP6, KP9 és KP10 esetet, de ezekhez nem készült teljes mutációs FULL;
- a 8 hash-seed determinizmus sora.

A beültetett esetek FULL-ja egy helyi, teljes mutációs mérés (eddig git-alapú sorral, esetenként kb. 23 perc 4 workerrel), vagy egy CI-futás a fork egy ágán. **Mindkettő költséggel jár, ezért a végrehajtás módja külön döntés.**

**A tulajdonos döntése (P1B.7):** a 8 hash-seed determinizmus helyben, a kontrollkorpusz FULL-ja CI-ben a fork külön ágán, a három modell (A1–A4, T, S) összevetése riportként. Lásd lent.

## P1B.7 — determinizmus és a 20 esetes kontrollkorpusz (FULL CI-ben; A1–A4, T, S riportként)

**Változatlan:** az A1–A4, a kiválasztás, az 1/337 szelektivitás, a P1B.5 elbukott kontrolljai (K-INV6, G-POS2), minden gate. Nincs méréskihagyás, nincs evidencia-újrafelhasználás. A T és az S csak riport.

### 1. 8 hash-seed determinizmus (`determinism/`, helyben)

Az elvárások a futás előtt rögzítve (`expected.json`, commit `5823ffa`).

| Kontroll | Eredmény |
|---|---|
| D1: `object_keys.py` azonos bemeneten, `PYTHONHASHSEED` 0, 1, 2, 3, 42, 1000, 123456, 4294967295 | 8 bájtra azonos dokumentum (`6d5ec5e2…`) — **AS_EXPECTED** |
| D2: két független teljes futás (`tree.py`, két friss worktree, seed 7 és 11) | kulcs, gráf, tábla, katalógus bájtra azonos — **AS_EXPECTED** |
| D3: D2 a D1-gyel szemben | azonos — **AS_EXPECTED** |

Az `rt.json` a két futásban csak a fán kívüli hozzáférések számlálóiban tér el (például `cmd/relay` RUN 86198 vs. 86203). Ezek nem részei a kulcsnak; a kulcsolt runtime digestek azonosak.

**A 13. pont „Determinizmus” sora teljesül.**

### 2. A korpusz (`../p1b-corpus/`)

- **Felépítés:** 20 beültetett változás 6 csoportban (`corpus.py.txt`). Mindegyik eset fája = az alap (`98d3824`, Go-fája azonos a `c34274e`-ével) + csak az az egy eset; a fák nem halmozódnak.
- **Ág:** `research/cir-01-objqueue-p1b-corpus` (az alap és 20 commit, `commits.txt`). A név a javasolt `research/cir-01-p1b-corpus` helyett azért ez, mert a `cir01-objqueue` FULL módja csak `research/cir-01-objqueue*` ágra indul; a workflow-hoz nem nyúltam, a mérőeszköz változatlan.
- **Elvárások:** esetenként a FULL, az A1–A4, a T és az S várt eredménye, rögzítve minden alkalmazás, kulcsolás és mérés előtt (`expected.json`, commit `5823ffa`).
- **Előzetes validáció (helyben):** minden eset alkalmazható, a `go vet` és a négy package tesztjei zöldek. A C07 applierét a `go vet` miatt javítani kellett (két import csak a törölt teszté volt), az eset és az elvárás nem változott (`98d3824`).
- **FULL:** 21 `cir01-objqueue` futás sorosan, változatlan mérőeszközzel (`runs.txt`, `full/*.final.json.gz`). Minden futás sikeres.
- **Tesztek:** a teljes `go test -count=1 -json ./...` helyben, mind a 21 fán 0 bukott teszttel (`tests/`).
- **Kulcsok:** `tree.py.txt` MEASURED módban (`keys/`). A RECONSTRUCTED mód a companion YAML-t felülírná, és ezzel eltüntetné a C17-et.

| Csoport | Esetek |
|---|---|
| Objektum és függőség | C01 objektumtörzs, C02 hívott függvény, C03 konstans, C04 új `error`-implementáció (KP12) |
| Teszt és tesztsegéd | C05 új belső teszt (megöli a `6aee1e9f` CONTRACT_EQUIVALENT mutánst), C06 segédfüggvény, C07 teszttörlés, C08 TestMain |
| Reflection, dinamikus hívás | C09 csak `reflect.Call`-lal elért függvény, C10 `MethodByName` tesztsegédben, C11 a `decodeClientBody` által vizsgált struct mezője |
| Futásidejű és környezeti bemenet | C12 egy másik package testdata-ja, C13 külső program indítása tesztből, C14 go:embed fájl |
| Szemantikailag irreleváns | C15 csak dokumentáció, C16 sorbeszúrás minden objektum fölé, C17 companion YAML leírása |
| Sérült evidencia, gráfintegritás | C18 a hivatkozott sorszám elcsúsztatva, C19 egy tesztfájl pozíciói, C20 egy kötött evidenciafájl rekordja |

### 3. Eredmény

Az alap FULL-ja mind a 6101 mutánsra egyezik a `c34274e` CI-mérésével (AS_EXPECTED).

| | A1–A4 (érvényben) | T (riport) | S (riport, a 337-en) |
|---|---|---|---|
| Kihagyható teszt (51 221-ből, 20 eset) | 793 (1,5%) | 30 907 (60,3%) | — |
| **FALSE_SKIP** | **0** | **0** | — |
| Átvitt mutáns (122 020-ből) | 1416 (1,16%) | 8574 (7,03%) | — |
| **FALSE_CARRY** | **0** | **0** | — |
| Instabil státuszú átvitt mutáns | 0 | 0 | — |
| Átvitt bejegyzés a 337-ből (esetenként átlag) | 0,6 | — | 241,6 |
| Átvitt, de nyers státusza változott | — | — | **0** |

- **A FULL a 20 esetből 3-ban változott:**
  - **C05:** `6aee1e9f` LIVED → KILLED (elvárt), és a `b0cc6e13` NOT COVERED → KILLED (nem elvárt; az új teszt egy addig el nem ért mutánst is lefed).
  - **C07:** a csak a törölt teszt által ölt 4 mutáns: 1 LIVED-re, 3 NOT COVERED-re vált.
  - **Instabilitás:** egyetlen LIVED ↔ TIMED OUT váltás sem jelent meg a korpuszon.
- **Egyik modell sem vitt át változott mutánst, és egyik sem hagyott ki változott tesztet.**
- **Integritás (`integrity.json`):** mind a 21 fa a saját dokumentumaival SAME_TREE; a C19 fa a B0 dokumentumaival NOT_SAME_TREE (G1: 8 elcsúszott teszt) — AS_EXPECTED.
- **CI-költség (`ci-cost.json`):** futásonként 18 job, átlagosan 11,4 perc falióra (10,9–12,8), összesen 3137 runner-perc (futásonként kb. 150).

### 4. Eltérések az előre rögzített elvárásoktól (`result.json`: 82 ítélet, 69 AS_EXPECTED, 13 NOT_AS_EXPECTED)

Az elvárások nem módosultak; minden eltérés itt és a `result.json`-ban áll.

1. **A1–A4, 9 eset (C09, C11, C14–C20): „minden átvitt” helyett 118.** Az elvárás nem számolt azzal, hogy az alapon csak a `tools/cidag` 118 mutánsa vihető át:
   - az m5evidence és a hostsign UNVERIFIABLE a bindmodule go:embed opacitása miatt;
   - a principal mutánsait UNVERIFIABLE tesztbinárisok (cmd/relay stb.) is elérik.
   
   A 118 tehát a lehetséges maximum. Az eltérés az elvárás hibája, és konzervatív irányú.
2. **C05 FULL:** a `b0cc6e13` NOT COVERED → KILLED. Az elvárás csak a `6aee1e9f`-et nevezte meg. Egyik modell sem vitte át (m5evidence).
3. **C08 T:** a T 118 cidag-mutánst átvitt a TestMain hozzáadása után. A TestMain nincs benne egyetlen teszt típusos lezárásában sem, így a T nem látja; az A1–A4 (R3) látja. A FULL nem változott, ezért ez nem hamis átvitel, de **a T-ből hiányzik egy függés, amit az A1–A4 kezel**. Egy T-alapú szabályhoz a TestMain-t és a teszt-init-eket minden teszthez hozzá kellene adni.
4. **C10 T:** a T egy cidag-mutánst átvitt; azt csak olyan tesztek érik el, amelyek a `MethodByName`-et tartalmazó segédet nem hívják. Ez a T definíciójából következik; a FULL nem változott.
5. **C17:** egyik teszthalmaz sem mozdult. A `tools/cidag/main.yaml`-t egyetlen megfigyelt futás sem stat-olja: a cidag runtime-jában nincs YAML-bemenet, és a hostsign 434 stat-olt YAML-je között ez nincs. A K-INV6 eltérés (P1B.3) valós, és változatlanul megmarad, de ez az eset nem éri el. A FULL nem változott.
6. **C18 S: a sorszám-elcsúsztatást semmi nem látja.** Ez a korpusz legfontosabb új eredménye. A `ledger.go:161` → `:162` átírás után a hivatkozás a feltételsorról egy `refuse(...)` sorra mutat, mindkettő a `parseLedger`-ben (`aux.json`). Nem látják:
   - a kulcsok (E8);
   - az evidencia fájl+sha kötése;
   - **a P1B.6-ban javasolt object-id/1 szintű `evidence-ref/1`**.
   
   Egy objektumon belüli állításhoz a hivatkozott szövegtartomány digestje kell (például a sor vagy span sha256-ja az object-id mellett), nem elég a sorszám, és az objektum sem.

**Megerősített várakozások, a teljesség kedvéért:**
- **C04:** a KP12 327 objektumot mozdított, mind a B0-n is UNVERIFIABLE; a 337 objektumai közül egyiket sem érinti.
- **C12, C13:** a runtime miatt a cidag mozdul.
- **C16:** K-INV4: minden kulcs azonos.
- **C20:** az S 27 bejegyzést utasít el EVIDENCE kóddal.

### 5. Mire nem bizonyíték

- **A korpusz beültetett, egyfájlos változásokból áll.** A FALSE_CARRY 0 ezen a 20 esetes korpuszon igaz, nem általánosan.
- **A T és az S összevetésnek, nem javaslatnak készült.** A T két esetben (C08, C10) kevesebb függést lát, mint az A1–A4; a hamis átvitel itt csak azért 0, mert a FULL nem változott.
- **Az S a 337 közül esetenként kb. 242-t vinne át.** Hogy a nyers státusz mindig változatlan maradt, az az állítás és a mérés egybeesése ezen a korpuszon, nem az S helyességének bizonyítéka (P1B.6, 3. pont).
- **D17, D10, upstream integráció, production kapuváltás, claim státuszemelés: HOLD.**

