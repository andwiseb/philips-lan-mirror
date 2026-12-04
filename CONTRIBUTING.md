# Contributing

Compatibility reports and small, focused pull requests are welcome. Please preserve compatibility with older TV browsers and avoid requiring new runtime dependencies without discussion.

1. Reproduce the issue and record the TV model, firmware, sender OS and Chrome version.
2. Use `python3 mirror.py --verbose` for receiver diagnostics. Remove private data before sharing.
3. Run `python3 -m unittest discover -s tests -v` before submitting a change.
4. Report any physical device testing separately from automated tests. Do not claim a model is supported without evidence.

Please keep discussion respectful. For security concerns, do not publish sensitive details, recordings, or credentials in public issues; contact the repository maintainer privately if a private reporting channel is available.
