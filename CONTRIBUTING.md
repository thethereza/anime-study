# Contributing

Bug reports, reproducible fixes, language review and documentation improvements
are welcome. Keep changes focused and describe the input, expected behavior,
actual behavior and validation.

1. Start with a small, redistributable clip or a supplied demo fixture.
2. Run `python -m unittest -v` (or the Docker test command in the README).
3. Add a focused regression test for a behavior change, especially Japanese
   evidence, negation, timing, cache reuse, audio-track preservation and rendering.
4. For UI changes, run `tests/ui-layout.cjs` with Playwright against a disposable
   development instance. See [development](docs/development.md).
5. Do not include real anime episodes, private file lists, credentials, runtime
   metadata, job databases, local absolute paths or model binaries in a PR.
6. Describe any AI assistance. AI-generated changes need human review and tests
   just like other contributions. Do not invent test results or translation review.

For Japanese learning content, preserve the distinction between speech, OCR and
inference. Phrase/word groups must reconstruct the supplied Japanese, including
negation. Natural English can differ from literal glosses; label uncertainty.
Structural validation cannot prove a reading or translation correct.

By contributing, you agree your original contributions can be distributed under
the project's MIT license. Only submit material you have permission to share.
