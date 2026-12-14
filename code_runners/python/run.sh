#!/bin/bash
cd "$WORKSPACE" || exit 1

# Cap runaway output and, with a dedicated uid, fork bombs.
ulimit -f 20480
[ -n "$DEDICATED_UID" ] && ulimit -u 256

echo runtime_error > status.txt

START=$(date +%s%3N)
timeout -k 1s 2s python3 main.py < input.txt > output.txt 2> error.txt
EXIT_CODE=$?
END=$(date +%s%3N)
echo $((END - START)) > time.txt

if [ $EXIT_CODE -eq 124 ]; then
    echo time_limit > status.txt
    echo TIME_LIMIT_EXCEEDED > error.txt
elif [ $EXIT_CODE -eq 0 ]; then
    echo ok > status.txt
elif [ ! -s error.txt ]; then
    echo "Process exited with code $EXIT_CODE" > error.txt
fi
