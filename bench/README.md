# Benchmarks and what they showed

Three scripts, all driving a real daemon and the token-gated mock site as separate processes
over real HTTP (no real third-party site is touched):

| Script | What it does |
|---|---|
| `uv run python bench/benchmark.py` | Latency under load (20 concurrent callers, pool 10, queue 20) and behaviour under overload (100 concurrent callers), then checks the PRD's targets |
| `uv run python bench/soak.py --seconds 180` | Steady load while sampling the daemon's and Chrome's memory from `/v1/stats`; `--no-recycle` for comparison |
| `uv run python bench/replay_demo.py` | The core claim in 30 seconds: a replayed request gets 403, a captured one works every time |

Results are written to `bench/results/` (git-ignored). Each records how busy the machine was
before the run and says when it was not quiet.

**Getting a valid run.** The machine counts as quiet when the whole CPU is at most 25% busy,
sustained for 60 seconds (measured directly, not from the lagging load average). Pass
`--wait-for-quiet` and the script waits for such a window before starting, up to
`--wait-timeout-minutes` (default 10), and refuses to run (exit code 3) if none appears, because
the numbers would not be valid; `--run-anyway` runs regardless and marks the results. To catch a
quiet moment unattended, for example overnight:

```bash
uv run python bench/benchmark.py --wait-for-quiet --wait-timeout-minutes 480
uv run python bench/soak.py --seconds 3600 --wait-for-quiet --wait-timeout-minutes 480
```

Close virtual machines, Docker, editors and chat apps first: on the author's machine those alone
kept the CPU more than 70% busy.

## The honest summary

**The v0.1 latency targets have not been met, and they have not been properly measured either.**
The author's machine was never quiet during these runs (load average 5 to 35 on 10 cores, from
iCloud sync, a virtual machine, screen recording and other apps), so every number below is from
a busy machine and is pessimistic by an unknown amount. Run the benchmark on a quiet machine
before trusting any absolute number.

What the runs do show, and what is solid regardless of load:

- **Backpressure works.** Under 100 concurrent callers against pool 10 + queue 20, the excess is
  turned away with HTTP 429 `queue_full` (about 260 of every 300 requests), only 200 and 429
  were ever returned, nothing hung, and the daemon was healthy afterwards.
- **Isolation costs throughput, by design.** Every run gets its own isolated context and page.
  On an idle browser, creating one takes about 90 to 130 ms and creation scales almost
  serially (10 at once took 940 ms, about 10 per second), so sustained throughput with
  single-use isolated leases is capped near 10 runs a second on this machine. A closed loop of
  20 callers then settles near 2 seconds per run however good the pool is. Pages inside one
  shared context are about four times cheaper (24 ms each) but would share cookies
  (see `docs/adr/0002-warm-single-use-leases.md`).
- **Pre-warming helps only in quiet moments.** In one back-to-back comparison, 10 ready leases
  moved the headline median from 7.3 s to 4.6 s. But refilling leases while runs were in
  flight made a burst of 8 concurrent runs slower (6.7 to 14.8 s against 2.3 to 4.6 s without),
  because opening pages slows pages that are navigating. Leases are now opened only while the
  Chrome is idle. That change is reasoned and unit-tested but not re-confirmed by timing,
  because the machine was too busy afterwards (load 48 to 84).
- **The daemon itself is not the bottleneck.** At moderate load its Python process used about
  10% of one core during an overload run; Chrome and its driver used about 1.2 cores.
- **Memory is bounded but noisy.** See the soak result below.

## Recorded runs

All on one machine (macOS, 10 cores, Chrome 157), all with the machine **not quiet**. (These
runs predate the CPU-busy measure and were judged by load average, so their `machine_quiet`
flag used the older, lagging rule; they were not quiet by either measure.)

| When / commit | Setup | Load (start to end) | Result |
|---|---|---|---|
| 2026-11-15, `0784325` (no pre-warming) | 400 runs at 20 concurrent; 600 requests at 100 concurrent | 5.2 to 34.7 | p50 5335 ms, p99 27269 ms, 97.5% success (10 timed out); 560 of 600 overload requests got 429; accepted p99 32 s; a 429 took up to 6.4 s |
| 2026-11-15, `2fdb1b3`, warm leases 0 | 160 runs at 20; 300 at 100 | 8.6 to 13.9 | p50 7301 ms, p99 8932 ms, 100% success; 260 of 300 got 429; accepted p99 9.7 s; a 429 p99 3.5 s |
| same, warm leases 10 | same | 13.9 to 11.5 | p50 4575 ms, p99 9087 ms, 100% success; 259 of 300 got 429; accepted p99 8.4 s; a 429 p99 3.1 s |
| same code, one overload run at lower load | 300 requests at 100 concurrent | about 6 | a 429 took p50 186 ms, p99 987 ms; accepted p50 3.5 s; daemon CPU 10% of a core |
| 2026-11-15, `3acc816`, warm leases 4 (`--run-anyway`) | 400 runs at 20; 600 at 100 | **90% busy** before; load 37 to 116 | p50 18.0 s, p99 43.8 s, 97.0% success (7 `deadline_exceeded`, 3 `queue_timeout`, 2 `action_failed`); 559 of 600 overload requests got 429; accepted p99 32 s; a 429 p99 7.4 s |
| same, warm leases 0 | same | **43% busy** before; load 26 to 51 | p50 14.2 s, p99 21.0 s, 100% success; 555 of 600 got 429; accepted p99 28.5 s; a 429 p99 7.6 s |
| soak, 180 s, 4 concurrent, 4 warm leases, recycle every 150 runs | 695 runs, 4 Chrome restarts | about 5 | 100% success; p50 948 ms, p99 2597 ms; memory (daemon + Chrome) swung 530 MB to 1617 MB, last third 1.01x the first third, slope +38.6 MB/min |
| 2026-11-27, `06f6b03`, Chrome 158 (`--run-anyway`) | 40 runs at 20 concurrent; 60 at 100 | **26.5% busy** before; load 4.36 to 6.17 | 100% success (3.1 runs/s), p50 6005.5 ms, p99 7073.7 ms; 30 of 60 overload got 429 (`p99 226.3 ms`); single-caller cold 1100.5 ms, warm p50 529.8 ms, `cache_ttl` p50 0.82 ms |

The last two rows are the most recent and the most pessimistic: with other apps keeping the CPU
43% to 90% busy, throughput fell to 1.0 to 1.4 runs a second and the median to 14 to 18 s, against
4.6 s earlier at moderate load. So how fast this runs depends heavily on how much CPU everything
else is using; the two rows are also not comparable with each other (90% against 43% busy), so
they say nothing about pre-warming. Even there every failure carried a precise error code
(`deadline_exceeded`, `queue_timeout`, `action_failed`), nothing hung, and the daemon was healthy
afterwards.

Targets from the PRD against these runs: headline p50 under 1 s **failed** (best 4.6 s), p99 under
3 s **failed** (best 8.9 s), success rate 99% **passed** when no run timed out, and the overload
targets passed except that turned-away callers did not always hear back fast on the busiest runs.

## The two onboarding targets (checked 2026-11-15)

Both were checked from a built wheel installed into a clean virtual environment in an empty
directory, with no repo and no config file, on the same busy machine.

- **A first JSON result within 5 minutes of installing: met.** The wheel built in 7 s and
  contains the bundled recipes and the licence. Installing it took 3 s with a warm cache (one
  cold attempt stalled for 180 s on a network timeout, which is outside this project's control).
  `api-everything serve` was ready in 28 s (a cold Chrome on a busy machine) and the first JSON
  came back 2.6 s later: about 30 s of the tool's own time.
- **A new recipe in under 10 minutes: the workflow works, but a newcomer was not timed.**
  Following `docs/RECIPES.md` on the clean install, a 20-line recipe was written, `validate`
  found it in a custom recipes directory, and `api-everything check demo.feed` passed (a 3.6 s
  run, 28 s including a cold Chrome). The author, who knows the project, wrote it in about a
  minute; how long it takes someone new has not been measured.

On that overloaded machine (load average up to 255) even `validate` took 12 s instead of under 1,
and one first import stalled for more than 15 s compiling Python source, so absolute times here
should be read as upper bounds.

## Where a run's time goes

Measured with a plain Playwright script on the same machine (median milliseconds, one run at
a time): creating the context 15, opening its page about 200, navigating and receiving the
response about 70, closing about 45. Opening the page is the dominant cost and does not
parallelise well, which is why the pool now keeps ready leases (ADR 0002).

## What is still unmeasured

- The latency targets on a quiet machine, which may pass or may need relaxing. Closed-loop
  saturation with 20 callers is a hard test; at a moderate arrival rate the latency is much lower.
- Whether memory truly stays flat over hours. Three minutes showed no clear growth but a very
  noisy sawtooth; run `bench/soak.py --seconds 3600` on a quiet machine, and compare with
  `--no-recycle`.
- Behaviour against any real third-party site.
