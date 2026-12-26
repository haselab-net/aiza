#!/bin/sh
# End-to-end check of the Docker demo: build the image, start it on a free
# loopback port, log in as the demo user, start a shell session, type into
# it and read the screen back; make a branch in the work tree; set up the
# 新着まとめ; then start Claude (its login first, then its chat). Removes the container afterwards (the image stays).
#   docker/test.sh                # from the repository root
#   WITH_CLAUDE=0 docker/test.sh  # without Claude Code in the image (faster)
set -eu
cd "$(dirname "$0")/.."
img=aiza-demo:test
name=aiza-demo-test-$$
with_claude=${WITH_CLAUDE:-1}
fail() { echo "FAIL: $*" >&2; docker logs "$name" 2>&1 | tail -20 >&2; exit 1; }
cleanup() { docker rm -f "$name" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker build -q --build-arg WITH_CLAUDE="$with_claude" -f docker/Dockerfile -t "$img" . >/dev/null
docker run -d --name "$name" -p 127.0.0.1::8878 "$img" >/dev/null
port=$(docker port "$name" 8878/tcp | sed -n 's/^127\.0\.0\.1://p' | head -1)
base="http://127.0.0.1:$port/agents"
i=0
until curl -fs -m 2 -o /dev/null "$base/"; do
  i=$((i + 1)); [ $i -gt 50 ] && fail "gateway did not answer"; sleep 0.2
done

page=$(curl -fs -m 5 "$base/")
echo "$page" | grep -q 'demo-login' || fail "logged-out page has no demo login"

cookie=$(curl -s -m 5 -D - -o /dev/null "$base/demo-login" | tr -d '\r' \
         | sed -n 's/^[Ss]et-[Cc]ookie: \(__Host-aiza_session=[^;]*\).*/\1/p')
[ -n "$cookie" ] || fail "demo-login gave no session cookie"
api() { curl -fs -m 30 -H "Cookie: $cookie" -H 'Content-Type: application/json' "$@"; }
json() { python3 -c "import json,sys; print(json.load(sys.stdin)$1)"; }

[ "$(api "$base/api/me" | json '["username"]')" = demo ] || fail "/api/me is not the demo user"

sid=$(api -d '{"preset":"shell","label":"e2e"}' "$base/api/sessions" | json '["id"]')
api -d '{"text":"echo e2e-$((6*7)) $(id -un)"}' "$base/api/sessions/$sid/messages" >/dev/null
i=0
until api "$base/api/sessions/$sid/screen" | json '["text"]' | grep -q 'e2e-42 demo'; do
  i=$((i + 1)); [ $i -gt 50 ] && fail "the shell did not echo back"; sleep 0.2
done
[ "$(api "$base/api/sessions" | json '["sessions"].__len__()')" = 1 ] || fail "session list"
echo "ok: login, shell session, input and screen"

# The work tree (docker/start-tree-store): a branch made is there
api -d '{"op":"add","title":"e2e-branch"}' "$base/api/tree" >/dev/null || fail "making a branch in the work tree"
api "$base/api/tree" | grep -q 'e2e-branch' || fail "the work tree does not have the branch"
echo "ok: the work tree"

# The 新着まとめ (the Email box being this container, docker/README.md): the setup page
# at /email/, its steps (one's own OAuth client among them), Google's login coming
# back to this gateway's /gdrive, and the digest's own page once it is turned on.
root="http://127.0.0.1:$port"
curl -fs -m 10 -H "Cookie: $cookie" "$root/email/" | grep -q 'digest-setup.js' || fail "/email/ is not the setup page"
setup() { api -d "$1" "$base/api/digest/setup"; }
setup '{"action":"init","name":"e2e","sources":["gmail","calendar"]}' | json '["steps"]' | grep -q "'client'" || fail "no OAuth client step"
setup '{"action":"client","json":"{\"installed\":{\"client_id\":\"1-e2e.apps.googleusercontent.com\",\"client_secret\":\"x\"}}"}' >/dev/null || fail "client"
url=$(setup '{"action":"login","which":"gmail"}' | json '["url"]')
echo "$url" | grep -q 'redirect_uri=http%3A%2F%2Flocalhost%3A8878%2Fgdrive' || fail "login does not come back to /gdrive"
curl -fs -m 10 "$root/gdrive?error=access_denied" | grep -q access_denied || fail "/gdrive did not reach the login"
api -X POST -d '{}' "$base/api/digest/on" >/dev/null || fail "turning the digest on"
[ "$(api "$base/api/tasks/digest" | json '["running"]')" = True ] || fail "the digest is not running"
curl -fs -m 10 -H "Cookie: $cookie" "$root/email/" | grep -q '<title>新着まとめ</title>' || fail "/email/ is not the digest's page"
curl -fs -m 10 -H "Cookie: $cookie" "$root/email/" | grep -q 'digest-setup.js' && fail "/email/ still the setup page"
curl -fs -m 10 -D - -o /dev/null -H "Cookie: $cookie" "$root/email/" | grep -qi '^content-security-policy:' || fail "the digest's page has no CSP"
echo "ok: 新着まとめ: setup, OAuth client, Google login via /gdrive, the digest's page"

# The page itself, in a browser (when one is here): log in as the demo user, the list draws
# the shell session made above, and the 新着 tab opens on its setup.
chrome=$(command -v google-chrome || command -v chromium || true)
if [ -n "$chrome" ]; then
  prof=$(mktemp -d)
  dom=$("$chrome" --headless=new --no-sandbox --disable-gpu --user-data-dir="$prof" --virtual-time-budget=8000 \
        --dump-dom "http://localhost:$port/agents/demo-login" 2>/dev/null)
  echo "$dom" | grep -q 'e2e' || { rm -rf "$prof"; fail "the page in a browser does not list the session"; }
  dom=$("$chrome" --headless=new --no-sandbox --disable-gpu --user-data-dir="$prof" --virtual-time-budget=8000 \
        --dump-dom "http://localhost:$port/inbox" 2>/dev/null)
  rm -rf "$prof"
  echo "$dom" | grep -q 'email-overlay' || fail "the 新着 tab is not on the page"
  echo "ok: the page in a browser: logged in, the session listed, the 新着 tab"
fi

if [ "$with_claude" = 1 ]; then
  # Not logged in yet: 「Claude」 opens the login's own session instead, waiting for its code. What it prints goes
  # to the browser that asked for it only, so here: it runs, and goes on running.
  login=$(api -d '{"preset":"claude-tui","label":"cc"}' "$base/api/sessions") || fail "starting Claude"
  [ "$(echo "$login" | json '.get("login_first")')" = claude ] || fail "Claude without a login did not open the login: $login"
  asking() { docker exec -u demo "$name" pgrep -f '^[^ ]*claude auth login' >/dev/null; }
  i=0
  until asking; do i=$((i + 1)); [ $i -gt 50 ] && fail "the Claude login does not run"; sleep 0.3; done
  sleep 3; asking || fail "the Claude login ended by itself"
  echo "ok: Claude without a login: the login's session"
  # Logged in, it is a chat without a screen (`claude -p`, aiza-backend _new_chat_preset). An empty login file
  # stands in for the login: enough for the chat to start and say what it can do; nothing is asked of the API.
  docker exec -u demo "$name" sh -c 'umask 077; mkdir -p /home/demo/sandhome/.claude && echo "{}" > /home/demo/sandhome/.claude/.credentials.json'
  chat=$(api -d '{"preset":"claude-tui","label":"cc"}' "$base/api/sessions") || fail "starting the Claude chat"
  [ "$(echo "$chat" | json '["preset"]')" = claude-chat ] || fail "Claude is not a chat: $chat"
  cid=$(echo "$chat" | json '["id"]')
  i=0
  until docker exec -u demo "$name" sh -c "cat /home/demo/sandhome/.aiza/$cid/chat.out" 2>/dev/null | grep -q '"control_response"'; do
    i=$((i + 1)); [ $i -gt 100 ] && fail "the Claude chat did not answer its first request"; sleep 0.3
  done
  docker exec -u demo "$name" sh -c 'rm /home/demo/sandhome/.claude/.credentials.json'
  echo "ok: Claude Code chat started"
  # the Email box's Claude (what 新着まとめ's 「AI で対応」 starts): in ~/mailbox, no passkey here
  mid=$(api -d '{"preset":"mail-tui","label":"digest: e2e","cwd":"digest"}' "$base/api/sessions" | json '["id"]') || fail "Email session"
  i=0
  until api "$base/api/sessions/$mid/screen" | json '["text"]' | grep -qi 'claude\|theme\|style'; do
    i=$((i + 1)); [ $i -gt 100 ] && fail "the Email box's Claude Code did not draw its first screen"; sleep 0.3
  done
  echo "ok: the Email box's Claude Code session started"
fi
echo "PASS"
