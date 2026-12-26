# ext/digest — Email の箱の新着まとめ

2026-11-29 から公開する(利用者)。研究室のホストでは nginx・systemd・Email の箱の容器と組み、
Docker 版(`docker/README.md`)ではコンテナ自身が箱になる(`docker/sandbox`の`box`、`docker/digest-ctl`、`docker/ext/demo`の`/email/`・`/gdrive`)。
ホストだけの設定(`$AIZA_DIGEST_CTL`・`$AIZA_DIGEST_SITE_OAUTH`)は、どちらも Docker 版の入口が渡す。

aiza の拡張(`ext/README.md`)。箱の新着まとめ(`email-digest/`)と aiza をつなぐ部分:
📨 新着まとめ のフォルダとまとまり、「やること」の 📨 新着まとめの行と件数、箱からのセッション(`POST /sessions`)、まとめのページとの行き来。

## 待ちのとき

「新着まとめ」の項目に待ちが付くと、寝かせ由来も含め、会話を「新着まとめ」内の「待ち」に移す。
連携はそのまま。返答が終わって静かになれば停止する。返信、期限、手動解除で親フォルダへ戻し、箱側の再開を優先する。
以前の自動アーカイブは digest_wait.put がある会話だけを移す。既に切れた連携は自動でつなぎ直さない。
既決のときのアーカイブと停止は従来どおり。

## 登録するもの

バックエンド(`backend.py`)

- `api.folder`: 組み込みのフォルダ`digest`(「📨 新着まとめ」)。消せない。フォルダ単位では共有できない(Email のセッションは1つずつ共有する)
- `api.session_group("digest", infer=…, folder="digest")`: 箱のまとめのページが始めたセッション。記録の無い古いものは
  「Email のセッションで、名前が`digest: `で始まり、作業ディレクトリが`…/digest`」で判定する
- `api.get(("tasks", "digest"))`: 「やること」の 📨 新着まとめの行の数(箱の`:9100/counts`を署名付きで聞く。60 秒覚えておく)と、
  この箱にまとめがあるか(`mailbox`)
- `api.peer_post(("sessions",), "mail", …, unlock_exempt=True)`: 通知専用リスナーの`POST /sessions`。箱のまとめのページが、
  項目のためのセッションを始める(または続ける)。形は1つだけ(preset `mail-tui`・cwd `digest`・group `digest`・名前 40 字・
  最初のメッセージ 500 字まで)、同時に 8 個・1 時間に 10 個まで
- `api.post(("digest", "on"))`: 「▶ 新着まとめを動かす」。本人として`sudo -n mailbox-digest-ctl on`
- `api.get/post(("digest", "setup"))`: 新着まとめを始める準備(2026-11-17)。手順は共用のコピーの`setup.mjs`(箱の Claude が動かすのと同じ道具)で、
  ホストで本人として箱のフォルダに対して動かす(`status`・`init`・`confirm`)。箱の画面(noVNC)が要るもの(`open`・`show`・`close`)は
  `sandbox box`で箱の中で動かす。Google のログイン(`gmail.py`・`gcal.py login`)は戻り先がホストにしか届かないので、ここで本人として
  後ろで動かし、承認の URL だけを返す(同時に1つ。待っているものがあれば止めてから)
- `api.peer_post(("digest", "setup", "login"), "mail", …, unlock_exempt=True)`: 箱の Claude が`setup.mjs login gmail|calendar`で
  同じ Google のログインを始める。体は`{"which": "gmail"|"calendar"}`だけ
- `api.post(("digest", "decide"))`: チャットの ⋯ の「✅ 既決にしてアーカイブ」(2026-12-02)。体は`{"session", "step"}`。
  `decide`は、そのセッションの項目(`/counts`の items で session か会話 id が合うもの)を、箱のサーバーの`POST /status`で既決にする。
  まとめのページで既決にしたのと同じ扱いで、ask は付けない(利用者が決めたので、元のメールの片付け`done-sync.mjs`も走る)。
  `archived`は、ページがセッションを止めてアーカイブした後に`POST /session-deleted`を送る(ページの`cleanupSessions`と同じ印)。
  これで、まとめのページも`session-end.mjs`(前の変更 の待ちの後の停止)も、もう止めにいかない。項目の id と状態だけを渡し、メールは読まない
- `api.static(js=["digest.js"], css=["digest.css"])`

画面(`static/digest.js`・`static/digest.css`)

- `folders`: 「📨 新着まとめ」の見せ方(ドラッグしない、中が空なら出さない、アーカイブは自分の一覧「📨 新着まとめ のアーカイブを開く」、
  開いているかを localStorage `aiza-digest-open`にも残す)
- `folderOf`: group が`digest`のセッションは「📨 新着まとめ」へ
- `api.get(("digest", "merge-cands"))`・`api.post(("digest", "merge"))`: ⋯ の「🔗 同じ件にまとめる」(2026-12-04)。`?session=`のセッションの項目を元に、
  箱のサーバーの`GET /merge-cands`(同じ箱の続きにできる項目、手がかりの重なるものが先)を返す。返すのは id・題・時刻・状態・same だけで、差出人とキーワードは落とす。
  merge の体は`{"session", "to"}`で、箱の`POST /merge`へ渡す(id の確かめは箱がする)。
- `paneActions`: digest のセッションのチャットの ⋯ に「🔗 同じ件にまとめる」。相手を`aizaExt.app.ask`の選択肢で選び、merge → セッションを止める → アーカイブ → archived。
- `paneActions`: digest のセッションのチャットの ⋯ に「✅ 既決にしてアーカイブ」。`/digest/decide`の decide → セッションを止める
  → ページがアーカイブして次へ → `/digest/decide`の archived。普通の 🗄 アーカイブ・🗑 削除もそのまま残る
  (2026-12-04、利用者)一覧の行・フォルダの中の行・探すの結果・アーカイブの行・木の項目の ⋯(そのセッションを指すもの)にも出し、
  番ごとの行の ⋯(一覧の行と同じ ⋯)にも出す。チャットの外では次へは進まない
- `todo`: 一覧の上の「📨 新着まとめ」の行(`/email/`へのリンク)と、まとめの項目があるセッションの名前(項目の題)と 📨 ボタン
- 準備の画面(`static/digest-setup.js`、2026-11-17): `/email/`そのものが、まとめが無い・止まっているときの準備の画面になる
  (nginx の`@email_off`がホストの`email-off.html`を返し、それがこのファイルを読む。返すときに`X-Aiza-Email-Off: 1`)。
  `GET /digest/setup`の手順を出す。最初に使うもの(読む先)と名前を選び、残りの手順ごとにボタン(Google の承認のページ・箱のブラウザの画面を開く、
  済んだと記録する)。「箱の Claude を開く」は`/agents/?digest-claude`へ移り、aiza がその場で Email のセッションを作って開く。
  8 秒ごとに手順を聞き直すが、描き直すのは手順が変わったときだけで、選ぶ画面を入力している間は描き直さない。ログインは本人が画面でする
- aiza の重ね画面(`#email-overlay`)は、いつも`/email/`を枠に出す(止まっていれば枠の中が準備の画面)。`/agents/?digest-setup`で開いた状態で始まる
- `links`・`back`・`closeOverlay`: `/email/`(まとめのページ)をこの画面の上に開く(`#email-overlay`)、戻るボタンで閉じる、
  まとめの中の aiza のセッションへのリンクはこの画面で開く
- 訳語(英語・中国語)

ほか

- `reap-keep`: `mailbox-digest@<user>.service`が動いている間は、そのユーザーのバックエンドを止めない(まとめがそこを通して知らせるので)

## パスキーの例外(`unlock_exempt`)の理由

箱からの`POST /sessions`は、ブラウザを通らない。呼ぶのは本人の Email の箱そのもの(通知専用リスナーが相手の IP で
確かめる。ほかの箱やコンテナからは 403)で、箱は aiza の Cookie もパスキーも持たない。始まる Claude はその同じ箱の中で動き、
箱はもともと自分で Claude を動かしている(`claude -p`)。だからこの経路の処理の間だけ、ホストの段のパスキーの窓を求めない。
始まったセッションをブラウザから読む・送る・止めるには、今までどおりパスキーが要る。root の段には効かない。
ユーザーの判断(2026-11-07)。

箱からの`POST /digest/setup/login`も同じ理由で例外にする。この経路がすることは、ホストで本人の`gmail.py`・`gcal.py login`を始めて
承認の URL を返すことだけで、トークンは本人が Google の画面で承認したときに、本人の箱のフォルダに書かれる。箱はもともと
そのトークンでメールを読んでいる。

## 入れ方

- ホスト: この拡張を aiza の拡張の場所に置き、バックエンドとゲートウェイを起こし直す。`/email/`は手前の Web サーバーが利用者の Email の箱へ渡す。
- Docker 版: イメージに入っている(`docker/README.md`の「新着まとめ」)。
- 拡張を外すと: 本体は拡張が無くても動く(`CorePurity`の試験)。

データは変えない。今ある`folders.json`の`digest`フォルダや、メタの`group: "digest"`は、拡張が無ければ「知らないフォルダ・まとまり」として、セッションが一覧の先頭に出るだけになる(消えない)。
