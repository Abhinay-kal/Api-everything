# Attach to a Chrome the user starts, instead of launching or borrowing one

Some sites answer a freshly launched automated Chrome differently from a Chrome a person has been
using. To let a logged-in profile run on a long-lived Chrome that a person set up, a profile can
be written as `profiles: {name: {attach: "http://127.0.0.1:PORT"}}`. `api-everything chrome
<name>` starts a normal, visible Chrome on the profile's own folder with remote debugging on that
port; the person signs in by hand and leaves it open; the daemon connects over the DevTools
protocol, gives each run its own tab in the profile's context, and only disconnects when it
stops. The port lives in the config address and nowhere else, so there is one source of truth.

Considered and rejected:

- **Attaching to the user's everyday Chrome.** Chrome 136 and later ignores remote debugging on
  the default profile unless a separate user-data folder is given, so it cannot be done, and it
  would hand a program the person's whole browsing session.
- **`chrome` picking a free port and writing it to a file.** No port to choose, but two sources
  of truth and stale files; a fixed port in the config is simpler to explain and to debug.
- **Letting the attach address be a remote machine.** Anything that can reach a debugging port
  can control that browser, so only loopback addresses are accepted, and Chrome is started with
  `--remote-debugging-address=127.0.0.1`.
- **Disguising the automation** (patched fingerprints, hiding `webdriver`). The project only
  reads responses a page already received; attaching changes who started the browser, not
  whether it is automated.

Consequences, stated plainly: any program on this machine can reach that port and drive that
Chrome (the cost of any local debugging port), so use a dedicated profile with only the logins
the recipes need. An attached profile may still be blocked by sites that detect automation;
whether it helps a given site is a measured question per recipe, and recipe status follows the
evidence. First measurement (2026-11-16): `reddit.search` through an attached Chrome on a fresh
profile still got HTTP 403, so it stays experimental; `quora.answers` needs a human to sign in
and pass Cloudflare's check, so it was not attempted. Chrome closing is a normal event: runs answer `503 browser_unavailable` naming the
command, and the lane reconnects with the usual capped backoff. The attach driver is tested
against a real headless Chrome on macOS; Linux and CI are not verified.
