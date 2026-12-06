#!/bin/sh
set -eu

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$script_dir"

python_command=${PYTHON:-python3}
firefox_command=${FIREFOX_BIN:-firefox}
port=${REC_TRACING_PORT:-8000}
url="http://127.0.0.1:${port}"
config_dir=${XDG_CONFIG_HOME:-"${HOME:?HOME must be set}/.config"}
python_path=
firefox_path=
profile_dir=${REC_TRACING_FIREFOX_PROFILE_DIR:-"$config_dir/rec-tracing/firefox-profile"}
server_pid=
firefox_pid=

cleanup_process() {
  process_id=$1
  if [ -n "$process_id" ] && kill -0 "$process_id" 2>/dev/null; then
    kill "$process_id" 2>/dev/null || true
    wait "$process_id" 2>/dev/null || true
  fi
}

cleanup() {
  exit_status=$?
  trap - EXIT INT TERM
  cleanup_process "$firefox_pid"
  cleanup_process "$server_pid"
  exit "$exit_status"
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if ! command -v "$python_command" >/dev/null 2>&1; then
  printf 'Python executable not found: %s\n' "$python_command" >&2
  exit 1
fi

if ! command -v "$firefox_command" >/dev/null 2>&1; then
  printf 'Firefox executable not found: %s\n' "$firefox_command" >&2
  exit 1
fi
firefox_path=$(command -v "$firefox_command")

if [ ! -x "$script_dir/.venv/bin/python" ]; then
  printf 'Creating local Python environment...\n'
  "$python_command" -m venv "$script_dir/.venv"
fi
python_path="$script_dir/.venv/bin/python"

if ! "$python_path" -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
  printf 'Python 3.10 or newer is required.\n' >&2
  exit 1
fi

if ! "$python_path" -m pip --version >/dev/null 2>&1; then
  "$python_path" -m ensurepip --upgrade
fi

printf 'Installing local application dependencies...\n'
"$python_path" -m pip install -e "$script_dir"

mkdir -p "$profile_dir"

printf 'Starting Requirement Tracing at %s\n' "$url"
"$python_path" -m uvicorn rec_tracing.main:app --host 127.0.0.1 --port "$port" &
server_pid=$!

attempt=0
while ! curl --fail --silent "$url/" >/dev/null 2>&1; do
  if ! kill -0 "$server_pid" 2>/dev/null; then
    printf 'The web server stopped before it became ready.\n' >&2
    exit 1
  fi
  attempt=$((attempt + 1))
  if [ "$attempt" -ge 120 ]; then
    printf 'Timed out waiting for the web server at %s.\n' "$url" >&2
    exit 1
  fi
  sleep 0.25
done

printf 'Opening Firefox with its dedicated profile at %s. Close that Firefox window to stop the app.\n' "$profile_dir"
if [ "${REC_TRACING_HEADLESS:-0}" = "1" ]; then
  "$firefox_path" --headless --no-remote --new-instance \
    --profile "$profile_dir" "$url" &
else
  "$firefox_path" --no-remote --new-instance \
    --profile "$profile_dir" "$url" &
fi
firefox_pid=$!

if wait "$firefox_pid"; then
  firefox_status=0
else
  firefox_status=$?
fi
firefox_pid=
exit "$firefox_status"
