# CIR-01 object queue: local evidence (before the first GitHub run)

- `costs.json`: seconds per mutant per file, from the 8 shard reports of the GitHub go-mutants run 51175922696
  (commit c4a7a88), `scripts/object_mutation.py costs`. Used for the order of the queue only.
- `local-e2e-*`: two workers, one local bare remote as the queue, `pkg/principal` + `pkg/hostsign`
  (1529 mutants, 23 object tasks, every task DONE in epoch 1, no corrupt record), measured on c4a7a88.
  Compared with the CLI run of d7534ce (same code under pkg/ and tools/cidag): 1526 equal, 3 differ
  (`local-e2e-diff-vs-cli.json`, CLI KILLED, queue LIVED), all in pkg/hostsign, all killed in the CLI run by
  the whole `centralrelay/pkg/hostsign` binary, not by a named test.
- `cli-rerun-of-the-3.txt`: the CLI again, one mutant at a time: 616d6267 and e269a219 killed by the whole
  hostsign binary, 41bac253 SURVIVES (its kill in the full CLI run did not repeat).
- `objmutexec-widened-the-3.txt`: the executor after the fix (a survivor of the covering tests is confirmed
  against the whole binaries of its own and its covering packages): the same three verdicts as the CLI rerun.
