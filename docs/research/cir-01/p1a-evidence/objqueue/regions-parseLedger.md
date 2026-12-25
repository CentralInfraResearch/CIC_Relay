| object | lines | region | mutants | survived | uncovered | efficacy |
|---|---|---|---|---|---|---|
| `parseLedger` | 70-72 | `if len(raw) == 0 \|\| raw[len(raw)-1] != '\n'` | 10 | 2 | 0 | 80.00% |
| `parseLedger` | 95-97 | `if busy[t] != ap && blocked[t] != ap && occupied[t] != ap` | 8 | 0 | 0 | 100.00% |
| `parseLedger` | 99-101 | `if p == object` | 5 | 0 | 0 | 100.00% |
| `parseLedger` | 106-384 | `for range bytes.Split(raw[:len(raw)-1], []byte{'\n'})` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 107-107 | `n := uint64(i + 1)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 109-111 | `if err != nil` | 7 | 2 | 0 | 71.43% |
| `parseLedger` | 113-115 | `if !ledgerKeys[k]` | 7 | 2 | 0 | 71.43% |
| `parseLedger` | 120-120 | `e.approval, _ = m["approval_digest"].(string)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 121-121 | `e.decision, _ = m["decision_digest"].(string)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 122-122 | `e.target, _ = m["target"].(string)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 123-123 | `e.etag, _ = m["etag"].(string)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 124-124 | `e.opc, _ = m["opc_request_id"].(string)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 125-125 | `e.reason, _ = m["reason"].(string)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 126-126 | `e.creates, _ = m["creates"].(bool)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 127-127 | `e.object, _ = m["object"].(string)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 128-128 | `e.logical, _ = m["logical"].(string)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 129-129 | `e.creator, _ = m["creator"].(string)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 130-130 | `e.deletes, _ = m["deletes"].(bool)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 131-131 | `e.refs, _ = m["refs"].(string)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 132-132 | `e.realization, _ = m["realization"].(string)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 133-135 | `if has && !e.deletes` | 8 | 2 | 0 | 75.00% |
| `parseLedger` | 136-136 | `e.outcome, _ = m["outcome"].(string)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 137-137 | `e.evidence, _ = m["evidence_digest"].(string)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 138-138 | `e.resolution, _ = m["resolution_digest"].(string)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 139-139 | `e.resolver, _ = m["resolver_approval_digest"].(string)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 140-142 | `if has && !e.creates` | 8 | 2 | 0 | 75.00% |
| `parseLedger` | 143-145 | `if st == "ADOPTED" && (e.object == "" \|\| e.logical == "" \|\| e.creates ...` | 23 | 2 | 0 | 91.30% |
| `parseLedger` | 146-148 | `if st == "BOUND" && (e.object == "" \|\| e.logical != "" \|\| e.creates \|\|...` | 23 | 2 | 0 | 91.30% |
| `parseLedger` | 149-151 | `if st != "RESOLVED" && st != "RELEASED" && (e.outcome != "" \|\| e.resol...` | 27 | 2 | 0 | 92.59% |
| `parseLedger` | 152-154 | `if st != "RESERVED" && st != "ADOPTED" && st != "BOUND" && (e.creates ...` | 19 | 2 | 0 | 89.47% |
| `parseLedger` | 155-157 | `if e.realization != "" && (!approvalid.ValidDigest(e.realization) \|\| s...` | 27 | 2 | 0 | 92.59% |
| `parseLedger` | 158-160 | `if e.refs != "" && (st != "RESERVED" && st != "ADOPTED" \|\| st == "RESE...` | 18 | 3 | 0 | 83.33% |
| `parseLedger` | 161-163 | `if st == "RESERVED" && (e.deletes && (e.object == "" \|\| e.logical == "...` | 22 | 2 | 0 | 90.91% |
| `parseLedger` | 164-166 | `if ok` | 4 | 0 | 0 | 100.00% |
| `parseLedger` | 167-169 | `if !sok \|\| e.seq != n \|\| p != prev` | 11 | 2 | 0 | 81.82% |
| `parseLedger` | 170-172 | `if !approvalid.ValidDigest(e.approval) \|\| !approvalid.ValidDigest(e.de...` | 11 | 2 | 0 | 81.82% |
| `parseLedger` | 174-240 | `case "RESERVED"` | 102 | 25 | 0 | 75.49% |
| `parseLedger` | 189-191 | `if ok` | 6 | 2 | 0 | 66.67% |
| `parseLedger` | 196-198 | `if !ok` | 7 | 2 | 0 | 71.43% |
| `parseLedger` | 199-201 | `if realOf[ap] != e.realization` | 7 | 2 | 0 | 71.43% |
| `parseLedger` | 203-205 | `if ok` | 6 | 2 | 0 | 66.67% |
| `parseLedger` | 241-255 | `case "BOUND"` | 27 | 6 | 0 | 77.78% |
| `parseLedger` | 249-251 | `if held` | 6 | 2 | 0 | 66.67% |
| `parseLedger` | 256-295 | `case "ADOPTED"` | 17 | 3 | 0 | 82.35% |
| `parseLedger` | 261-263 | `if held` | 6 | 2 | 0 | 66.67% |
| `parseLedger` | 264-266 | `if held` | 6 | 2 | 0 | 66.67% |
| `parseLedger` | 269-271 | `if held` | 6 | 2 | 0 | 66.67% |
| `parseLedger` | 275-277 | `if !ok` | 7 | 2 | 0 | 71.43% |
| `parseLedger` | 278-280 | `if realOf[ap] != e.realization` | 7 | 2 | 0 | 71.43% |
| `parseLedger` | 282-284 | `if ok` | 6 | 2 | 0 | 66.67% |
| `parseLedger` | 296-319 | `case "COMPLETED", "UNCERTAIN", "REQUESTED"` | 52 | 6 | 0 | 88.46% |
| `parseLedger` | 320-331 | `case "REFUSED"` | 29 | 5 | 0 | 82.76% |
| `parseLedger` | 332-351 | `case "RELEASED"` | 53 | 10 | 0 | 81.13% |
| `parseLedger` | 352-377 | `case "RESOLVED"` | 56 | 9 | 0 | 83.93% |
| `parseLedger` | 378-379 | `default` | 3 | 2 | 0 | 33.33% |
| `parseLedger` | 381-381 | `prev = sha256Hex(line)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 382-382 | `entries = append(entries, e)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 383-383 | `heads = append(heads, prev)` | 1 | 0 | 0 | 100.00% |
| `parseLedger` | 385-385 | `return` | 4 | 0 | 0 | 100.00% |
