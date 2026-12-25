# Az `m5evidence` ekvivalensnek mondott túlélőinek átnézése

**Forrás:** a package-szintű ágens-futások ekvivalens-listái, összesen 238 bejegyzés. Az ítéletek az 5. kör (`69e1bfc`) állapota szerint.

**Módszer:**
- A csoportokat gépileg igazoltam (`../equivalents-parseLedger.md`).
- A maradékot három független ágens próbálta megölni, mutánsonként egy teszttel. Ahol nem sikerült, ott maguk vezették végig az invariánst a kódon.
- Minden ölést külön worktree-ben megismételtem: a teszt az eredetin átmegy, a kézzel alkalmazott mutánson elbukik.

## Összesítés

| | Bejegyzés |
|---|---|
| Valójában NOT COVERED, nem túlélő (elérhetetlen ágak) | 25 |
| Túlélő | 213 |
| ebből ekvivalens, igazolva | 201 |
| ebből megölve | 12 |

**A 201 ekvivalens igazolása:**
- 119 gépi, csoportonként:
  - 102 + 4 `return-empty-slice`: a hívók elutasításkor eldobják a szeleteket;
  - 7 üres objektumkulcs;
  - 2 üres `parents` lista;
  - 4 kétszeri parse.
- 82 ágensi: az invariánst kódhelyre vezették vissza (`A/B/C-verdicts.json`).

**Igazolatlan nem maradt.**

## A 12 megölt mutáns

| Mutáns | Hely | Mit mutat | Súly |
|---|---|---|---|
| `c58198c0` | `ledger.go:242`, a második `\|\|` → `&&` | Egy create kétszer, két különböző objektumhoz kötve: az eredeti elutasítja, a mutáns elfogadja. Erre nincs teszt. | **valódi teszthiány** |
| `fdce2316` | `ledger.go:406` (`stepLedger`), `\|\|` → `&&` | Egy csak RESERVED bejegyzést tartó ledger: az eredeti CHAIN_GAP-pel utasít el, a mutáns nil-dereferenciával pánikol. | **valódi teszthiány** |
| `a942f9a9` | `delete_verify.go:715`, `condition-to-false` | A creatort a törlés foglalása után más objektumhoz kötő BOUND bejegyzést a `parseLedger` átengedi; csak ez a sor utasítja el (BINDING_NOT_PROVEN). Az eredeti indoklás téves volt. | **valódi teszthiány** |
| `258ea896` | `adoption_verify.go:234`, a `sort.Strings` törlése | Rendezés nélkül az elutasítás szövege a map bejárási sorrendjétől függ, így nem determinisztikus. | determinizmus; csak a részletszöveg |
| `042e6c73` | `ledger.go:158`, `\|\|` → `&&` | Ugyanaz a kód (LEDGER_CORRUPT), csak a részletszöveg más. | gyenge |
| 6 mutáns (`751a14a7`, `f0e9e31e`, `d2370b79`, `cbc5898f`, `54fed4d8`, `59ca4413`) | `delete_verify.go:509, 563, 566` | Csak sha256-ütközéssel érhető el; a teszt a `canonicaljson.SetToJSONMock` hookkal szimulálja. | a hash-feltevés alatt ekvivalens |
| `6aee1e9f` | `delete_verify.go:159` (`intList`) | Csak közvetlen belső hívással érhető el; a `ParsePolicy` ilyen bemenetet nem enged át. | belső |

**Döntés (a tulajdonos, 2026-12-23):**
- **Az 5 elérhető viselkedés tesztje bekerült a package-be:** a 3 valódi teszthiány, a determinizmus és a részletszöveg. Helyük:
  - `pkg/m5evidence/ledger_reachable_test.go`: kettős kötés, a misplaced refs, a csak RESERVED ledger;
  - `pkg/m5evidence/verify_reachable_test.go`: rendezett tag-sorrend, a creator más objektumhoz kötése.
- **A 6 ütközéses és az 1 belső mutáns ekvivalens:** a sha256 ütközésmentességére, illetve arra hivatkozva, hogy a `ParsePolicy` ilyen bemenetet nem enged át.

**A `[[mutation.expect]]` jelöltjei: 208 mutáns** (201 + 7). A gyilkos tesztek eredetijei bizonyítékként maradnak (`*-kills_test.go.txt`).
