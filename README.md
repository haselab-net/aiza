# AI座 (AI-za)

**AI座の名前のもとは「相座(あいざ)」**。「相」は「互いに・共に」、「座」は「同じ場に集う仲間」で、座を共にすることをいう。
その「相」に AI を重ねた。

**AI座(英語では AI-za)は、人々と AI たちの一座**。座は、会社・部署・研究室など、仕事を共に進める仲間の集まりのこと
(英語の company にも、もとは「共にパンを食べる仲間」と「一座」の意味がある)。座の中の人が話し合い、その周りで AI のセッションたちが
仕事を進める。誰のどのセッションが何を持っているかを、座の中で見て、渡し合う。
2026-11 まで名前は aigw(AI gateway)だった。コマンド・サービス・パス・リポジトリの名前も 2026-11-23 に `aiza` にそろえた。

**スマホのブラウザで動くPWA(Webアプリ)から、テキストチャットの画面で
ターミナル操作や Claude Code などのAIエージェントとの対話を行うための
仕組み**。ターミナルへの入力・出力をチャットのメッセージのように
やり取りするUIで、tmuxペインの中身をチャット形式で見たり操作したりできる。

**使い方を画面写真で見る → [チュートリアル](https://haselab-net.github.io/aiza/tutorial/)**(日本語・English・简体中文)。手元で試すなら [Docker で試す](https://haselab-net.github.io/aiza/tutorial/docker.html)。

その認証・実行基盤として、「パスキー(WebAuthn)でrootシェルの窓を
開閉するデーモン」と「1ユーザー1プロセスのバックエンドへ、systemdの
ソケットアクティベーションで振り分けるプロキシ」を備えている。

**使い方のチュートリアル**(画面写真付き、利用者向け、GitHub Pages): [入口](https://haselab-net.github.io/aiza/tutorial/)・[Docker で試す](https://haselab-net.github.io/aiza/tutorial/docker.html)(自分の PC で動かす。サーバーが無くてもよい)・[基本編](https://haselab-net.github.io/aiza/tutorial/basic.html)・[発展編](https://haselab-net.github.io/aiza/tutorial/advanced.html)。[English](https://haselab-net.github.io/aiza/tutorial/en/)・[简体中文](https://haselab-net.github.io/aiza/tutorial/zh/) もあり、各ページの右上で切り替えられる。ページの元は`docs/tutorial/`。

**主な機能**(利用者から見たもの): 仕事・新着・設定のタブ、セッションとチャット画面、ターミナル画面の表示とソフトキーボード、続きからの再開、途中からの分岐、送った発言の削除、
フォルダ(入れ子・作業ディレクトリ・アーカイブの中も同じ形)、仕事の木(枝ごとの番、担当と協力)、確認待ちと巡回、
探す(状態・名前・したこと・会話の中身から。したことは話し言葉で聞ける。AI は使わず、言葉の重なりで近い順に並べる)、共有(1件ずつ・フォルダごと・木ごと、閲覧のみ/共同作業。止まったチャットの再開は、共有していても同じ)、
共有されたチャットを自分のアカウントで続ける分岐(会話ごと/文だけ)、チャットどうしの接続(協力・連携。どちらの側からでもつなげる)、
セッション同士の文のやり取り(`talkto`)、パスキーで開閉するホスト/root/別コンテナのシェル、ssh でつないだ他のマシン(Windows は画面ありのデスクトップでも)、
自宅の Windows PC(登録した本人だけ。サーバーの側の準備が要り、その道具はこのリポジトリに含まれない)、
その Windows 機を誰のどのセッションが使っているかの黒板(`aiza-board`)、全員のログインの一覧(見るだけ)、表示言語の切り替え。

**共同作業と AI の契約**: 個人契約の規約は、認証情報の共有と、自分のアカウントをほかの人が使えるようにすることを禁じている(Anthropic、OpenAI とも。確認日 2026-12-25)。
共有はアカウントを貸すための機能ではなく、持ち主の仕事を一緒に進めるためのもの。共同作業の相手が送った文は持ち主の契約で処理されるので、相手自身の仕事には、相手のアカウントへの分岐か相手自身の契約を使う。
これは作者の解釈で、提供元に確認したものではない。規約の原文と注意は、上のチュートリアルの基本編「共有」の節にある。

**現状のスコープ**: このリポジトリには、上記2つの仕組み、PWAの
コアフロントエンド(セッション一覧・チャットUI)、そしてセッション管理・
tmux操作を行うバックエンド本体(`bin/aiza-backend`・`bin/aiza-gateway`)の
汎用コアが入っている。サーバー固有の実装(特定ドメイン限定の自己登録、
社内ドキュメントビューア連携など)は「拡張ポイントの実装」という形で
コアから切り離されており、このリポジトリには含まれない——後述の
「バックエンドの拡張ポイント」を参照。「WebAuthnでLinuxのroot権限を
時限式に開閉する」「systemdでuid単位にプロセスをファンアウトする」
「モバイル向けPWAでtmuxセッションを操作するUI」の実装例として読むもの、
という位置づけ。

**外部依存**: `bin/aiza-backend`は、コンテナ内でコマンドを実行するための
別ツール(`sandbox exec`/`sandbox ip`相当のCLI)の存在を前提にしている。
このツール自体は本リポジトリには含まれない。将来的にはこの依存ツール
自体も公開し、Linux/Windows(MSYS2等)で動く形にする計画があるが、
現時点では未着手。

**Docker で試す**: その代わりを仮に用意したデモが`docker/`にある。ゲートウェイ・1人分のバックエンド・PWA をコンテナ1つで動かし、
手元のブラウザでセッション一覧・チャット画面・シェルと Claude Code のセッションを試せる(Google ログインやパスキーは無い)。

```sh
docker build -f docker/Dockerfile -t aiza-demo .
docker run -d --name aiza-demo -p 127.0.0.1:8878:8878 -v aiza-demo-home:/home/demo aiza-demo
# http://localhost:8878/agents/ を開く。詳しくは docker/README.md
```

画面写真付きの手順はチュートリアルの[Docker で試す](https://haselab-net.github.io/aiza/tutorial/docker.html)(English・简体中文あり)。

## このリポジトリについて

**このリポジトリは、実際に稼働しているホスト上のツリーからの
スナップショットである。** 内部リポジトリのコミット履歴は含まれず、
更新は「Snapshot YYYY-MM-DD」という単一のコミットとして、まとめて
反映される。各修正がいつ・どの順で入ったかは公開されない。

コード中にあった「このデプロイ固有のドキュメントへの参照」は、公開時に
一般的な文章へ書き換えてある。機材名(`winbox-a`/`winbox-b`/`linuxbox`)や
外部ツール名(`media-cli`)も同様に中立な仮名で、実在のホスト名ではない。

**製品ではなく実装例**である。サポート・後方互換性・追従の保証は無い。
脆弱性報告の窓口は`SECURITY.md`を参照。

## 何が入っているか

| ファイル | 役割 |
|---|---|
| `bin/aiza-unlockd` | パスキー解錠の信頼の起点。root権限で動く唯一のプロセスで、WebAuthnの検証(`Fido2Server`)とroot用tmuxサーバーの起動/停止を一手に握る。ネットワークに直接触れるプロセス(ゲートウェイやバックエンド)は一切信用せず、検証結果を左右できない。 |
| `bin/aiza-passkey` | パスキーの登録・一覧・失効・状態表示を行うCLI。判定は一切せず、`aiza-unlockd`のUnixソケットへ中継するだけ。 |
| `bin/aiza-proxy-handler` | ソケットアクティベーションされた接続1本ごとに、対象ユーザーの停止中バックエンドを起こしてから中継する。 |
| `bin/aiza-reap-idle` | しばらく使われていないユーザーごとのバックエンドを止める。 |
| `bin/aigw-root-tmux-grant` | パスキー解錠が成立した瞬間だけ、そのユーザーにroot用tmuxサーバーへのアクセスを与える(逆に閉じる)。 |
| `bin/aiza-gateway` | 共有フロントドア。OAuthログイン・PWA配信・per-userバックエンドへのプロキシ。サーバー固有のルート(下記「バックエンドの拡張ポイント」)は`aiza_site_routes`という任意のPythonモジュールに委譲する形になっており、そのモジュール自体は本リポジトリに含まれない。 |
| `bin/aiza-backend` | ユーザーごとのバックエンド。tmuxセッション管理・SSE配信。`sandbox exec`相当の外部CLIに依存する(前述)。 |
| `bin/talkto`・`bin/talkto-remote` | 連携した相手のセッションに文を1つ送るCLI(セッションの中で使う)。ネットワークは使わず、セッションのディレクトリのファイルに1行書いてバックエンドの返事を待つ。`-remote`はssh先のマシン用(bash)。 |
| `bin/aiza-board` | Windows機の黒板を見るCLI(セッションの中で使う)。`talkto`と同じ経路でバックエンドに頼む。書き込みは不要: Windows機の上のセッションと、セッションの中からの ssh/scp/sftp/rsync は、各バックエンドが自分のユーザーの分を3分ごとの点検で自動で載せる(終了・SSH終了・30分以上動きなし)。`use`/`done` はメモを残したいときだけ。 |
| `bin/aiza-port` | 自分の devbox のアプリのページを、番号ごとに、ほかの人へ見せる・やめるCLI(セッションの中で使う)。`talkto`と同じ経路で頼む。開けるのは、どのチャットからでも、バックエンドが出す許可のカードを持ち主が押した時だけ。ssh 先のチャットからは不可。 |
| `bin/aiza-apps-cert` | 箱のページの名前(下の「箱のアプリのページの名前」)の証明書を、人が増えたら取り直す root の道具(`systemd/aiza-apps-cert.timer`)。 |
| `bin/aiza-desk` | チャットの AI が窓口(不具合・要望・配備の依頼)へ出すCLI(セッションの中で使う)。`talkto`と同じ経路でバックエンドに頼み、誰のチャットかはバックエンドが session から決める。devbox・ホスト・root はすぐ送り(10分に5件)、Email の箱は題と本文を見せる許可のカードが出て、許可されるまで送らない(カードはバックエンドが自分で作り、本文はホストが持つ)。ssh 先のチャットと、Email からの配備の依頼は不可。見えない文字は Email では断り、ほかでは消す。利用者ごとに全チャットで1時間20件まで。既知で残っていること: Email の箱は devbox のチャットとして名乗れる口が残っている(talkto の経路の既知の穴)。devbox のチャットから出した報告は、AI が出したものでも窓口がその会話を読める。 |
| `bin/aiza-box-chat` | Email の箱の中で、画面なしの Claude のチャットを動かす中継。箱の中で `claude -p` を起こし、通してよい行だけを外へ渡す。箱を起動する外部のCLIから呼ばれる。 |
| `bin/aiza-box-door.c` | `aiza-box-chat` の手前に置く小さな入口(C)。入出力のパイプを、箱の中のほかのプロセスから開き直せないようにする。Email の箱で画面なしのチャットを使うときだけ要る。作り方は下の「Email の箱の入口」。 |
| `bin/aiza-board-sync` | 黒板を1台にまとめる(root、黒板のあるホストで毎分)。`/etc/aiza/board.json` が `{"role": "feed"}` のホストの書き込みを ssh で取り込み、そのホストには全体の写しを置く(そちらには 📋 を出さない)。 |
| `bin/aiza-login-list` | 全員のClaude Code・Codexのログイン(アカウントのメール・組織・プランだけ、秘密は出さない)を返すrootのCLI。sudoで引数なしで呼ばれ、誰に何を見せるかを`$SUDO_USER`で自分で決める(rootのログインは、呼んだ人のroot階層の窓が開いているときだけ)。 |
| `bin/aiza-agent` | ssh先のマシンで長く動く小さな中継。バックエンドの見回り(画面の取得など)を1本のssh接続のJSON行で受け、ポーリングのたびにプロセスを起こさない。 |
| `bin/aiza-ssh-tmux-watchdog` | ssh先のtmuxサーバーが応答しなくなったのを見つけて立て直す見張り。 |
| `bin/aiza-desktop-tmux-start` | Windows機のログオン中のデスクトップ側でtmuxサーバーを起動するスクリプト(スケジュールタスクから)。画面のあるアプリを動かすセッション用。 |
| `bin/aiza-set-email` | 各ユーザーが自分のGoogleアカウントのメールアドレスを自分のGECOS "Other"欄に自己登録するCLI(`aiza-gateway`はログイン時にこれで発行されたメール↔Unixユーザー名の対応を見る)。`root`への昇格はsudo経由、`etc/sudoers.d/aiza.example`参照。 |
| `systemd/*` | 上記を動かすためのユニット一式(`aiza-gateway.service`・`aiza-backend@.service`含む)。 |
| `systemd/aiza-backend-proxy-generator` | systemdのgenerator。起動時と`daemon-reload`のたびに、ポート21000〜21099ごとの`aiza-backend-proxy-<port>.socket`と、その接続用の雛形`aiza-backend-proxy-<port>@.service`を作る(下記「ソケットアクティベーションによるuid単位のファンアウト」)。`/etc/systemd/system-generators/`に置く。 |
| `etc/tmpfiles.d/aiza-backend.conf` | `/run/aiza-backend/`(ソケットアクティベーション用ディレクトリ)を早期boot時に作る`systemd-tmpfiles`設定。`/etc/tmpfiles.d/`にコピーする。 |
| `etc/sudoers.d/aiza.example` | `aiza-set-email`をNOPASSWDで許可するsudoersルールの例。`/etc/sudoers.d/aiza`として設置(グループ名は自分のデプロイに合わせて変更)。 |
| `requirements.txt` | `aiza-gateway`/`aiza-backend`が必要とするPythonパッケージ。 |
| `static/index.html`・`static/app.js`・`static/manifest.json`・`static/sw.js` | モバイル向けPWAのコアフロントエンド(セッション一覧・チャット画面・tmuxペインの表示/操作・共有・検索)。バックエンドAPI(未公開)への依存はあるが、コード自体にサーバー固有の情報は無い。 |
| `static/i18n.js` | 表示言語(日本語・English・简体中文)。日本語の原文をキーにした辞書と`t()`、静的なHTMLを一度だけ訳す`apply()`。選んだ言語はブラウザ(localStorage)とユーザーごとのバックエンド(`GET/POST /prefs`)に保存する。チャットの中身は訳さない。 |
| `static/outbox-browse.html` | チャットに置かれたフォルダの中を見るページ。 |
| `docker/` | Docker で試すデモ(上の「Docker で試す」)。`Dockerfile`・起動スクリプト・`sandbox`の仮の代わり・デモのログインの拡張・通しのテスト`test.sh`。説明は`docker/README.md`。 |

### フロントエンドの拡張ポイント

`static/index.html`には2つの空のフック(`#site-extra-header-links`・
`#site-extra-auth-rows`)があり、`static/app.js`はページ読み込み時に
`window.aizaSiteExtras.init(...)`(存在すれば)を呼ぶ。`/agents/
site-extras.js`という決まった場所に置いた追加スクリプトがあれば、
サーバー固有の機能をコアの
ファイルを一切変更せずに追加できる——ファイルが無いデプロイでは黙って
404になり、何も変わらない。3Dモデル添付を開く処理も同じ仕組み
(`window.aizaSiteExtras.openModel3d`)で、無ければ素のファイルを
ブラウザ既定の扱いで開く。

表示言語の辞書(`static/i18n.js`)にはコアの画面の文しか入っていない。
`site-extras.js`やサーバー固有のページ(ログイン画面など)は、自分の文の訳を
`window.aizaI18n.define({"site.<名前>": {ja: "…", en: "…", "zh-CN": "…"}})`で足してから
`t("site.<名前>")`/`apply()`を使う。鍵は`<場所>.<名前>`(英小文字と`_`)で、3言語を対等に並べる。変数は`{name}`。
画面の HTML は`data-i18n="<鍵>"`(属性は`data-i18n-title`など)で鍵を書き、`apply()`が埋める。

### バックエンドの拡張ポイント

`bin/aiza-gateway`・`bin/aiza-backend`はどちらも起動時に一度だけ
`try: import aiza_site_routes`(無ければ`None`のまま)し、組み込みの
どのルートにも一致しなかったリクエストをその戻り値へ委譲する
(`aiza_site_routes.handle_get(handler, ctx, path, qs)`のように、
コア側の`sign`/`unsign`等いくつかの関数参照を束ねた小さな`ctx`
オブジェクトを明示的に渡す——両ファイルとも`.py`拡張子を持たない
実行ファイルで、Pythonの通常のimport解決には乗らないため)。
`aiza_site_routes`が存在しなければ、それらのリクエストは単に404に
フォールバックするだけで、コア自体の動作には一切影響しない。

このモジュール自体(社内向けのアカウント自己登録・独自ドキュメント
ビューア連携など、デプロイごとに異なる実装)は本リポジトリには
含まれない——それぞれのデプロイが自分の`aiza_site_routes.py`を
別途用意する前提の拡張ポイントである。

## 設計の要点

### なぜ `sudo` ラッパーではなくデーモンなのか

最初は「決まった動詞だけを許すNOPASSWDのsudoラッパー」として作った。しかし
この方式には構造的な弱点がある:

- ユーザーがargv・環境変数を完全に握ったプロセスがrootで走る。動詞の
  allowlist・引数検証を書くほど、その検証コード自体が攻撃面になる。
- sudoルールがある以上、rootへの経路をアプリケーション経由に限定できない。
  そのUnixアカウントとして動く**何でも**(SSH鍵ログイン、cron)が
  パスワード無しでrootになれてしまう。

今の方式は逆で、**sudoルールは1行も無く、ユーザーが引数を渡すroot側の
プログラムも存在しない**。`aigw-root-tmux@<user>.service`という、ただの
`tmux -D -S ...`サーバー(rootで動くだけの何の変哲もないtmux)を用意しておき、
`aiza-unlockd`がWebAuthnの検証に成功した15分間だけ、そのソケットへの
アクセス権(tmuxの`server-access`ACL + ファイルパーミッション)を
`aigw-root-tmux-grant`で与える/剥奪する。ユーザーが動かせるのは
ただのシェルであり、あらかじめ用意された「rootにできる動詞」の集合ではない。

### 検証結果をどこで計算するか

ネットワークに直接触れるプロセス(ゲートウェイは無権限ユーザーで動き、
バックエンドはリクエストしたUnixユーザーで動く)のどちらも、WebAuthnの
アサーションが妥当かどうかを判定しない。判定するのは`aiza-unlockd`
だけで、これはネットワークから見えない(Unixドメインソケットのみ)。
ゲートウェイ/バックエンドが仲介するのは、ブラウザの
`navigator.credentials.*` が作った不透明なJSONのやり取りだけ——
もしゲートウェイやバックエンドの脆弱性を突かれても、`aiza-unlockd`の
署名検証(WebAuthn認証器の秘密鍵はデバイスの外に出ない)を偽造すること
はできない。

`/run/aiza-unlockd.sock` はあえて`0666`(誰でも接続できる)にしてある。
接続できても「ここに資格情報があるが妥当か」と**尋ねられる**だけで、
状態を変える動詞はすべて`SO_PEERCRED`で呼び出し元の実uidを見て
本人(かroot)以外を拒否する。ソケットのパーミッションではなく、
この署名検証とuidチェックの組み合わせが実際の境界になっている。

### ソケットアクティベーションによるuid単位のファンアウト

1ユーザー1バックエンドプロセスを、そのユーザーがアクセスしたときだけ
systemdに起動させたい。`aiza-backend-proxy-<port>.socket`
(`port = 21000 + (uid - 1000)`)がuidごとに1つずつあり、
接続が来ると`aiza-proxy-handler`が実際のバックエンドソケットへ中継する
(存在しなければ`systemctl start`で起こしてから)。

ソケットはポートごとに別の雛形(`aiza-backend-proxy-<port>@.service`)を持つ。
`Accept=yes`のAF_UNIXソケットは、接続ごとのサービスを
`<雛形>@<n>-<相手のPID>-<相手のUID>.service`と名付ける(`n`はソケットごとの
受け付け数)。100個のソケットが1つの雛形を共有すると、ゲートウェイという
1つのプロセスから2つのポートへの接続は`n`が同じなら同じ名前になり、
先の接続が開いている間、後のソケットが`Device or resource busy`でfailedになる。
起動直後は全ソケットの`n`が0から揃って始まるので、すぐに起きる。
100組のユニットはgenerator(`systemd/aiza-backend-proxy-generator`)が作るので、
直すのは1か所でよい。

素朴に「リクエストごとに新規TCP/Unix接続」だと、1回のページ読み込みで
添付が100枚あれば100本超の接続バーストになり、systemdの既定の
`TriggerLimitBurst`/`MaxConnections`にすぐ当たって
`Trigger limit hit`でソケット自体がfailedに落ちる(復旧しない)。
対策は3つ同時: (1) ゲートウェイ側で接続をポートごとに使い回すプール、
(2) 上限自体も余裕を持って引き上げる、(3) 完了したインスタンスの
自動回収(`CollectMode=inactive-or-failed`、`socat`のBroken pipeを
`SuccessExitStatus`で正常終了扱いにする)。どれか1つでは足りない。

## 導入時に必要な設定

### Python実行環境

`aiza-gateway`/`aiza-backend`の1行目(shebang)は`/opt/aiza/venv/bin/python3`
に固定してある。この通りの場所にvenvを作れば、シェバンを書き換える必要は無い:

```sh
python3 -m venv /opt/aiza/venv
/opt/aiza/venv/bin/pip install -r requirements.txt
```

`google-auth-oauthlib`/`google-auth`は`aiza-gateway`のOAuthログイン処理が
直接importする必須の依存(無いとログインできない)。`pywebpush`は
`aiza-backend`がtry/exceptで囲んで遅延importしており、無ければWeb Push
送信を静かにスキップするだけの任意の依存。

### 専用システムユーザーとCookie署名鍵

```sh
useradd --system --no-create-home --shell /usr/sbin/nologin aiza
mkdir -p /etc/aiza
openssl rand -base64 32 > /etc/aiza/cookie_secret
chown aiza:aiza /etc/aiza/cookie_secret
chmod 600 /etc/aiza/cookie_secret
```

`aiza-gateway`はこのファイルを無条件に読む(`Path(...).read_bytes()`)。
セッションCookieのHMAC署名鍵なので、**存在しないとログインが機能する
以前にクラッシュする**。値を変えると既存の全セッションが即座に無効になる。

### Web Push用VAPID鍵ペア(任意)

```sh
/opt/aiza/venv/bin/python3 <<'EOF'
from py_vapid import Vapid02, b64urlencode
from cryptography.hazmat.primitives import serialization

v = Vapid02()
v.generate_keys()
v.save_key("/etc/aiza/vapid_private.pem")

raw_pub = v.public_key.public_bytes(
    serialization.Encoding.X962,
    serialization.PublicFormat.UncompressedPoint,
)
with open("/etc/aiza/vapid_public.txt", "w") as f:
    f.write(b64urlencode(raw_pub))
EOF
chmod 644 /etc/aiza/vapid_private.pem /etc/aiza/vapid_public.txt
```

（`py_vapid`は`pywebpush`が依存として引き込む。`vapid_public.txt`は
ブラウザの`PushManager.subscribe()`にそのまま渡す生の楕円曲線点の
base64url表現で、`save_public_key()`が書き出すPEM形式とは別物なので
注意。）このペアが無くても`aiza-gateway`は`/agents/api/vapid-public-key`を
404で返すだけで、コア機能(ログイン・セッション操作)には影響しない
——Web Pushだけが使えなくなる。

### 自己登録用sudoersルール

```sh
cp etc/sudoers.d/aiza.example /etc/sudoers.d/aiza
# ファイル内の %sandboxusers を、自分のデプロイでaizaを使わせたい
# グループ名に置き換える
chmod 440 /etc/sudoers.d/aiza
visudo -c -f /etc/sudoers.d/aiza
```

### systemdユニットの設置

```sh
cp systemd/*.service systemd/*.timer /etc/systemd/system/
install -d /etc/systemd/system-generators
install -m 755 systemd/aiza-backend-proxy-generator /etc/systemd/system-generators/
cp etc/tmpfiles.d/aiza-backend.conf /etc/tmpfiles.d/aiza-backend.conf
systemd-tmpfiles --create
systemctl daemon-reload        # generator が aiza-backend-proxy-<port>.socket を作り sockets.target に入れる
systemctl enable --now aiza-gateway.service aiza-unlockd.service \
  aiza-reap-idle.timer
# aiza-backend@<user>.service はソケットアクティベーションで起きるので enable しない。
# ソケットは次の起動から自動で listen する。今すぐ使うなら:
for port in $(seq 21000 21099); do
  systemctl start "aiza-backend-proxy-${port}.socket"
done
```

`port = 21000 + (uid - 1000)`という前提(`aiza-backend-proxy-<port>.socket`
の対応するuid範囲)は`aiza-gateway`側のコードにハードコードされている。
別の割り当てにしたい場合はそちら側の定数も合わせて変える必要がある。

### リバースプロキシ・TLS(このリポジトリの範囲外)

`aiza-gateway`自体は`127.0.0.1:8878`で平文HTTPをlistenするだけで、TLS
終端は行わない。**WebAuthnはHTTPS(またはlocalhost)を要求し、Google
OAuthのredirect URIも実在するHTTPSのURLでなければならない**ため、実際に
動かすにはnginx等のリバースプロキシで`/agents/`を`127.0.0.1:8878`へ
そのまま(パスを剥がさずに)中継し、TLSを終端する設定が別途必要——
具体的な設定例は本リポジトリの範囲外。SSE(`text/event-stream`)を使うため
`proxy_buffering off`相当の設定が要る点にだけ注意。

### 箱のアプリのページの名前(任意)

箱(devbox・Email の箱)の中で動くアプリのページを`/sandbox/port<N>/`などでブラウザに中継するとき、AI座 と同じ名前で
出すと、そのページは開いた人として AI座 を操作できる。そこで、**既定では中継しない**(`sandbox-auth`が断る)。開ける形は2つ:

- `AIZA_APPS_BASE=apps.example.com`(勧める): 持ち主と箱の種類ごとに別の名前(`https://<札>.apps.example.com/sandbox/port<N>/`)で出す。
  AI座 のログインからそのつど切符で入り、ログアウトは次の要求から効く。ほかの人には、`AIZA_SANDBOX_OTHERS=1`のとき、
  持ち主が開けた番号だけが見える(チャットの AI が`aiza-port open <番号>`で頼み、持ち主がカードで、パスキーを確かめて許可する。設定の画面に一覧と「閉じる」)。
  `AIZA_SANDBOX_OTHERS`は、`AIZA_APPS_BASE`が無ければ何もしない。
- `AIZA_SANDBOX_SAME_ORIGIN=1`: AI座 と同じ名前のまま、自分の箱だけ。上の危なさを承知の上で。

`AIZA_APPS_BASE`には、AI座 の名前(受信箱の名前も)と同じ物・その親は使えない(gateway が使わず、起動の時にログへ書く)。
Safari 16.3 までは、ほかの名前のページに置かれた画像・script の GET が、開いた人の印つきで届く(要求の出どころをブラウザが言わないため)。

`AIZA_APPS_BASE`の用意: ①DNS に`*.apps.example.com`をこのホストへ向けて1行 ②`/etc/aiza/apps.env`に`AIZA_APPS_BASE=…`を書き、
gateway の unit に`EnvironmentFile=-/etc/aiza/apps.env`(`AIZA_SANDBOX_OTHERS`も同じ所) ③`etc/nginx/`の`aiza-apps-maps.conf`・
`aiza-apps-acme.conf`と`aiza-apps-proxy.conf`を置いて reload ④`aiza-apps-cert --now` ⑤`aiza-apps.conf`を有効にして reload
⑥前からの`/sandbox/…`があれば`aiza-box-go.conf`・`aiza-box-go-location.conf`で新しい名前へ送る。置き場所は各ファイルの1行目。

### Google Cloud ConsoleでのOAuthクライアント作成(手作業)

`/etc/aiza/oauth_client.json`の`client_id`/`client_secret`は、Google Cloud
ConsoleでOAuth 2.0クライアントID(種別: ウェブアプリケーション)を作成し、
承認済みのリダイレクトURIに`https://<public_host>/agents/oauth2callback`を
登録して取得する。コマンドで再現できない手作業。

### WebAuthn設定

`aiza-unlockd`/`aiza-passkey` は WebAuthn の Relying Party 情報を
`/etc/aiza/webauthn.json` から読む(このリポジトリには実ファイルを含めない):

```json
{
  "rp_id": "example.com",
  "rp_name": "aiza root unlock (example.com)",
  "origin": "https://example.com"
}
```

- `rp_id`/`origin` は実際にこのサービスを配信するドメインと一致している
  必要がある(WebAuthnの検証がその場で失敗する)。
- 一度登録したパスキーは`rp_id`に紐づくため、**運用開始後にこの値を
  変えると既存のパスキーが全て無効になる**。

### OAuthクライアント設定

`aiza-gateway`はGoogle OAuthのクライアント情報を`/etc/aiza/oauth_client.json`
から読む(このリポジトリには実ファイルを含めない):

```json
{
  "client_id": "YOUR_CLIENT_ID.apps.googleusercontent.com",
  "client_secret": "YOUR_CLIENT_SECRET",
  "public_host": "example.com"
}
```

- `public_host`は省略可——省略時はホストの`socket.getfqdn()`を使う。
  OAuthのredirect URI等に使うホスト名を明示したい場合にだけ指定する。

### SSH経由マシン設定(任意)

`aiza-backend`は、SSH経由でも操作したい追加のマシンがあれば
`/etc/aiza/ssh_machines.json`から読む(このリポジトリには実ファイルを
含めない。ファイルが無ければ空のまま——この機能を使わないデプロイでは
単に無視される):

```json
{
  "example-machine": {
    "tmux": "/usr/bin/tmux",
    "bash": "/usr/bin/bash",
    "claude": "/home/you/.local/bin/claude"
  }
}
```

### 鍵を共有する Linux 機(任意)

`ssh_machines.json`で`per_user`と`keyshare`の両方を付けた Linux 機へは、管理者の SSH 設定(`/opt/aiza-ssh/config`)の
決まった項目だけを信じてつなぐ。どの項目か、そこに書いてよいアカウントはどれかは`/etc/aiza/keyshare-admin.json`
(root の持ち物で、ほかの人が書けないこと)に置く。ファイルが無い・形が違うときは、つながない:

```json
{"host": "gpubox", "user": "ops", "jump_users": ["ops"]}
```

`jump_users`は、前に踏み台があるときに踏み台側で許すアカウント。機械が2台以上あるときは`host`を`["gpubox", "gpubox2"]`のように並べる
(`user`・`jump_users`は共通)。

### 音声の文字起こし(任意)

`/etc/aiza/stt.json`に文字起こしのサーバーの場所を、`/etc/aiza/lm-stt.key`にその鍵を置くと、声を文字にする
中継が使える。`stt.json`が無い・形が違うときは、この機能は無い(404):

```json
{"base": "https://speech.example.com", "asr": "/asr", "health": "/health", "wake": "/wake"}
```

`wake`は省ける(サーバーの機械を起こす口があるときだけ)。

### Email の箱の入口(任意)

Email の箱で、画面なしの Claude のチャットを使うときだけ要る(ほかのチャットと、Docker のデモには要らない)。
`bin/aiza-box-door.c`を静的リンクで作り、箱のイメージの`PATH`の通った所に、**root の持ち物・`0711`**(箱の利用者が、動かせるが読めない)で置く。
読める形で置くと守りにならないので、起動を断る。C のコンパイラと静的な libc が要る(Debian なら`gcc`と`libc6-dev`)。

```sh
gcc -O2 -static -Wall -Wextra -Werror -o aiza-box-door bin/aiza-box-door.c
install -o root -g root -m 0711 aiza-box-door <箱のイメージ>/usr/local/bin/aiza-box-door
```

箱を起動する外部のCLI(このリポジトリには含まれない)は、中継を次の形で起こす:
`podman exec -i <箱> aiza-box-door python3 -I <aiza-box-chat の場所> -- claude … -p …`。
作った物の確かめは`tests/test_box_chat.py`(`gcc`があれば、この作り方で作って動かす)。

### 相手の番に読ませてよい文書の置き場(任意)

共有の相手の番に Email の箱の中で読めるのは、共用の道具と文書の決まった置き場だけ。ほかにも読ませてよい置き場があれば
`/opt/sandbox-shared/aiza/guest-readable.json`に`{"dirs": ["/usr/share/our-docs"]}`の形で書く(箱の中から書けない所に置くこと)。

### 既知の制限

- **コンテナ実行基盤(`sandbox`)が無い**: `shell`/`claude-tui`/`claude`の
  各プリセットはコンテナ内でコマンドを実行する外部CLIに依存しており
  (前述「外部依存」)、これが無いままではセッション作成自体が失敗する。
  動作を確かめるだけなら`docker/`のデモを使う(`docker/sandbox`が、そのコンテナの中で
  利用者として実行する仮の代わりをする)。
- **「Kill Chrome」ボタンは動かない**: `aiza-backend`のコードには、
  ヘッドフルChromeのデバッグセッションを止めるボタンの実装
  (`chromedbg-kill-own`をsudo経由で呼ぶ、`chrome-debug@<user>.service`を
  操作する)が残っているが、その対象となる`chrome-debug@`サービス一式・
  `chromedbg-*`ツール自体は全く別のデバッグ用サブシステムで本リポジトリ
  には含まれない。押しても失敗するだけで、ログイン・セッション操作等の
  中核機能には影響しない。

## ライセンス

MIT — `LICENSE` を参照。

### 第三者の部品

このリポジトリに入っている、ほかの人が作った物。版と入手元は`static/vendor/README`と`static/fonts/README`にある。

| 部品 | 使っている所 | ライセンス(全文) |
|---|---|---|
| Preact | `static/vendor/preact*.js` | MIT(`static/vendor/LICENSE-preact`) |
| htm | `static/vendor/htm.umd.js` | Apache-2.0(`static/vendor/LICENSE-htm`) |
| Lucide | 画面のアイコン(`static/icons.js`・`static/icons.html`・`static/style.css`・`email-digest/digest/icons.js`) | ISC(`static/vendor/LICENSE-lucide`) |
| Tailwind CSS | 作った CSS(`static/style.css`・`email-digest/digest/shadcn.css`) | MIT(`static/vendor/LICENSE-tailwindcss`) |
| shadcn/ui | 見た目の値と形(`static/tw.css`・`static/md-view.css`と、そこから作った CSS) | MIT(`static/vendor/LICENSE-shadcn`) |
| Geist | 書体(`static/fonts/`) | SIL OFL 1.1(`static/fonts/LICENSE-geist.txt`) |
| acorn | 試験だけ(`tests/vendor/acorn.js`) | MIT(`tests/vendor/LICENSE-acorn`) |

新着まとめだけを入れても付いてくるよう、Lucide・Tailwind CSS・shadcn/ui の許諾の文は`email-digest/digest/`にも置いてある。
`requirements.txt`の Python の部品と、Docker のイメージに入る物(Claude Code など)は、入れるときにそれぞれの配布元から取る。
