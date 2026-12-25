# A 8. kör (51389853450, `c34274e`): kutatási referencia-baseline

**Elfogadva (tulajdonos, 2026-12-23): ez a CIR-01 kutatási referencia-baseline-ja** (`research-baseline.json`).
- A production mutation baseline-t nem cseréli le.
- A `.mutation-baseline.json` és a meglévő kapuk változatlanok.

**A futás:**
- 18 job, mind zöld, a falióra 11,5 perc;
- 16 worker, mind ugyanazzal a `prepared_digest`-tel, újrapróbálás nélkül;
- 150 feladat, mind epoch 1, sérült rekord nincs.

## Elfogadási kritériumok

Az ellenőrzés: `accept8.py.txt`, a kimenete `accept8.out.txt`.

| Feltétel | Elvárt | Eredmény |
|---|---|---|
| Tervezett mutánsok végrehajtása | 100% | 6101/6101 |
| Hat újonnan tesztelt mutáns (`six.json`) | 6/6 KILLED | 6/6 KILLED |
| Korábban megölt mutánsok regressziója | 0 megmagyarázatlan | 0. A 7. körben KILLED mutánsok közül egy sem változott. |
| Timeout-kísérletek nyers evidenciája | 100% | 7/7, mindkét kísérlet megvan (`timeouts-attempts.json`) |
| Automatikus evidencia-újrafelhasználás | 0 | 0. A 337 bejegyzés STALE, a lista nem változott (byte-azonos). |
| Expect-lista státusza | PROPOSED | 337/337 PROPOSED |
| Meglévő production kapuk módosítása | 0 | 0 a 7. kör óta (`ddcd0a4..b1ee841`) |

### A production kapuk

**A 7. kör óta egyik kapufájl sem változott.** A PR #2 egésze a P0 alaphoz képest a korábban jóváhagyott prototípusokból hoz kiegészítéseket a fork kapu-workflow-iba:
- **cancel-siblings** (`d779801`, `eb2552e`, `e80e470`): egy elbukott kapu leállítja a commit többi ellenőrzését (`if: failure() && !cancelled()`);
- **az `objmutexec` tesztlépés** a `verify.yml`-ben (`fff6823`).

Ezek csak hozzáadnak: egyik sem lazít kaput, nem hagy ki ellenőrzést, és nem változtat elfogadási feltételt.

## Eredmény (nyers)

| Státusz | 7. kör | 8. kör |
|---|---|---|
| KILLED | 5758 | 5764 |
| LIVED | 282 | 282 |
| NOT COVERED | 54 | 48 |
| TIMED OUT | 7 | 7 |
| Efficacy | 95,33% | 95,34% |

**Az átmenetek:**
- NOT COVERED → KILLED: 4;
- LIVED → KILLED: 2;
- NOT COVERED → LIVED: 2. Ez a `957774cd` és a `a9febf5b` (`evidence.go:568`). Az új belső teszt lefedi őket, és az átnézés szerint ekvivalensek, így a várt eredmény LIVED.

**A 7 TIMED OUT** mindkét kísérletben időtúllépés volt: 38,5 s, majd 77 s. Ez a NON_TERMINATING besorolás nyers evidenciája.

Az expect-riport: `../expect/report-r8.md`. A lista a 7. kör bemenetére készült, ezért minden bejegyzés STALE. A lista ezen a futáson nem épült újra. Az átkötéshez az indoklásokat újra kellene ellenőrizni; objektumszintű érvényességhez a P1B kell.

A baseline adatai: `research-baseline.json` (package-enkénti státuszok, a futás bemenete, a `final.json` sha256-ja).
