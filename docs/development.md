# Development and release checks

[Back to README](../README.md)

## Native dependencies

Python 3.10+ (tests use 3.11), FFmpeg/ffprobe, Fontconfig, DejaVu/Noto CJK fonts,
Tesseract with Japanese/English data, and whisper.cpp for live Japanese speech.
Docker installs these dependencies. Native setup varies by OS; on Ubuntu/Debian:

```sh
sudo apt-get update
sudo apt-get install -y python3-venv ffmpeg fontconfig fonts-dejavu-core fonts-noto-cjk tesseract-ocr tesseract-ocr-jpn
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-web.txt
python -m unittest -v
```

Build whisper.cpp separately for live speech; model/CLI paths are explicit
configuration. Fixture/render/provider-parser tests do not require a live AI
account. `demo/make_fixture.py` additionally requires NumPy and pyopenjtalk-plus;
these are optional regeneration dependencies, not app runtime requirements.

## Development server

Use dedicated media/state folders; do not reuse a production job DB for tests.
The application writes outputs beside sources, and a live worker can start jobs.
Use a different port and `start_worker=False` for a screenshot-only instance:

```sh
python -c "from waitress import serve; from web import create_app; serve(create_app('./test-media','./test-state',start_worker=False),host='127.0.0.1',port=8082)"
```

Create `test-media` first. With `start_worker=False`, UI jobs can be queued but
are not processed. Do not mistake this test-only server for a working production
installation. Runtime state and real-library screenshots must not be committed.

## Optional Playwright checks

Install Playwright outside the runtime image (Node.js required):

```sh
npm install --no-save --prefix /tmp/anime-study-browser playwright
/tmp/anime-study-browser/node_modules/.bin/playwright install chromium
NODE_PATH=/tmp/anime-study-browser/node_modules ANIME_TEST_URL=http://127.0.0.1:8082 node tests/ui-layout.cjs
```

Use a disposable demo library with an authenticated/provider-ready test fixture
when exercising processing controls. The test captures three actual preview
frames, checks selected-track/seek URLs, validates form settings and cancels
existing-output confirmation before a conversion is queued. It deliberately
intercepts playback streaming; that check verifies controls, not decoding quality.
Screenshots and errors go to `ANIME_UI_ARTIFACTS` (default `/tmp/anime-study-ui`).
`PW_EXECUTABLE` selects a browser binary; `PW_HEADED=1` uses a display/Xvfb when
headless compositor behavior is unsuitable. No browser is bundled in app images.

## Reproduce documentation artwork

```sh
python tools/make_showcase.py
```

This draws an original procedural scene and uses the real expanded renderer to
compose `docs/images/output-expanded.png`, replacing the current user-supplied
README screenshot with a synthetic example. It does not reproduce that
screenshot. The UI image is a real Playwright
screenshot of a dedicated demo-only library, not a screenshot of a user's files.
Do not substitute private episode frames or filenames into public screenshots.

## Public-release checklist

1. Run Python tests, optional UI checks, source privacy checks and a real secret
   scanner such as Gitleaks on files **and Git history** before publishing.
2. Inspect binary assets visually and inspect media/image metadata. The simple
   privacy helper skips binary content and cannot replace this review.
3. Review diffs, author/commit metadata, tracked files, release ZIP contents,
   workflow permissions and Docker context/layers. Never publish a working state
   directory, mounted volume or container exported after authentication.
4. Verify fixture licensing/attribution; keep `THIRD_PARTY_NOTICES.md` with images.
5. Build/test CPU and GPU targets. A CPU test of the GPU image does not prove
   live CUDA execution on every GPU; record actual hardware test coverage honestly.
6. Use the release CLI to generate checksummed source/image artifacts.
7. Tag a reviewed commit as `vX.Y.Z` to start GHCR builds. The container workflow
   uses the repository-scoped `GITHUB_TOKEN`, not a personal secret checked into
   source. Make the resulting package public and verify an anonymous pull.
8. Publish release notes explaining behavior, known limitations and verification.
   Do not include internal paths, reports containing credentials or private logs.
9. Enable private vulnerability reporting and GitHub secret scanning/push
   protection where available. Keep Actions permissions minimal.

A clean automated scan is not a guarantee. Keep credential management outside
source/build inputs and review changes that modify external access or data flows.

## Portable archives from published images

Maintainers can run **Actions → Publish portable image archive → Run workflow**
with an existing release version and CPU/GPU target. It pulls the public image,
checks the source-revision label against the release tag, runs container tests,
exports a local-tagged image archive, and attaches checksummed files to that
release. GPU archives are split below GitHub's per-file size limit.

This avoids exporting any maintainer's running container or data volumes. The
workflow uses a repository-scoped token only for release upload; the token is
not passed to the test container or included in the image/archive. Run it only
for an already-published image and reviewed tag. It can replace same-named
archive assets, so do not re-export a published archive casually after users
have downloaded its checksums.

After a successful version-tagged container publication, the workflow also
attempts the GPU archive automatically when a matching release exists. If no
release exists yet, it skips and can be run manually later. The triggered job
checks out only the validated version tag, never an upstream branch/head SHA;
public pull-request code is not used as privileged archive input. Existing
same-named GPU assets may be replaced by a deliberate re-export.
