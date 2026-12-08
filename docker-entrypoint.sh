#!/bin/sh
set -eu
umask 077
export WHISPER_MODEL="${WHISPER_MODEL:-/models/ggml-large-v3-turbo-q5_0.bin}"
if [ ! -s "$WHISPER_MODEL" ]; then
    temp=$(mktemp /models/model.XXXXXX)
    trap 'rm -f "$temp"' EXIT
    echo "Downloading Whisper Large v3 Turbo Q5_0 to the persistent model cache."
    curl -fsSL --retry 3 --connect-timeout 15 --max-time 900 \
        'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin?download=true' -o "$temp"
    echo "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2  $temp" | sha256sum -c -
    mv "$temp" "$WHISPER_MODEL"
    trap - EXIT
fi
exec "$@"
