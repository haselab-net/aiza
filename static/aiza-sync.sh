#!/bin/sh
# AI座 同期 (段3: この PC の ~/.claude ⇄ AI座 の devbox。Mac・Linux 用。the deployment notes)
#
#   sh aiza-sync.sh setup <AI座 のホスト> <端末の ID>   はじめに一度。鍵は画面に出ないように聞きます
#   sh aiza-sync.sh                                    同期する(何度でも)
#
# することは次だけです。読める短い台本です。自分で書き換えたり、どこかから更新を取ってきたりはしません。
#  1. AI座 に「どの種類を、どの作業(projects/ の下の名前)を同期するか」を聞く(この PC の作業の名前だけを送る)
#  2. その種類・作業のファイルだけについて、道・大きさ・sha256 の一覧を送る(中身は送らない)
#  3. AI座 が欲しいと言った物(一覧にある物だけ)を tar.gz にして、その時だけの受け口へ送る
#  4. AI座 の画面であなたがファイルごとに許した物だけを下ろす(段3b。初めはオフ。PC の物が前のままのときだけ、
#     前の物は ~/.config/aiza-sync/backups/ に残す)。ほかに PC へ書くことはしません。
# 鍵は ~/.config/aiza-sync/ に 0600 で置き、画面・ログ・コマンドの引数には出しません。
set -eu
umask 077
export LC_ALL=C
CONF="${XDG_CONFIG_HOME:-$HOME/.config}/aiza-sync"
CL="$HOME/.claude"
MAXFILES=20000
die() { printf 'aiza-sync: %s\n' "$*" >&2; exit 1; }
clean() { tr -d '\000-\010\013-\037\177'; }     # AI座's words to the terminal: no control characters (ESC ...)

# A name the server takes: segments of [A-Za-z0-9._-], none starting with a dot, 8 deep at most
NAME_RE='^([A-Za-z0-9_-][A-Za-z0-9._-]{0,119}/){0,7}[A-Za-z0-9_-][A-Za-z0-9._-]{0,119}$'
UUID='[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'

nolink() {      # no link anywhere on the way from ~/.claude to it, and a plain file
	_p="$CL"
	_rest="$1"
	[ -L "$_p" ] && return 1
	while :; do
		case "$_rest" in
		*/*) _p="$_p/${_rest%%/*}"; _rest="${_rest#*/}" ;;
		*) _p="$_p/$_rest"; break ;;
		esac
		[ -L "$_p" ] && return 1
	done
	[ -L "$_p" ] && return 1
	[ -f "$_p" ]
}

case "${1:-run}" in
setup)
	host="${2:-}"
	dev="${3:-}"
	printf '%s' "$host" | grep -Eq '^[A-Za-z0-9.-]{1,200}(:[0-9]{1,5})?$' || die "ホストの名前の形が違います"
	printf '%s' "$dev" | grep -Eq '^[0-9a-f]{32}$' || die "端末の ID の形が違います(画面の32文字)"
	[ -L "$CONF" ] && die "$CONF がリンクです"
	mkdir -p "$CONF"
	chmod 700 "$CONF"
	printf 'AI座 の画面に出た鍵を貼って Enter を押してください(画面には出ません): ' >&2
	stty -echo 2>/dev/null || true
	key=""
	IFS= read -r key || true
	stty echo 2>/dev/null || true
	printf '\n' >&2
	printf '%s' "$key" | grep -Eq '^[A-Za-z0-9_-]{20,100}$' || die "鍵の形が違います(もう一度貼ってください)"
	tmp="$(mktemp "$CONF/.auth.XXXXXX")"
	printf 'Authorization: Bearer %s\n' "$key" >"$tmp"
	key=""
	mv -f "$tmp" "$CONF/auth"
	tmp="$(mktemp "$CONF/.conf.XXXXXX")"
	printf 'host=%s\ndev=%s\n' "$host" "$dev" >"$tmp"
	mv -f "$tmp" "$CONF/conf"
	rm -f "$CONF/cache"
	printf 'できました。同期するときは: sh %s\n' "$0" >&2
	exit 0
	;;
run) ;;
*) die "使い方: sh aiza-sync.sh setup <ホスト> <端末の ID> / sh aiza-sync.sh" ;;
esac

[ -f "$CONF/conf" ] && [ -f "$CONF/auth" ] && [ ! -L "$CONF/auth" ] || die "先に setup をしてください"
host="$(sed -n 's/^host=//p' "$CONF/conf" | head -n 1)"
dev="$(sed -n 's/^dev=//p' "$CONF/conf" | head -n 1)"
printf '%s' "$host" | grep -Eq '^[A-Za-z0-9.-]{1,200}(:[0-9]{1,5})?$' || die "設定のホストの形が違います"
printf '%s' "$dev" | grep -Eq '^[0-9a-f]{32}$' || die "設定の端末の ID の形が違います"
[ -d "$CL" ] && [ ! -L "$CL" ] || die "~/.claude がありません(またはリンクです)"
command -v curl >/dev/null 2>&1 || die "curl が要ります"
if command -v sha256sum >/dev/null 2>&1; then SHA="sha256sum"; else SHA="shasum -a 256"; fi
if stat -c %s / >/dev/null 2>&1; then STATFMT="gnu"; else STATFMT="bsd"; fi

WORK="$(mktemp -d "${TMPDIR:-/tmp}/aiza-sync.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT INT TERM
URL="https://$host/agents/sync/$dev/manifest"

ask() {         # the list in $1 -> the answer in $WORK/ans (text lines)
	code="$(curl -sS --max-time 300 -o "$WORK/ans" -w '%{http_code}' -H @"$CONF/auth" \
		-H 'Content-Type: text/plain' --data-binary @"$1" "$URL")" || die "AI座 に届きませんでした"
	if [ "$code" != 200 ]; then
		sed -n 's/^ERR	//p' "$WORK/ans" | head -n 3 | clean >&2
		die "AI座 が断りました($code)"
	fi
	sed -n 's/^SAY	/AI座: /p' "$WORK/ans" | clean
}

# 1. what may be read: the kinds ticked, the projects tied (only the projects' names go)
: >"$WORK/projects"
if [ -d "$CL/projects" ] && [ ! -L "$CL/projects" ]; then
	for d in "$CL"/projects/*/; do
		[ -d "$d" ] || continue
		n="$(basename "$d")"
		[ -L "$CL/projects/$n" ] && continue
		printf '%s' "$n" | grep -Eq '^[A-Za-z0-9-]{1,200}$' || continue
		printf '%s\n' "$n"
	done | head -n 500 >"$WORK/projects"
fi
{
	printf 'V\t1\nQ\n'
	awk '{ print "P\t" $0 "\t\t" }' "$WORK/projects"
} >"$WORK/q"
ask "$WORK/q"
sed -n 's/^KIND	//p' "$WORK/ans" >"$WORK/kinds"
sed -n 's/^TIED	//p' "$WORK/ans" | grep -E '^[A-Za-z0-9-]{1,200}$' >"$WORK/tied" || true
if [ ! -s "$WORK/kinds" ]; then
	echo "同期する種類がまだ選ばれていません(AI座 の設定の「🧳 同期」で選んでください)"
	exit 0
fi
has() { grep -Fxq -e "$1" "$WORK/kinds"; }

# 2. the files of those kinds and projects (names first; a link is never followed)
(
	cd "$CL"
	if has claude_md && [ -f CLAUDE.md ] && [ ! -L CLAUDE.md ]; then echo CLAUDE.md; fi
	for k in skills commands agents rules; do
		if has "$k" && [ -d "$k" ] && [ ! -L "$k" ]; then find "$k" -type f || true; fi
	done
	while IFS= read -r p; do
		[ -d "projects/$p" ] && [ ! -L "projects/$p" ] || continue
		if has memory && [ -d "projects/$p/memory" ] && [ ! -L "projects/$p/memory" ]; then
			find "projects/$p/memory" -maxdepth 1 -type f -name '*.md' || true
		fi
		if has convs; then
			find "projects/$p" -mindepth 1 -maxdepth 4 -type f | grep -E \
				"^projects/[A-Za-z0-9-]+/($UUID\\.jsonl|$UUID/(subagents|tool-results)/[A-Za-z0-9._-]{1,120}(/[A-Za-z0-9._-]{1,120})?)\$" || true
		fi
	done <"$WORK/tied"
	true
) 2>/dev/null | grep -E "$NAME_RE" | grep -v '^skills/synced/' | head -n "$MAXFILES" >"$WORK/names0" || true
: >"$WORK/names"
while IFS= read -r r; do
	nolink "$r" && printf '%s\n' "$r" >>"$WORK/names"
done <"$WORK/names0"

# sizes and times (one stat for many), the sha256 only of what changed since the last run
(
	cd "$CL"
	if [ "$STATFMT" = gnu ]; then
		tr '\n' '\0' <"$WORK/names" | xargs -0 -r stat --printf '%Y\t%s\t%n\n'
	else
		tr '\n' '\0' <"$WORK/names" | xargs -0 stat -f '%m%t%z%t%N'
	fi
) >"$WORK/stat" 2>/dev/null || true
touch "$CONF/cache"
awk -F '\t' 'FILENAME == ARGV[1] { c[$4] = $1 "\t" $2 "\t" $3; next }
	{ if (($3) in c && c[$3] ~ ("^" $1 "\t" $2 "\t")) print c[$3] "\t" $3 > "'"$WORK/hit"'"; else print $3 }' \
	"$CONF/cache" "$WORK/stat" >"$WORK/need"
touch "$WORK/hit"
(
	cd "$CL"
	tr '\n' '\0' <"$WORK/need" | xargs -0 $SHA 2>/dev/null || true
) | awk '{ sha = $1; sub(/^[0-9a-f]+ [ *]/, ""); print sha "\t" $0 }' >"$WORK/hashed"
awk -F '\t' 'FILENAME == ARGV[1] { h[$2] = $1; next } ($3 in h) { print $1 "\t" $2 "\t" h[$3] "\t" $3 }' \
	"$WORK/hashed" "$WORK/stat" >"$WORK/new"
cat "$WORK/hit" "$WORK/new" >"$WORK/cache"
mv -f "$WORK/cache" "$CONF/cache"

now="$(date +%s)"
{
	printf 'V\t1\n'
	awk '{ print "P\t" $0 "\t\t" }' "$WORK/projects"
	awk -F '\t' -v now="$now" '{
		big = ($4 ~ /\.jsonl$/ && $4 ~ /^projects\//) ? 300 * 1048576 : 50 * 1048576
		if ($2 > big) next
		print "F\t" $3 "\t" $2 "\t" $4
		if (now - $1 < 60) print "B\t" $4      # written in the last 60 s: a running conversation is left
	}' "$CONF/cache"
} >"$WORK/list"
ask "$WORK/list"

TAB="$(printf '\t')"
hostre="$(printf '%s' "$host" | sed 's/[.]/[.]/g')"
hash_of() { $SHA "$1" | cut -d ' ' -f 1; }

# 3. what is wanted (only what this list had), to the one-use receiver
upload() {
	sed -n 's/^WANT	//p' "$WORK/ans" >"$WORK/want0"
	[ -s "$WORK/want0" ] || { echo "送る物はありません"; return 0; }
	awk -F '\t' 'FILENAME == ARGV[1] { if ($1 == "F") s[$4] = 1; next } ($0 in s)' "$WORK/list" "$WORK/want0" >"$WORK/want"
	: >"$WORK/send"
	while IFS= read -r r; do
		nolink "$r" && printf '%s\n' "$r" >>"$WORK/send"
	done <"$WORK/want"
	[ -s "$WORK/send" ] || { echo "送る物はありません"; return 0; }
	recv="$(sed -n 's/^RECV	//p' "$WORK/ans" | head -n 1)"
	rkey="$(sed -n 's/^KEY	//p' "$WORK/ans" | head -n 1)"
	printf '%s' "$recv" | grep -Eq "^https://$hostre/agents/movein/[0-9a-f]{32}\$" || die "受け口の形が違います"
	printf '%s' "$rkey" | grep -Eq '^[A-Za-z0-9_-]{20,100}$' || die "受け口の鍵の形が違います"
	printf 'Authorization: Bearer %s\n' "$rkey" >"$WORK/rauth"
	rkey=""
	(cd "$CL" && COPYFILE_DISABLE=1 tar -czf "$WORK/up.tgz" -T "$WORK/send") || die "tar.gz を作れませんでした"
	size="$(wc -c <"$WORK/up.tgz" | tr -d ' ')"
	[ "$size" -le 1073741824 ] || die "1 GB を超えました。種類か作業を減らしてください"
	echo "送ります: $(wc -l <"$WORK/send" | tr -d ' ') 個($size バイト)"
	code="$(curl -sS --max-time 3600 -o "$WORK/res" -w '%{http_code}' -H @"$WORK/rauth" \
		-H 'Content-Type: application/gzip' --data-binary @"$WORK/up.tgz" "$recv")" || die "送れませんでした"
	sed -n 's/^SAY	/AI座: /p; s/^ERR	/AI座: /p' "$WORK/res" | clean
	[ "$code" = 200 ] || die "AI座 が断りました($code)"
	echo "sha256 の頭8桁: $(sed -n 's/^OK	//p' "$WORK/res" | clean)"
}

# 4. 段3b: what the person let go down on the AI座 screen (each file by its sha256). One is written only where
# the PC still has what it had (or nothing), never through a link, to a temporary file in its own folder first
# (then mv); the one it replaces is kept in ~/.config/aiza-sync/backups/. 200 files and 5 MB each at most.
DOWN_RE='^(CLAUDE\.md|(skills|commands|agents|rules)/.+|projects/[A-Za-z0-9-]+/memory/[A-Za-z0-9._-]+\.md)$'
down_one() {        # n sha size old path
	n="$1"; sha="$2"; size="$3"; old="$4"; rel="$5"
	printf '%s' "$n" | grep -Eq '^[0-9]{1,3}$' || return 1
	printf '%s' "$sha" | grep -Eq '^[0-9a-f]{64}$' || return 1
	printf '%s' "$old" | grep -Eq '^([0-9a-f]{64}|-)$' || return 1
	printf '%s' "$size" | grep -Eq '^[0-9]{1,8}$' || return 1
	[ "$size" -le 5242880 ] || return 1
	printf '%s' "$rel" | grep -Eq "$NAME_RE" || return 1
	printf '%s' "$rel" | grep -Eq "$DOWN_RE" || return 1
	case "$rel" in
	CLAUDE.md) k=claude_md ;;
	projects/*) k=memory; p="${rel#projects/}"; grep -Fxq -e "${p%%/*}" "$WORK/tied" || return 1 ;;
	*) k="${rel%%/*}" ;;
	esac
	has "$k" || return 1
	d="$CL"
	rest="$rel"
	while :; do
		case "$rest" in */*) ;; *) break ;; esac
		d="$d/${rest%%/*}"
		rest="${rest#*/}"
		if [ -L "$d" ]; then echo "リンクなので書きません: $rel"; return 1; fi
		[ -e "$d" ] || mkdir "$d" || return 1
		[ -d "$d" ] && [ ! -L "$d" ] || return 1
	done
	t="$d/$rest"
	if [ -L "$t" ]; then echo "リンクなので書きません: $rel"; return 1; fi
	if [ "$old" = "-" ]; then
		if [ -e "$t" ]; then echo "PC にもう在るので書きません: $rel"; return 1; fi
	elif ! [ -f "$t" ] || [ "$(hash_of "$t")" != "$old" ]; then
		echo "PC で変わったので書きません: $rel"
		return 1
	fi
	tmp="$(mktemp "$d/.aiza-sync.XXXXXX")" || return 1
	code="$(curl -sS --max-time 600 -o "$tmp" -w '%{http_code}' -H @"$WORK/gauth" "$geturl/$n" </dev/null)" || code=000
	if [ "$code" != 200 ] || [ "$(wc -c <"$tmp" | tr -d ' ')" != "$size" ] || [ "$(hash_of "$tmp")" != "$sha" ]; then
		rm -f "$tmp"
		echo "受け取れませんでした($code): $rel"
		return 1
	fi
	if [ -L "$t" ]; then rm -f "$tmp"; return 1; fi
	if [ -f "$t" ]; then
		b="$CONF/backups/$stamp/$rel"
		mkdir -p "${b%/*}" && cp "$t" "$b" || { rm -f "$tmp"; return 1; }
	fi
	mv -f "$tmp" "$t" || { rm -f "$tmp"; return 1; }
	echo "下ろしました: $rel"
}
download() {
	grep -q '^GET	' "$WORK/ans" || return 0
	geturl="$(sed -n 's/^GETURL	//p' "$WORK/ans" | head -n 1)"
	gkey="$(sed -n 's/^GETKEY	//p' "$WORK/ans" | head -n 1)"
	printf '%s' "$geturl" | grep -Eq "^https://$hostre/agents/sync/$dev/file/[0-9a-f]{32}\$" || die "下ろす口の形が違います"
	printf '%s' "$gkey" | grep -Eq '^[A-Za-z0-9_-]{20,100}$' || die "下ろす口の鍵の形が違います"
	printf 'Authorization: Bearer %s\n' "$gkey" >"$WORK/gauth"
	gkey=""
	stamp="$(date +%Y%m%d-%H%M%S)"
	got=0
	left=0
	sed -n 's/^GET	//p' "$WORK/ans" | head -n 200 >"$WORK/gets"
	while IFS="$TAB" read -r a1 a2 a3 a4 a5; do
		if down_one "$a1" "$a2" "$a3" "$a4" "$a5"; then got=$((got + 1)); else left=$((left + 1)); fi
	done <"$WORK/gets"
	echo "下ろした物 $got、下ろさなかった物 $left"
}

upload
download
