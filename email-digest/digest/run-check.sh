#!/bin/sh
# 定期の新着チェックを1回行う。ホストの systemd timer が箱の中で利用者として呼ぶ(docker exec など。aiza は経由しない)
# 読むのは claude.ai のコネクタ(この箱の ~/.claude のログイン)も使うので、必ず箱の中の claude で動かす
# 利用者ごとのもの(アカウント・前後に動かす道具)は local/config.json(conf.mjs)、手順の追記は local/PROCEDURE.md、定形ルールは local/RULES.md
# 拡張(private/。ext.mjs)があれば、読む前後の処理と手順書の断片が足される。設定の ext.require が欠けていれば claude を呼ばずに止まって知らせる
CODE=$(cd "$(dirname "$0")" && pwd)
DATA=${DIGEST_DATA:-$CODE}
export HOME=${MAILBOX_HOME:-$(dirname "$DATA")}
export CODE DATA EXT="${DIGEST_EXT:-$CODE/private}"
# 箱の道具は名前で呼ぶ。自分の ~/bin にあればそれが先、無ければ箱の PATH の共用のもの
export PATH="$HOME/bin:$PATH"
cd "$HOME" || exit 1
LOG=$DATA/run.log
exec 9>"$DATA/.run.lock"; flock -n 9 || { echo "$(date -Is) skip: 前回がまだ実行中" >> "$LOG"; exit 0; }
cf() { node "$CODE/conf.mjs" "$@"; }
# 初めての回: 前回チェック時刻が無ければ1日前から
[ -f "$DATA/cursor.json" ] || echo "{\"last\": $(( $(date +%s) - 86400 ))}" > "$DATA/cursor.json"
# 「秒<TAB>コマンド」の行を順に動かす(sh -c なので $HOME などが使える。秒が 0 なら時限なし)
run_lines() { while IFS="$(printf '\t')" read -r sec cmd; do if [ "$sec" = 0 ]; then sh -c "$cmd" >> "$LOG" 2>&1 9>&-; else timeout "$sec" sh -c "$cmd" >> "$LOG" 2>&1 9>&-; fi; done; }
# 設定の hooks.<名前> を順に動かす
hooks() { cf hooks "$1" | run_lines; }
sh "$CODE/start.sh" >/dev/null 2>&1
# 拡張が揃っているか・手順書を組み立てられるか。だめなら claude を呼ばない(守りの文や確かめの手順が抜けたまま動かないように)
# 知らせは lib.mjs から直に(拡張が読めないときも届くように)
notify() { node --input-type=module -e "import { notifyText } from '$CODE/lib.mjs'; await notifyText(process.argv[1], process.argv[2]);" "$1" "$2" >> "$LOG" 2>&1; }
stop() { echo "=== $(date -Is) stop: $1" >> "$LOG"; notify "定期チェックを止めた" "$1"; exit 1; }
node "$CODE/ext.mjs" verify >> "$LOG" 2>&1 || stop "拡張が足りないか読めない(run.log。local/config.json の ext.require)"
node "$CODE/compose.mjs" >> "$LOG" 2>&1 || stop "手順書を組み立てられない(run.log)"
node "$CODE/compose.mjs" prompt regular > /dev/null || stop "依頼文を組み立てられない(run.log)"
# 拡張の読む前の処理
node "$CODE/ext.mjs" cmds prepare regular | run_lines
echo "=== $(date -Is) start" >> "$LOG"
# チェックの前に動かすもの(設定の hooks.preCheck)
hooks preCheck
# 箱には uuidgen が無い(util-linux の別パッケージ)。無ければカーネルの乱数 UUID を使う。空だと check-denials が会話の記録を引けない(2026-11-14)
SID=$(uuidgen 2>/dev/null || cat /proc/sys/kernel/random/uuid)
# 読めなかった読む先の記録(Claude と、読む先の道具の入口が書く)と、回の前の cursor.json の控え(読めなかったら戻す)
rm -f "$DATA/.failed-sources"; cp "$DATA/cursor.json" "$DATA/.cursor-before"
# この回の範囲(拡張の後の処理が使う。2026-11-11)
LAST=$(python3 -c "import json;print(json.load(open('$DATA/cursor.json'))['last'])" 2>/dev/null || echo 0); START=$(date +%s)
export LAST START
# 取り込みを Claude より前に機械で(2026-11-18): メールは一覧を全ページ、拡張の読む先は拡張の fetch。<data>/in/ に置き、Claude はそれを読む。
# 終了コードが 0 でない読む先は .failed-sources に書く(下で知らせ、last を進めない)
IN=$DATA/in; mkdir -p "$IN"; rm -f "$IN"/* "$IN"/.[!.]*
Q=$IN; export Q
# DIGEST_GATE_INLINE=0: 読む道具は出す前に関門に聞かない(すぐ下の gate がまとめて確かめる。Claude が自分で動かすときは聞く)
fetch() { DIGEST_GATE_INLINE=0 sh -c "$2" > "$IN/$1" 2>>"$LOG" 9>&-; rc=$?; [ "$rc" = 0 ] || echo "$1: rc=$rc" >> "$DATA/.failed-sources"; }
node "$CODE/ext.mjs" cmds fetch regular > "$DATA/.fetch-cmds" 2>>"$LOG"
{ "$(dirname "$CODE")/gmail.py" list -q "after:$LAST -in:sent -in:drafts" --all -n 100 > "$IN/q-mail.jsonl" 2>>"$LOG" 9>&- || echo "q-mail.jsonl: rc=$?" >> "$DATA/.failed-sources"; } & PIDS="$!"
# 受信トレイに残った未読を分類ごとに(2026-12-04: 前は Claude が手順 1b で一覧を取っていた)。項目にしなければ apply.mjs が既読・アーカイブにする
for c in updates social forums promotions; do
  { "$(dirname "$CODE")/gmail.py" list -q "in:inbox is:unread category:$c" --all -n 100 > "$IN/inbox-$c.jsonl" 2>>"$LOG" 9>&- || echo "inbox-$c.jsonl: rc=$?" >> "$DATA/.failed-sources"; } & PIDS="$PIDS $!"
done
while IFS="$(printf '\t')" read -r slow out cmd; do fetch "$out" "$cmd" & PIDS="$PIDS $!"; done < "$DATA/.fetch-cmds"
wait $PIDS; rm -f "$DATA/.fetch-cmds"
# 関門(拡張の gate。2026-11-25): 取ったものをローカルで読み、機微なものを抜いてから突き合わせと Claude に渡す。
# 確かめられなかったものがあれば(0 でない)、この回は Claude を呼ばず時刻も進めない(次の回に読み直す)。取ったファイルも消す
node "$CODE/ext.mjs" cmds gate regular > "$DATA/.gate-cmds" 2>>"$LOG"
GATED=; while read -r cmd; do sh -c "$cmd" >> "$LOG" 2>&1 9>&- < /dev/null || GATED=1; done < "$DATA/.gate-cmds"; rm -f "$DATA/.gate-cmds"
if [ -n "$GATED" ]; then
  rm -f "$IN"/* "$IN"/.[!.]*
  node "$CODE/cursor.mjs" hold "$LAST" "$START" "$DATA/.cursor-before"
  rm -f "$DATA/.failed-sources" "$DATA/.cursor-before"
  notify "定期チェック: 新着を Claude に渡していない" "ローカルの確認が済まなかった($(date -d "@$LAST" '+%m/%d %H:%M') からの分)。次の回に読み直す。急ぐときはまとめのページの「決まりだけで進める」"
  echo "=== $(date -Is) end: 関門で止めた(last を $LAST のまま)" >> "$LOG"
  exit 0
fi
# 取ったものを既存の項目とスレッドの印で突き合わせ、返信の項目はここで進めて起こす(Claude の分類に頼らない)
node "$CODE/match.mjs" "$IN" >> "$LOG" 2>&1; node "$CODE/autostart.mjs" --sure >> "$LOG" 2>&1
# 取ったものを単位にまとめる(2026-12-04): 項目の決まった欄・定形ルールの当たり・待ちの候補は台本が付け、Claude は単位ごとの判断だけを書く
node "$CODE/units.mjs" "$IN" --inbox >> "$LOG" 2>&1 || stop "取り込みを単位にまとめられない(run.log)"
# 回の終わり(Claude を呼んだ回も呼ばなかった回も): 既決の片付け、時刻(読めなかった読む先があれば進めない)、後の処理
finish() {
  node "$CODE/done-sync.mjs" >> "$LOG" 2>&1
  if [ -s "$DATA/.failed-sources" ]; then
    notify "定期チェックで読めなかった読む先" "$(cut -d: -f1 "$DATA/.failed-sources" | sort -u | tr '\n' ' ')($(date -d "@$LAST" '+%m/%d %H:%M') からの分。run.log)"
    # この回は時刻を進めない: cursor.json を回の前に戻し(読む先ごとの時刻も)、held に回の開始を残す(次の回に同じ時刻から読み直す)
    node "$CODE/cursor.mjs" hold "$LAST" "$START" "$DATA/.cursor-before"
    echo "=== $(date -Is) last を $LAST のまま(読めなかった読む先がある)" >> "$LOG"
  else
    node "$CODE/cursor.mjs" set-all "$START"; node "$CODE/cursor.mjs" clear-held
  fi
  rm -f "$DATA/.failed-sources" "$DATA/.cursor-before"
  node "$CODE/autostart.mjs" >> "$LOG" 2>&1
  hooks postCheck
  echo "=== $(date -Is) $1" >> "$LOG"
  # 拡張の後の処理。裏に回すと、終了後にホスト(mailbox-box-run)が同じタグのプロセスとして片付けるので、lock を放してから前面で
  exec 9>&-
  node "$CODE/ext.mjs" cmds after regular > "$DATA/.after-cmds" 2>>"$LOG"
  while read -r cmd; do sh -c "$cmd" >> "$LOG" 2>&1; done < "$DATA/.after-cmds"
  rm -f "$DATA/.after-cmds"
  exit 0
}
# 新着が無い回は Claude を呼ばない(2026-12-04、利用者の決定): 単位が1つも無ければ、まとめを作らず時刻だけ進める。中身は見ない
if node "$CODE/usage.mjs" units "$IN/units.json" 2>>"$LOG"; then
  node "$CODE/usage.mjs" skip
  finish "end: 新着なし(Claude は呼ばない)"
fi
PROMPT=$(node "$CODE/compose.mjs" prompt regular) || stop "依頼文を組み立てられない(run.log)"
# 毎回同じ部分(「この回の値」より前)はシステムプロンプトの末尾に、回の値だけを -p に(2026-12-04): 一つのメッセージの終わりが
# 毎回違うと、キャッシュはメッセージごと書き直しになる(初回の観測: 頭の 39k のうち使えたのは既定のシステムプロンプトの 15k だけ)
FIXED=$(printf '%s\n' "$PROMPT" | awk '/^# この回の値$/{exit} {print}')
VALUES=$(printf '%s\n' "$PROMPT" | awk '/^# この回の値$/{f=1} f')
[ -n "$FIXED" ] && [ -n "$VALUES" ] || stop "依頼文の「この回の値」が見つからない(run.log)"
# 頭を軽く(2026-12-04): 専用の作業フォルダ(~/.digest-check。上に CLAUDE.md が無く、MEMORY.md も無い)から、スキル・コマンドと
# サブエージェントの一覧を出さずに起動する。本人の ~/.claude/settings.json(守りのフック・関所)はそのまま効く。モデルは設定の check.model
# (既定 opus。sonnet を試して取りこぼしが増えたので戻した、2026-12-04)。使ったトークンと金額は usage.jsonl に(週の合計: node usage.mjs week)
# 一覧を取り直す道具は渡さない(取り込みは台本が済ませてある)
WORK="$HOME/.digest-check"; mkdir -p "$WORK"
MODEL=$(cf get check.model opus)
rm -f "$IN/decide.json"
# 渡さない道具(核の一覧の取り込みと、拡張の deny)。引数に1つずつ
# aiza-shared(本人に共有されたセッションを読む)は、対話の Email セッションで本人が頼んだときだけ(2026-12-04)。定期チェックでは使わない
set -- Agent "Bash(~/gmail.py list:*)" "Bash(gmail.py list:*)" "Bash(aiza-shared:*)"
node "$CODE/ext.mjs" cmds deny regular > "$DATA/.deny" 2>>"$LOG"; while read -r x; do set -- "$@" "$x"; done < "$DATA/.deny"; rm -f "$DATA/.deny"
# 固定部分はファイルで渡す(漏洩対策、2026-12-04): 箱の手順書・定形ルールの全文がコマンド行に載ると、ホストのほかの利用者の ps に出る
FIXF="$DATA/.fixed-prompt.md"; ( umask 077; printf '%s\n' "$FIXED" > "$FIXF" ) || stop "依頼文を書けない(run.log)"
( cd "$WORK" && timeout 1800 env -u AIZA_BOX_TAG claude --session-id "$SID" --append-system-prompt-file "$FIXF" \
    -p "システムプロンプトの終わりにある「定期の新着チェック」の依頼のとおりに、下の値で進めてください。

$VALUES" --model "$MODEL" \
    --permission-mode auto --disable-slash-commands --output-format json \
    --disallowedTools "$@" < /dev/null ) > "$DATA/.claude-out.json" 2>> "$LOG"
rc=$?
rm -f "$FIXF"
node "$CODE/usage.mjs" record "$DATA/.claude-out.json" "$MODEL" "$SID" >> "$LOG" 2>&1
rm -f "$DATA/.claude-out.json"
# Claude の判断を項目・対応不要のまとめ・既読/アーカイブ・待ちの成立にする(決まった欄は単位から埋める)
node "$CODE/apply.mjs" "$IN" >> "$LOG" 2>&1 || echo "=== $(date -Is) apply が失敗(run.log)" >> "$LOG"
# 回の後の点検: 取ったもののうち、項目にもまとめにも出ていないものの数(切り替えてしばらく。2026-11-18)
node "$CODE/cover.mjs" "$IN" >> "$LOG" 2>&1
# Auto モードで断られた操作があればスマホに知らせる(まとめが欠けていないかの確認、2026-11-04)
python3 "$CODE/check-denials.py" "$SID" >> "$LOG" 2>&1
finish "end rc=$rc"
