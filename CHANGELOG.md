# Changelog

## 0.1.1

- Include upstream whisper.cpp and NVIDIA license notices in distributed images.
- Add checksummed image archive split/join commands for GitHub-sized downloads.

## 0.1.0

First public experimental release.

- Docker web UI with shared media storage, per-video audio selection, batch queue,
  responsive Processing/AI settings and frame/playback previews.
- Local parallel OCR/Whisper extraction, subtitle-timed contextual annotations,
  Codex/Claude adapters and editable intermediate JSON.
- Expanded picture-plus-study layout, compact band and transparent outline;
  Study Hepburn and English-friendly Study Pronunciation modes.
- Cached word definitions, phrase roles and conjugation notes with validation.
- CPU/NVIDIA image targets, CUDA decoding and CPU fallback, encoder probing.
- Compatible stage-only retries in the same job entry, atomic output replacement,
  partial coverage and resilient long-note handling.
- Per-file timing, resource, token, coverage and warning metadata.
- Standalone CLI stages, supplied-answer export and legacy Ollama support.
- MIT license, AI-coding disclosure, privacy guidelines, safe showcase assets,
  image/source release CLI and GitHub Actions tests/container builds.

This release remains experimental. Cloud-provider compatibility, model access,
real-dialogue accuracy and GPU behavior depend on the user's environment. The
fixture/regression suite is not a full-episode language-quality benchmark.
