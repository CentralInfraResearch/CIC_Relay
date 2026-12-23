# Mutation expect report (CIR-01, report only)

Run input `sha256:7982596d900665b5d71364a9c83beed2792fa175fe5baa1b2b471fbdb2ff81de` (run-level), tree `629d49cfe8f023f4e7b0cd9e4a29d327e60ef8b2`.

## Raw result (the measurement)

| Status | Mutants |
|---|---|
| KILLED | 5758 |
| LIVED | 282 |
| NOT COVERED | 54 |
| TIMED OUT | 7 |

Raw efficacy (KILLED / (KILLED + LIVED)): **95.33%**.

## Evaluated by the expect list (separate; changes no verdict)

ACCEPTED classifications take 0 LIVED mutants out: evaluated efficacy **95.33%**. TIMED OUT stays 7.

| Survivor verdict | Mutants |
|---|---|
| ACCEPTED_DIFFERENCE/PROPOSED | 4 |
| CONTRACT_EQUIVALENT/PROPOSED | 12 |
| EQUIVALENT/PROPOSED | 314 |
| NON_TERMINATING/PROPOSED | 7 |
| UNRESOLVED | 6 |

STALE: 0 classifications made on another input; they are not carried over (a new input needs each reason re-checked, per object only with P1B).

Problems: 0 entries of mutants that did not survive.
