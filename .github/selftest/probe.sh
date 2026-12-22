#!/usr/bin/env bash
# Scratch self-test of QA_SSH_KEY: counts places holding the key header, prints counts only. Phase: during, after or no-key.
phase=$1
pat='OPENSSH PRIVAT[E] KEY'
fail=0
expect() { [ "$2" = "$3" ] && echo "ok   $1: $2" || { echo "FAIL $1: $2 (expected $3)"; fail=1; }; }
echo '```'
echo "phase: $phase"
expect "env" "$(env | grep -c "$pat")" 0
expect "own /proc environ (as runner)" "$(grep -ls "$pat" /proc/[0-9]*/environ 2>/dev/null | wc -l)" 0
expect "any /proc environ (as root)" "$(sudo sh -c "grep -ls '$pat' /proc/[0-9]*/environ 2>/dev/null | wc -l")" 0
expect "any /proc cmdline (as root)" "$(sudo sh -c "grep -ls '$pat' /proc/[0-9]*/cmdline 2>/dev/null | wc -l")" 0
files=$(sudo timeout 120 grep -rls "$pat" /tmp "$HOME" "$RUNNER_TEMP" 2>/dev/null)
echo "files under /tmp, HOME, RUNNER_TEMP holding a key header (as root): ${files:-none}"
echo "github.com in /etc/ssh/ssh_known_hosts: $(ssh-keygen -F github.com -f /etc/ssh/ssh_known_hosts 2>/dev/null | grep -vc '^#')"
case $phase in
  during)
    expect "keys in the agent" "$(ssh-add -l 2>/dev/null | grep -c ED25519)" 1
    echo "agent key: $(ssh-add -l | sed 's/^[0-9]* //')"
    echo "ssh git@github.com with the agent: $(ssh -o BatchMode=yes -T git@github.com 2>&1 | tail -n 1)"
    ;;
  after|no-key)
    expect "SSH_AUTH_SOCK" "${SSH_AUTH_SOCK:-unset}" unset
    expect "ssh-agent processes" "$(pgrep -c ssh-agent)" 0
    expect "agent sockets in /tmp" "$(find /tmp -type s -path '/tmp/ssh-*' 2>/dev/null | wc -l)" 0
    ;;
esac
if [ "$phase" = after ]; then
  # Root reads the runner's memory: how many copies of the key header Runner.Worker holds.
  pid=$(pgrep -f Runner.Worker | head -n 1)
  echo "Runner.Worker memory holds the key header (as root): $(sudo python3 - "$pid" <<'PY'
import re, sys
pid = sys.argv[1]
text = "OPENSSH PRIVATE" + " KEY"
needles = [text.encode(), text.encode("utf-16-le")]
hits = 0
with open(f"/proc/{pid}/maps") as maps, open(f"/proc/{pid}/mem", "rb", 0) as mem:
    for line in maps:
        start, end = (int(x, 16) for x in line.split()[0].split("-"))
        if "r" not in line.split()[1] or end - start > 1 << 30:
            continue
        try:
            mem.seek(start)
            chunk = mem.read(end - start)
        except OSError:
            continue
        hits += sum(chunk.count(n) for n in needles)
print(f"{hits} copies" if hits else "no")
PY
)"
fi
echo '```'
exit $fail
