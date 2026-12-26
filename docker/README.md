# Docker で試す(デモ)

aiza のゲートウェイ・1人分のバックエンド・PWA を、コンテナ1つで動かす。手元のブラウザ(PCでもスマホの開発者表示でも)で、
仕事の画面(セッションとフォルダ)・チャット画面・ターミナル画面・Claude Code のセッションを試せる。**試すためのもので、本番の構成ではない。** 画面写真付きの手順は`docs/tutorial/docker.html`(GitHub Pages では https://haselab-net.github.io/aiza/tutorial/docker.html )。

```sh
# リポジトリの一番上で
docker build -f docker/Dockerfile -t aiza-demo .
docker run -d --name aiza-demo -p 127.0.0.1:8878:8878 -v aiza-demo-home:/home/demo aiza-demo
# ブラウザで http://localhost:8878/agents/ を開き、「Log in as the demo user」
```

- **ログイン**: Google のログインは無い。ページを開ける人は誰でも、ただ1人のデモの利用者(`demo`)になる。だからポートは
  **`127.0.0.1:` を付けてホストのループバックにだけ出す**(付けないと、同じネットワークの誰でも入れる)。
  離れたサーバーで動かすときも、ポートは外に出さず、手元から`ssh -L 8878:127.0.0.1:8878 <サーバー>`でつないで開く。
  デモのログインは、アドレスが`localhost`・`127.0.0.1`・`[::1]`のときだけ通す(別の名前で開くなら`-e AIZA_DEMO_HOSTS=名前,名前`)。
- **ブラウザ**: Chrome・Firefox・Edge で開く。セッションの Cookie に`Secure`が付いているので、`http://localhost`では Safari はログインを受け取らない。
- **始められるセッション**: 一覧の一番下、「チャットを始めるには →」の右の ☰ の「チャットを始める」で開く始める画面の2つの選択肢(何を動かすか × どこで動かすか)で、「Claude」(Claude Code との会話。端末の画面は出さず、チャットで話す)または「Shell」× 「devbox」。
  「Codex」はイメージに入っていない。場所の「ルート」はパスキーで開く窓が要るので使えない。「ホスト」と「mailbox」(Email の箱)はこのコンテナ自身なので、窓なしで使える(新着まとめが使う)。
- **Claude Code**: イメージに入っている(`--build-arg WITH_CLAUDE=0` で外せる)。初回は「Claude」を始めると、代わりに「Claude ログイン」のチャットが開くので、そこでログインする。ログインと作業ファイルは `/home/demo` にあるので、上の `-v aiza-demo-home:/home/demo` を付ければ
  コンテナを作り直しても残る。
- **仕事の木**: コンテナの中で木の置き場(`aiza-tree-store`)が動く。木は `/var/lib/aiza-tree` にあり、コンテナを作り直しても残すなら `-v aiza-demo-tree:/var/lib/aiza-tree` も付ける。
  利用者は1人なので、共有の相手はいない。Discord への知らせは出さない。
- **新着まとめ(📨 新着のタブ)**: 自分の Gmail・Google カレンダーの新着を Claude が読んでまとめる。研究室の Email の箱の代わりに、このコンテナ自身が箱になる
  (`~/mailbox`。箱の中の Claude のセッションもここで動く)。始め方は「新着」のタブの準備の画面で、上から順に:
  1. 使うもの(Gmail・カレンダー)と名前を選ぶ。
  2. **自分の Google の OAuth クライアントを置く**: [Google Cloud Console](https://console.cloud.google.com/) でプロジェクトを作り、
     「API とサービス」で Gmail API と Google Calendar API を有効にする。「OAuth 同意画面」を作り(外部、自分のアドレスを連絡先に)、
     公開ステータスを「本番環境」にする(「テスト」のままだと7日でログインが切れる。自分だけが使うので審査は要らず、承認のときに「確認されていないアプリ」の警告が出るので、詳細から進む)。
     「認証情報」で OAuth クライアント ID を「デスクトップアプリ」で作り、JSON をダウンロードして、準備の画面に貼る。
  3. Gmail・カレンダーにログインする(承認のページを開き、読ませたいアカウントで承認する。戻り先は `http://localhost:8878/gdrive`)。
     `-p` で 8878 以外のポートに出したときは、`-e AIZA_PORT=<そのポート>` も付ける(戻り先がそのポートになる)。
  4. 新着まとめ用の Claude にログインする(箱の Claude は `~/mailbox` に別にログインする)。
  5. 「▶ 新着まとめを動かす」。まとめのページが起き、30 分ごとに新着を読む(`-e DIGEST_CHECK_MINUTES=<分>` で変えられる)。
  トークンとまとめは `/home/demo/mailbox` にあるので、`-v aiza-demo-home:/home/demo` で残る。研究室のホストでの形は `email-digest/README.md`。
  将来、公開用の OAuth クライアントが Google の審査に通ったら、`-e AIZA_GOOGLE_CLIENT=<そのクライアントの JSON のパス>` で2の手順が要らなくなる。
- **止める・消す**: `docker stop aiza-demo` / `docker rm aiza-demo`(`docker volume rm aiza-demo-home` でデータも。仕事の木を残していれば `aiza-demo-tree` も)。
- **確かめる**: `docker/test.sh` がイメージを作って起動し、ログイン・シェルのセッション・入力と画面・仕事の木・新着まとめの準備とページ・Claude のログインの案内と会話の始まりまでを確かめる
  (`WITH_CLAUDE=0 docker/test.sh` で Claude Code を外して速く)。Docker の要らない部分は `tests/test_docker_demo.py`、イメージに入る物の不足は `tests/test_docker_images.py`(新着まとめは `ext/digest/tests/test_digest_images.py`)。公開デモの部屋のイメージ(`room/Dockerfile`)は、部屋を開いてから `demo-host/aiza-demo-check` で確かめる。

## 本番の構成との違い

| 本番 | デモ |
|---|---|
| Google OAuth でログインし、メールアドレスから Unix ユーザーを引く | `docker/ext/demo/` の拡張が `/agents/demo-login` で `$AIZA_DEMO_USER` としてログインさせる(この拡張はデモのイメージにだけ入る) |
| 利用者ごとのバックエンドを systemd のソケットアクティベーションで起こす(`aiza-backend-proxy-<port>.socket` と `aiza-proxy-handler`) | `entrypoint.sh` がバックエンドを1つ起動し、`socat` で `/run/aiza-backend/<port>.sock` からつなぐ |
| セッションのコマンドは利用者ごとのコンテナで動く(`sandbox exec`) | `docker/sandbox` が代わりをする: そのコンテナの中で、利用者として、`HOME=$HOME/sandhome` で動かす(tmux は別のソケット) |
| ゲートウェイは 127.0.0.1 で待ち、手前の nginx 等が TLS を終える | ゲートウェイはコンテナの中で 0.0.0.0(`AIZA_GATEWAY_HOST`)、外へはループバックだけに出す。TLS は無い(localhost なので PWA・Cookie は動く。Safari を除く) |
| mailbox(Email の箱)は別のコンテナ。ホスト・ルートで動くセッションはパスキーで開く窓が要る | 箱もホストもこのコンテナ自身(`docker/sandbox`の`box`)で、窓は要らない(`AIZA_HOST_IS_SANDBOX`)。ルートは無い |
| ssh の機械、自宅の PC、Web Push | 無い(VAPID の鍵も無い。画面にボタンが出ても使えない) |

コンテナの中では、デモの利用者のセッションとバックエンドが同じ箱にいるので、本番のような「利用者のコンテナ」と「ホスト」の隔たりは無い。
**信頼できない人に触らせない**こと(デモの利用者のシェルが、そのままコンテナの中のシェルになる)。
**ポートは必ず `-p 127.0.0.1:…` で出す。** `-p 8878:8878` のように付けないと、同じネットワークの誰でもログインの確かめ(Host の名前)を自分で書いた値で通れて、
あなたとしてシェルを使い、新着まとめを動かしていれば Gmail・カレンダーまで扱える。
**新着まとめの箱の Claude は、外から来たメールを読み、あなたと同じ利用者で、確かめなしに(`--dangerously-skip-permissions`)動く。**
研究室のホストと違って箱が別の容器ではないので、メールに仕込まれた指示に乗ると、ホームの全部・Gmail とカレンダーのトークン・OAuth クライアントの秘密・
AI座 のバックエンドに届く。大事なものを置いたコンテナで新着まとめを動かさないこと。
同じ理由で、デモにログインしたブラウザで**信頼できないページを開いたままにしない**(同じ機械の別のポートのページは、Cookie の上では同じサイトに当たる)。

## ファイル

| ファイル | 役割 |
|---|---|
| `Dockerfile` | イメージ(Debian、Python の venv、tmux、socat、任意で Claude Code のネイティブ版)。デモの利用者は uid 1000 |
| `start-tree-store` | 仕事の木の置き場を起動する(初めてのときだけ、知らせの台帳を作る)。公開デモの部屋も使う |
| `entrypoint.sh` | 木の置き場・バックエンド・中継・ゲートウェイを起動し、どれかが終わったらコンテナを止める。Cookie の署名鍵はコンテナごとに作る |
| `sandbox` | `sandbox exec`・`sandbox ip` の代わり(ほかの使い方は失敗する) |
| `ext/demo/gateway.py` | デモのログイン(上) |
| `static/login.html`・`static/not_configured.html` | ログイン前のページ(デモのログインへのボタン) |
| `test.sh` | 上の「確かめる」 |
