# Architecture, editable data and CLI reference

[Back to README](../README.md)

## Two entry points

| Entry point | Intended use | Annotation choices |
| --- | --- | --- |
| `web.py` → `batch.py` → `pipeline.py` | Queued local Japanese-audio videos with burned-in English caption evidence | Codex or Claude API |
| `study.py run/extract/export` | Independently runnable Japanese/English-caption CLI stages and reviewed exports | Codex, Ollama, supplied answers JSON |

The original CLI remains useful and testable; its options and annotation schema
are not identical to the web pipeline. The UI does not currently expose Ollama
or a Japanese-caption language switch. Do not treat a model adapter test with a
simulated reply as an end-to-end live-provider verification.

## Web/batch stages and gates

1. **Input check.** Probe video duration/dimensions, keep the selected audio
   track, validate region/rate/layout, and create a source/settings cache key.
2. **Parallel OCR and transcription.** Sample frames in the selected region;
   detect text pixels/changes and OCR stable events. Whisper decodes overlapping
   audio chunks locally and saves timestamped segments/tokens. Completed
   extraction/chunks survive interruptions. Failed OCR can retain speech;
   absent usable Japanese speech can stop the pipeline with saved OCR intact.
3. **Limited subtitle recovery.** Review isolated uncertain captions, capped per
   file. A full frame may be sent to the annotation provider; recovered evidence
   is marked separately. Broad unreadability is not a reason to upload an episode.
4. **Timeline matching.** Assign speech evidence to OCR subtitle windows. Keep
   local Japanese, neighboring ASR context and original English evidence distinct.
5. **Contextual annotation.** Send batches with nearby cues. Request reconstructed
   Japanese, meaningful groups, Latin readings, contextual phrase meanings,
   natural English, type and uncertainty. Cache successful batches.
6. **Limited speech review.** A small number of suspect cues can be decoded with
   broader audio context and reviewed again. Songs/non-dialogue are handled
   best-effort; caps avoid endless recovery over opening/ending music.
7. **Validation and usable coverage.** Groups must reconstruct normalized
   Japanese; timing/order, IDs and visible fields are checked. Bad Japanese
   can fall back to supported English evidence. Unsupported intervals can be
   omitted. Warnings and skipped/unusable intervals remain in metadata.
8. **Expanded word analysis.** For expanded layout, request word-level readings,
   meanings, forms and phrase roles. Validate group reconstruction/negation and
   cache each cue. Failed word analysis need not discard base phrase translation.
9. **Layout/encode.** Preserve the full source picture in expanded mode, add
   notes, paginate dense cues, and clear gaps. Long readings fit or wrap with
   continuation hyphens. An unfit detailed cue uses a recorded simplified display.
   Encode into a temporary file beside the output; check duration before an
   atomic replacement. Preserve the selected audio, copying compatible codecs
   or converting to AAC when MP4 requires it.
10. **Result/stats.** Save MP4 and metadata beside input, plus private stage
    checkpoints. Distinguish completed, completed-with-warnings, partial and failed.

Structural gates cannot prove language accuracy. A plausible wrong homophone,
name, conjugation or subject can pass validation. Natural translation may differ
from the English subtitle. Review learning content, particularly flagged cues.

## Subtitle detection

The UI's four region fractions are **left, top, right, bottom**, between 0 and 1.
They describe where OCR looks, not where study notes will be drawn. For example,
`0 .75 1 .98` searches most of the lower quarter. Include both subtitle lines
and little unnecessary background. Use per-file Frames/Play to verify it.
The detection region is currently shared for the selected jobs, not per-image.

Sampling is configurable at 2/4/8 FPS. This is not every video frame. Text-pixel
comparison confirms transitions over neighboring samples; detector boxes and
background/mask variation can trigger false changes. Adjacent touching OCR
readings that match after whitespace normalization are joined. Different words,
punctuation or pauses remain distinct; there is no broad fuzzy merge that might
hide a negation or speaker change. Top/bottom simultaneous dialogue and colored
captions remain difficult and can be flattened or missed.

## Saved data and resuming

Each job has a directory under `/state/work/<job-id>/`. A cache identity includes
source path/size/mtime, speech model/size, audio track, region, sampling rate,
reading mode and annotation provider/model. It is not a full content hash of a
large input video. Changing those settings may invalidate evidence. Layout is
handled by later-stage manifests so extraction can still be reused.

Typical artifacts include:

| File | Meaning |
| --- | --- |
| `stage.json` | Live progress/resources; polled by the UI |
| `result.json` | Attempt result, warnings, usage and checkpoint location |
| `process.log` | Worker subprocess output; retries append |
| `cache/<id>/inputs.json` | Cache/source settings |
| `ocr.json`, `ocr-reviewed.json` | Read caption text, event times, detection data, optional AI-reviewed evidence |
| `asr.json`, `audio/…` | Speech transcript/tokens and chunk checkpoints |
| `cues.json` | Matched dialogue timeline and separate evidence fields |
| `answers-*.json`, `answers-reviewed.json` | Contextual annotations/reviews |
| `issues.json`, `study.json` | Validation/coverage issues and usable phrase record |
| `word-analysis/words-*.json` | Validated per-cue word/form analyses |
| `study-expanded.json` | Editable final expanded-layout record |
| `validated.json`, `render-ready.json` | Stage manifests for direct resume |
| `usage.json` | Provider call usage accumulated across compatible work |

Retry updates the **same job row**, retains its original configuration and
resumes compatible saved stages. Render failures read `study-expanded.json`
directly; no OCR, transcription or AI pass is needed. Interrupted word analysis
starts from validated phrases and per-cue caches. Existing old render failures
with saved study data are supported. Reused stages report **Reused saved result**.
A rendering retry does not repair an already uncertain transcription/translation.

Output metadata may include previous attempts. Token totals can include reused
prior provider calls; a render-only retry can have the same cumulative total
while consuming **zero new tokens**. Subscription credits/dollar billing are not
available unless a provider supplies them; no price estimate is invented.
Metadata contains filenames/paths/dialogue—sanitize it before sharing.

## Reading/editing a cue

```json
{
  "id": 1,
  "start": 0.5,
  "end": 3.25,
  "ja": "もう大丈夫？",
  "groups": [
    {"ja": "もう", "romaji": "mō", "gloss": "now"},
    {"ja": "大丈夫？", "romaji": "daijōbu?", "gloss": "okay?"}
  ],
  "english": "Are you okay now?",
  "word_analysis": {
    "words": [
      {"ja": "もう", "reading": "mō", "meaning": "now / already", "group": 1},
      {"ja": "大丈夫", "reading": "daijōbu", "meaning": "okay / all right", "group": 2}
    ],
    "forms": [],
    "roles": ["time / context", "state / question"],
    "warning": ""
  }
}
```

`romaji` is the historical field name in both reading modes. `group` is one-based.
Raw Japanese remains available for validation even when hidden in the video.
Preserve IDs/order/timestamps and Japanese reconstruction when editing. Save a
copy before changes; use a separate render output if you want to keep the old one.

## Independent commands

Use the installed tools natively, or run these inside the Docker image with
`docker compose run --rm --entrypoint python anime-study …`. Docker media paths
are `/media`, app source is `/app`, model paths are `/models` and work is `/state`.

### Modern caption-guided batch CLI

```sh
python batch.py episode.mkv study work/episode --model /path/to/ggml-large-v3-turbo-q5_0.bin --provider codex --layout expanded --track 0 --roi 0 .81 1 1 --hz 4
```

Audio `--track` is zero-based among audio streams. `--whisper` can select a
whisper.cpp executable or the provided automatic wrapper. Annotation model can
be specified with `--annotation-model`; otherwise provider defaults apply.
`study-pronunciation` changes the readings; `--layout band`/`outline` keep the
other styles. The CLI writes outputs beside the source, just like the UI.

### Offline reviewed demo (no provider/model download)

With native dependencies installed:

```sh
python study.py run demo/input-ja.mp4 work/demo demo-study.mp4 --lang jpn --roi .17 .855 .83 .935 --answers demo/answers.json --style outline --hide-japanese --trim-bottom .165
```

The ROI/trim above are fixture-specific, never a general default. To bypass the
Docker model-downloading entrypoint for this reviewed-answer demonstration:

```sh
docker compose run --rm --entrypoint python anime-study study.py run /app/demo/input-ja.mp4 /state/demo /media/demo-study.mp4 --lang jpn --roi .17 .855 .83 .935 --answers /app/demo/answers.json --style outline --hide-japanese --trim-bottom .165
```

### Extract, inspect and export separately

```sh
python study.py extract input-ja.mp4 work-ja --lang jpn --roi 0 .75 1 .98
python study.py export work-ja studied.mp4 --answers answers.json --hide-japanese
```

For burned-in English subtitles and Japanese audio, supply a multilingual model:

```sh
python study.py extract input-en.mkv work-en --lang eng --model /path/to/model.bin --track 0
python study.py export work-en studied.mp4 --codex --hide-japanese
```

Ollama is a **separate legacy CLI option**, not a web/batch provider:

```sh
python study.py export work-en studied.mp4 --ollama your-installed-model --hide-japanese
```

The legacy command defaults to Ollama at `http://localhost:11434`; inside a
container that is the container itself. Configure network access or use
`annotate.py --url`/reviewed answers for a local server elsewhere. No Ollama
model is bundled. Models must return the expected JSON/group structure.

### Enrich saved phrases and render again

```sh
python enrich.py work/study.json work/study-expanded.json --work work/word-analysis --provider codex
python render.py input.mkv work/study-expanded.json output.mp4 --style expanded --width 1920 --hide-japanese
```

`--provider claude` and `--mode study-pronunciation` are available to enrichment.
Rendering itself makes no AI requests. `--hide-japanese` only hides written
Japanese in legacy layouts; it retains readings, phrase glosses and full English.
Expanded layout rejects cropping/outline offset to keep the full source image.

## Components and network boundaries

- `detect.py`, `ocr.py`: legacy independently runnable caption sampling/OCR.
- `subtitle_events.py`, `alignment.py`, `transcribe.py`: web/batch detection,
  timeline matching and local speech, including checkpoints.
- `annotate.py`, `batch.py`, `enrich.py`: schemas, validation/provider calls,
  speech/caption review and word-level data.
- `expanded.py`, `render.py`, `media.py`: local layout, probing, encoding and I/O.
- `web.py`, `templates/`, `static/`, `preview.py`, `playback.py`: UI, queue,
  per-file previews and state.
- `compute.py`, `whisper-auto.py`, `whisper-gpu.py`: compute probing/fallback.
- `tools/`: release/privacy checks and reproducible showcase assets.

Builds/downloads contact Debian/Ubuntu/NVIDIA/Node/Python package sources,
GitHub for whisper.cpp, npm for Codex, and Hugging Face for the speech model.
Runtime cloud annotation uses OpenAI authentication/Codex services or
`https://api.anthropic.com/v1/messages`. Legacy Ollama calls its configured URL.
The Codex batch adapter disables shell and web-search tools, uses a read-only
sandbox setting and treats captions as data. Third-party services/dependencies
have their own privacy/retention/usage terms; this is not a blanket guarantee
of offline processing or prompt-injection resistance.
