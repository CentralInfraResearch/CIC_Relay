// Command objmutexec is the CIR-01 (research fork) mutation executor of one worker: it prepares ONE go-mutants session
// (one instrumented tree holding every mutant, the test binaries compiled once) and then measures any set of mutants
// against those binaries, without rebuilding, for as long as it is fed.
//
// Mutation, instrumentation, compilation and the execution of a mutant are go-mutants' (its engine API,
// github.com/P4suta/go-mutants, pinned in go.mod). This program only chooses what to run for one mutant:
//
//   - not accepted by go-mutants (does not compile) -> NOT VIABLE, not executed;
//   - no passing test covers it (Session.CoveringTests) -> NOT COVERED, not executed;
//   - otherwise each package whose tests cover it, with -test.run naming exactly those tests, until one kills it;
//   - a mutant that survives that is confirmed against the WHOLE test binary of its own package and of every covering
//     package (no -test.run): go-mutants' own run widens a package to its whole binary when it cannot narrow it
//     (GOM7603/GOM7604), and a kill the narrowing missed is a kill;
//   - the timeout is max(10s, 5 x the slowest control run), the rule go-mutants derives its own timeout by,
//     measured here with Session.Control on the covering packages.
//
// Protocol (JSON lines): `objmutexec serve` writes one ready line (the catalogue and the measured preparation), then
// reads one request per line, {"task": "...", "mutants": ["<64-hex id>", ...]}, and answers each with
// {"task": "...", "mutants": [{"id", "status", "outcome", "killed_by", "duration_ms"}]} in the request's order.
// status is the vocabulary of scripts/go_shards.py: KILLED, LIVED, TIMED OUT, NOT COVERED, NOT VIABLE. An outcome
// go-mutants could not decide (inconclusive, errored) fails the request; it is never turned into a verdict.
package main

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"regexp"
	"slices"
	"sort"
	"strings"
	"sync"
	"time"

	gomutants "github.com/P4suta/go-mutants"
)

type stringList []string

func (s *stringList) String() string     { return strings.Join(*s, ",") }
func (s *stringList) Set(v string) error { *s = append(*s, v); return nil }

// CatalogueEntry is one mutant of the prepared session.
type CatalogueEntry struct {
	ID        string `json:"id"`
	Path      string `json:"path"`
	Package   string `json:"package"`
	Line      int    `json:"line"`
	Column    int    `json:"column"`
	StartByte uint32 `json:"start_byte"`
	EndByte   uint32 `json:"end_byte"`
	Rule      string `json:"rule"`
	Accepted  bool   `json:"accepted"`
	Covered   bool   `json:"covered"`
}

// Ready is the first line serve writes.
type Ready struct {
	Schema          string           `json:"schema"`
	CatalogDigest   string           `json:"catalog_digest"`
	WorkspaceDigest string           `json:"workspace_digest"`
	PreparedDigest  string           `json:"prepared_digest"`
	Toolchain       string           `json:"toolchain"`
	TimeoutMS       int64            `json:"timeout_ms"`
	PrepareMS       int64            `json:"prepare_ms"`
	CoveringMS      int64            `json:"covering_ms"`
	ControlMS       int64            `json:"control_ms"`
	Mutants         []CatalogueEntry `json:"mutants"`
}

// Request is one task to measure.
type Request struct {
	Task    string   `json:"task"`
	Mutants []string `json:"mutants"`
}

// Verdict is the measured state of one mutant.
type Verdict struct {
	ID         string `json:"id"`
	Status     string `json:"status"`
	Outcome    string `json:"outcome,omitempty"`
	KilledBy   string `json:"killed_by,omitempty"`
	Widened    bool   `json:"widened,omitempty"`
	DurationMS int64  `json:"duration_ms"`
}

// Response answers one request.
type Response struct {
	Task    string    `json:"task"`
	Mutants []Verdict `json:"mutants,omitempty"`
	Error   string    `json:"error,omitempty"`
}

// session is what the executor needs of a prepared go-mutants session (an interface, so the policy can be tested).
type session interface {
	Exec(ctx context.Context, request gomutants.ExecRequest) (gomutants.MutantResult, error)
}

// executor holds the prepared session.
type executor struct {
	session  session
	accepted map[string]bool
	pkgOf    map[string]string
	covering map[string][]gomutants.TestRef
	timeout  time.Duration
	jobs     int
}

// testPattern is an anchored -test.run alternation of top-level test names.
func testPattern(names []string) string {
	sorted := append([]string(nil), names...)
	sort.Strings(sorted)
	quoted := make([]string, len(sorted))
	for i, n := range sorted {
		quoted[i] = regexp.QuoteMeta(n)
	}
	return "-test.run=^(" + strings.Join(quoted, "|") + ")$"
}

// byPackage groups test references by package, in package order.
func byPackage(refs []gomutants.TestRef) ([]string, map[string][]string) {
	m := map[string][]string{}
	for _, r := range refs {
		m[r.Package] = append(m[r.Package], r.Name)
	}
	pkgs := make([]string, 0, len(m))
	for p := range m {
		pkgs = append(pkgs, p)
	}
	sort.Strings(pkgs)
	return pkgs, m
}

// measure runs one mutant: NOT VIABLE and NOT COVERED without execution, else the covering packages until a kill.
func (e *executor) measure(ctx context.Context, id string) (Verdict, error) {
	accepted, known := e.accepted[id]
	if !known {
		return Verdict{ID: id}, fmt.Errorf("%s: not in the prepared catalogue", id)
	}
	if !accepted {
		return Verdict{ID: id, Status: "NOT VIABLE"}, nil
	}
	refs := e.covering[id]
	if len(refs) == 0 {
		return Verdict{ID: id, Status: "NOT COVERED"}, nil
	}
	pkgs, names := byPackage(refs)
	v := Verdict{ID: id, Status: "LIVED"}
	for _, p := range pkgs {
		res, err := e.session.Exec(ctx, gomutants.ExecRequest{
			Mutant: id, Package: p, Args: []string{testPattern(names[p])}, Timeout: e.timeout,
		})
		v.DurationMS += res.Duration.Milliseconds()
		if err != nil {
			return v, fmt.Errorf("%s in %s: %w", id[:20], p, err)
		}
		switch res.Outcome {
		case gomutants.OutcomeKilled:
			v.Status, v.Outcome, v.KilledBy = "KILLED", string(res.Outcome), res.KilledBy
			return v, nil
		case gomutants.OutcomeTimedOut:
			v.Status, v.Outcome = "TIMED OUT", string(res.Outcome)
			return v, nil
		case gomutants.OutcomeSurvived:
			v.Outcome = string(res.Outcome)
		default:
			return v, fmt.Errorf("%s in %s: go-mutants could not decide: %s", id[:20], p, res.Outcome)
		}
	}
	// confirmation: the whole binaries of its own and of the covering packages
	whole := append([]string(nil), pkgs...)
	if own := e.pkgOf[id]; own != "" && !slices.Contains(whole, own) {
		whole = append(whole, own)
	}
	sort.Strings(whole)
	for _, p := range whole {
		res, err := e.session.Exec(ctx, gomutants.ExecRequest{Mutant: id, Package: p, Timeout: e.timeout})
		v.DurationMS += res.Duration.Milliseconds()
		if err != nil {
			return v, fmt.Errorf("%s in %s (whole binary): %w", id[:20], p, err)
		}
		switch res.Outcome {
		case gomutants.OutcomeKilled:
			v.Status, v.Outcome, v.KilledBy, v.Widened = "KILLED", string(res.Outcome), res.KilledBy, true
			return v, nil
		case gomutants.OutcomeTimedOut:
			v.Status, v.Outcome, v.Widened = "TIMED OUT", string(res.Outcome), true
			return v, nil
		case gomutants.OutcomeSurvived:
		default:
			return v, fmt.Errorf("%s in %s (whole binary): go-mutants could not decide: %s", id[:20], p, res.Outcome)
		}
	}
	return v, nil
}

// serveOne measures the mutants of one request with e.jobs concurrent executions.
func (e *executor) serveOne(ctx context.Context, req Request) Response {
	out := make([]Verdict, len(req.Mutants))
	errs := make([]error, len(req.Mutants))
	sem := make(chan struct{}, max(1, e.jobs))
	var wg sync.WaitGroup
	for i, id := range req.Mutants {
		wg.Add(1)
		sem <- struct{}{}
		go func() {
			defer wg.Done()
			defer func() { <-sem }()
			out[i], errs[i] = e.measure(ctx, id)
		}()
	}
	wg.Wait()
	if err := errors.Join(errs...); err != nil {
		return Response{Task: req.Task, Error: err.Error()}
	}
	return Response{Task: req.Task, Mutants: out}
}

// loop answers requests line by line until the input ends.
func (e *executor) loop(ctx context.Context, in io.Reader, enc *json.Encoder) error {
	sc := bufio.NewScanner(in)
	sc.Buffer(make([]byte, 1<<20), 64<<20)
	for sc.Scan() {
		var req Request
		if err := json.Unmarshal(sc.Bytes(), &req); err != nil {
			return fmt.Errorf("request: %w", err)
		}
		if err := enc.Encode(e.serveOne(ctx, req)); err != nil {
			return err
		}
	}
	return sc.Err()
}

// controlTimeout is max(10s, 5 x the slowest second control run of every covering package), go-mutants' rule.
func controlTimeout(ctx context.Context, s *gomutants.Session, pkgs []string) (time.Duration, error) {
	slowest := time.Duration(0)
	for _, p := range pkgs {
		for run := 0; run < 2; run++ {
			res, err := s.Control(ctx, gomutants.ControlRequest{Package: p, Timeout: 10 * time.Minute})
			if err != nil {
				return 0, fmt.Errorf("control of %s: %w", p, err)
			}
			if res.ExitCode != 0 || res.TimedOut {
				return 0, fmt.Errorf("control of %s does not pass unmutated (exit %d)", p, res.ExitCode)
			}
			if run == 1 && res.Duration > slowest {
				slowest = res.Duration
			}
		}
	}
	return max(10*time.Second, 5*slowest), nil
}

func serve(ctx context.Context, root string, include []string, profile string, jobs int, in io.Reader, out io.Writer) error {
	ws, err := gomutants.Open(ctx, root)
	if err != nil {
		return err
	}
	defer ws.Close()
	t0 := time.Now()
	s, err := ws.Prepare(ctx, gomutants.PrepareOptions{Profile: profile, Include: include, Jobs: jobs})
	if err != nil {
		return err
	}
	prepared := time.Since(t0)
	t1 := time.Now()
	covering, err := s.CoveringTests(ctx)
	if err != nil {
		return err
	}
	covered := time.Since(t1)
	cat := s.Catalog()
	e := &executor{session: s, accepted: map[string]bool{}, pkgOf: map[string]string{}, covering: covering, jobs: jobs}
	ready := Ready{
		Schema: "objmutexec-ready/1", CatalogDigest: cat.Digest, WorkspaceDigest: cat.WorkspaceDigest,
		PreparedDigest: cat.PreparedDigest, Toolchain: cat.Toolchain,
		PrepareMS: prepared.Milliseconds(), CoveringMS: covered.Milliseconds(),
	}
	pkgSet := map[string]bool{}
	for _, m := range cat.Mutants {
		e.accepted[m.ID] = m.Accepted
		e.pkgOf[m.ID] = m.Package
		_, cov := covering[m.ID]
		ready.Mutants = append(ready.Mutants, CatalogueEntry{
			ID: m.ID, Path: m.Path, Package: m.Package, Line: m.Line, Column: m.Column,
			StartByte: m.StartByte, EndByte: m.EndByte, Rule: m.Rule, Accepted: m.Accepted, Covered: cov,
		})
		for _, r := range covering[m.ID] {
			pkgSet[r.Package] = true
		}
	}
	pkgs := make([]string, 0, len(pkgSet))
	for p := range pkgSet {
		pkgs = append(pkgs, p)
	}
	sort.Strings(pkgs)
	t2 := time.Now()
	if e.timeout, err = controlTimeout(ctx, s, pkgs); err != nil {
		return err
	}
	ready.ControlMS, ready.TimeoutMS = time.Since(t2).Milliseconds(), e.timeout.Milliseconds()
	enc := json.NewEncoder(out)
	if err := enc.Encode(ready); err != nil {
		return err
	}
	return e.loop(ctx, in, enc)
}

func main() {
	if len(os.Args) < 2 || os.Args[1] != "serve" {
		fmt.Fprintln(os.Stderr, "usage: objmutexec serve --root DIR [--include GLOB]... [--profile NAME] [--jobs N]")
		os.Exit(2)
	}
	fs := flag.NewFlagSet("serve", flag.ExitOnError)
	root := fs.String("root", ".", "module root")
	profile := fs.String("profile", "all", "go-mutants operator profile")
	jobs := fs.Int("jobs", gomutants.DefaultJobs(), "concurrent mutant executions and builds")
	var include stringList
	fs.Var(&include, "include", "mutation glob, repeatable")
	_ = fs.Parse(os.Args[2:])
	if err := serve(context.Background(), *root, include, *profile, *jobs, os.Stdin, os.Stdout); err != nil {
		fmt.Fprintln(os.Stderr, "objmutexec:", err)
		os.Exit(1)
	}
}
