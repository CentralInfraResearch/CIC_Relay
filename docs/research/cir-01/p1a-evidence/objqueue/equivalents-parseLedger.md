# A `parseLedger` 117 túlélőjének átnézése

A forrás a ledger-ágens package-szintű futása, az ágens ekvivalens-indoklásaival. Tételesen: `equivalents-parseLedger.json`.

| Csoport | Mutáns | Ellenőrzés |
|---|---|---|
| `return-empty-slice` | 102 | **Igazolt.** A függvényben 51 elutasító `return nil, nil, refuse(...)` van, 51 × 2 szelet = 102. Mindkét éles hívó (`bindings.go:56`, `ledger.go:424`) `rf != nil` esetén azonnal visszatér, és eldobja a szeleteket. |
| üres objektumkulcs (187, 238, 306, 311, 329, 349 ×2) | 7 | **Igazolt.** A `busyObj`/`blockedObj`/`pendingObj` lekérdezése csak `e.object != ""` alatt (189) és a `validLedgerRefs` által ellenőrzött, nem üres hivatkozásokon (202, 281) történik; az üres kulcs írása vagy törlése nem figyelhető meg. |
| üres `parents` (235, 287) | 2 | **Igazolt.** Hivatkozás nélküli bejegyzés üres listát kap; a `dependent()` belső ciklusa ezen semmit nem talál, a `targetOf`-ot csak ez a ciklus olvassa. |
| Soron átívelő invariánsok | 6 | **Az ágens indoklása, külön nem igazolt.** Mindegyik egy korábbi sor elutasítására vagy egy állapot-invariánsra épül. |

**Az ágens indoklásával maradó 6 mutáns:**

| Sor | Szabály | Az ágens indoklása (rövidítve) |
|---|---|---|
| 158 | or-to-and | line 158 or-to-and: line 158 'st == RESERVED && !e.creates // e.deletes' -> '&&' (textually x1 // x2 && x3 // x4): it differs only when x2 (a RESERVED |
| 242 | or-to-and | line 242 or-to-and: line 242 first '//' -> '&&': differs only when the state is neither COMPLETED nor RESOLVED while occupied[target] == approval; occ |
| 242 | or-to-and | line 242 or-to-and: line 242 second '//' -> '&&' (textually x1 // x2 && x3 // x4): differs only for a non-create in state COMPLETED/RESOLVED with occu |
| 334 | or-to-and | line 334 or-to-and: line 334 'mk.object == "" // !effected' -> '&&': with mk.object == "" effected is never set (REQUESTED requires a delete, which ha |
| 343 | delete-assignment | line 343 delete-assignment: line 343 RELEASED not recorded in state: the approval stays REQUESTED; state is read only for 'seen' (present either way), |
| 368 | condition-to-true | line 368 condition-to-true: line 368 forced true: for a resolved write without object it deletes blockedObj[""] and, if EFFECTED, sets effected[ap] an |

**Következtetés:**
- **111 túlélő igazoltan ekvivalens**, felvehető a `[[mutation.expect]]` listára.
- **A maradék 6** egy-egy célzott teszttel dönthető el: ha a teszt megöli, nem volt ekvivalens; ha a feltétel elérhetetlen, a teszt ezt dokumentálja.

**Utólag (`eqrev/README.md`):** a 6 maradékot egy független ágens is átnézte. A 158-as és a 242-es második mutánst egy teszt megölte, a többi 4 igazoltan ekvivalens. A `parseLedger` 117 túlélőjéből így 115 ekvivalens és 2 nem az.
