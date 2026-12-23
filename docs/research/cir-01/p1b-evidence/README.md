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
