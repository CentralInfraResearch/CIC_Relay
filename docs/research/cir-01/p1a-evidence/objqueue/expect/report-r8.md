# Mutation expect report (CIR-01, report only)

Run input `sha256:237091461ce7a4b376c56df4317c11fc78df4066be84cda37fc75a2ac02bfbd8` (run-level), tree `39709cb3651ed22ba13860694e805d1324b1c449`.

## Raw result (the measurement)

| Status | Mutants |
|---|---|
| KILLED | 5764 |
| LIVED | 282 |
| NOT COVERED | 48 |
| TIMED OUT | 7 |

Raw efficacy (KILLED / (KILLED + LIVED)): **95.34%**.

## Evaluated by the expect list (separate; changes no verdict)

ACCEPTED classifications take 0 LIVED mutants out: evaluated efficacy **95.34%**. TIMED OUT stays 7.

| Survivor verdict | Mutants |
|---|---|
| STALE | 337 |

STALE: 337 classifications made on another input; they are not carried over (a new input needs each reason re-checked, per object only with P1B).

Problems: 0 entries of mutants that did not survive.
