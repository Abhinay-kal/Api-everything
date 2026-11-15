# Two session modes: isolated contexts for public recipes, one persistent profile with tabs for login recipes

A Playwright persistent profile (`launch_persistent_context`) yields exactly one browser context, and a user-data directory cannot be opened by two Chrome instances at once, so a logged-in profile cannot also give each run its own isolated context. We therefore let each recipe declare `session: none` (one non-persistent Chrome, N isolated contexts, measured by the mock-site benchmark) or `session: profile:<name>` (one persistent Chrome per profile, N tabs sharing its session, with a lower concurrency cap and its own queue).

Considered and rejected: tabs-only in one persistent profile for everything (no isolation for public recipes and a weaker pool story), and one full Chrome plus profile per worker (true isolation, but heavy memory and a manual login per profile).

Consequence: runs sharing a `profile:<name>` can see each other's cookies and storage, which is acceptable for the user's own account but means that mode cannot give per-run isolation.
