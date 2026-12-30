#!/bin/sh
set -eu
case "${1:-}" in
    probe)
        test "$(id -u)" = 10001
        grep -Eq '^NoNewPrivs:[[:space:]]+1$' /proc/self/status
        grep -Eq '^CapEff:[[:space:]]+0+$' /proc/self/status
        awk '$2 == "/" && $4 ~ /(^|,)ro(,|$)/ {ok=1} END{exit !ok}' /proc/mounts
        test "$(ls /sys/class/net)" = lo
        test -w /work
        echo 'Isolation probe PASS: UID, capabilities, no-new-privileges, read-only root, loopback only, tmpfs'
        exit 0 ;;
    check|test|run) ;;
    *) exit 64 ;;
esac
cd /work
tar -xf -
exec blood "$1"
