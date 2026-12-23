# Az 54 NOT COVERED mutáns vizsgálata (7. kör)

A 7. kör 54 NOT COVERED mutánsát két ágens nézte át a `3a1a1a0`-n:
- **X**, 29 mutáns: `evidence.go`, `jsonx.go`, `resolution_v1.go`, a hostsign `engine.go`, `headers.go`, `policy.go`;
- **Y**, 25 mutáns: `delete_verify.go`, `write_resolution_verify.go`, `binding_verify.go`, `create_verify.go`.

Az Y 25 mutánsából 24-nél egy korábbi átnézés elérhetetlenséget állított. Az ágens ezt cáfolandó hipotézisként kapta. Egyiket sem cáfolta.

| Verdict | X | Y | Összesen | Expect-kategória |
|---|---|---|---|---|
| unreachable-verified | 22 | 20 | 42 | EQUIVALENT (PROPOSED) |
| elérhető, de ekvivalens (`unverified`, az indoklás szerint ekvivalens) | 3 | 0 | 3 | EQUIVALENT (PROPOSED) |
| reachable-only-by-collision | 0 | 5 | 5 | CONTRACT_EQUIVALENT (PROPOSED) |
| covered-killed | 4 | 0 | 4 | nincs a listán, teszt öli |

## A megölt mutánsok

**`bf787855`, `evidence.go:168`:** ölő teszt a `pkg/m5evidence/notcovered_reachable_test.go`-ban.
- Csak a nil és az üres lista különbségét rögzíti az exportált Policy-ben.
- A Verify ítélete ettől nem változik.

**`54aa1f26`, `policy.go:472`:** ölő teszt a `pkg/hostsign/notcovered_reachable_test.go`-ban.
- Csak egy kézzel épített `OperationPolicy` éri el.
- A `Policy.Validate` az ilyen policyt elutasítja.

**`3fd0f96f`, `9ba5bf97`, `engine.go:534`:** a `71691f0` `TestABodyReadPastTheDeadlineIsATimeout` tesztje már megöli őket.

Az első kettőt kézi mutációval újraellenőriztem: a teszt az eredeti kódon zöld, a mutánson piros.

## Az ekvivalens, elérhető mutánsok

**`957774cd`, `a9febf5b`, `evidence.go:568`:** a `v == 0` ág ugyanazzal a kóddal és ugyanazzal a részletszöveggel utasít el.
- A `pkg/m5evidence/notcovered_reachable_internal_test.go` lefedi a kódrészt.
- A teljes m5evidence suite zöld a mutánson; a `957774cd`-n újraellenőriztem.

**`8716de5e`, `policy.go:523`:** az elhagyott bindingeket senki nem olvassa.
- Egyetlen hívó van, az `engine.go:439`.
- A hívott `ValidateTargetIn` csak a `Bindings[in.ResourceID]`-t olvassa.

## Érvényességi megjegyzés

**`b0cc6e13`:** 64 bites `int` mellett elérhetetlen. 32 bites `int` mellett (386/arm) a `Sscanf` 2^31−1 fölött hibázna, így ott elérhető.

## Fájlok
- `X.json`, `Y.json`: a bemenetek;
- `*-verdicts.json`: a verdictek;
- `*-kills*_test.go.txt`: az ágensek eredeti tesztjei.
