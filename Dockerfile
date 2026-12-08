FROM debian:bookworm-slim AS whisper
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates cmake g++ git make && rm -rf /var/lib/apt/lists/*
ARG WHISPER_VERSION=v1.7.6
RUN git clone --depth 1 --branch "${WHISPER_VERSION}" https://github.com/ggml-org/whisper.cpp.git /src \
 && cmake -S /src -B /build -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE=OFF -DWHISPER_BUILD_TESTS=OFF \
 && cmake --build /build --target whisper-cli --parallel 2

FROM nvidia/cuda:12.8.1-devel-ubuntu22.04 AS whisper-cuda
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates cmake g++ git make && rm -rf /var/lib/apt/lists/*
ARG WHISPER_VERSION=v1.7.6
ARG CUDA_ARCHITECTURES=75
RUN git clone --depth 1 --branch "${WHISPER_VERSION}" https://github.com/ggml-org/whisper.cpp.git /src \
 && cmake -S /src -B /build -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE=OFF \
    -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES="${CUDA_ARCHITECTURES}" -DWHISPER_BUILD_TESTS=OFF \
 && cmake --build /build --target whisper-cli --parallel 2

FROM nvidia/cuda:12.8.1-runtime-ubuntu22.04 AS cuda-runtime

FROM node:22-bookworm-slim AS cpu
RUN apt-get update && apt-get install -y --no-install-recommends \
    bubblewrap ca-certificates curl ffmpeg fontconfig fonts-dejavu-core fonts-noto-cjk \
    libgomp1 libgl1 libglib2.0-0 python3 python3-venv tesseract-ocr-eng \
 && rm -rf /var/lib/apt/lists/*
ARG CODEX_VERSION=0.172.0
RUN npm install -g "@openai/codex@${CODEX_VERSION}" && npm cache clean --force
COPY --from=whisper /build/bin/whisper-cli /usr/local/bin/whisper-cli
COPY --from=whisper /build/bin/whisper-cli /usr/local/bin/whisper-cpu-cli
WORKDIR /app
COPY requirements.txt requirements-web.txt ./
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r requirements-web.txt
ENV PATH="/opt/venv/bin:${PATH}" PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-jpn \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --home-dir /home/anime --uid 10001 anime \
 && mkdir -p /state /models /home/anime/.codex /media \
 && chown anime:anime /state /models /home/anime/.codex /home/anime
ARG APP_VERSION=0.1.1
ARG VCS_REF=unknown
LABEL org.opencontainers.image.title="Anime Study" \
      org.opencontainers.image.description="Learn Japanese from subtitled anime and local video" \
      org.opencontainers.image.source="https://github.com/thethereza/anime-study" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${VCS_REF}"
COPY . ./
COPY --from=whisper /src/LICENSE /usr/share/licenses/whisper.cpp/LICENSE
RUN chmod 755 /app/whisper-auto.py /app/whisper-gpu.py
USER anime
EXPOSE 8080
ENTRYPOINT ["/bin/sh", "/app/docker-entrypoint.sh"]
CMD ["python", "web.py"]


FROM cpu AS gpu
USER root
COPY --from=whisper-cuda /build/bin/whisper-cli /usr/local/bin/whisper-cli
COPY --from=cuda-runtime /usr/local/cuda/targets/x86_64-linux/lib/ /usr/local/cuda/lib64/
COPY --from=cuda-runtime /NGC-DL-CONTAINER-LICENSE /usr/share/licenses/nvidia/NGC-DL-CONTAINER-LICENSE
ENV LD_LIBRARY_PATH="/usr/local/cuda/lib64:/usr/local/nvidia/lib:/usr/local/nvidia/lib64" \
    NVIDIA_VISIBLE_DEVICES=all NVIDIA_DRIVER_CAPABILITIES=compute,utility,video \
    WHISPER_CUDA_CLI=/usr/local/bin/whisper-cli \
    ANIME_VIDEO_ENCODER=auto
USER anime
