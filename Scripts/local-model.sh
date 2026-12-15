#!/bin/bash
# Optional, interactive only. This experiment owns neither the app nor its ASR environment.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
root="$HOME/Library/Application Support/FlowType/local-model"
python="$root/venv/bin/python"
[[ "$(uname -m)" == arm64 && "$(uname -s)" == Darwin ]] || { echo "Apple Silicon macOS required" >&2; exit 1; }
export HF_HOME="$root/hf" HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_IMPLICIT_TOKEN=1
export TOKENIZERS_PARALLELISM=false
case "${1:-}" in
    setup)
        mkdir -p "$root"
        if [[ ! -x "$python" ]]; then uv venv --python 3.12 "$root/venv"; fi
        uv pip sync --python "$python" Scripts/local-model.lock
        ;;
    bench|serve|probe|test)
        [[ -x "$python" ]] || { echo "First run bash Scripts/local-model.sh setup" >&2; exit 1; }
        export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
        if [[ $1 == test ]]; then exec "$python" -I -B Tests/test_local_model.py; fi
        ;;
    *)
        echo "Usage: bash Scripts/local-model.sh setup|bench|serve|probe|test [--size 0.6B|1.7B|4B] [--rounds N] [--baseline]" >&2
        exit 2
        ;;
esac
exec "$python" -I -B Scripts/local_model.py "$@"
