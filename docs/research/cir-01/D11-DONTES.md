# CIR-01 D11: mérőeszköz és bevezetés

**Döntés (2026-12-23):** a Go mutációs mérés eszköze a **go-mutants** (a gremlins helyett).

**Ami ettől még HOLD:**
- az upstreambe vitel;
- a production-integráció;
- a Relay mai kapuinak (`mutation-pr`, `mutation`, `nightly`) lecserélése.

Ezek a gazda külön döntései. Lent bevezetési sorrendként szerepelnek.

## 1. Mire épül a döntés (mérve, a kutatási forkban)

| Kérdés | Eredmény | Hol |
|---|---|---|
| Pontosabban mér-e? | Igen. Ugyanazon a 4 package-en: `m5evidence` gremlins 92,18% vs go-mutants 80,72%, `hostsign` 97,61% vs 93,27%. A go-mutants 602 túlélő sorából 279-et a gremlins nem is mutál. | P1A 8.2 |
| Fut-e a Relay-ben? | Igen, két tesztillesztéssel: `573c7ac` (hostsign arch-teszt) és `d7534ce` (realizationrel `TestMain`). | P1A 8.1 |
| Lefuttatható-e a teljes kör ésszerű idő alatt? | 6102 mutáns, 150 feladat, 16 GitHub-runner: **10,5 perc**. A CLI 8 fix shardja 36 perc. | P1A 9.2a |
| Megismételhető-e? | 6102 mutánsból körönként 0–3 eltérés: időkorlát egy lassú runneren, és egy instabil teszt (`hostsign/policy.go:237`, KILLED és LIVED között vált). | P1A 9.2a |
| PR-kapuként olcsóbb-e? | A diff-mód egy valódi upstream változáson 222 mutánst mér a package 3256-jából: 5,0 perc, kb. 4,6 runner-perc. A `mutation-pr` ugyanerre 10,7 perc, kb. 9,2 runner-perc. | P1A 9.4 |
| Biztonságos-e a szűkítés? | A `mutation_plan.py` szabályait változatlanul használja, csak szűkít. Bizonytalan esetben (tesztsegéd, package-szintű sor, törlés) a teljes package-et méri. | P1A 9.4 |

## 2. Bevezetési sorrend (javaslat a gazdának; mind HOLD)

1. **A két tesztillesztés upstreambe** (`573c7ac`, `d7534ce`). Ez önmagában semmit nem változtat a mai kapukon, de nélküle a go-mutants nem fut.
2. **`cancel-siblings` a kapukban:** egy bukó kapu leállítja a commit többi ellenőrzését (79 helyett 4,3 runner-perc), a leállításra pedig nem reagál. Független a D11-től, külön is bevezethető.
3. **A teljes mérés:** a `mutation` / `nightly` gremlins-shardjai helyett az objektumverem.
   - Egy ideig mindkettő fusson párhuzamosan, csak riportként.
   - A váltás feltétele, hogy két egymást követő kör egyezzen.
4. **A PR-kapu:** a `mutation-pr` helyett a diff-mód.
   - Előbb riportként, a `mutation-pr` mellett, néhány valódi PR-on.
   - Kapuvá csak az alábbi 3. pont nyitott kérdéseinek lezárása után váljon.
5. **Küszöbök:** a gremlins-ratchet számai nem vihetők át. A go-mutants efficacy-je más mutánshalmazon számol, ezért új baseline kell, és egy ekvivalens-lista (`[[mutation.expect]]`).

## 3. Nyitott, a kapuvá tétel előtt

- **Tesztsegéd-változás:** `0a252a9` óta a segédre név szerint, tranzitívan hivatkozó tesztek számítanak, nem a teljes package. A 6428db5-ön ez 7521 helyett 3761 mutáns.
  - Továbbra is a teljes package számít, ha egy package-szintű deklaráció hivatkozik a segédre, vagy ha a `TestMain` vagy egy `init` változik, illetve eléri a segédet.
  - A névalapú egyezés túlbecsül. Pontosabb csak típusinformációval lenne.
- **Kihagyott tesztek:** egy önmagát kihagyó teszt (például `CIC_ORACLE_MODULE` nélkül) a mérésben láthatatlan, mindkét eszköznél. A diff-mód kiírja az ilyet; a mérési környezetnek kell eldöntenie, futnak-e ezek a tesztek.
- **Diagnosztika és instabil tesztek:** az előkészítés a modul összes tesztjét futtatja, így egy mért package-en kívüli instabil teszt is kiejthet egy workert. Ez a 6. kör w8-ja: `core/nexus/operator` `TestPollingWatcher_StateDiff_Create`.
  - Az `objmutexec` kiírja a bukott tesztet, és egyszer újra előkészít (`7c8d8e0`).
  - A watcher teszt javítása upstream javaslat, HOLD.
- **Ekvivalensek:** az `m5evidence` 213 túlélőjét átnéztük (`p1a-evidence/objqueue/eqrev/README.md`). 201 igazoltan ekvivalens, igazolatlan nem maradt, 12-t pedig egy teszt megölt.
  - A 12-ből 3 valódi teszthiány: egy create kettős kötése, egy pánik a csak RESERVED ledgeren, és a törlés kötés-ellenőrzése.
  - Döntve (2026-12-23): az 5 elérhető viselkedés tesztje bekerült a package-be. A 7 ütközéses és belső mutáns ekvivalens, így a jelölt 208.
  - Az ekvivalensekből lesz a `[[mutation.expect]]` lista.
- **A maradék 272 túlélő** (`p1a-evidence/objqueue/eqrev2/README.md`): a go-mutants mérése szerint **199 megölhető**, 72 ekvivalens, 1 nyitott.
  - Az előző kör 94%-os ekvivalens-aránya nem általánosítható. A `hostsign/policy.go` 55 túlélőjéből 51-et megölt egy teszt.
  - Három ellenőrző-oldali eltérés került elő: az üres `expected_relations`, az érvénytelen UTF-8 kulcs és a `/` a `resource_id`-ben. Ezekről külön döntés kell.
  - Döntve (2026-12-23): a gyilkos tesztek bekerültek a package-ekbe. A 7. körben 282 túlélő maradt (efficacy 95,33%): 280 ekvivalens és 2 nyitott.
  - A 3 eltérés reprodukáló tesztet kapott (`pkg/m5evidence/known_discrepancy_test.go`). Ezek a jelenlegi viselkedést rögzítik; a javításuk upstream döntés, HOLD.
- **Időmérés:** PR-forgalom nélkül is 12,5 perc (5. kör); a runnerek sebessége szór, a mérés 7,3–9,4 perc között mozog.
- **Expect-lista (prototípus, csak riport):** `.mutation-expect.json` és `scripts/mutation_expect.py`, leírása: `p1a-evidence/objqueue/expect/README.md`.
  - A 7. kör 280 LIVED túlélője és 7 lefagyása javasolt (PROPOSED) besorolást kapott. Elfogadott besorolás nincs, ezért a nyers és az értékelt efficacy egyaránt 95,33%.
  - Az `input_merkle_hash` futásszintű, így minden besorolás csak a saját futására érvényes. Szelektív érvényességhez a P1B kell.
- **Az 54 NOT COVERED vizsgálata** (`p1a-evidence/objqueue/notcovered/README.md`):
  - 4 elérhető, és teszt öli: 2 új teszt, 2-t a `71691f0` öl;
  - 45 elérhetetlen vagy elérhető, de ekvivalens;
  - 5 csak ütközéssel ölhető.
  - Mind PROPOSED az expect-listában. Az expect-lista így 337 bejegyzést tartalmaz.
- **A 8. kör (51389853450) a kutatási referencia-baseline** (tulajdonos, 2026-12-23). A production mutation baseline-t nem cseréli le.
  - Az expect-lista bejegyzései STALE állapotban maradnak a P1B-ig, és nem épülnek újra minden futásra.
- **Időkorlát lassú runneren:** a túlélő határán a TIMED OUT nem stabil ítélet. A kapunak a TIMED OUT-ot újra kell mérnie, vagy külön kell kezelnie.
- **Bizalom:** a verem a fork git refjein fut (D4), `contents: write` joggal. Upstreamben ez a fő repo refjeit jelentené, ami külön döntés.
