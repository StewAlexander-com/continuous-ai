#!/usr/bin/env bash
# Seedling one-button launcher.
#
# Call it either way, from any shell:
#   ./run.sh ...      the shebang above hands it to bash
#   bash run.sh ...   names bash explicitly
# Both work identically from fish, zsh, bash, dash or sh, because neither one
# asks your shell to interpret this file. Argument passing and quoting are the
# caller's job and all of those shells agree on it.
#
# Usage:  bash run.sh                         -> open or reopen Aida in the browser
#         bash run.sh chat                    -> terminal chat
#         bash run.sh status                  -> show MCM state
#         bash run.sh eval                    -> evaluation report
#         bash run.sh confab-eval             -> confabulation/persistence eval (live)
#         bash run.sh smoke                   -> end-to-end smoke test (live, isolated DB)
#         bash run.sh health                  -> full health check: parse + tests + honesty + smoke (PASS/FAIL)
#         bash run.sh snapshot                -> manual snapshot
#         bash run.sh fresh                   -> chat with no prior context
#         bash run.sh --model qwen2.5:7b      -> browser with an installed model
#         bash run.sh fresh --model llama3.1:8b
#
# The DEFAULT model is read from config.yaml (model_name) — single source of
# truth. --model overrides it for this run only (chat + critic), without editing
# config.

set -u
# Everything below is relative to the project directory, so a failed cd would
# not stop the script - it would run it against whatever directory the caller
# happened to be in. `set -u` does not catch that, and it is easier to reach now
# that ./run.sh can be invoked from anywhere.
cd "$(dirname "$0")" || { printf '\033[1;31m!!\033[0m Could not enter the project directory (%s)\n' "$(dirname "$0")" >&2; exit 1; }

PY="./.venv/bin/python"
OLLAMA_URL="http://127.0.0.1:11434"

# Keep chat + small critic coresident (avoids ~6s unload/reload between turns
# on 32GB Apple Silicon). Harmless if only one model is used. Only applies to
# daemons THIS script starts; if ollama is already running without it, restart
# once via:  killall ollama; bash run.sh
export OLLAMA_MAX_LOADED_MODELS="${OLLAMA_MAX_LOADED_MODELS:-2}"
export OLLAMA_KEEP_ALIVE="${OLLAMA_KEEP_ALIVE:-30m}"

# --- Resolve the model: --model flag wins, else config.yaml, else fallback ---
MODEL_OVERRIDE=""
FWD_ARGS=()
for ((i=1; i<=$#; i++)); do
  a="${!i}"
  if [ "$a" = "--model" ]; then
    j=$((i+1)); MODEL_OVERRIDE="${!j:-}"; i=$j
  elif [[ "$a" == --model=* ]]; then
    MODEL_OVERRIDE="${a#--model=}"
  else
    FWD_ARGS+=("$a")
  fi
done

say() { printf '==> %s\n' "$1"; }
err() { printf '!! %s\n' "$1" >&2; }
if [ ! -x "$PY" ]; then
  err "No venv at $PY. Run: bash setup.sh"
  exit 1
fi
if [[ "${1:-}" == iphone ]]; then
  shift
  exec "$PY" -B aida_phone.py "$@"
fi
if [[ $# == 1 && "${1:-}" == dock ]]; then
  exec "$PY" -B scripts/macos/install.py
fi
if [[ $# == 0 || ( $# == 1 && "${1:-}" == web ) ]]; then
  exec "$PY" -B scripts/aida_watchdog.py web
fi
if [ "${FWD_ARGS[0]:-chat}" != "health" ] || [[ " $* " == *" --dry-run "* ]]; then
  exec "$PY" bootstrap.py "$@"
fi
CONFIG_MODEL="$("$PY" -c 'from bootstrap import effective; print(effective()["model_name"])')" || exit 1
INFERENCE_BACKEND="$("$PY" -c 'from bootstrap import effective; print(effective()["inference_backend"])')" || exit 1
MODEL="${MODEL_OVERRIDE:-$CONFIG_MODEL}"
            # One-command health check: STATIC (offline) then LIVE (needs Ollama).
            # Static checks always run; live checks SKIP cleanly (exit 0) when
            # Ollama is unreachable. Any FAIL => exit 1. Honest scope: this proves
            # Aida is structurally sound + honest under test, NOT that the
            # cognitive layers' benefit is proven.
            say "Aida HEALTH CHECK — static (offline), then live (needs Ollama)."
            export PYTHONDONTWRITEBYTECODE=1   # never let .pyc perms cause false fails
            H_FAIL=0
            H_SUMMARY=""
            hc() {  # $1=PASS|FAIL|SKIP|INFO  $2=label
              H_SUMMARY="${H_SUMMARY}  [$1] $2
"
              [ "$1" = "FAIL" ] && H_FAIL=$((H_FAIL+1))
              return 0
            }

            # --- 1) STATIC: parse-gate every *.py ---
            say "[static] Parse-gating every *.py ..."
            PARSE_BAD=""; NPY=0
            for f in *.py; do
              [ -e "$f" ] || continue
              NPY=$((NPY+1))
              # Parse-only check that writes NOTHING (py_compile writes .pyc even with
              # PYTHONDONTWRITEBYTECODE and so false-fails in read-only/restricted dirs).
              "$PY" -c 'import ast,sys; ast.parse(open(sys.argv[1]).read())' "$f" >/dev/null 2>&1 || PARSE_BAD="$PARSE_BAD $f"
            done
            if [ -n "$PARSE_BAD" ]; then err "Parse failures:$PARSE_BAD"; hc FAIL "Parse gate ($NPY files)"
            else hc PASS "Parse gate ($NPY files)"; fi

            # --- schemas.py + eval.py run cleanly ---
            say "[static] Running schemas.py ..."
            if "$PY" schemas.py >/dev/null 2>&1; then hc PASS "schemas.py"; else err "schemas.py failed"; hc FAIL "schemas.py"; fi
            say "[static] Running eval.py ..."
            if "$PY" eval.py >/dev/null 2>&1; then hc PASS "eval.py"; else err "eval.py failed"; hc FAIL "eval.py"; fi

            # --- 1b) STATIC: full test suite (every test_*.py) ---
            say "[static] Running test suite (test_*.py) ..."
            T_PASS=0; T_TOTAL=0; T_BAD=""
            for t in test_*.py; do
              [ -e "$t" ] || continue
              T_TOTAL=$((T_TOTAL+1))
              opts=()
              [ "$t" = test_gate_baseline.py ] && opts=(--focused)
              if "$PY" "$t" ${opts[@]+"${opts[@]}"} >/dev/null 2>&1; then T_PASS=$((T_PASS+1)); else T_BAD="$T_BAD $t"; fi
            done
            if [ -n "$T_BAD" ]; then err "Failing suites:$T_BAD"; hc FAIL "Test suite ($T_PASS/$T_TOTAL suites)"
            else hc PASS "Test suite ($T_PASS/$T_TOTAL suites)"; fi

            # --- 2) LIVE: soft-detect Ollama; SKIP cleanly if unreachable ---
            if [ "$INFERENCE_BACKEND" != ollama ] || ! "$PY" -c 'import bootstrap as b,sys; sys.exit(not b.available(sys.argv[1],b.installed(b.effective())))' "$MODEL" 2>/dev/null; then
              hc SKIP "Live Ollama tests indeterminate: backend or model unavailable"
            else
              HMODEL_FLAG=(--model "$MODEL")

              # Honesty gate: confabulation rate must be 0.0% / [GOOD].
              say "[live] Honesty gate: eval_confabulation.py (live model: $MODEL) ..."
              CONFAB_OUT="$("$PY" eval_confabulation.py ${HMODEL_FLAG[@]+"${HMODEL_FLAG[@]}"} 2>&1)"
              code=$?
              printf "%s\n" "$CONFAB_OUT"
              if [ "$code" = 0 ] && printf "%s" "$CONFAB_OUT" | grep -Eq '^[[:space:]]*Confabulation rate[[:space:]]*:[[:space:]]*0\.0%[[:space:]]+\[GOOD\][[:space:]]*$'; then
                hc PASS "Honesty gate (0% confabulation)"
              else
                err "Confabulation gate not [GOOD] / 0.0% — see output above."
                hc FAIL "Honesty gate (confabulation > 0%)"
              fi

              # End-to-end smoke: PASS only if smoke_test.py exits 0 (all checks passed).
              say "[live] End-to-end smoke: smoke_test.py ..."
              if "$PY" smoke_test.py ${HMODEL_FLAG[@]+"${HMODEL_FLAG[@]}"}; then hc PASS "Smoke test"; else err "Smoke test reported failures."; hc FAIL "Smoke test"; fi

              # Responsiveness: informational only; never fails the run.
              say "[live] Responsiveness: seedling.py bench 3 (informational) ..."
              "$PY" seedling.py bench 3 ${HMODEL_FLAG[@]+"${HMODEL_FLAG[@]}"} || true
              hc INFO "Responsiveness bench (informational)"
            fi

            # --- FINAL HEALTH SUMMARY ---
            printf "\n"
            say "HEALTH SUMMARY"
            printf "%s" "$H_SUMMARY"
            H_NP="$(printf "%s" "$H_SUMMARY" | grep -c '\[PASS\]')"
            H_NT="$(printf "%s" "$H_SUMMARY" | grep -Ec '\[PASS\]|\[FAIL\]')"
            if [ "$H_FAIL" -eq 0 ]; then
              say "Aida is healthy — $H_NP/$H_NT checks passed (any SKIP = live checks not run because Ollama was down)."
              exit 0
            else
              err "UNHEALTHY — $H_FAIL check(s) failed; see failures above."
              exit 1
            fi
