#!/bin/sh
# Generic stub for box tools (claude, uuidgen, curl, ...). Logs argv as one JSON line to $FAKE_LOG.
n=$(basename "$0")
# claude: a prompt given in a file (--append-system-prompt-file) is logged as its text in place of the path,
# and one given on stdin (-p with nothing after it) as one more element (2026-12-04: not on the command line)
node -e 'const fs=require("fs");const a=process.argv.slice(1);
if(a[0]==="claude"){const i=a.indexOf("--append-system-prompt-file");if(i>0)a[i+1]=fs.readFileSync(a[i+1],"utf8");
const p=a.indexOf("-p");if(p>0&&(p===a.length-1||a[p+1].startsWith("--")))a.push(fs.readFileSync(0,"utf8"));}
fs.appendFileSync(process.env.FAKE_LOG,JSON.stringify(a)+"\n")' "$n" "$@"
case "$n" in
  uuidgen) echo 00000000-0000-4000-8000-000000000000 ;;
  # the digest page answers (start.sh sees it running); anything else (a browser debug port) is down
  curl) case "$*" in *:9100/*|*:${DIGEST_PORT:-9100}/*) exit 0 ;; *) exit 7 ;; esac ;;
esac
exit 0
