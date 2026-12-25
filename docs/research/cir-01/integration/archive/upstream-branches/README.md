# A CentralInfraCore/CIC_Relay 11 mérő- és próba-ágának archívuma

Ezeket az ágakat a CIR-01 mérései hozták létre. A tulajdonos jóváhagyásával az upstreamből törlődnek; törlés előtt minden tartozékuk ide került.

| Fájl | Tartalom |
|---|---|
| `MANIFEST.json` | ág → pontos commit SHA → kutatási tag → CI-futás(ok): azonosító, URL, konklúzió, artefaktok a GitHub `digest`-jével; minden archivált fájl sha256-ja |
| `SHA256SUMS` | `sha256sum -c SHA256SUMS` formában ugyanezek, plusz a `MANIFEST.json` hash-e |
| `branches.txt`, `runs.ndjson` | a nyers ág- és futáslista az API-ból |
| `logs/<run>-logs.zip` | a futások teljes naplója (`/actions/runs/<id>/logs`) |
| `artifacts/zip/<run>-<artifact>-<név>.zip` | az eredeti artefakt-zipek; mind a 64 sha256-ja egyezik a GitHub `digest`-jével |
| `sources.bundle` | `git bundle` a 11 ág csúcsával (`refs/cir01-archive/<ág>`); előfeltétele a `c629b2b` (upstream `main`, a kutatási repóban is megvan) |

**Forrásfák.** A 11 commit ebben a repóban `cir01-archive/<ág cir01/ nélkül>` tagként is megvan, pontosan az upstream SHA-n. A `d3aa009` (go-mutants első próba) máshonnan nem érhető el.

**Ellenőrzés:**
```
sha256sum -c SHA256SUMS
git bundle verify sources.bundle          # a c629b2b-t tartalmazó klónban
git bundle list-heads sources.bundle      # = MANIFEST.json branches[].sha
git rev-parse cir01-archive/measure/pool-1   # = 75aa12f4…
```

**Megjegyzés:** az `51542333532` (`pool-smoke`) futás „success” konklúziója hamis zöld volt. A seal valójában `pass=False`-t jelentett, de a pipefail nélküli `| tee` elnyelte. A #334 ezt `bash -eo pipefail`-lel javította. A mérések kiértékelése: `../../measure/`, `../../ATADAS.md`.
