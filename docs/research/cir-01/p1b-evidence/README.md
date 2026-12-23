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
