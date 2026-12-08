# Installation and run methods

[README](../README.md) · [Docker reference](docker.md) · [CLI reference](architecture.md) · [Troubleshooting](troubleshooting.md)

## Choose a method

| Method | Required on your computer | Best for | How media is configured |
| --- | --- | --- | --- |
| [1. Direct registry image](#1-direct-registry-image-no-compose) | Docker | Easiest install; no source, Python or Compose | `--mount` in `docker run` |
| [2. Downloaded image archive](#2-downloaded-image-archive) | Docker; Python only to join split GPU parts | Moving an image or avoiding registry pulls | Same `--mount` arguments |
| [3. Docker Desktop](#3-docker-desktop) | Docker Desktop in Linux-container mode | Managing the app visually | Mounts chosen when creating the container |
| [4. Compose + prebuilt image](#4-compose-with-prebuilt-images) | Docker + Compose + source/Compose files | Reproducible saved configuration | `MEDIA_DIR` in `.env` |
| [5. Compose + source build](#5-compose-with-source-builds) | Docker + Compose + source | Building the released code yourself | `MEDIA_DIR` in `.env` |
| [6. Docker build + direct run](#6-build-an-image-without-compose) | Docker + source | Local builds without Compose | `--mount` in `docker run` |
| [7. Image build/export CLI](#7-release-cli-build-test-export-and-transfer) | Python 3.10+ + Docker + source | Creating tested portable images | Set when the exported image is run |
| [8. Native Python web app](#8-native-python-web-app) | Python + native tools + optional provider CLI | Linux/WSL development or custom setups | `ANIME_MEDIA_DIR` environment variable |
| [9. CLI-only processing](#9-cli-only-no-web-server) | App image or native dependencies | Automation, reviewed answers or legacy Ollama | Input/output command arguments |

Published containers target **Linux x86-64**. Docker Desktop must use Linux
containers; ARM/Apple Silicon execution is not verified. The project is not a
Windows-native all-in-one installer. Native instructions below target Linux/WSL.

For Docker methods, FFmpeg, OCR libraries, fonts, Python and Whisper tools are
inside the image. The speech model is downloaded at first startup unless already
present in the model volume. Cloud annotation needs an eligible Codex account or
an Anthropic API key. Reviewed-answer rendering needs no live provider.

## CPU/GPU selection and automatic detection

The **GPU image** includes CUDA-enabled Whisper, NVIDIA runtime libraries and a
CPU Whisper binary for fallback. The **CPU image** is a smaller download with
CPU-only Whisper. Nothing installs itself halfway through a conversion.

The app automatically detects usable CUDA **inside the started container** and
can retry GPU decoding on CPU. Docker must first grant GPU access. For direct
runs that means `--gpus all`; for Compose it means the appropriate GPU override.
A CPU image cannot turn itself into a CUDA image. The current release has **no
host-side launcher that automatically chooses the image or Docker GPU flags**.

A GPU image can run without GPU access using its CPU decoder, but is larger.
Passing `--gpus all` on an unsupported host can stop Docker from starting the
container, before application fallback is possible. Host GPU drivers/runtime
must already work; they are not installed into Windows/Linux by the app image.
See [GPU setup and architecture targets](docker.md#nvidia-gpu).

## 1. Direct registry image (no Compose)

This path needs **only Docker and a media folder**. No source ZIP, `.env`, Git,
Python or Compose is required. The image is pulled automatically if absent.

### Windows PowerShell — CPU

```powershell
New-Item -ItemType Directory -Force 'C:\anime-study\media' | Out-Null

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

### Windows PowerShell — NVIDIA GPU

```powershell
New-Item -ItemType Directory -Force 'C:\anime-study\media' | Out-Null

docker run -d `
  --name anime-study `
  --init `
  --restart unless-stopped `
  --gpus all `
  -p 127.0.0.1:8080:8080 `
  --mount "type=bind,source=C:/anime-study/media,target=/media" `
  --mount "type=volume,source=anime-study-state,target=/state" `
  --mount "type=volume,source=anime-study-models,target=/models" `
  --mount "type=volume,source=anime-study-codex,target=/home/anime/.codex" `
  ghcr.io/thethereza/anime-study:0.1.1-gpu
```

Use **one** command, not both: they use the same container name/port. If the GPU
registry build is still running, use the CPU image, a verified GPU archive, or
build the GPU image yourself. An NVIDIA-compatible Docker host is required.

### Linux shell — CPU

Use an existing writable absolute media folder. For a new dedicated Linux folder:

```sh
sudo install -d -o 10001 -g 10001 -m 0750 /srv/anime-study/media

docker run -d --name anime-study --init --restart unless-stopped \
  -p 127.0.0.1:8080:8080 \
  --mount type=bind,source=/srv/anime-study/media,target=/media \
  --mount type=volume,source=anime-study-state,target=/state \
  --mount type=volume,source=anime-study-models,target=/models \
  --mount type=volume,source=anime-study-codex,target=/home/anime/.codex \
  ghcr.io/thethereza/anime-study:0.1.1-cpu
```

Do not change ownership of an existing shared collection blindly; use appropriate
read/write ACLs instead. The container runs as UID 10001. A dedicated folder
owned only by UID 10001 may require elevated host access to add videos. To keep
your own folder ownership while granting the app access on Linux, an alternative
for a user-owned folder is:

```sh
sudo apt-get install -y acl
mkdir -p "$HOME/anime-study-media"
setfacl -m u:10001:rwx "$HOME/anime-study-media"
setfacl -m d:u:10001:rwx "$HOME/anime-study-media"
```

Use that folder's absolute path in `--mount`. Existing files may need their own
read ACL (`setfacl -m u:10001:r /path/to/input.mkv`); a directory's default ACL
applies to newly created files, not retroactively. Follow your filesystem/NAS
permissions policy; do not make an entire collection world-writable.

### Linux shell — NVIDIA GPU

```sh
docker run -d --name anime-study --init --restart unless-stopped --gpus all \
  -p 127.0.0.1:8080:8080 \
  --mount type=bind,source=/srv/anime-study/media,target=/media \
  --mount type=volume,source=anime-study-state,target=/state \
  --mount type=volume,source=anime-study-models,target=/models \
  --mount type=volume,source=anime-study-codex,target=/home/anime/.codex \
  ghcr.io/thethereza/anime-study:0.1.1-gpu
```

### Configure and use

Open **http://localhost:8080** after the first model download. View startup:

```sh
docker logs --tail 100 -f anime-study
```

Connect Codex/Claude in AI settings. Put videos into the host media folder,
preview subtitles/audio, select files and process. Outputs and statistics appear
beside inputs. Named Docker volumes preserve login, models, settings and work.

**A direct `docker run` does not read `.env`.** Change the media host path in its
`--mount` argument. Changing an existing container's mount requires recreation.
Change the first port number to use another host port, e.g.
`-p 127.0.0.1:8085:8080`; then open port 8085 in the browser.

## 2. Downloaded image archive

Download the appropriate image assets from [Releases](https://github.com/thethereza/anime-study/releases).
A source ZIP alone is not a prebuilt image.

### CPU image

Verify its checksum, then load:

```sh
sha256sum -c anime-study-0.1.1-cpu.tar.gz.sha256
docker load --input anime-study-0.1.1-cpu.tar.gz
```

Windows checksum comparison:

```powershell
Get-FileHash .\anime-study-0.1.1-cpu.tar.gz -Algorithm SHA256
docker load --input .\anime-study-0.1.1-cpu.tar.gz
```

Compare the hash with the accompanying `.sha256` file. Then use the same direct
run command from method 1, replacing the final image with **`anime-study:0.1.1-cpu`**.
That local tag is printed by `docker load`; it is different from the GHCR name.
No registry pull or Compose is needed after loading.

### GPU image

Download every `.part-*` file and the `.parts.json` manifest from the **same**
release. Extract the source ZIP to get the transfer helper; Python 3.10+ is
needed only for reassembly, not for running the container:

```sh
python tools/docker_release.py join /path/to/anime-study-0.1.1-gpu.tar.gz.parts.json
docker load --input /path/to/anime-study-0.1.1-gpu.tar.gz
```

On Windows use a quoted Windows manifest path. Reassembly validates every part
and the final hash and refuses an existing destination. Then use method 1's GPU
run command with final image **`anime-study:0.1.1-gpu`**. Keep `--gpus all` only
when the host can expose an NVIDIA GPU.

Images do not include private media, accounts or Whisper models. Image loading
alone is not a fully offline automatic-annotation installation: the first model
download and Codex/Claude still require network unless separately prepared.

## 3. Docker Desktop

Docker Desktop can manage images/containers created without Compose.

1. Start Docker Desktop using Linux containers.
2. Pull an image with `docker pull ghcr.io/thethereza/anime-study:0.1.1-cpu`,
   or load a downloaded archive with `docker load --input image.tar.gz`.
3. Use the method 1 `docker run` command so the host port, media bind mount and
   three persistent volumes are all explicit and reproducible.
4. The app appears under **Containers**; use Desktop to start/stop it, view logs
   and inspect its mounts. The downloaded image appears under **Images**.

Desktop also offers Run controls for local images, but optional-settings UI
capabilities vary. A plain Run click does not configure this application's
media folder/persistence for you. Use the CLI command to ensure correct volumes,
loopback port binding and GPU access, then manage it visually. No Compose file
is required for that workflow.

## 4. Compose with prebuilt images

Get the source ZIP/checkout for its Compose files. Create the media folder and
copy `.env.example` to `.env`. Example Windows `.env`:

```dotenv
MEDIA_DIR=C:/anime-study/media
WEB_PORT=8080
BIND_ADDRESS=127.0.0.1
ANIME_IMAGE=ghcr.io/thethereza/anime-study:0.1.1-cpu
```

CPU:

```sh
docker compose -f compose.yaml -f compose.image.yaml pull
docker compose -f compose.yaml -f compose.image.yaml up -d
```

GPU: change `ANIME_IMAGE` to `ghcr.io/thethereza/anime-study:0.1.1-gpu`, then:

```sh
docker compose -f compose.yaml -f compose.image.yaml -f compose.image.gpu.yaml pull
docker compose -f compose.yaml -f compose.image.yaml -f compose.image.gpu.yaml up -d
```

For a **loaded image archive**, set `ANIME_IMAGE` to the local loaded tag and
use the same `up` command with `--pull never`; omit the `pull` command.
This requires Compose 2.24.4+ because the image override removes source build
settings with `!reset`. Use the **image GPU override**, not the source-build
`compose.gpu.yaml`, for this method.

## 5. Compose with source builds

Download/extract the source ZIP or clone the repository. Configure `.env` as in
method 4, but **remove `ANIME_IMAGE` or set `ANIME_IMAGE=anime-study:local`** so a
local build is not misleadingly tagged with a registry image name.

CPU:

```sh
docker compose up --build -d
```

NVIDIA:

```sh
docker compose -f compose.yaml -f compose.gpu.yaml up --build -d
```

The GPU build defaults to `CUDA_ARCHITECTURES=75`; set it appropriately in `.env`
before building for another supported GPU. First builds compile Whisper and fetch
dependencies; build cache helps later starts. The CPU/GPU source overrides differ
from the image-only overrides. Keep the same project directory/name so named
volumes are reused across updates.

## 6. Build an image without Compose

With source files and Docker:

```sh
docker build --target cpu -t anime-study:0.1.1-cpu .
```

GPU:

```sh
docker build --target gpu --build-arg CUDA_ARCHITECTURES=75 -t anime-study:0.1.1-gpu .
```

Then use method 1's `docker run` with the corresponding **local** image tag.
Tools are installed inside the image; you do not need native FFmpeg, Whisper,
OCR or Python on the host. Host Docker/NVIDIA support is still external.
This manual build does not automatically run tests; use the release CLI below
for a tested image/archive, or run tests explicitly as documented in the README.

## 7. Release CLI: build, test, export and transfer

Requires source, Python 3.10+ and Docker; the helper itself needs no Python
packages. It stages an allowlisted context, checks source privacy, builds the
image, runs container tests and exports only image layers/configuration:

```sh
python tools/docker_release.py build --target cpu --archive dist/anime-study-0.1.1-cpu.tar.gz
python tools/docker_release.py build --target gpu --archive dist/anime-study-0.1.1-gpu.tar.gz
```

Use `--test-gpu` to grant GPU access during the GPU image's tests; otherwise
its unit tests can run through CPU paths. `--cuda-architectures` changes the
compile target. Tests are on by default; `--skip-tests` is a deliberate override,
not a verified release. The command does not auto-select a GPU flag/target.

```sh
python tools/docker_release.py split dist/anime-study-0.1.1-gpu.tar.gz
python tools/docker_release.py join /downloads/anime-study-0.1.1-gpu.tar.gz.parts.json
docker load --input /downloads/anime-study-0.1.1-gpu.tar.gz
```

Archives include `.sha256` and build-manifest sidecars; split archives include
per-part/full hashes. Models, volumes, media, login and API keys are not exported.
Then run the image using methods 1/2, or use method 4 with its local loaded tag.

## 8. Native Python web app

This is an advanced Linux/WSL development path, not the easy-install path.
Windows-native and ARM configurations are not verified. Install the native
prerequisites:

```sh
sudo apt-get update
sudo apt-get install -y python3-venv ffmpeg fontconfig fonts-dejavu-core fonts-noto-cjk tesseract-ocr tesseract-ocr-jpn cmake g++ make git curl libgomp1 libgl1 libglib2.0-0
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-web.txt
```

Build the CPU Whisper executable:

```sh
git clone --depth 1 --branch v1.7.6 https://github.com/ggml-org/whisper.cpp.git whisper.cpp
cmake -S whisper.cpp -B whisper.cpp/build -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE=OFF -DWHISPER_BUILD_TESTS=OFF
cmake --build whisper.cpp/build --target whisper-cli --parallel 2
```

Download the default multilingual model, verifying its expected checksum:

```sh
mkdir -p models
curl -fL --retry 3 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin?download=true' -o models/ggml-large-v3-turbo-q5_0.bin
echo '394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2  models/ggml-large-v3-turbo-q5_0.bin' | sha256sum -c -
```

Do not use a failed/partial download. Other installed multilingual models can
be selected; English-only `.en` models cannot transcribe Japanese.
Set explicit native paths:

```sh
mkdir -p media state models
export ANIME_MEDIA_DIR="$PWD/media"
export ANIME_STATE_DIR="$PWD/state"
export WHISPER_MODEL="$PWD/models/ggml-large-v3-turbo-q5_0.bin"
export WHISPER_CLI="$PWD/whisper.cpp/build/bin/whisper-cli"
```

For Codex, first install a compatible Node.js/npm (the image uses Node 22),
then install the pinned CLI in a user-owned prefix without copying any auth file:

```sh
npm install --prefix "$HOME/.local/share/anime-study-codex" @openai/codex@0.172.0
export PATH="$HOME/.local/share/anime-study-codex/node_modules/.bin:$PATH"
codex --version
```

Keep that PATH when starting the app (persist it in your shell profile if wanted).
Use the web sign-in button or `codex login --device-auth`. Claude uses its API
adapter and does not require Codex to be installed. Start on loopback:

```sh
python -c "from waitress import serve; from web import create_app; serve(create_app(),host='127.0.0.1',port=8080,threads=6)"
```

Open localhost:8080 and configure the provider. Native state lives under your
chosen state directory, not Docker volumes. `.env` is a Compose interpolation
file; it is **not automatically loaded** by this native command. A CUDA-native
setup additionally needs a CUDA-capable Whisper build, host toolkit/driver and
configured executable paths; Docker GPU is the documented packaged path.
If you already have a compatible native CUDA toolkit/driver, a separate build
can preserve the CPU decoder for fallback:

```sh
cmake -S whisper.cpp -B whisper.cpp/build-cuda -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE=OFF -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=75 -DWHISPER_BUILD_TESTS=OFF
cmake --build whisper.cpp/build-cuda --target whisper-cli --parallel 2
export WHISPER_CUDA_CLI="$PWD/whisper.cpp/build-cuda/bin/whisper-cli"
export WHISPER_CPU_CLI="$PWD/whisper.cpp/build/bin/whisper-cli"
export ANIME_VIDEO_ENCODER=auto
```

Adjust the compile architecture for your GPU. Host CUDA/toolchain installation
is outside this app and is not automatic; native combinations are not exhaustively
verified. Restart the native server with these variables to enable detection.

For UI-only development, `create_app(...,start_worker=False)` disables processing.
Do not use that test-only setting for an installation expected to convert files.

## 9. CLI-only (no web server)

The same modules can process/export without running a web server. See the
[complete command reference](architecture.md#independent-commands).

A reviewed demo needs no model download or live annotation provider. With native
dependencies:

```sh
python study.py run demo/input-ja.mp4 work/demo demo-study.mp4 --lang jpn --roi .17 .855 .83 .935 --answers demo/answers.json --style outline --hide-japanese --trim-bottom .165
```

To run it from a Docker image **without Compose**, mount a writable media folder
and a disposable/persistent work volume and bypass the model-downloading entrypoint:

```sh
docker run --rm \
  --mount type=bind,source=/srv/anime-study/media,target=/media \
  --mount type=volume,source=anime-study-cli-state,target=/state \
  --entrypoint python \
  ghcr.io/thethereza/anime-study:0.1.1-cpu \
  study.py run /app/demo/input-ja.mp4 /state/demo /media/demo-study.mp4 \
  --lang jpn --roi .17 .855 .83 .935 --answers /app/demo/answers.json \
  --style outline --hide-japanese --trim-bottom .165
```

The region/trim are **fixture-specific**. For real Japanese audio with English
caption evidence, use `batch.py` with the selected multilingual model/provider,
or the separate extract/export commands. The legacy CLI also supports Japanese
captions, reviewed answers and Ollama; Ollama is not a web UI provider. Docker
`localhost` means the container itself, so a host Ollama instance needs explicitly
configured networking or a native CLI run. No local language model is bundled.

For an edited study record, rendering needs no provider:

```sh
python render.py input.mkv study-expanded.json output.mp4 --style expanded --width 1920 --hide-japanese
```

## First run, updates and switching methods

All web methods end at http://localhost:8080 (or your chosen port): wait for the
model download, connect a provider, check subtitles/audio with a short clip,
select files and process. Input/output videos share the configured host folder.
Do not expose an unprotected instance publicly; keep loopback binding or use an
authenticated VPN/HTTPS proxy and the web password.

**Direct-container update:** pull the desired tag, wait for jobs to finish,
stop/remove only the app container, and rerun its command with the **same named
volumes**. Do not delete the volumes. `docker rm anime-study` removes that
container, not the named volumes or host media.

**Compose update:** keep `.env`, the host media directory and named volumes.
For images, `pull` then `up -d`; for source, `up --build -d`. Use the same `-f`
files/project name. `docker compose down --volumes` erases saved app/model/login
volumes; normal recreation does not.

**Changing media folder:** direct runs change the `--mount` source; Compose
changes `MEDIA_DIR` in `.env`; both require recreation. Native runs change
`ANIME_MEDIA_DIR` before restarting. None of those require browser video uploads.

**Switching direct/Compose/native:** media can stay in the same host folder,
but app state does not migrate automatically. Direct commands above use volumes
`anime-study-state`, `anime-study-models`, `anime-study-codex`. Compose normally
uses project-prefixed `app-data`, `model-cache`, `codex-login` volumes. Inspect
the existing container's mounts and reuse/migrate the actual storage privately;
new volume names produce a fresh login/history. Never publish state/model/login
volume exports as a project image or release asset.

References: [Docker run](https://docs.docker.com/engine/containers/run/),
[Docker Desktop Images](https://docs.docker.com/desktop/use-desktop/images/),
[save/load and GPU details](docker.md).
