# Contributing

Run `python -m unittest discover -s tests -v` (Python 3.10 or newer). The
core CLI must stay dependency-free and offline. Add a test for any new
format or behavior. Keep JSON changes backward compatible or bump
`schema_version`.

For a format bug, tell us your Playwright version, which trace mode you
used, the command, and expected vs. observed behavior. A small
reproduction with fabricated local data is preferable to a trace ZIP.
**Do not attach production traces**: they can contain credentials,
source, screenshots and personal data. The same goes for output
containing sensitive step titles.

For a feature request, describe the investigation the feature would
replace, not just the proposed output. The first priority is reliable
comparison of two attempts of the same Playwright Test.
