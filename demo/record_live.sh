#!/usr/bin/env bash
# Record two real runs on screen, live, for the demo video.
#
# The run takes longer than it looks: the model call plus settlement is 10-20s.
# Earlier attempts cleared the screen mid-run, so this waits for the audit trace
# to appear rather than guessing with sleep.
set -u
cd ~/Projects/sluice
source .venv/bin/activate
mkdir -p demo/out/live
rm -f demo/out/live/*.mov

make clean >/dev/null 2>&1

osascript <<'AS' >/dev/null 2>&1
tell application "Terminal"
  activate
  set w to window 1
  set bounds of w to {0, 34, 1716, 1051}
  set font size of w to 26
  set font name of w to "Menlo"
  set number of columns of w to 100
  set number of rows of w to 30
  do script "clear" in w
end tell
AS
sleep 2

run_and_wait () {           # $1 = item file, $2 = seconds to hold the result on screen
  local before after
  before=$(ls audit/run-*.jsonl 2>/dev/null | wc -l | tr -d ' ')
  # do script starts a fresh shell, so the venv has to be sourced in the command
  osascript -e "tell application \"Terminal\" to do script \"cd ~/Projects/sluice && source .venv/bin/activate && python -m sluice.run --item inbox/clean/$1\" in window 1" >/dev/null 2>&1
  for _ in $(seq 1 35); do                 # the run takes 10-20s; wait for its trace
    sleep 1
    after=$(ls audit/run-*.jsonl 2>/dev/null | wc -l | tr -d ' ')
    [ "$after" -gt "$before" ] && break
  done
  sleep "$2"                                # hold the result in frame
  echo "    run $1 done ($((after - before)) new trace)"
}

echo "recording to demo/out/live/run-live.mov"
screencapture -v -V75 -x demo/out/live/run-live.mov &
REC=$!
sleep 5                                     # recorder warm-up + a beat on the prompt

run_and_wait 01-ashcombe-water.eml 4
osascript -e 'tell application "Terminal" to do script "clear" in window 1' >/dev/null 2>&1
sleep 2
run_and_wait 05-tarnside-council.eml 6

wait $REC 2>/dev/null
echo "  -> $(ls -la demo/out/live/run-live.mov 2>/dev/null | awk '{print $5, $9}')"