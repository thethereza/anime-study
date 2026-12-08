# Third-party notices and demo provenance

The MIT license in `LICENSE` covers original Anime Study application code,
documentation and original showcase artwork. It does not relicense third-party
software, models, fonts, or source videos.

## Bundled regression fixture

`demo/input-ja.mp4` and `demo/input-en.mp4` contain an 11-second picture excerpt
(beginning at 06:27) from **Momotarō's Sea Eagles** (1943), directed by Mitsuyo Seo.
The source was the Wikimedia Commons 240p transcode:

https://commons.wikimedia.org/wiki/File:Momotar%C5%8D%27s_Sea_Eagles.webm

Commons identifies the film as public domain in Japan and the United States.
The original soundtrack is absent. Original practice dialogue was synthesized
using pyopenjtalk-plus; Japanese/English burned-in captions and reviewed
annotations were added for testing. The dialogue is not a translation of the
historical scene. These deliberately controlled clips are regression fixtures,
not evidence of natural full-episode recognition accuracy. `demo/make_fixture.py`
recreates them from a separately obtained source and optional synthesis tools.

## Documentation images

`docs/images/output-expanded.png` is a user-supplied screenshot of expanded
study output. The underlying anime artwork and original subtitle are third-party
material and remain the property of their respective rights holders; the MIT
license does not cover them. The image illustrates the study layout, not a
claim of verified transcription or translation accuracy.

`docs/images/ui-library.png` and preview images show the actual app with a demo-
only library. They contain no private media names, account details or job data.
`docs/images/source-scene.png` is original procedural artwork.
`tools/make_showcase.py` generates an alternative output illustration from that
artwork and original practice dialogue; it does not reproduce the supplied
screenshot.

## Main dependencies

Consult the versions and license files inside each dependency/distribution.

| Component | Purpose | Upstream |
| --- | --- | --- |
| FFmpeg | Decode, audio extraction and encode | https://ffmpeg.org/legal.html |
| whisper.cpp and Whisper models | Japanese speech recognition | https://github.com/ggml-org/whisper.cpp · https://github.com/openai/whisper |
| OpenAI Codex CLI | Subscription-backed annotation adapter | https://github.com/openai/codex |
| Tesseract | Subtitle recognition | https://github.com/tesseract-ocr/tesseract |
| RapidOCR / ONNX Runtime | Text-region detection | https://github.com/RapidAI/RapidOCR · https://github.com/microsoft/onnxruntime |
| Pillow | Study layout and raster rendering | https://python-pillow.github.io/ |
| Flask, Waitress, psutil | Web UI and process metrics | https://palletsprojects.com/ · https://github.com/Pylons/waitress · https://github.com/giampaolo/psutil |
| DejaVu and Noto fonts | Latin and Japanese glyphs | https://dejavu-fonts.github.io/ · https://notofonts.github.io/ |
| NVIDIA CUDA | Optional GPU runtime | https://docs.nvidia.com/cuda/eula/ |
| pyopenjtalk-plus | Optional fixture speech synthesis | https://github.com/tsukumijima/pyopenjtalk-plus |

The CUDA container carries NVIDIA's runtime and its applicable terms. Distribution
of FFmpeg builds and other dependencies must retain their required notices.
Provider services, subscriptions and APIs have their own terms. No affiliation
with OpenAI, Anthropic, NVIDIA, anime publishers or subtitle groups is claimed.
