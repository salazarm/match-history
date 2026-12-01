# Security

Match History is a local desktop application. Its backend binds to loopback and
uses the already signed-in League client to request match and replay data. The
renderer must not receive League authentication credentials, direct filesystem
access, or Node integration. Keep Electron sandboxing and context isolation enabled.

Replay files and normalized match caches are untrusted inputs. Validate them at
adapter/API boundaries, preserve build gating and provenance checks, and publish
cache files atomically. Bundled static resources must be served from the application
allowlist; private library paths must not become public resource routes.

Do not attach authentication tokens, raw replay files, personal match history,
client lockfiles, or unredacted logs to public issues. Report security issues through
[GitHub's private vulnerability reporting](https://github.com/salazarm/match-history/security/advisories/new).

The distributable should contain application code, verified decoder data, and
bundled static assets only. It must not contain the developer's library or credentials.
