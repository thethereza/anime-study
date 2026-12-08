# Docker installation, images and shared storage

[Back to README](../README.md) · [All installation/run methods](install.md) · [Troubleshooting](troubleshooting.md)

## Requirements

- Docker Engine or Docker Desktop in Linux-container mode.
- Docker Compose 2.24.4+ (`docker compose version`). The image-only override uses
  `!reset` to remove the source-build configuration.
- Linux x86-64 image execution. Native ARM/macOS GPU execution is not verified.
- Sufficient disk space for Docker layers/build cache, the speech model, your
  source video, extracted work and a second video during atomic replacement.
  Allow several GB for images/models and much more for an episode library.
- Enough CPU/RAM for the chosen Whisper model and parallel OCR. Larger speech
  models and several OCR workers can consume substantial resources. Start with
  a short clip before committing a full library.

The app is an offline batch processor with a browser UI, not a real-time
subtitle generator. AI/provider latency can dominate after GPU acceleration.

## Shared folders and permissions

**`MEDIA_DIR` in `.env` chooses the media folder on the Docker host.** The app
always sees `/media` inside its container. It reads sources and writes results
there. The browser's own machine/path does not determine the bind mount.

```dotenv
MEDIA_DIR=C:/anime-study/media
BIND_ADDRESS=127.0.0.1
WEB_PORT=8080
```

Linux example: `MEDIA_DIR=/srv/anime-study/media`. Create the folder first.
Keep forward slashes in Windows `.env` paths. Quote paths containing spaces.
A remote Docker engine needs a path on the remote host. A Windows UNC/NAS path
is not automatically a Linux Docker mount: mount/share it on the engine host
and point `MEDIA_DIR` at that accessible directory. Avoid publishing NAS names,
credentials, paths or SMB mount commands containing passwords in bug reports.

The container runs as **UID 10001**. On Linux, give it appropriate write access
using ownership or ACLs for that specific folder. For a new dedicated folder:

```sh
sudo install -d -o 10001 -g 10001 -m 0750 /srv/anime-study/media
```

This dedicated-folder example gives the app ownership; host users may need appropriate group/ACL access to add files. A user-owned folder with a narrow UID 10001 ACL is another option; see the [Linux ACL example](install.md#linux-shell--cpu).

Do not blindly change ownership of an existing shared collection. Existing
files need read access; the directory needs write access for MP4/metadata.
Docker Desktop must have permission to share the Windows/macOS host directory.
The health check reports whether the app can read/write the selected folder.

A bind mount is chosen when the container is created. To change it:

1. Wait for active conversions to finish.
2. Edit `MEDIA_DIR` in `.env`.
3. Rerun the same Compose `up -d` command. Compose recreates the container as needed.

Editing `.env` alone does not update a running container's mount. Sources are
not uploaded or copied into the image. The app deliberately does not mount the
host root, personal home or Docker socket.

## Direct image installation (no Compose)

The image can run by itself. Use the `docker run` commands at the top of the
[README](../README.md#install-the-image-directlyno-compose-or-source-zip-needed).
Docker pulls the named registry image if it is not already installed.
The minimum configuration is a host port, your media bind mount and persistent
state/model/login volumes. No source ZIP, `.env` file or Compose file is needed.
With direct `docker run`, configure the media directory in the `--mount` argument,
not `.env`. An existing container's bind mount changes only when recreated.

Useful operations for a container named `anime-study`:

```sh
docker logs --tail 100 -f anime-study
docker stop anime-study
docker start anime-study
```

For an update, wait for conversions to finish, pull the desired version, stop
and remove **only the application container**, then rerun your original
`docker run` command with the new image tag and the **same named volumes**:

```sh
docker pull ghcr.io/thethereza/anime-study:0.1.1-cpu
docker stop anime-study
docker rm anime-study
# Rerun the README's docker run command with the same mounts and desired tag.
```

`docker rm` does not delete these explicitly named volumes or the host media
folder. Do not add a volume-delete command unless you intend to erase saved
configuration/login/checkpoints/models. Compose installations use their own
project-prefixed volumes by default; switching installation styles with new
volume names creates a new app state rather than migrating the old one.
If another app already uses port 8080 or the name `anime-study`, choose an unused
host port/container name. Keep the internal app port 8080.

After pulling/loading an image, Docker Desktop can manage it and the resulting
container through its Images/Containers views. Use the exact CLI command to make
the three persistent volumes, media bind mount and loopback binding reproducible;
a plain Run click does not configure those application-specific settings.
For NVIDIA use the GPU CLI command with `--gpus all` on a compatible host.
A downloaded release archive can be loaded with `docker load --input image.tar.gz`
and run with its local image tag using exactly the same mounts.

## Source builds

CPU:

```sh
docker compose up --build -d
```

NVIDIA:

```sh
docker compose -f compose.yaml -f compose.gpu.yaml up --build -d
```

`compose.yaml` uses the CPU target and persistent named volumes. The GPU override
selects the CUDA target, requests NVIDIA devices and enables automatic encoder
selection. All paths in override files are relative to the first Compose file.
Use the same project folder/project name for later updates so volumes are reused.

## NVIDIA GPU

Install a Docker-compatible NVIDIA driver/runtime for your platform. Docker
Desktop on Windows needs a working WSL GPU setup. The application cannot repair
host driver/runtime configuration.

The default CUDA build architecture is **75** (compute capability 7.5). Set an
architecture supported by your GPU/toolkit before building, for example:

```dotenv
CUDA_ARCHITECTURES=86
```

This is a compile target, not a GPU detection setting. Multiple CMake architecture
values can be separated with semicolons; more targets increase build time.
Consult NVIDIA's architecture documentation for your exact device. Other targets
and ARM images are not covered by the supplied release tests.

The UI displays detected CUDA/device status. GPU speech failures can retry on
CPU after startup. NVENC is probed independently and encoding can fall back to
libx264. The GPU image retains a CPU Whisper binary. A Docker device-reservation
error occurs before any app fallback can run; start the CPU configuration if
Docker cannot grant a GPU. Preview/OCR work is still primarily CPU work.

## Prebuilt images

Versioned images are published to the GitHub Container Registry by the
[container workflow](../.github/workflows/container.yml):

| Tag | Runtime |
| --- | --- |
| `ghcr.io/thethereza/anime-study:0.1.1-cpu` | CPU |
| `ghcr.io/thethereza/anime-study:0.1.1-gpu` | NVIDIA CUDA + CPU fallback |
| `ghcr.io/thethereza/anime-study:latest-cpu` | Moving CPU release tag |
| `ghcr.io/thethereza/anime-study:latest-gpu` | Moving GPU release tag |

Prefer a version tag or digest over a moving `latest` tag for repeatable installs.
A newly tagged release's image may take time to build; inspect the Actions page.
Source builds remain available independently of registry availability.

CPU:

```sh
docker compose -f compose.yaml -f compose.image.yaml pull
docker compose -f compose.yaml -f compose.image.yaml up -d
```

GPU—set this in `.env` first:

```dotenv
ANIME_IMAGE=ghcr.io/thethereza/anime-study:0.1.1-gpu
```

Then:

```sh
docker compose -f compose.yaml -f compose.image.yaml -f compose.image.gpu.yaml pull
docker compose -f compose.yaml -f compose.image.yaml -f compose.image.gpu.yaml up -d
```

Do not combine `compose.gpu.yaml` (a source-build override) with the image-only
instructions. Use `compose.image.gpu.yaml` for prebuilt/loaded GPU images.
Public images should pull anonymously. If the registry denies access, check
whether publishing completed and whether the package is public. Do not paste
credentials into a Compose file or Dockerfile to fix a failed pull.

## Save and load an image

### Generate an image archive with the CLI

Python 3.10+ and Docker are required on the build machine. The script itself uses
only the Python standard library. It copies only allowlisted source to a fresh
build context, checks release files for private data, builds/tests the image,
and streams `docker image save` through gzip. It never exports a running
container, mounted directory or Docker volume.

```sh
python tools/docker_release.py --help
python tools/docker_release.py build --target cpu --archive dist/anime-study-0.1.1-cpu.tar.gz
python tools/docker_release.py build --target gpu --archive dist/anime-study-0.1.1-gpu.tar.gz
```

Options include `--tag`, `--cuda-architectures` and `--test-gpu`. Container tests
run by default. `--skip-tests` is available for a deliberate local experiment;
do not present that result as a tested release. Docker honors its normal
`DOCKER_HOST` / `DOCKER_CONTEXT` / `DOCKER_CONFIG` settings. No registry login is
needed to build an image locally; base/dependency downloads still need network.

Each archive has a `.sha256` checksum and a `.json` build manifest recording the
image ID, version, platform, revision, test status and source privacy-check scope.
Binary asset review and third-party notices are still required before sharing.

### Load on another machine

Copy the image archive, its checksum and the Compose files. Verify SHA-256:

```sh
sha256sum -c anime-study-0.1.1-cpu.tar.gz.sha256
```

PowerShell alternative:

```powershell
Get-FileHash .\anime-study-0.1.1-cpu.tar.gz -Algorithm SHA256
```

Compare that hash with the `.sha256` file, then load:

```sh
docker load --input anime-study-0.1.1-cpu.tar.gz
```

Set `.env` with `MEDIA_DIR` and the tag reported by `docker load`, for example:

```dotenv
ANIME_IMAGE=anime-study:0.1.1-cpu
```

Start without attempting a registry pull:

```sh
docker compose -f compose.yaml -f compose.image.yaml up --pull never -d
```

For a GPU archive use its GPU tag and add `-f compose.image.gpu.yaml`.
The image archive does not include Whisper models or an AI account. A fully
network-disconnected workflow also needs a preseeded model and reviewed answers
or a separately configured local-model CLI workflow. Codex/Claude need network.

### Split GPU archives

Large GPU archives may exceed GitHub's per-file release limit. Maintainers can split them:

```sh
python tools/docker_release.py split dist/anime-study-0.1.1-gpu.tar.gz
```

Download **every** `.part-*` file and the `.parts.json` manifest from the same
release into one directory, then verify/reassemble on Windows, Linux or macOS:

```sh
python tools/docker_release.py join anime-study-0.1.1-gpu.tar.gz.parts.json
docker load --input anime-study-0.1.1-gpu.tar.gz
```

The join command checks each part's size/hash and the full archive hash before
making the final file available. It refuses an existing destination. Do not
mix parts from different releases. The CPU archive normally fits in one file.

For manual export (without the helper):

```sh
docker build --target cpu -t anime-study:local .
docker save --output anime-study-image.tar anime-study:local
docker load --input anime-study-image.tar
```

Use `docker save`/`docker load`, not `docker export`/`docker import`, to preserve
image configuration, tags and layers. Never package an authenticated running
container or its volumes as a public image.

### Package source

```sh
python tools/docker_release.py source --output dist/anime-study-source.zip
```

The source archive contains no Git history, `.env`, runtime DB, media library,
credentials or models. Demo fixtures and reviewed showcase assets are included.

## First startup and persistent data

The entrypoint downloads Large v3 Turbo Q5_0 if absent and verifies the configured
SHA-256 before moving it into place. The initial health status can take several
minutes; the Compose health check has a startup allowance. A failed/interrupted
download can be retried on restart. Do not interpret a model-download wait as
transcription progress.

| Volume | Stores |
| --- | --- |
| `app-data` → `/state` | Settings, API key, jobs, stage checkpoints, OCR images, analyses |
| `model-cache` → `/models` | Whisper model files |
| `codex-login` → `/home/anime/.codex` | Codex-managed login/session state |

`docker compose down` retains named volumes. **`docker compose down --volumes`
removes them**, including login/settings/checkpoints/models. It does not remove
the separate host media bind mount. Back up sensitive volumes privately. Never
upload them as release assets. GUI-saved API keys are private files, not an
encrypted secret vault.

To add another Whisper model, place a recognized, non-empty multilingual
whisper.cpp `.bin` in `/models`, then refresh. English-only `.en` models are
excluded. A model change applies to new jobs; Retry preserves the original job
configuration. The default model file's expected path is
`/models/ggml-large-v3-turbo-q5_0.bin`.

## Updates and operations

Wait for active jobs to finish. Keep `.env`, the media folder and named volumes.
Extract new source into the same project directory, then repeat the source-build
or image-only command. Image-only upgrades need an explicit `pull` first.

Use the same `-f` options for status, logs, stops and starts:

```sh
docker compose ps
docker compose logs --tail 100
docker compose stop
docker compose up -d
```

Change `WEB_PORT` to avoid a conflict. `BIND_ADDRESS=127.0.0.1` is local-only.
For remote access, set a web password and use an authenticated VPN/HTTPS proxy;
this is not a hardened public web service.

Upstream reference: [Docker save](https://docs.docker.com/reference/cli/docker/image/save/),
[Docker load](https://docs.docker.com/reference/cli/docker/image/load/),
[Compose file merging](https://docs.docker.com/compose/how-tos/multiple-compose-files/merge/),
[GitHub Container Registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry).
