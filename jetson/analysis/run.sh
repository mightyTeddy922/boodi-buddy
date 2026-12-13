#!/usr/bin/env bash
# From any working directory. Only explicit benchmark commands use the board.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
if [[ -z ${BOODI_TEAM:-} && -f ../../llm/runtime.py ]]; then
    export BOODI_TEAM="$(cd ../.. && pwd)"
fi
export PYTHONDONTWRITEBYTECODE=1
export BOODI_TEAM="${BOODI_TEAM:-$PWD/../boodi-buddy-team}"
cmd=${1:-summary}
if (($#)); then shift; fi
case "$cmd" in
  bottleneck) python3 scripts/bottleneck.py "$@"; exec python3 scripts/plot_bottleneck.py "$@" ;;
  summary) python3 scripts/verify.py; python3 summarize.py; python3 scripts/history.py; python3 scripts/compare.py; python3 scripts/first.py; python3 scripts/figures.py ;;
  models|exp04|exp04_plot|compare|evaluate|resources|trace|roofline|history|audit|verify|final|package)
    name=$cmd
    if [[ $cmd == resources ]]; then name=common; fi
    exec python3 "scripts/$name.py" "$@" ;;
  selection)
    python3 scripts/verify.py
    for entry in models/{functiongemma270m,qwen3_0.6b_exp01,qwen3_0.6b_exp03}-{Q4_K_M,Q8_0}.gguf; do
      [[ -f $entry ]] || { echo "모델 준비 필요 $entry"; exit 1; }
    done
    python3 scripts/models.py
    for entry in models/{functiongemma270m,qwen3_0.6b_exp01,qwen3_0.6b_exp03}-{Q4_K_M,Q8_0}.gguf; do
      profile=exp01
      if [[ $entry == *exp03* ]]; then profile=exp03; fi
      python3 scripts/evaluate.py --file "$entry" --profile "$profile" --label "$(basename "$entry" .gguf)" --protocol notebook --task function "$@"
    done
    python3 scripts/compare.py; python3 scripts/first.py ;;
  first-test) python3 scripts/verify.py; python3 scripts/evaluate.py --protocol notebook --task function --stage ft1 --profile exp03 --split test --file models/qwen3_0.6b_exp03-Q8_0.gguf --label exp03-q8-first-test "$@"; python3 scripts/compare.py; python3 scripts/first.py ;;
  vision-compare) exec python3 scripts/vision_compare.py "$@" ;;
  vision-game) exec "$BOODI_TEAM/.venv/bin/python" scripts/vision_game.py "$@" ;;
  vision-install) exec python3 scripts/vision_install.py "$@" ;;
  vision-build) exec "$BOODI_TEAM/.venv/bin/python" scripts/vision_build.py "$@" ;;
  yolo) exec "$BOODI_TEAM/.venv/bin/python" scripts/yolo.py "$@" ;;
  test) exec python3 -m unittest discover -s tests -v ;;
  *) echo 'summary | bottleneck | verify | models | selection | first-test | exp04 | exp04_plot | evaluate | compare | resources | history | vision-install | vision-game | vision-compare | vision-build | yolo | audit | trace | roofline | final | package | test'; exit 2 ;;
esac
