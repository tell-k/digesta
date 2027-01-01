# スタイル

見た目は skill の `assets/styles/<名前>/` にまとまっていて、設定の `style` で選ぶ。テキスト(議事録、原稿、カット表、カードの文言)はスタイルに依存しないので、同じ会議を別のスタイルで出し直せる。

| スタイル | 向き | 特徴 |
|---|---|---|
| `doodle`(meeting の既定) | 勉強会、社内イベント、くだけた共有 | クリーム色の紙、手書きフォント、揺れる線の枠、人物アイコン、明るい BGM |
| `business` | 定例会議、報告、社外にも見せるもの | 白地、濃紺、ゴシック体(BIZ UDPGothic)、直線の枠、人物なし(名前の文字だけ)、単色の線画ピクトグラム、静かな BGM |
| `mono` | 落ち着いた記録。カラフルすぎるのは避けたいが、business ほど硬くしたくないとき | 黄・黒・グレーの3色だけ。白地、手書きフォント、黒い枠線、黄色のハイライト、黒地に白抜きの強調。イラストは doodle と同じ(色が3色に寄る)。静かなギターの BGM |
| `breeze` | ビジネス寄りだが、少し明るくカジュアルにしたいとき。社内勉強会や社内の定例 | 淡いブルーグレーの地に白い角丸パネル、濃紺の文字、章ごとの明るい差し色、黄色のマーカー、丸ゴシック(Zen Maru Gothic)。人物なし、ピクトグラムは business と同じ線画に薄い色の丸を敷く。グラレコは左 2/3 に 2×2 のパネル、右 1/3 に決定事項とネクストアクション。軽めのエレピとギターの BGM |
| `pop` | 会議の記録を明るく見せたいとき、参加者の顔ぶれを出したいとき | 白地にカラフルなパステルの帯と太い枠、手書きの見出し、番号付きパネル、下部に決定事項とネクストアクション。**キャラクターは Gemini の画像生成**で作った水彩風イラスト(`chars.yaml`)。明るいギターとマリンバの BGM |
| `cozy` | 社内勉強会、解説動画、ふりかえりなど、やわらかく親しみやすく見せたいとき | 生成りの紙(`#faf7f0`)に太い黒の角丸の枠、極太のゴシック(Noto Sans JP Black)。黄・ミント・水色・紺の面、紺の丸い札、黄色のマーカー、見出しの横に縦棒で区切った補足。ピクトグラムは黒い線で縁取ったフラットな絵で、右上に「ピッ」と光る 3 本線。人物は 2 人(肩までの髪でミントの服、短い髪で水色の服)を同じ線画で描き、表紙・中扉・まとめ・締めに置く。アコースティックギターとグロッケンの軽い BGM |
| `sorbet` | 勉強会、社内共有、サービスや記事の紹介など、明るく軽く見せたいとき | 淡い桃色の紙(`#fcf5f2`)に珊瑚・山吹・空色の 3 色と濃い灰の文字、Noto Sans JP の太字。左上に 3 色の小さな丸、題の下に細い罫線、薄い色の面に同じ色の細い枠と色の角丸の番号札、表紙と締めの隅に大きな淡い円。人物なし、ピクトグラムは章の色の線画 |
| `lilac` | 勉強会、講座、ノウハウの解説、社内共有など、すっきり読ませたいとき | 淡い青紫の地(`#f0f2ff`)に、大きな角丸と柔らかい影の白いカード。文字は濃い紺、色は藤紫(`#6a5bbd`)の 1 色が中心、Noto Sans JP の太字。題は読点のあとを藤紫に、番号は藤紫の角丸の札、箱は薄い藤紫、結論の箱だけ藤紫で塗って白抜き。表紙と締めの地は細い方眼。人物なし、ピクトグラムは章の色の線画 |
| `civic` | 報告会、説明会、定例など、端正に見せたいとき。社外にも見せるもの | 白地に濃い青 1 色(DADS の blue-900 `#0017c1`)と生成りの面(`#f3eee6`)。Noto Sans JP、小さな黒い見出しの下に青い太字の題、中扉は生成りの面に大きな題、まとめは青い面に白抜きの 3 本柱、表紙と締めの下端に青のグラデーション。角丸は小さめ(8〜12px)。人物なし、ピクトグラムは青の線画。落ち着いたピアノとマリンバの BGM |

## 公的な場面の選び方

官公庁・自治体・議会などの主催なら、明るい催しでも端正な business や breeze を選ぶ。表彰式や式典は `genre: ceremony`、議会は `genre: council` とすると business、カンファレンスは conference で breeze になる。ほかのジャンルの既定は doodle。プロジェクトや会議で指定済みの style は維持する。

## 切り替え方

1. プロジェクト全体か、その会議の `digesta.md` の設定に `style: business` と書く。
2. グラレコは、スタイルごとに書き方が違うので、そのスタイル用の HTML を書く。`digest/grareco.<style>.html` があればそれが使われ、なければ `digest/grareco.html`。両方のスタイルを残したいときは `grareco.doodle.html` と `grareco.business.html` のように分ける。雛形は `digest/lib/grareco-base.html`(選んだスタイルのものが同期される)。
3. 会議ごとの追加イラストも同様に、`digest/icons.<style>.js` があればそれを使う。
4. `digest.py image` → `digest.py video`。動画は本編の切り抜きを使い回し、カードと枠だけ撮り直す。BGM はスタイルの既定の指示文が違うので、作り直される(固定したいなら `bgm:` にファイルを指定)。
5. 見比べたいときは、会議の `digesta.md` の `output_dir` を `output_business` などにして出し分ける。

ユーザーが「硬い感じに」「キャラなしで」「ビジネス向けに」と言ったら business、「もっとゆるく」「手描き風に」なら doodle、「カラフルに」「議事録っぽいグラレコ」「人のイラストを入れて」なら pop、「色を抑えて」「3色くらいで」「黄色と黒で」なら mono、「ビジネスっぽいけど明るく」「硬すぎない感じで」なら breeze、「行政の資料みたいに」「端正に」「デザインシステムに沿って」「青 1 色で」なら civic、「かわいく」「やわらかく」「図解っぽく」「太い線で」なら cozy、「明るく軽く」「パステルで」「桃色っぽく」なら sorbet、「すっきり」「紫で」「講座のスライドみたいに」なら lilac。

mono のグラレコは doodle と同じ部品で書く。`data-box` の色名は `yellow`(薄い黄の塗り)、`gray`(グレーの線)、`white`、`none` だけを使い、強調は `<mark>`(薄い黄)か `.xl`(黒地に白抜き)にする。doodle 用に書いた HTML から色指定を置き換えるだけで移せる。

## pop スタイルのキャラクター(Gemini 画像生成)

pop は人物を Gemini の画像生成モデル(`image_model`、既定 `gemini-3.1-flash-image`)で作る。1枚ずつ API を呼ぶので、`external_api: allow` が必要。

1. `digest/chars.yaml` に、キャラクターの名前(ファイル名になる英数字)と、見た目・ポーズの英文を書く。**実在の人物の似顔絵にはしない。人名、会社名、会議の内容は書かない**(Google に送られるのはこの文だけ)。発表の内容を暗示する小物(猫、雲の中の箱、うちわ)を持たせると、グラレコで何の話か伝わる。
   **年齢、体型、ひげ、しわなど、本人が見て気にしそうな特徴は書かない。** スタイルの共通指示(`char_style`)が全員を「清潔感のある成人」に同じ調子でデフォルメするので、区別は髪型・髪色・服の色・小物・ポーズで付ける。性別も書かなくてよい(`A person with …` でよい)。本人が目にする成果物なので、似せることより、見て嫌な気持ちにならないことを優先する(ユーザーの指示)。
   ```yaml
   - name: minato
     prompt: An adult man in his 40s with short black hair and glasses, wearing a purple shirt, smiling and holding a small cat.
   ```
2. `digest.py chars <会議>` で生成する。出力は `digest/chars/<name>.jpg`(白背景の JPEG。`mix-blend-mode: multiply` で白が消えるので、色の帯の上にも置ける)。プロンプトが同じなら再生成しない。やり直しは `--only 名前 --force`。
3. 生成した画像は必ず見る。写真調になっていないか、人数が1人か、文字が入っていないか。写真調になるときは、スタイルの共通指示(`style.yaml` の `char_style`)が効いていない可能性があるので、`digest.py status` で `style: pop` になっているか確かめる。
4. 使う場所:
   - 動画: `episode.yaml` の章に `char: minato` と書くと、章タイトルカード、まとめカード、本編の枠の右下に出る。オープニングの一覧にも出る。
   - グラレコ: `<img class="char" src="chars/minato.jpg">`。ヘッダーの参加者一覧(`.cast`)と、各パネルの右下(`.panel img.char`)が定位置。
5. 画像は `digest/chars/` に残る(`work/` ではない)。生成に費用がかかるので、消さない。

### pop のグラレコの部品

doodle の部品(`tag` `big` `xl` `note` `bub` `chip` `ar` `qa` `data-box`)に加えて:

| 部品 | 書き方 | 用途 |
|---|---|---|
| パネル | `<section class="panel c1" data-box="purple,purple" data-sw="4" data-r="18">` | 章。`c1`〜`c7` でテーマ色。`data-box` の色名は PAL の名前 |
| リボン | `<span class="ribbon" style="background:var(--c1)">決定事項</span>` | 角が斜めの帯見出し |
| 薄い帯 | `<div class="tint">…</div>` | パネル内の小区画 |
| 参加者 | `<div class="cast"><div class="p"><img class="char" src="chars/x.jpg">名前<br><span class="k">(役)</span></div>…</div>` | ヘッダーの顔ぶれ |
| 工程 | `<div class="steps"><div class="st" data-box="white,purple" data-sw="2"><i data-ico="cat" data-s="40"></i><b>見出し</b>補足</div><span class="ar">→</span>…</div>` | 流れ |
| 決定事項 / タスク表 | `<ol class="dec">` / `<table class="todo">` | 下部 |

パネルの右下にキャラを置くときは、重なる要素に `style="margin-right:215px"` を付けて避ける。

## business スタイルでのグラレコの書き方

雛形 `grareco-base.html`(business)の構成は、会議の議事録を1枚にしたもの。

```
ヘッダー: タイトル / 日時・場所 / 参加者(文字) / アジェンダ(番号付き)
本体:     議題(章)ごとの番号付きパネル。3列が基本
下部:     決定事項(番号付き) / ネクストアクション(タスク・担当・期限の表)
```

勉強会のように決定事項がない会議では、下部を「各発表の持ち帰り」と「連絡事項・次回」に読み替える。

部品(CSS クラス):

| 部品 | 書き方 | 用途 |
|---|---|---|
| パネル | `<section class="panel c1">` | 章。`c1`〜`c3` でテーマ色。ヘッダーは `<div class="hd"><span class="num">1</span><div><div class="ttl">題名</div><div class="who">発表: ◯◯</div></div></div>` |
| 札 | `<span class="tag">見出し</span>` | 枠線だけの小さな見出し |
| 強調 | `<div class="big">…</div>` / `<span class="xl">数字</span>` / `<mark>語</mark>` | 太字、大きい色文字、青太字(蛍光ペンの代わり) |
| 注記 | `<div class="note">…</div>` | 補足。グレーの小さめの文字 |
| 枠 | `<div class="box">…</div>` / `<div class="tint">…</div>` | 細い罫線の枠 / 薄い色の帯 |
| 工程 | `<div class="steps"><div class="st"><b>A</b>補足</div><span class="ar">→</span>…</div>` | 流れ |
| チェック箇条書き | `<ul class="pts"><li>…</li></ul>` | 項目 |
| 質疑 | `<span class="qa">Q</span>` | 質疑の印 |
| ○△ | `<span class="ok">○</span>` / `<span class="ng">△</span>` | 可否 |
| 決定事項 | `<ol class="dec">` | 下部の番号付き |
| タスク表 | `<table class="todo">` | 下部の表(タスク・担当・期限) |
| ピクトグラム | `<i data-ico="名前" data-s="36" data-c="blue"></i>` | 単色の線画。`data-c` はテーマ色の名前か色コード |

doodle と同じ `data-box` 属性も使えるが、揺れない直線の枠に変換される。

ピクトグラムの名前(`assets/styles/business/pict.js`。breeze / civic / cozy / sorbet / lilac も同じ。cozy で足した名前は「cozy スタイル」。sorbet と lilac にも同じ名前の線画がある): `calendar` `check` `bulb` `target` `chart` `trend` `people` `person` `clock` `flag` `warning` `question` `note` `rocket` `doc` `gear` `cloud` `server` `laptop` `phone` `mail` `chat` `search` `money` `home` `wrench` `shield` `arrow` `cycle` `thermo` `pin` `mic` `list` `numbered`。doodle 系の名前のうち `docs` `checklist` `coin` `standing` `tablet` `map` も、同じ意味の絵の別名として使える(スタイルを切り替えても止まらないように)。人物の絵は用意していない(人は名前の文字で表す)。

追加するときは `digest/icons.business.js` に、`Object.assign(ICONS, { 名前(p) { p.rect(...); p.path("M…"); } })` の形で書く。ペンのメソッドは `rect(x,y,w,h,r)` `circ(cx,cy,r)` `line(x1,y1,x2,y2,太さ)` `path(d,塗り,太さ)` `poly(点)` `dot(cx,cy,r)` `text(x,y,文字,サイズ)`。100x100 の枠に、太さ4前後の線で、塗りなしで描く。

書き方の心得:

- 装飾より情報の密度。1パネルに「要点の見出し → 根拠や経緯 → 結論」の順で並べる。
- 強調は色文字(`mark`)と太字だけ。蛍光ペンや吹き出しは使わない。
- 発表者・参加者は文字で書く(`.who`、ヘッダーの `.kv`)。
- 数字と固有名詞は正確に。business の読者は内容を仕事に使う。

## breeze スタイルでのグラレコの書き方

雛形 `grareco-base.html`(breeze)は、左 2/3 に 2×2 のパネル(`main`)、右 1/3 に決定事項とネクストアクション(`aside`)を縦に並べる。章が3つなら、3つ目のパネルに `style="grid-column:span 2"` を付けて横長にする。勉強会では、右の列を「各発表の持ち帰り」と「連絡事項・次回」に読み替える。

部品の名前と書き方は business と同じ(`panel c1`〜`c4`、`hd` / `num` / `ttl` / `who`、`tag`、`big`、`xl`、`mark`、`note`、`box`、`tint`、`chip`、`steps`、`pts`、`qa`、`ok` / `ng`、`dec`、`todo`)。見た目だけが違う。

- パネルは白の角丸。見出し(`.hd`)は章の薄い色の帯で、番号は色つきの丸。
- `mark` は黄色のマーカー(文字色は変えない)。数字は `.xl`(章の色の太字)。
- `tag` は章の色の丸い札。
- ピクトグラムは `data-c` に章の色名(`blue` `teal` `orange` `coral` `purple` `green` `sky` `navy` `magenta` `yellow`)を書くと、36px 以上なら後ろに薄い色の丸が付く。付けたくなければ `data-bg="none"`。
- 章の色は `--c1`〜`--c4`(青、ティール、オレンジ、コーラル)。`episode.yaml` の `color` には上の色名を使う。

## civic スタイル

デジタル庁デザインシステム(DADS)の色・書体・角丸と、行政の説明資料の組み方をもとにしたスタイル。

- 出典: デジタル庁デザインシステムウェブサイト https://design.digital.go.jp/dads/ をもとに digesta で作成。値を選んで組み替えたもので、デジタル庁が作ったものではない。ロゴ、省庁名、紋章は入れない。成果物にデジタル庁の名前を出さない
- 色: `@digital-go-jp/design-tokens` 2.1.0(MIT License)の primitive カラー。章の色名(`blue` `sky` `teal` `navy` `green` `orange` `coral` `purple` `magenta` `yellow`)は、各色の 900(白地で 4.5:1 以上)と 50(薄い面)に対応する。**青 1 色で組むのが基本**なので、`episode.yaml` の章の `color` は全部 `blue` でもよい。生成り(`#f3eee6`)は DADS のトークンにはない色で、面の色として使う
- 書体: Noto Sans JP(OFL)。google/fonts には可変フォントしかないので、`style.yaml` の `fonts` の 4 つ目に可変フォントのファイル名を書き、太さごとの静的なファイルを作って使う(字幕の libass が可変フォントを読まないため)。初回は 9.6MB の取得と変換で 1〜2 分かかる
- カード: 表紙(左に題と日付、右に今回の章、下端に青のグラデーションと `badge`)、中扉(生成りの面に「第 N 章」と大きな題、右に白い大きな章番号)、まとめ(青い面に白抜きの 3 本柱。`<mark>` は黄色の下線)、締め(生成りの面と青枠の担当)
- 本編の枠: 白地、細い罫線のスライド窓、右に生成りの章の欄(今の話題は青い面に白抜き)、下に生成りの字幕欄
- スライド(`slide.html`): 黒い小見出し(`label`)の下に青い太字の題。箇条は細い罫線で区切り、行頭は青い小さな四角。`<mark>` は青の太字
- グラレコ: 部品の名前と書き方は breeze と同じ。パネルの見出しは章の色の面に白抜き、`tag` は黒い小見出し、`box` は章の色の枠、`tint` `chip` `steps` は生成りの面。決定事項は青い面、ネクストアクションは生成りの面。ピクトグラムの薄い丸は `data-bg="blue"` などと書いたときだけ付く

## cozy スタイル

生成りの紙に太い黒の線で組む、やわらかい図解風のスタイル。

- 色: 生成りの紙 `#faf7f0`、線と文字は黒 `#1a1a1a`。面は黄 `#f7c623`、ミント `#74d3c3`、水色 `#9ec3f2`、紺 `#1d4fb0`、クリーム `#f5ecdc`
- 章の色: `episode.yaml` の章の `color` は、`orange` が黄、`teal` がミント、`blue` が紺の面(白抜きの文字)になる。3 章なら `orange` → `teal` → `blue` の順が既定の見た目に合う。`coral` `green` `purple` `magenta` は淡い色の面
- カード: 画面全体を太い黒の角丸の枠で囲む。表紙(極太の題、紺の丸い日付、右に白い札の章一覧)、中扉(章の色の大きな札に白い丸の章番号と「ピッ」の線)、まとめ(題 | 補足の見出しと、白い札 3 枚。札の上段に章の色の番号とピクトグラム)、締め(クリームの札と、淡い色の担当の札)
- 本編の枠: 生成りの紙、太い黒の角丸のスライド窓、右に白い章の欄(今の話題は章の色の面)、下に白い字幕欄
- スライド(`slide.html`): 小見出し(`label`)は紺の丸い札、題は極太の黒。箇条は白い角丸の札で、行頭は色の丸。図解は黒い線と白い札、強調は紺
- ピクトグラム: business 系(`pict.js`)と同じ名前に、`robot` `book` `network` `browser` `building` `plane` `train` `suitcase` `parcel` `stamp` `layers` `puzzle` `filter` `cubes` `scale` `image` `summit` `clipboard` `star` を足した。`checklist` は `clipboard` の絵。`data-c` は 1 つ目の面の塗り(`yellow` `teal` `sky` `navy` や章の色名)で、2 つ目からの面は白。56px 以上の絵には右上に 3 本線が付く(`data-spark="none"` で消す)
- 人物: `pict.js` の `person(who, pose, 高さ)`。`who` は `mina`(肩までの髪、ミントの服)か `taku`(短い髪、水色の服)、`pose` は `point`(指さす)・`think`(あごに手)・`cheer`(両手を上げる)。カードには自動で置く(表紙に 2 人、中扉に指さす 1 人、まとめに考える 1 人、締めに 2 人)。グラレコに置くなら `<i data-person="mina:point" data-s="160"></i>`。外部の画像生成は使わない。`episode.yaml` の `face` は無視する
- グラレコ: 部品の名前と書き方は breeze と同じ。パネルの見出しは章の色の面(1 黄、2 ミント、3 水色、4 紺)、`tag` は紺の丸い札、`box` `tint` `steps` は黒い枠の札。決定事項は紺の面、ネクストアクションはクリームの面

## sorbet スタイル

淡い桃色の紙に、珊瑚・山吹・空色の 3 色で組む、明るく軽いスタイル。

- 色: 紙 `#fcf5f2`、文字は濃い灰 `#2b2626`、罫線 `#eaddd9`。基本の 3 色は珊瑚 `#ee6a7c`、山吹 `#f3a73f`、空色 `#4a9ccd`、薄い面はそれぞれ `#fde6e6` `#fdf0db` `#e2f1f9`
- 章の色: `episode.yaml` の章の `color` をそのまま使う。3 章なら `coral` → `orange` → `blue` が既定の見た目に合う(書かなければこの順に回る)。`teal` `green` `purple` `magenta` `navy` も使える
- カード: 左上に 3 色の小さな丸。表紙(太字の題の下に短い罫線と日付、右に白い札の章一覧と色の番号札、隅に淡い円)、中扉(白い札の左に章の色の薄い帯と大きな番号札、題の下に細い罫線)、まとめ(題の下に細い罫線、A・B・C の 3 段。各段は薄い色の面に同じ色の細い枠、左に色の札、右にピクトグラム)、締め(淡い桃色の札と、空色・山吹の担当の札)
- 本編の枠: 紙の色の地に角丸のスライド窓、左上に 3 色の丸、右に白い章の欄(今の話題は章の色の面)、下に白い字幕欄
- スライド(`slide.html`): 小見出し(`label`)は灰、題は太字で下に細い罫線。箇条は薄い色の面(珊瑚・山吹・空色の順)で、行頭は色の角丸の四角。図解は珊瑚と淡い桃色の面、強調は淡い桃色のマーカー
- グラレコ: 部品の名前と書き方は breeze と同じ。パネルは白い面に細い枠で、見出しは章の色の薄い面と色の番号札(1 珊瑚、2 山吹、3 空色、4 青緑)。決定事項は珊瑚の面、ネクストアクションは白い面

## lilac スタイル

淡い青紫の地に白いカードを浮かべ、濃い紺の文字と藤紫の 1 色で組む、すっきり読ませるスタイル。

- 色: 地 `#f0f2ff`、カードは白(角丸 36px、柔らかい影)、文字は濃い紺 `#1e2033`。中心の色は藤紫 `#6a5bbd`(淡い地の文字は `#5847ad`)、薄い面 `#f0ecfa`。表紙の題は青 `#4f6cd4` から藤紫へのグラデーション
- 題の書き方: 題・まとめの題・締めの見出し・スライドの見出しは、最初の読点(、)のあとが藤紫になる。「今ゼロから始めるなら、この順番」のように、前半に場面、後半に言いたいことを置くと映える。読点がなければ全体が紺(表紙とサムネイルは全体がグラデーション)
- 章の色: `episode.yaml` の章の `color` をそのまま使う。既定の見た目に合うのは `purple` → `blue` → `green`(書かなければこの順に回る)。`coral` `orange` `teal` `magenta` `navy` も使える
- カード: 表紙(方眼の地に題と日付、右に少し傾けた白いカードで章の一覧)、中扉(白いカードに題、下に全章の並びを「CHAPTER n ▶」でつなぎ、今の章だけ章の色で塗る)、まとめ(白いカードに番号の札つきの薄い藤紫の行。最後の行は結論として藤紫で塗って白抜き)、締め(藤紫で塗った結論の箱と、灰紫の面に白い担当の箱)
- 本編の枠: 淡い青紫の地に影つきの角丸のスライド窓、上に章の並び(今の章は章の色の札)、右に白い章の欄(話題は番号の札つきの薄い藤紫の行、今の話題は章の色で塗る)、下に白い字幕欄
- スライド(`slide.html`): 小見出し(`label`)は藤紫、見出しは太字で読点のあとが藤紫。箇条は薄い藤紫の行に藤紫の番号の札。図解は藤紫と薄い藤紫の面、強調は淡い藤紫のマーカー
- グラレコ: 部品の名前と書き方は breeze と同じ。パネルは影つきの白いカードで、見出しは章の色の番号札と題(1 藤紫、2 青、3 緑、4 山吹)。題の後半を章の色にするなら `<span class="acc">`。決定事項は藤紫の面、ネクストアクションは白い面

## 同梱していないスタイルを使う(styles_path)

企業のブランド配色など、公開しないスタイルは skill の外のフォルダに置き、設定 `styles_path` で探す場所に足す。フォルダの中身は `assets/styles/` と同じ形(`<スタイル名>/style.yaml` など)。

```yaml
---
styles_path: ~/src/my-digesta-themes/styles   # プロジェクトか会議の digesta.md の冒頭に書く
style: mybrand
---
```

- 複数あるときは `:` 区切りか YAML のリスト。相対パスはプロジェクトのフォルダ(会議の親)から解決する。
- 環境変数 `DIGESTA_STYLES_PATH` にも同じ形式で書ける(全プロジェクトに効かせたいとき)。
- 同じ名前のスタイルは、`styles_path` > `DIGESTA_STYLES_PATH` > 同梱、の順に先に見つかったものを使う。
- 実際に使われたフォルダは `digest.py status` の「スタイルのフォルダ」に出る。

## 新しいスタイルを追加する

`assets/styles/<名前>/`(公開しないなら `styles_path` のフォルダの `<名前>/`)に次を置く。既存のスタイルをコピーして直すのが早い。キャラクター画像を使うスタイルは、`style.yaml` に `char_style`(画像生成プロンプトの共通の前置き)を書き、cards / frame / grareco で `../chars/<name>.jpg` を参照する。

| ファイル | 役割 |
|---|---|
| `style.yaml` | 名前、説明、フォント(Google Fonts の OFL フォント。ファイル名: [フォルダ, family, weight]。google/fonts に可変フォントしかないときは [フォルダ, family, weight, 可変フォントのファイル名] で、その太さの静的なファイルを作る)、字幕フォント、動画の背景色 `paper`、BGM の既定の指示文 |
| `cards.html` | 動画のカード5種(opening / chapter / recap / ending / outro)と、任意でサムネイル(`<section id="thumb">`。タイトルスライドの体裁。動画の先頭フレームと `_thumbnail.png` になる。無ければ opening の完成状態を使う)。`#id=…&ch=…&nd=…&img=…` で内容を切り替え、まとめカードは `ch=all` のとき `EP.chapters` の章の代わりに `EP.summary`(章と同じ形。`n` は 0)で描き(`compact: true` の全体のまとめ)、`window.seek(ms)` と `window.END` と `window.READY` を実装する |
| `frame.html` | 本編の枠。`#ch=…&topic=…`。スライド領域(44,104 から 1344x756)を透明にする |
| 描画部品の JS | `ICONS` / `icon()` / `mountIcons()` / `mountBoxes()` / `mountArrows()` / `PAL`(章の色名 → `{hex, tint}`)を定義する。cards / frame / grareco から呼ばれる |
| `grareco-base.html` | グラレコの雛形。`lib/fonts.css` と `lib/<描画部品>.js` と `lib/icons.js` を読み込み、描画が終わったら `window.READY = true` にする |

`episode.yaml` の項目(`chapters[].color` の色名、`face`、`deco`、`recap`、`ending`、`outro`)はすべてのスタイルで同じ意味に解釈されるようにする。使わない項目は無視してよい(business は `face` を無視する)。
