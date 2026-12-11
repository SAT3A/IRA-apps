#!/usr/bin/env bash
# Usage: ./run.sh [start|stop|restart|status|logs]
set -euo pipefail

cd "$(dirname "$0")"

HOST="127.0.0.1"
PORT="8000"
PID_FILE=".run.pid"
LOG_FILE="run.log"

is_running() {
  [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null
}

start() {
  if is_running; then
    echo "Already running (pid $(cat "$PID_FILE"))"
    return 0
  fi
  if [[ ! -x .venv/bin/python ]]; then
    echo "Error: .venv/bin/python not found. Create the venv first." >&2
    exit 1
  fi
  nohup setsid .venv/bin/python -m uvicorn app.main:app \
    --host "$HOST" --port "$PORT" --reload \
    >>"$LOG_FILE" 2>&1 &
  echo $! >"$PID_FILE"
  sleep 1
  if is_running; then
    echo "Started (pid $(cat "$PID_FILE")) on http://$HOST:$PORT, log: $LOG_FILE"
  else
    rm -f "$PID_FILE"
    echo "Failed to start, see $LOG_FILE" >&2
    exit 1
  fi
}

stop() {
  if ! is_running; then
    echo "Not running"
    rm -f "$PID_FILE"
    return 0
  fi
  pid="$(cat "$PID_FILE")"
  # setsid makes the pid a process group leader; kill the whole group (reloader + worker)
  kill -- "-$pid" 2>/dev/null || kill "$pid"
  rm -f "$PID_FILE"
  echo "Stopped"
}

case "${1:-start}" in
  start)   start ;;
  stop)    stop ;;
  restart) stop; start ;;
  status)  if is_running; then echo "Running (pid $(cat "$PID_FILE"))"; else echo "Not running"; fi ;;
  logs)    tail -f "$LOG_FILE" ;;
  *) echo "Usage: $0 [start|stop|restart|status|logs]" >&2; exit 1 ;;
esac
