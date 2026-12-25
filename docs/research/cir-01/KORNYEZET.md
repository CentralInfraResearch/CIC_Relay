# CIR-01 munkakörnyezet (kutatási fork)

A P1B-pipeline teljes környezete a repóból újraépíthető. A munkakönyvtár és a cache eldobható: a rekord a `scripts/research_env.py` és a `scripts/research_env.lock.json`.

```sh
python3 scripts/research_env.py bootstrap --forms <a cic-primitive-forms klónja>
python3 scripts/research_env.py verify
```

| Elem | Forrás | Ellenőrzés |
|---|---|---|
| Go 1.26.12 (mérés) és Go 1.27.2 (extractor) | go.dev/dl archívum | sha256 a lockban; `go env GOVERSION` |
| Modul-cache-ek | egyszeri feltöltés a proxyról | go.sum és sum.golang.org; mérés közben `GOPROXY=off` |
| typeddeps | a Forms lockolt commitja (`forms_tools.lock.json`) | kettős építés, bájtra azonos; sha256 = `extractor-identity.json` |
| go-mutants | `go install …@<az objmutexec go.mod verziója>` | kettős építés, sha256 a lockban |
| objinventory | `tools/objinventory` | kettős építés, sha256 a lockban |
| Python | `requirements.txt` (`--require-hashes`) | `pip freeze` a pinekhez |
| strace | rendszercsomag | verzió = 6.19 |
| companion YAML | `scripts/py_companion.py` | a kutatási companionokat bájtra reprodukálja |

Elhelyezés: `~/cic-research/cir-01/` (toolchainek, eszközök, venv, `menv.sh`, `xenv.sh`) és `~/.cache/cic-research/` (letöltések, modul- és build-cache).

**Folytonosság a korábbi környezettel (2026-12-23):**
- a typeddeps újraépítve bájtra azonos (`cd9ff8d2…`);
- a go-mutants modulverziója és h1-e azonos a korábban használt binárisé;
- a mérési `go` bináris bájtra azonos a korábban használttal.

A nyers mérési evidencia a repóba kerül (`docs/research/cir-01/p1b-evidence/`), nem csak a munkakönyvtárba.
