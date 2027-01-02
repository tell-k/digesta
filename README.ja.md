# digesta

[English](README.md) | 日本語

会議や勉強会の録画と文字起こしから、議事録・グラレコ・ダイジェスト動画を作る [Agent Skill](https://agentskills.io/)。名前はラテン語で「整理してまとめたもの」。

- **議事録**: 決定事項や発表の要点をまとめた文書
  - Markdown、指定すれば docx(`<名前>_summary.md`)
- **グラレコ画像**: 内容を1枚にまとめた画像
  - PNG(`<名前>_graphic_4k.png`、`_1920.png`)
- **ダイジェスト動画**: 発言者本人の声の切り抜きに、字幕、ナレーション付きのカード、BGM を付けた数分の動画
  - mp4(`<名前>_digest.mp4`、1920x1080)
  - 字幕データ SRT / VTT(mp4 と同じ名前の `.srt`、`.vtt`)。焼き込んだ字幕と同じ文と時刻。YouTube などに字幕として上げる用
- **縦型のショート動画**(頼んだときだけ): 録画の場面を 1080x1920 の動画にする。スライドと登壇者を上下に並べるか、話す人の顔を追って縦に切る。話した所まで色が変わる字幕付き(`<名前>_short_<場面>.mp4`)
- **スライド資料**(頼んだときだけ): 要旨、論点ごとの根拠、決定事項と TODO を並べた、配って読んでもらう資料
  - 文字・表・図形を PowerPoint でそのまま直せる pptx と、PDF(`<名前>_deck.pptx`、`.pdf`)

スタイル(設定の `style` で切り替え。同じ内容を別のスタイルで出し直せる):

- `doodle`: 手描き風、キャラクターあり(勉強会向け)
- `business`: 白地・ゴシック体・直線、キャラクターなし(会議や報告向け)
- `pop`: カラフルな議事録風。人物のイラストは Gemini の画像生成で作る
- `mono`: 黄・黒・グレーの3色だけ
- `breeze`: ビジネス寄りだが明るくカジュアル。淡いブルーグレーの地に白い角丸パネル、黄色のマーカー、丸ゴシック、キャラなし
- `civic`: 行政の説明資料のような端正な見た目。白地に濃い青 1 色と生成りの面、Noto Sans JP、キャラなし。色と書体はデジタル庁デザインシステム(DADS)の値をもとにしている(出典: デジタル庁デザインシステムウェブサイト https://design.digital.go.jp/dads/ をもとに作成。デジタル庁が作ったものではない)
- `cozy`: やわらかい図解風。生成りの紙に太い黒の角丸の枠、極太のゴシック、黄・ミント・水色・紺の面、黒い縁取りのフラットなピクトグラムと人物(SVG の線画)
- `sorbet`: 明るく軽い見た目。淡い桃色の紙に珊瑚・山吹・空色の 3 色と濃い灰の文字、太字のゴシック、左上の 3 色の小さな丸、題の下の細い罫線、薄い色の面に色の番号の札。線画のピクトグラム、キャラなし
- `lilac`: すっきり読ませる見た目。淡い青紫の地に大きな角丸の白いカード、濃い紺の文字に藤紫の 1 色、題は読点のあとを藤紫に、番号は藤紫の札、箱は薄い藤紫、結論の箱だけ藤紫で塗る。線画のピクトグラム、キャラなし

同じ架空の勉強会(`skills/digesta/assets/examples/study/`)を各スタイルでグラレコにした見本(描画元は `previews/<スタイル>.html`。doodle は `examples/study/grareco.html`):

| doodle | business |
|---|---|
| ![doodle](previews/doodle.png) | ![business](previews/business.png) |
| **pop** | **mono** |
| ![pop](previews/pop.png) | ![mono](previews/mono.png) |
| **breeze**(架空のプロダクト定例。`previews/breeze.html`) | **civic**(同じ定例。`previews/civic.html`) |
| ![breeze](previews/breeze.png) | ![civic](previews/civic.png) |
| **cozy**(同じ定例。`previews/cozy.html`) | **sorbet**(同じ定例。`previews/sorbet.html`) |
| ![cozy](previews/cozy.png) | ![sorbet](previews/sorbet.png) |
| **lilac**(同じ定例。`previews/lilac.html`) | |
| ![lilac](previews/lilac.png) | |

作り直し:

- 内容はすべてテキストで持つ(議事録、ナレーション原稿、カット表、ルール)
- テキストを直して同じコマンドを実行すると、関係する部分だけが作り直される

## システム構成

![システム構成図。番号は、会議を指定してから成果物ができるまでの流れ](docs/img/architecture.ja.svg)

番号は、会議を指定してから、議事録・グラレコ・動画ができるまでの流れを表す。

| 番号 | 流れ | 中身 |
|---|---|---|
| 1 | ユーザー → エージェント | 会議のフォルダと、作るもの(議事録・画像・動画・スライド資料)を伝える |
| 2 | 会議のフォルダ → 取り込み | 文字起こしを読みやすい形にし、録画から音声と画面の一覧を取り出す。文字起こしがなければ、手元の faster-whisper で起こす |
| 3 | 取り込み → エージェント | 文字起こしと画面を見て、内容をつかむ |
| 4 | エージェント → 正本のテキスト | 議事録、グラレコ、カット表、ナレーション原稿などを `digest/` に書く |
| 5 | 正本のテキスト → ビルド | `digest.py` が、頼まれたものを作る。動画では、録画から切り抜く場面もここで読む |
| 6 | ビルド ⇄ Gemini API | 動画のときだけ、ナレーションの原稿と BGM の指示を送り、音声を受け取る |
| 7 | ビルド → 成果物 | 議事録、画像、動画、スライド資料を `output/` に出す |
| 8 | 成果物 → エージェント | 数字や人名、画像の文字、ナレーションの読み、動画の切れ目を確かめてから報告する |

図の読み方は次のとおり。

- 録画は手元のマシンで処理し、Gemini API には送らない。ただし、エージェントが読んだ文字起こしや画面は、使うエージェントの提供元に送られる。
- 6 は、`external_api: allow` のときだけ動く。`deny` なら macOS の音声で、BGM なしになる。`allow` のときは、8 で読みを確かめるために、合成した声も Gemini API に送る。
- 点線は、できたあとの直し。テキストを直して作り直すと、変わった部分だけがやり直しになる。
- 図にないもの: `pop` スタイルとワイプのキャラクターの絵も、Gemini で作る。何を送るかは「外部送信」を参照。

## 必要なもの

### 必須

- **Agent Skills に対応したエージェント**
  - [Claude Code](https://code.claude.com/) で動作確認。Codex なども使えるはず(シェルコマンドの実行と画像の読み取りができること)
- **macOS**
  - 動作確認した唯一の OS(Intel、Apple シリコン)。Linux は未確認
  - `say` によるナレーションは macOS のみ
- **[uv](https://docs.astral.sh/uv/)**(`brew install uv`)
  - Python スクリプトの実行。依存(PyYAML、Playwright、Pillow、faster-whisper、imageio-ffmpeg)は自動で入る
- **[ffmpeg](https://ffmpeg.org/)**(`brew install ffmpeg`)
  - 動画と音声の処理
  - Homebrew 版には字幕の焼き込みに使う libass がない。その場合は、uv が自動で入れる imageio-ffmpeg に同梱の ffmpeg を使うので、追加の準備は要らない
- **Gemini API キー**
  - ナレーション(Gemini TTS)と BGM(Lyria)。Lyria は課金が有効なキーが必要
  - ないとき: `external_api: deny`(ナレーションは macOS の `say`、BGM なし)にするか、`narration: voicevox` / `bgm: none` にする
  - 議事録とグラレコには要らない。設定は「使い方」の 1

### 任意

- **[pandoc](https://pandoc.org/)**(`brew install pandoc`)
  - docx の文字起こし(Gemini メモ、Teams の文字起こしなど)の取り込み、議事録の docx 出力
- **[LibreOffice](https://ja.libreoffice.org/)**(`brew install --cask libreoffice`)
  - スライド資料の PDF 出力。ないときは pptx だけ作る
- **Docker と [VOICEVOX エンジン](https://voicevox.hiroshiba.jp/)**
  - ローカルで日本語のナレーションを作る(`narration: voicevox`。クレジット表記が必要)
  - 入れ方: `docker run -d --name voicevox_digesta -p 127.0.0.1:50021:50021 voicevox/voicevox_engine:cpu-latest`

## インストール

- 標準的な Agent Skill(`skills/digesta/SKILL.md`)なので、Claude Code、Codex など skill に対応したエージェントで使える
- 1 つのエージェントにはどちらか一方の方法で入れる(両方入れると、Claude Code では skill が 2 つ並ぶ)

### どのエージェントでも: `npx skills`

[skills CLI](https://github.com/vercel-labs/skills) で入れる。

```
npx skills add tell-k/digesta                 # 今のプロジェクトに入れる(エージェントは対話で選ぶ)
npx skills add tell-k/digesta -g -a codex     # Codex 用に全体へ(~/.agents/skills/)
npx skills add tell-k/digesta -g -a claude-code
```

### Claude Code: プラグイン

マーケットプレイス [tell-k/agent-skills](https://github.com/tell-k/agent-skills) を追加してからインストールする。

```
/plugin marketplace add tell-k/agent-skills
/plugin install digesta@tell-k
```

- 更新: `/plugin marketplace update tell-k` のあと `/plugin` から
- 手元のクローンを直接読み込む: `claude --plugin-dir /path/to/digesta`

## 使い方

### 1. Gemini API キーを設定する

動画のナレーションと BGM に使う(議事録とグラレコだけなら要らない)。プロジェクトのフォルダ(リポジトリ直下。例: `tech-lunch/`)に `.env` を作る。

```
GEMINI_API_KEY=ここにキー
```

- git で管理しているなら `.gitignore` に `.env` を入れる
- キーはチャットに貼らない

### 2. skill を呼ぶ

会議のフォルダを並べたプロジェクトのフォルダ(例: `tech-lunch/`)をエージェントで開いて skill を呼ぶ。

- Claude Code: `/digesta`(`npx skills` で入れたとき)、`/digesta:digesta`(プラグインで入れたとき)
- Codex など: skill を指定する(`$digesta` など)
- コマンドを使わず「012 の議事録を作って」「ナレーションを直したから動画を更新して」と頼んでもよい

```
/digesta <会議のディレクトリ> [minutes|image|video|all] [--fresh] [直したい内容]
```

例:

- `/digesta tech-lunch/012`
  - 議事録、画像、動画を全部作る
- `/digesta tech-lunch/012 minutes`
  - 議事録だけ
- `/digesta tech-lunch/012 minutes,image`
  - 議事録と画像
- `/digesta tech-lunch/012 image 章ごとにも分割して`
  - 章ごとの 16:9 画像(`<名前>_graphic_chN.png`)も出す。Slack のスレッドに1章ずつ貼るとき
- `/digesta tech-lunch/012 video`
  - 動画だけ。テキストを直したあとの作り直しもこれ
- `/digesta tech-lunch/012 minutes docx でも出して`
  - 議事録を docx でも出す
- `/digesta tech-lunch/012 deck`
  - 配布用のスライド資料(pptx と PDF)
- `/digesta tech-lunch/012 video BGM を小さく`
  - 直したい内容を文章で添える
- `/digesta tech-lunch/012 --fresh`
  - 既存のテキストを捨てて、素材から書き直す

所要時間の目安:

- 議事録: 数分
- 画像: 10〜20 分
- 動画(初回): 40〜60 分。素材の読み込みとカット選びを含む。ビルドだけなら 20〜30 分
- 動画(テキストを直したあとの作り直し): 2〜10 分
- **文字起こしがないとき**: 先に録画を一から文字起こしするので、録画の長さ以上の時間が上乗せされる
  - 50 分の会議で、Intel Mac では 1 時間以上かかった。Apple シリコンのほうが速い
  - Zoom / Teams / Google Meet の文字起こしや字幕があれば、一緒に置いておく
  - これらには話者名が入るので、議事録の出席者や発言者を話者名で確かめられ、人名の「要確認」も減る

トークンを節約するには:

- 会議 1 回につき新しいセッションで始める。長いセッションの続きだと、会話の文脈を毎回読み直すぶんが数倍になる
- skill の中では、カット表・グラレコ・検査の 3 工程をサブエージェントに任せる(エージェントが対応していれば。`references/agents.md`)
- 文字起こしやフレームは、保存したファイルから必要な部分だけ読む

## 入力

会議1回分のフォルダに置くもの:

- **録画**(任意): mp4 / mov / m4v / mkv / webm、または音声だけ(m4a / mp3 / wav)
- **文字起こしやメモ**: docx(Google Meet の Gemini メモなど)、vtt / srt(Zoom や Teams の字幕)、txt、md
  - ないときは録画の全編を手元で文字起こしする(faster-whisper)。時間がかかり、話者の区別もつかない

録画がないとき:

- 文字起こしやメモだけでも、3 つの成果物をすべて作れる
- 動画は、本人の声の切り抜きの代わりに、話題ごとのスライドをナレーションと字幕で説明する形になる(`references/slides.md`「1. 録画がない話題」)
- Web サービスの紹介動画のように、枠とカードのない全画面のスライドだけで作るなら `layout: full`(「2c. 枠なしの全画面」)

## フォルダ構成

```
<プロジェクト>/                 例: tech-lunch/
├── digesta.md                 プロジェクト共通の設定・ルール・用語集  ← 人が編集する
└── <会議>/                    例: 012/
    ├── 録画と文字起こし        元素材。skill は変更しない
    ├── digesta.md             この会議の設定・ルール・用語集        ← 人が編集する
    ├── digest/
    │   ├── minutes.md         議事録の正本                         ← 人が編集する
    │   ├── grareco.html       グラレコ本体                         ← 人が編集する
    │   ├── icons.js           この会議だけの追加イラスト           ← 人が編集する
    │   ├── episode.yaml       動画のカードの文言                   ← 人が編集する
    │   ├── cuts.yaml          動画のカット表と字幕                 ← 人が編集する
    │   ├── narration.md       動画のナレーション原稿               ← 人が編集する
    │   ├── deck.yaml          スライド資料の内容(頼んだときだけ)   ← 人が編集する
    │   ├── shorts.yaml        縦型のショート動画の内容(頼んだときだけ) ← 人が編集する
    │   ├── lib/               描画ライブラリ(自動生成。編集しない)
    │   └── work/              中間ファイルとキャッシュ(消してよい)
    └── output/                成果物
```

- `digest/` と、プロジェクト・会議の `digesta.md` は、最初に実行したときに作られる

## 直し方

正本のテキストを編集して同じコマンドを実行する(エージェントに文章で頼んでもよい)。

- **議事録の文言**
  - `digest/minutes.md` を直して `minutes`
- **グラレコの文言やレイアウト**
  - `digest/grareco.html` を直して `image`
- **ナレーションの言い回し、読み方**
  - `digest/narration.md` を直して `video`
- **字幕、切り抜く場面、言葉の頭切れ**
  - `digest/cuts.yaml` を直して `video`
- **カードの文言(タイトル、まとめ、締めの告知)**
  - `digest/episode.yaml` を直して `video`
- **カードを減らして、録画を早く見せる**
  - `digesta.md` に `compact: true` を書く。章名は録画に重ねる帯になり、まとめは最後の 1 枚だけになる(`episode.yaml` の `summary` と `narration.md` の `## summary` を書く)
- **録画の字幕を、話した所まで色を変える**
  - `digesta.md` に `karaoke: true` を書いて `video`
- **対談やオンライン会議で、話している人に画面を寄せる**
  - 会議の `digesta.md` の `speakers` にそれぞれが映る領域を、`digest/cuts.yaml` の clip に `follow: speakers` を書いて `video`。字幕に話者名がなければ、`follow` に切り替える時刻と人を書く
- **声、BGM の有無や音量、議事録の形式**
  - 会議かプロジェクトの `digesta.md` の設定を直して `video` / `minutes`
- **スタイル(手描き風 ↔ ビジネス)**
  - 設定の `style` を変え、グラレコはスタイル用に書き直して(`grareco.<style>.html`)、`image` → `video`

注意:

- 動画は変わった部分だけを作り直す。ナレーションを1文直せば、そのカードの音声と映像だけがやり直しになる
- YAML を手で直すとき、値に「 #」(空白のあとのシャープ)や「: 」を含むなら引用符で囲む。囲まないと、そこから後ろが欠ける

## ルールと設定

ルールは自由記述の Markdown で、3層ある。下にあるものほど優先される。

| 層 | ファイル | 書くこと |
|---|---|---|
| skill 共通 | `references/rules.md` | どの会議にも効くこと。事実の扱い、表記、秘密情報 |
| プロジェクト共通 | `<プロジェクト>/digesta.md` | 会議の種類、議事録の型、動画の尺、締めの告知、使わない素材。最後の「## 用語集」に人名・用語の表記、読み、聞き違い |
| 会議ごと | `<会議>/digesta.md` | プロジェクト共通と同じ形で、その会議だけの条件。「12:30〜14:00 は顧客の画面なので使わない」「◯◯さんの名前は文字起こしだと△△になる」など |

どのファイルも冒頭に `---` で挟んだ設定欄がある。会議ごとの設定が、プロジェクト共通の設定を上書きする。

| キー | 値 | 既定 | 説明 |
|---|---|---|---|
| `style` | `doodle` / `business` / `pop` / `mono` / `breeze` / `civic` / `cozy` / `sorbet` / `lilac`、または `styles_path` にあるスタイル名 | `business` (council / ceremony), `breeze` (conference), `doodle` (その他) | 見た目のスタイル |
| `styles_path` | フォルダのパス(`:` 区切りかリスト) | 空 | 同梱していないスタイルを探すフォルダ。下の「独自のスタイル」を参照 |
| `image_model` | モデル ID | `gemini-3.1-flash-image` | pop のキャラクター画像の生成に使う |
| `external_api` | `ask` / `allow` / `deny` | `ask` | Gemini にナレーション原稿などを送ってよいか。下の「外部送信」を参照 |
| `minutes_format` | `md` / `docx` / `both` | `md` | 議事録の出力形式 |
| `narration` | `gemini` / `voicevox` / `say` / `none` | `gemini` | 動画のナレーションの作り方 |
| `voice` | 声の名前 | `Leda` | gemini の声 |
| `voice_style` | 英文 | 明るい若い女性の語り | gemini への口調の指示 |
| `narration_speed` | 0.5〜2.0 | `1.0` | ナレーションを読む速さ(倍率)。声の高さは変えない。尺を指定したときは、この速さで読む前提で原稿の量を決める |
| `bgm` | `lyria` / `none` / ファイルのパス | `lyria` | 動画の BGM。パスは会議のディレクトリからの相対 |
| `bgm_gain` | 数値 | `0.166` | BGM の基準音量(声がないときの音量)。声がある間は、ほぼ聞こえないところまで自動で下がる |
| `bgm_prompt` | 英文 | スタイルの既定 | Lyria への曲の指示。doodle はゆったりしたウクレレ、business は静かなピアノ。どれも打楽器なしの遅いテンポ(倍速で再生しても崩れにくい) |
| `clean_audio` | `true` / `false` | `true` | 元音声の整音(低域カット、軽いノイズ除去、軽いコンプレッサー) |
| `credit` | 文字列 | 空 | 動画の締めカード最下部の表記 |
| `compact` | `true` / `false` | `false` | カードを減らして録画を早く見せる。章名は録画に重ねる帯、まとめは最後の 1 枚だけになる。式典や催しのように録画が見どころの動画向け |
| `karaoke` | `true` / `false` | `false` | 録画の切り抜きの字幕を、話した所まで色を変える。光るのは、文字起こしの語の時刻があり、話した言葉とほぼ同じ文の字幕だけ。要約した文は 1 色のまま出る |
| `speakers` | `名前: 幅:高さ:左:上` の組 | 空 | 話している人に画面を寄せるとき(`cuts.yaml` と `shorts.yaml` の `follow`)に、それぞれが映る領域。録画のピクセルで書く |
| `output_dir` | パス | `output` | 成果物の出力先 |
| `file_names` | `en` / `ja` | `en` | 成果物のファイル名。`en` は `_digest.mp4` / `_summary.md` / `_graphic_4k.png` / `_thumbnail.png`、`ja` は `_ダイジェスト.mp4` / `_要約.md` / `_グラレコ_4k.png` / `_サムネイル.png` |
| `video` | ファイル名 | 自動 | 録画が複数あるときに指定する |
| `asr_prompt` | 文字列 | 空 | 文字起こしに渡す固有名詞のヒント |

## 外部送信

- **議事録と画像**: 外部に何も送らない
  - 素材を読むのはエージェントのセッション自身。そのセッションがモデルの提供元に何を送るかは、使うエージェントによる
- **動画**: 既定ではナレーション原稿(会議の要約 10 文ほど)を Gemini TTS に、音楽の指示を Lyria に送る
- **pop スタイルのキャラクター**: `digest/chars.yaml` に書いた見た目とポーズの英文だけを Gemini の画像生成に送る(人名や会議の内容は書かない)
- **ワイプのキャラクター**(設定 `wipe`): `wipe.yaml` に書いた見た目の英文と、それから作ったキャラクター画像だけを Gemini の画像生成・編集に送る(会議の内容は送らない)
- **確認**: プロジェクトで初めて動画を作るときに一度だけ尋ね、答えを `digesta.md` の `external_api` に記録する
- **`deny` のとき**: ナレーションは macOS の音声、BGM なし。ローカルで自然な声にするなら `narration: voicevox`

## 利用規約とクレジット

- **VOICEVOX**: 動画内か投稿文にクレジット表記(例: `VOICEVOX:四国めたん`)が要る
  - 社内限定・非公開でも例外はない
  - `credit` が空だとビルドが止まる
- **Gemini TTS / Lyria**: クレジット表記の義務は見当たらなかった(2026-10 時点)
  - 生成した音声には、聞こえない電子透かし(SynthID)が入る
- **フォント**(Yusei Magic、Zen Kurenaido、Klee One、Zen Maru Gothic、Mochiy Pop One): SIL Open Font License
- **rough.js**(手描き風の線): MIT License。`assets/styles/*/rough.js` に同梱

## 気をつけること

- 自動の文字起こしは人名を聞き違える。文字起こしだけが根拠の人名は「要確認」として報告されるので、目を通す
- エージェントは音を聞けない
  - ナレーションの読みは、文字起こしし直して検証している
  - 声の抑揚、BGM の音量、整音の効き具合は耳で確かめる
- Gemini TTS は実行のたびに読みや抑揚が少し変わる。作り直すと別のテイクになる
- 気に入った BGM は `work/` の外にコピーし、`bgm: そのパス` で固定する。設定や skill の更新で作り直されなくなる
- `digest/work/` を消すとキャッシュがなくなる。次の動画ビルドは全部作り直し(ナレーションと BGM も再生成)

## 独自のスタイル

- 企業のブランド配色など、公開しないスタイルは別のフォルダ(別リポジトリでもよい)に置く
  - 形は同梱のスタイルと同じ(`<スタイル名>/style.yaml` など)
- プロジェクトの `digesta.md` の設定で、探す場所に足す

```yaml
---
styles_path: ~/src/my-digesta-themes/styles
style: mybrand
---
```

- 環境変数 `DIGESTA_STYLES_PATH` でも指定できる
- 探す順: `styles_path` → `DIGESTA_STYLES_PATH` → 同梱のスタイル
- 作り方: `skills/digesta/references/styles.md` の「新しいスタイルを追加する」

## 中身

```
digesta/
├── .claude-plugin/plugin.json   プラグインの定義
├── README.md                    英語版(README.ja.md: このファイル)
└── skills/digesta/
    ├── SKILL.md                 エージェントが読む手順
    ├── scripts/
    │   ├── digest.py            ビルドツール(init / status / minutes / image / video / narration / bgm / voices / sheet / grid / crop / frames / plan / storyboard / deck / short)
    │   ├── digestlib/           その本体。工程ごとのモジュール(common / prepare / browser / image / narration / chars / bgm / edit / slides / story / deck / check / video / words / captions / turns / avoid / shorts)
    │   ├── asr.py               文字起こし(カット点の特定、音声の検証)
    │   ├── faces.py             顔の位置と場面の切り替わりの検出(縦型のショート動画と、テロップが顔を避けるため)
    │   └── usage.py             セッションのトークン使用量の集計(Claude Code のみ)
    ├── references/
    │   ├── rules.md             共通ルール
    │   ├── agents.md            サブエージェントに任せる工程
    │   ├── genres.md            ジャンル(会議以外の素材)ごとの編集
    │   ├── minutes-guide.md     議事録の作り方
    │   ├── grareco-guide.md     グラレコ画像の作り方(doodle)
    │   ├── styles.md            スタイルの選び方・切り替え方・追加の仕方、business のグラレコの書き方
    │   ├── video-guide.md       ダイジェスト動画の作り方
    │   ├── storyline.md         スライドの筋の決め方(言い切りの見出し、図の選び方、絵コンテ)
    │   ├── slides.md            録画がない話題のスライドと図解、全画面(layout: full)
    │   ├── shorts.md            縦型のショート動画の作り方
    │   ├── deck-guide.md        配布用のスライド資料(pptx / PDF)の作り方
    │   ├── effects.md           テロップ・ロワーサード、つなぎと効果、ワイプ
    │   └── audio-internals.md   音声の時刻と配布先での聞こえ方
    └── assets/
        ├── styles/
        │   ├── doodle/          手描き風スタイル(イラスト部品、カード、動画の枠、グラレコ雛形)
        │   ├── business/        ビジネススタイル(同上。ピクトグラムは単色の線画)
        │   ├── pop/             カラフルな議事録風スタイル(キャラクターは Gemini で生成)
        │   ├── mono/            黄・黒・グレーの3色スタイル
        │   ├── breeze/          明るめのビジネス風スタイル(角丸のパネル、黄色のマーカー)
        │   ├── civic/           行政の説明資料風スタイル(DADS の青と生成り、Noto Sans JP)
        │   ├── cozy/            やわらかい図解風スタイル(生成りの紙、太い黒の枠、黄・ミント・紺)
        │   ├── sorbet/          明るく軽いスタイル(淡い桃色の紙、珊瑚・山吹・空色)
        │   └── lilac/           すっきり読ませるスタイル(淡い青紫の地、白いカード、藤紫)
        ├── faces/               顔の検出のモデル(YuNet)
        ├── templates/           ひな形(ルール、議事録、動画の3つのテキスト)
        ├── examples/            作例(架空の勉強会 study/)
        └── reference.docx       議事録 docx の体裁のひな形
```

スクリプトは単体でも使える(`<digesta>` はこのリポジトリの場所)。

```bash
uv run <digesta>/skills/digesta/scripts/digest.py --help
uv run <digesta>/skills/digesta/scripts/digest.py status tech-lunch/012
uv run <digesta>/skills/digesta/scripts/digest.py minutes tech-lunch/012 --format both
uv run <digesta>/skills/digesta/scripts/digest.py video tech-lunch/012
```

- 最初に実行したときにプロジェクトの `digesta.md` が作られる。会議の種類や表記の決まりを書き足す

## 困ったとき

- **「外部 API に内容を送る。…まだ確認が取れていない」で止まる**
  - `digesta.md` の `external_api` を `allow` か `deny` にする
- **「Gemini の API キーがない」**
  - プロジェクトのフォルダの `.env` に `GEMINI_API_KEY=...` を書く。`digest.py status` で読み込み元を確認できる
- **Lyria が HTTP 429 や課金のエラーになる**
  - 課金が有効なキーにするか、`bgm: none` にする
- **「Chromium がない」**
  - `uv run --with playwright playwright install chromium-headless-shell`
- **「VOICEVOX エンジンに繋がらない」**
  - Docker を起動して `docker run -d --name voicevox_digesta -p 127.0.0.1:50021:50021 voicevox/voicevox_engine:cpu-latest`
- **「録画ファイルが 2 個ある」**
  - 会議の `digesta.md` の設定に `video: ファイル名` を書く
- **カードの文言が途中で切れる**
  - YAML の値に「 #」か「: 」がある。引用符で囲む
- **言葉の頭や語尾が切れている**
  - `digest/cuts.yaml` の `start` を前へ、`end` を後ろへ 0.2〜0.4 秒ずらす
- **文字起こしが遅い**
  - Intel Mac では実時間より遅い。候補区間だけを起こす作りなので、全編の文字起こし(`asr.py full`)は必要なときだけ使う
  - 途中で止まっても、もう一度実行すれば続きから起こす(最初からなら `--force`)

## ライセンス

- MIT License(`LICENSE`)
- 同梱の rough.js と、顔の検出のモデル(YuNet): MIT License
- 初回にダウンロードするフォント: SIL Open Font License
