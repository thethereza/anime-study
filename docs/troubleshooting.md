# Troubleshooting

[Back to README](../README.md) · [Docker guide](docker.md)

Use the same Compose `-f` files/project directory used to start your app when
running `ps`, `logs`, `exec`, `stop` or `up`. Remove secrets and private file paths
before sharing logs. A Stats warning is not always an execution failure.

| Symptom | Check / remedy |
| --- | --- |
| `MEDIA_DIR` is unset / bind path missing | Edit `.env` beside `compose.yaml`, use an existing host folder, then recreate with `up -d`. |
| Health check says not ready | Wait for first model download; inspect logs. Verify the media directory is readable/writable by UID 10001. |
| No files listed | Confirm Docker's actual `/media` bind mount, file extensions and the selected subfolder. Output `*-study.mp4` files are excluded as sources. |
| CPU/GPU Compose command uses an old image | Source installs need `up --build -d`. Image-only installs need `pull` then `up -d`; loaded archives need the matching `ANIME_IMAGE` tag. |
| Port already in use | Set another `WEB_PORT` in `.env` and recreate. |
| GPU reservation prevents startup | Fix Docker host NVIDIA support or start CPU Compose. App fallback cannot run before Docker starts the container. |
| UI shows CPU on a GPU host | Verify the GPU image/override, driver passthrough, compatible compiled CUDA architecture and installed model. GPU speech and NVENC encoding are separate probes. |
| CUDA runs out of memory | Stop competing GPU work, choose a smaller installed multilingual model, or use CPU. Failed GPU decoding can retry on CPU. |
| First transcription looks stuck at 0% | The decoder may not emit progress until its first chunk completes. Check current stage detail and logs; do not assume OCR timing is transcription timing. |
| Codex sign-in gives no code | Check the CLI/network and enable device-code login in your account/workspace settings. Restart an expired sign-in attempt. Never post the device code or auth files in an issue. |
| Codex quota/auth/model error | Check subscription/account access, provider limits, connectivity and available model IDs. Retry after resolving the provider issue; saved successful work is retained. |
| Claude rejects a key/model | Confirm an Anthropic API key, API billing/access and a supported model ID. A Claude web subscription is not an API key. |
| Available model differs from the dropdown | Use `CODEX_MODEL` or `ANTHROPIC_MODEL` in `.env` to add your account's model to the dropdown, then recreate. CLI users can pass `--annotation-model`. |
| Wrong-language transcript | Select the Japanese audio stream per video and a multilingual model. English-only Whisper `.en` models are not supported for Japanese. |
| Fast OCR but inaccurate changes | A sampled detector estimates changes; text/background masks and moving boxes can produce false events. Matching adjacent OCR readings are joined, but spelling differences remain distinct. |
| Missing upper subtitles | Expand the region or prepare a focused clip. A full-frame ROI costs more, reduces small-text detail at fixed sampling width and does not reliably separate simultaneous speakers. |
| OCR misses colored/two-line captions | Include both lines, avoid extra background and inspect Frames. White outlined horizontal captions work best; colored/moving text remains a limitation. |
| Soft/selectable subtitles are not found | Burn a subtitle track into a copy before processing; the current detector reads pixels, not SRT/ASS tracks. See below. |
| Job says partial | Some cues lacked reliable Japanese/translation. Supported cues still render. Read coverage/warnings; rerendering alone does not fix language evidence. |
| Job fails while encoding | Check space, filesystem write access, codec/GPU issues and saved error. Retry reuses finished annotation/enrichment and renders again. |
| One long word/note | Current expanded renderer fits/wraps readings and simplifies only an unfit cue, with a warning. Update if you see the old `Shorten study note` fatal error. |
| Retry seems to show large token counts | Counts include compatible saved provider calls. A render-only retry can consume zero new AI tokens while showing the original cumulative total. |
| Output full English differs from subtitles | The full line is a contextual translation of recovered Japanese; subtitles are evidence, not a guaranteed verbatim output. Edit the saved English field if you want an exact reviewed caption. |
| Existing output is present | Select its source; Process selected asks before overwriting. Cancel queues nothing; old video remains until replacement succeeds. |
| Model repeatedly outputs song/thanks/credits | Opening/ending music and long-context repetition can confuse Whisper. Review affected cues. Full-track/large-model transcription is not automatically more accurate. |

## Useful checks

```sh
docker compose ps
docker compose logs --tail 100
docker compose exec anime-study python -c "import json,urllib.request; print(json.load(urllib.request.urlopen('http://localhost:8080/health')))"
```

A healthy service does not prove provider login, model correctness or translation
quality. Before reporting a problem, note version/image tag, host platform,
provider/model, selected track, failed stage and a sanitized short error.
Do not attach whole copyrighted episodes, account screenshots or raw state dumps.

## Preparing a soft-subtitled source

To burn the first **subtitle** track (subtitle index 0) into a new MKV with FFmpeg
inside the app image, preserving audio tracks:

```sh
docker compose run --rm --entrypoint ffmpeg anime-study -nostdin -n -i /media/episode.mkv -vf subtitles=/media/episode.mkv:si=0 -map 0:v:0 -map 0:a? -c:v libx264 -crf 18 -c:a copy /media/episode-hardsub.mkv
```

This is an explicit preparation step, not automatic subtitle import. Adjust
subtitle index/style/fonts for the source, review the result and select only the
new file for study processing. `-n` protects an existing destination. Paths with
spaces or filter-special characters may need additional FFmpeg filter escaping.
DRM-protected or network-only sources are not supported by this command.

## Backups and reset

Back up your media directory and Docker volumes privately. `down --volumes`
deletes settings, login, job checkpoints and model storage. A normal `down` does
not. Keep the same Compose project name to reuse volumes. Do not mount or upload
private authentication data just to make a public demo reproducible.
