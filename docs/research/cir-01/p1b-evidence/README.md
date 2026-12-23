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
