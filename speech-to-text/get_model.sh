#!/bin/bash
# Скачать GigaAM v4 (int8, 261 МБ) и сверить суммы: bash get_model.sh [папка]
set -e
LIST="$(cd "$(dirname "$0")" && pwd)/models.sha256"
mkdir -p "${1:-models}" && cd "${1:-models}"
HF=${HF:-https://huggingface.co/istupakov}
while read -r sum f; do
  case "$f" in
    gigaam-v4-onnx/*) url=$HF/gigaam-v4-onnx/resolve/8dc5855a691fb7f77081a46bf74c33980647c137/${f#*/} ;;
    gigaam-vad-onnx/*) url=$HF/gigaam-vad-onnx/resolve/17f30d12288ec3d3ab8daa698b8d79d6b5eabfbb/${f#*/} ;;
  esac
  mkdir -p "${f%/*}"
  [ -s "$f" ] || { curl -fL --retry 3 -sS -o "$f.part" "$url" && mv "$f.part" "$f"; }
done < "$LIST"
sha256sum -c "$LIST"
