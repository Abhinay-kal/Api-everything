# Pre-warmed single-use leases, not reused pages

Opening a context and a page is the most expensive part of a run: about 200 to 700 ms on the
author's machine, against about 70 ms to navigate a page that is already open, and it did not
speed up when 10 runs started together (throughput stayed flat at about 2 runs per second while
latency grew in proportion). So the pool keeps a few isolated contexts, each with a blank page
already open, and hands one to each run; it is used once, then discarded, and a replacement is
opened in the background.

Considered and rejected: reusing leases between runs after clearing cookies and storage. It was
about ten times faster in a test, but "isolated context" would weaken to "cleaned context":
service workers or IndexedDB could carry state from one caller's run into the next, and the HTTP
cache could serve a stale single-use token. The PRD's promise that `session: none` runs share
nothing is worth more than the extra speed. Reuse may return later as an opt-in setting.

Consequences: each ready lease costs memory (about a browser tab), so `pool.warm_leases` defaults
to a small number and 0 turns the feature off. Pre-warming hides the creation cost only while the
background refill keeps up; under sustained saturation, throughput is still bounded by how fast
Chrome can create pages. Profile lanes do not pre-warm: they share one context and run one at a
time.

Update, same day: the first version refilled ready leases in the background as soon as one was
handed out. Measured on the author's machine (load 5 to 8), 8 concurrent runs then took 6.7 to
14.8 s with pre-warming against 2.3 to 4.6 s without, and one pool test went from 4.7 s to 33 s.
Opening pages while other pages are navigating slows those navigations down, so refilling during
a burst made the burst slower. Ready leases are now opened only while the Chrome has no run in
flight (and topped up again as soon as it goes quiet). That fix was reasoned from the
measurement and checked with the fake-browser tests, but could not be re-confirmed by timing,
because the machine was too busy afterwards (load average 48 to 84).
