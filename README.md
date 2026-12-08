<div align="center">

# Anime Study

### Learn how Japanese works while you watch anime.

Break down **spoken Japanese in English-subtitled anime** into words, meaningful phrases, verb forms and grammatical structure. Generate a study video that helps you understand both what the characters say and how the language fits together.

[![License: MIT](https://img.shields.io/badge/license-MIT-a3e9cd)](LICENSE)
[![Docker](https://img.shields.io/badge/install-Docker-2496ED?logo=docker&logoColor=white)](#install-the-image-directlyno-compose-or-source-zip-needed)
[![Tests](https://github.com/thethereza/anime-study/actions/workflows/ci.yml/badge.svg)](https://github.com/thethereza/anime-study/actions/workflows/ci.yml)
[![Coded with AI](https://img.shields.io/badge/coded%20with-AI-8b7cf8)](#coded-with-ai)

[Get started](#install-the-image-directlyno-compose-or-source-zip-needed) · [How it works](#how-it-works) · [All install methods](docs/install.md) · [Docker guide](docs/docker.md) · [CLI & architecture](docs/architecture.md) · [Troubleshooting](docs/troubleshooting.md)

</div>

![Expanded study output: the original picture with word notes at the right and phrases underneath](docs/images/output-expanded.png)

*User-supplied example of expanded study output, with the complete scene, word breakdown, forms, phrase meanings and sentence translation. The underlying anime artwork belongs to its respective rights holders; see [image provenance](THIRD_PARTY_NOTICES.md#documentation-images).*

## Learn from the scene, not just the sentence

Anime Study is a self-hosted tool for learning Japanese through anime. It
combines **Japanese speech with English subtitle evidence** to reconstruct the
meaning, context and flow of dialogue, then creates a new video with synchronized
study notes. Word meanings, particles, conjugations and phrase roles help you
understand how each utterance is built, alongside a natural English translation.

The scene keeps playing at its original pace, so there can be more information
than you can absorb in one viewing. **Pause and replay as needed** to inspect a
word, follow a grammatical construction or compare the Japanese with the English.
Select a single video or **batch-process several files** from the web interface.

A compatible **NVIDIA GPU substantially speeds up audio transcription**. If you
are processing on CPU, **Whisper Small is the recommended starting point** for a
more practical speed/accuracy balance. Larger models can take much longer and do
not guarantee better results. Select the installed speech model in AI Settings;
see the [installation guide](docs/install.md) for model setup and GPU requirements.

The main web workflow targets **Japanese audio with burned-in English
subtitles**. Japanese-captioned material is supported by the separate CLI.
Selectable subtitle tracks must currently be burned into a copy first; embedded
SRT/ASS extraction, streaming sites, anime downloads and DRM removal are not
included. Accuracy varies with the audio, subtitle style and models; start with
a short scene. This is an experimental study aid, not a certified translation.

**For personal study only.** Use source material you are entitled to access, and
keep generated study videos for your own learning. This tool is not intended for
modifying and redistributing anime, subtitles or other copyrighted content. The
project's MIT code license does not grant rights to the media you process.

For example:

| Layer | Example |
| --- | --- |
| Words | `mō` → now/already · `daijōbu` → okay/all right |
| Meaningful phrases | `mō` \| `daijōbu?` |
| Phrase meanings | now \| okay? |
| Complete sentence | **Are you okay now?** |

Context matters: similar words in another scene may mean “I'm fine now.” The
model receives nearby dialogue and subtitle evidence instead of translating
isolated dictionary entries. Written Japanese remains in editable metadata;
the web output displays Latin readings rather than Japanese glyphs.

## What you get

| Feature | Behavior |
| --- | --- |
| Expanded study layout | Full original picture, word meanings/forms to the right, phrase readings/glosses/roles and a complete sentence below. Maintains the source aspect ratio. |
| Two reading modes | **Study** uses Hepburn spelling, such as `dōmo`. **Study Pronunciation** uses English sound spellings, such as `doh-moh`. These are different modes. |
| Other visual styles | Compact band beneath the picture, or outlined text directly over it. The outline stays transparent between glyphs and during gaps. |
| Shared media folder | Read input and save outputs in the same host folder. No browser upload/download step is required. |
| Batch selection | Select several files; choose a separate audio track for each. Processing settings apply to the selection. |
| Useful previews | Three random frames with subtitle-region/text boxes, plus a seekable video preview using the selected audio track. |
| Local extraction | OCR and Whisper run locally and in parallel. Subtitle changes anchor the display timeline. |
| Configurable detection | Select 2, 4 or 8 samples per second and adjust the subtitle search region. Stable repeated OCR readings are joined. |
| AI choices | Signed-in Codex CLI or Claude API in the web app. Reviewed answer JSON and Ollama are available in the legacy CLI. |
| GPU support | Optional NVIDIA CUDA speech decoding and NVENC encoding; CPU support remains available. |
| Resumable work | Extraction, speech chunks, annotation batches and word analyses are saved. Retry resumes the same job from compatible saved stages. |
| Editable results | Change a reading, gloss or grammar note in JSON and render again without repeating recognition or AI processing. |
| Per-file statistics | Elapsed/stage time, CPU seconds, sampled peak memory, cue coverage, warnings and provider-reported tokens. |
| Partial output | Unrecoverable cues can use supported English subtitles alone or omit the study layer. A bad note cannot abort the whole expanded render. |

## A clear workspace

![Anime Study web interface with Processing settings, AI settings and a full-width demo library](docs/images/ui-library.png)

*Real web UI with demo-only filenames. Processing options stay together, AI
connection/model choices stay together, and each source has its own audio and
preview controls.*

<details>
<summary>See the subtitle-region preview</summary>

![Three sampled frames with the subtitle search region](docs/images/ui-preview.png)

The preview uses the bundled, public-domain-picture regression fixture with
synthetic Japanese audio and deliberately added subtitles. Check your own
region on each source before starting a long run.

</details>

## Install the image directly—no Compose or source ZIP needed

If you only want to run the app, install Docker Desktop/Engine, create your media
folder and run the published image. **Compose is optional.** No Python, Git,
source checkout or manual tool installation is needed for this path. Configure
the media folder in `--mount`; **direct `docker run` does not read `.env`**.

Windows PowerShell:

```powershell
New-Item -ItemType Directory -Force C:\anime-study\media | Out-Null

docker run -d `
  --name anime-study `
  --init `
  --restart unless-stopped `
  -p 127.0.0.1:8080:8080 `
  --mount "type=bind,source=C:/anime-study/media,target=/media" `
  --mount "type=volume,source=anime-study-state,target=/state" `
  --mount "type=volume,source=anime-study-models,target=/models" `
  --mount "type=volume,source=anime-study-codex,target=/home/anime/.codex" `
  ghcr.io/thethereza/anime-study:0.1.1-cpu
```

Linux/macOS shell (use an existing writable absolute media path):

```sh
docker run -d --name anime-study --init --restart unless-stopped \
  -p 127.0.0.1:8080:8080 \
  --mount type=bind,source=/srv/anime-study/media,target=/media \
  --mount type=volume,source=anime-study-state,target=/state \
  --mount type=volume,source=anime-study-models,target=/models \
  --mount type=volume,source=anime-study-codex,target=/home/anime/.codex \
  ghcr.io/thethereza/anime-study:0.1.1-cpu
```

Open **http://localhost:8080** after the model download, then connect Codex or
Claude in AI settings. Docker pulls the image automatically if absent. Inputs
and outputs stay in your media folder; the three named volumes preserve state,
models and login. On Linux, give UID 10001 appropriate read/write access to the
media folder. macOS/ARM image execution has not been verified.

For NVIDIA, add `--gpus all` and change the tag to `:0.1.1-gpu`. This requires a
compatible Docker/NVIDIA driver setup and a completed GPU image publication.
If a registry build is still running, use a release image archive or build from
source. For an archive, run `docker load --input image.tar.gz` first, then use
its loaded tag (for example `anime-study:0.1.1-cpu`) in the same command.

[Direct-container updates, logs, image loading and Docker Desktop notes →](docs/docker.md#direct-image-installation-no-compose)

## Compose quick start

You need Docker Engine/Desktop using **Linux containers**, Docker Compose
**2.24.4 or newer**, free disk space for the image/model, and an existing writable
folder containing your videos. The supplied images target **Linux x86-64**;
Apple Silicon/ARM builds have not been verified. An NVIDIA GPU is optional.

### 1. Get the project

Download and extract the latest **source ZIP** from
[Releases](https://github.com/thethereza/anime-study/releases), or clone:

```sh
git clone https://github.com/thethereza/anime-study.git
cd anime-study
```

### 2. Configure the shared media directory

Copy `.env.example` to `.env` and set **`MEDIA_DIR`**. This is a directory on the
**Docker host**, not a path in the browser or inside the container.

Linux/macOS shell:

```sh
mkdir -p ./media
cp .env.example .env
```

Windows PowerShell:

```powershell
Set-Location 'C:\anime-study'
New-Item -ItemType Directory -Force '.\media' | Out-Null
if (-not (Test-Path '.env')) { Copy-Item '.env.example' '.env' }
notepad .env
```

Example Windows `.env`:

```dotenv
MEDIA_DIR=C:/anime-study/media
WEB_PORT=8080
BIND_ADDRESS=127.0.0.1
```

For Linux, use an absolute path such as `MEDIA_DIR=/srv/anime-study/media`.
A path containing spaces can be quoted: `MEDIA_DIR="C:/My Videos"`.
The folder must exist. Docker mounts it as **`/media`** and saves completed
videos beside their inputs. On Linux, container **UID 10001** must be able to
read/write that folder; use an appropriate owner, group/ACL rather than opening
an entire home directory. For NAS shares and remote Docker hosts, see
[the Docker guide](docs/docker.md#shared-folders-and-permissions).

### 3. Start the app

**Build from source—CPU (works without a GPU):**

```sh
docker compose up --build -d
```

**Build from source—NVIDIA GPU:**

```sh
docker compose -f compose.yaml -f compose.gpu.yaml up --build -d
```

The GPU image builds CUDA-enabled Whisper; its first build can take considerably
longer. The supplied default targets compute capability 7.5. For another GPU,
set `CUDA_ARCHITECTURES` appropriately before building; see [GPU setup](docs/docker.md#nvidia-gpu).
Docker must grant GPU access for the GPU Compose command to start successfully.

**Use a prebuilt release image—CPU:**

```sh
docker compose -f compose.yaml -f compose.image.yaml pull
docker compose -f compose.yaml -f compose.image.yaml up -d
```

The image override removes the build configuration. It uses
`ghcr.io/thethereza/anime-study:0.1.1-cpu` by default. If a registry image is not
available for your release, use the source-build commands above or a downloaded
image archive. [Image tags, GPU pulls and archive loading →](docs/docker.md#prebuilt-images)

### 4. Connect an annotation provider

Open **http://localhost:8080**.

- **Codex:** In **AI settings**, choose Codex and **Sign in with ChatGPT**.
  Open the displayed OpenAI link and enter the one-time code. Device-code login
  must be enabled for your account/workspace. An eligible subscription, account
  access and provider usage limits apply. The CLI manages authentication in its
  own Docker volume; no host `auth.json` copy is needed.
- **Claude:** Choose Claude API, open **Enter API key**, enter your key and save.
  Anthropic API usage is billed separately from a Claude chat subscription.
  The app also supports `ANTHROPIC_API_KEY` via `.env` for existing deployments.

The first startup downloads the default **Whisper Large v3 Turbo Q5_0** model
into persistent storage and verifies its checksum. The model, account login,
settings and job history survive normal container recreation. Annotation model
availability depends on your provider/account; select an available model.

### 5. Make your first study video

1. Put a **short** subtitled Japanese-audio clip in your media folder.
2. Choose the output mode and layout in **Processing settings**.
3. Expand **Subtitle detection** and check the search region using **Frames**.
   Use **Play** to preview and seek with the chosen audio track.
4. Select each video's Japanese audio track; numbering in the UI is human-friendly.
5. Select videos and click **Process selected**. Existing outputs prompt for confirmation.
6. Watch the live stage progress. When done, use **MP4** and **Stats**, or open the
   completed file directly in the same shared folder.

Outputs are named `episode-study.mp4` or `episode-study-pronunciation.mp4`, with
matching `.meta.json` statistics. Source videos are not edited. Cropping is
opt-in in the CLI; expanded output keeps the complete original frame.

## Build, export and load a Docker image

A small cross-platform **release CLI** is included. It uses Python 3.10+ and
Docker; no Python packages are needed for the packaging command itself.
It creates an allowlisted temporary build context, checks it for private data,
builds the image, runs container tests and can save a compressed image archive.

```sh
python tools/docker_release.py build --target cpu --archive dist/anime-study-0.1.1-cpu.tar.gz
python tools/docker_release.py build --target gpu --archive dist/anime-study-0.1.1-gpu.tar.gz
```

Copy the `.tar.gz` and checksum to another machine, then load:

```sh
docker load --input anime-study-0.1.1-cpu.tar.gz
```

Set the tag shown by `docker load` in `.env`, then use the image Compose override:

```dotenv
ANIME_IMAGE=anime-study:0.1.1-cpu
```

```sh
docker compose -f compose.yaml -f compose.image.yaml up --pull never -d
```

The archive contains the **image**, not your mounted media, accounts, API keys,
models, settings or job database. The model still downloads on first startup
unless you preseed it. See [the full offline/transfer procedure](docs/docker.md#save-and-load-an-image).

## How it works

```mermaid
flowchart LR
    A[Local video] --> B[Subtitle detection + OCR]
    A --> C[Selected Japanese audio → Whisper]
    B --> D[Match speech to subtitle transitions]
    C --> D
    D --> E[Contextual phrase annotation]
    E --> F[Validate + preserve usable cues]
    F --> G[Word and grammar analysis]
    G --> H[Render study MP4]
    H --> I[Shared media folder + statistics]
```

Whisper provides timestamped Japanese segments/tokens. OCR supplies subtitle
text and timing evidence. The app matches them into display cues and sends
neighboring dialogue to the selected language model. It preserves what was
heard, what was read and what was inferred. The model groups phrases, chooses
readings, gives contextual glosses and translates the full utterance.

The natural English line is generated from the recovered Japanese and subtitle
context; it is **not guaranteed to reproduce the original subtitle verbatim**.
For subtitle-only fallback cues the supported English evidence is shown.

The expanded layout adds a separate cached word/form analysis. Words must
reconstruct their Japanese phrase, including negation. Dense cues paginate.
Long readings shrink or use continuation hyphens; impossible note layouts
simplify only that cue and record a warning. Notes clear in saved timeline gaps.

## Resume, review and re-render

- **Retry** keeps the same history entry and reuses compatible stage results.
  A rendering failure goes straight to the saved study file: no repeat OCR,
  transcription or AI calls. Completed stages show **Reused saved result**.
- Interrupted word analysis starts from validated phrases and per-cue caches.
  Earlier stages retain OCR, speech chunks and annotation batches as well.
- A source/settings change can invalidate incompatible checkpoints. Starting a
  **new** job after overwrite confirmation is different from retrying saved work.
- Failed/uncertain language evidence remains a warning or partial coverage;
  repeating only a render does not repair the underlying translation.
- Edit `study-expanded.json` and call the renderer to change wording without
  re-analysis. Intermediate JSON lives under `/state/work/…`, outside the image.

```sh
python render.py input.mkv study-expanded.json output.mp4 --style expanded --width 1920 --hide-japanese
```

[Editable JSON, independent commands and provider differences →](docs/architecture.md)

## Privacy, costs and honest limits

**Local does not mean every step is offline.** OCR, speech recognition and
rendering run locally. Codex/Claude receive selected text and context. A small
number of uncertain subtitle cases can send **full video frames** to that
provider. Login, model downloads and image/dependency downloads also use the
network. [Security/privacy details →](SECURITY.md)

The app records provider-reported input/output/cache/reasoning tokens where
available. These are **not a subscription-credit meter or invoice**: the
provider may not expose credits or billing information. Statistics also include
wall time, per-stage time, CPU seconds, sampled process-tree peak RSS, coverage,
selected track/model and warnings. CPU and memory figures are sampled estimates,
not a profiler or energy measurement.

Recognition can struggle with songs, overlapping voices, very short reactions,
names, background noise, long/two-line subtitles, moving or colored captions,
on-screen signs, and simultaneous text at the top and bottom. Opening/ending
music is classified best-effort; there is no guaranteed song detector or automatic
chapter skipping. The default bottom region will not catch text elsewhere.
English subtitles often paraphrase or reorder speech. Full-track Whisper context
is not always more accurate; the current workflow uses checkpointed chunks and
limited targeted recovery.

Review material before learning from it. Group reconstruction and JSON validation
cannot establish that a translation, pronunciation or conjugation is correct.
Generated study videos are intended for personal learning, not redistribution;
source video and subtitle rights remain with their respective owners.

## Tests and development

```sh
python -m unittest -v
# Or test the built image without provider credentials:
docker compose run --rm --entrypoint python anime-study -m unittest -v
```

The regression suite exercises matching, Japanese reconstruction/negation,
provider parsing, selected audio, stage reuse, GPU fallback, cue layout and real
FFmpeg encoding. Provider unit tests use simulated replies; they do not establish
live API compatibility or natural-dialogue accuracy. The bundled fixture is
controlled animation with newly written synthetic Japanese speech, not a
full-episode benchmark. [Fixture provenance](THIRD_PARTY_NOTICES.md)

Optional Playwright checks cover responsive layout, provider settings, selection,
three-frame previews, audio/seek controls and overwrite/cancel. The public UI
screenshots use a dedicated demo library. [Development guide →](docs/development.md)

## FAQ

**Why CPU/GPU images if detection is automatic?** The GPU image contains
CUDA-enabled Whisper, NVIDIA runtime libraries and a CPU decoder for fallback.
The CPU image is smaller and cannot install CUDA support while processing.
The app detects usable CUDA inside the container; Docker must first expose it
with `--gpus all` or a GPU Compose override. Nothing installs midway through a job.

**Is there an automatic one-command GPU launcher?** Not in the current release.
Choose the tag/flags explicitly. The GPU image can run on CPU without GPU access,
but is a larger download. Docker can reject `--gpus all` before the app starts
on an unsupported host, so application fallback cannot repair that startup error.


**Where do I configure the media directory?** Direct Docker runs: in the
`--mount` host source. Compose: `MEDIA_DIR` in `.env` beside `compose.yaml`.
Native Python: `ANIME_MEDIA_DIR` before starting the server. Docker mount changes
require recreating the container. [All methods and switching storage](docs/install.md).

**Does a video have to be uploaded through the browser?** No. Inputs and outputs
use the shared host folder; the UI can also stream previews/results from it.

**Will a GPU installation fall back to CPU?** After the container starts, the app
probes CUDA and can retry failed GPU decoding on CPU. If Docker itself cannot
satisfy the GPU reservation, the container will not start—use CPU Compose instead.

**Can I use Japanese subtitles, Ollama or no language model?** The separate
`study.py` workflow supports Japanese-caption OCR, Ollama, Codex or supplied
reviewed answers. The current web/batch pipeline is built around English-caption
evidence and offers Codex/Claude. These are distinct entry points, not equal UI
features. Reviewed-answer demo rendering needs no live annotation provider.

**Can I change a gloss without paying for another AI pass?** Yes. Edit the saved
JSON and rerender. Rendering is deterministic local work and makes no AI calls.

**What happens to the original audio?** The selected stream is mapped into the
output. Compatible codecs are copied; an MP4-incompatible codec may be converted
to AAC. Check your selected track before processing.

**Does this support any anime perfectly?** No. You can bring any compatible local
subtitled source, but real material requires review and some scenes cannot be
recovered confidently. Partial outputs and warnings are deliberate.

## Coded with AI

**This project was coded with AI assistance.** AI tools contributed substantially
to implementation, documentation and iteration. Code and generated language
content can contain mistakes. Automated tests and selected manual checks improve
confidence; they do not constitute a comprehensive security audit, translation
certification or a guarantee of correctness. Review changes and learning material,
report reproducible problems, and keep human judgment in the loop.

## License and acknowledgments

Original project code is **[MIT licensed](LICENSE)**. Third-party software,
models, fonts, fixtures and source media retain their own terms; see
[Third-party notices](THIRD_PARTY_NOTICES.md). Built with FFmpeg, whisper.cpp,
Whisper, Tesseract, RapidOCR, Pillow, Flask and provider adapters. Not affiliated
with anime publishers, subtitle groups, OpenAI, Anthropic or NVIDIA.
