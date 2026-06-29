#!/bin/bash
CONCEPT="${1:-How does the pH scale work?}"
BASE="http://localhost:8000"
RESP=$(curl -s -X POST "$BASE/videos" -H "Content-Type: application/json" \
  -d "{\"concept\":\"$CONCEPT\"}")
JOB_ID=$(echo $RESP | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")
echo "Job: $JOB_ID"
while true; do
  R=$(curl -s "$BASE/videos/$JOB_ID")
  STATUS=$(echo $R | python3 -c "import sys,json; print(json.load(sys.stdin)['status'])")
  NOTE=$(echo $R | python3 -c "import sys,json; print(json.load(sys.stdin).get('progress_note') or '')")
  echo "  $(date '+%H:%M:%S') | $STATUS | $NOTE"
  if [ "$STATUS" = "completed" ]; then
    curl -s -o "output_${JOB_ID:0:8}.mp4" "$BASE/videos/$JOB_ID/download"
    echo "✅ Saved: output_${JOB_ID:0:8}.mp4"; break
  elif [ "$STATUS" = "failed" ]; then
    echo "❌ $(echo $R | python3 -c "import sys,json; print(json.load(sys.stdin).get('error',''))")"; break
  fi
  sleep 10
done