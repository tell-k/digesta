// 図解のスライド(cuts.yaml の kind。下の DIAGRAM_KINDS)を描く。slide.html から diagram(slide, q) で使う。
// 要素を読み上げの順に 1 つずつ出し、その要素を話している間だけ光らせる。時刻は slide.html の #lead(声が始まる秒)と
// #voice(声の長さ)から決める(digest.py が渡す)。アニメーションはすべて有限にし、終わった形(全部の要素が出た状態)で止める。
// 色はスライド側の CSS 変数で決める: --dg-accent(強調)、--dg-tint(光らせる面)、--dg-line(線)、--dg-card(箱の地)、
// --dg-ink(文字)、--dg-sub(補足の文字)、--dg-mark / --dg-mark-bg(<mark> の文字と背景)、--dg-radius(箱の角丸)
const DIAGRAM_KINDS = ["cycle", "hub", "layers", "matrix", "flow", "compare", "cards", "bars", "share", "stats", "timeline", "tree", "table", "waterfall", "line", "roadmap", "plot", "voices"];

(() => {
  const css = `
  .dg { flex:1; min-height:0; position:relative; color:var(--dg-ink, inherit);
    --acc:var(--dg-accent, var(--c, #2f7bd8)); --tint:var(--dg-tint, color-mix(in srgb, var(--acc) 14%, var(--dg-card, #fff)));
    --ln:var(--dg-line, color-mix(in srgb, currentColor 18%, transparent)); --card:var(--dg-card, var(--paper, #fff));
    --sub2:var(--dg-sub, var(--sub, #6b7280)); --rad:var(--dg-radius, 10px); }
  .dg mark { background:var(--dg-mark-bg, none); color:var(--dg-mark, var(--acc)); font-weight:700; }
  .dg-step { opacity:0; animation: dg-pop .5s ease-out var(--at) forwards, dg-active var(--per) ease-in-out var(--at); }
  @keyframes dg-pop { from { opacity:0; transform:translateY(14px); } to { opacity:1; transform:none; } }
  /* 話している間の要素を、強調の色の枠と薄い面で光らせる */
  @keyframes dg-active { 10%, 90% { border-color:var(--acc); background:var(--tint); } }
  @keyframes dg-draw { to { transform:scaleX(1); } }
  .dg-ico svg { display:block; }
  /* cycle・hub: 楕円の上に要素を並べる。位置は --i と --n から、楕円の大きさ --rx・--ry は PREPARE で測って決める */
  .dg-orbit { position:absolute; inset:0; --rx:440px; --ry:190px; }
  .dg-on { position:absolute; width:250px; --a:calc(-90deg + var(--i) * 360deg / var(--n));
    left:calc(50% + cos(var(--a)) * var(--rx)); top:calc(50% + sin(var(--a)) * var(--ry)); transform:translate(-50%, -50%); }
  .dg-node { box-sizing:border-box; padding:12px 14px; display:flex; flex-direction:column; align-items:center; gap:4px; text-align:center;
    background:var(--card); border:2px solid var(--ln); border-radius:var(--rad); }
  .dg-label { font-size:28px; font-weight:700; line-height:1.3; }
  .dg-detail { font-size:20px; line-height:1.4; color:var(--sub2); }
  .dg-ring { position:absolute; box-sizing:border-box; left:calc(50% - var(--rx)); top:calc(50% - var(--ry));
    width:calc(var(--rx) * 2); height:calc(var(--ry) * 2); border:6px solid var(--ln); border-radius:50%; }
  /* 話す長さに合わせて、上から時計回りに輪を描いていく */
  @property --dg-sweep { syntax:"<angle>"; inherits:false; initial-value:0deg; }
  .dg-ring.sweep { border-color:var(--acc); mask:conic-gradient(#000 var(--dg-sweep), transparent 0); animation:dg-sweep var(--span) linear var(--at) forwards; }
  @keyframes dg-sweep { to { --dg-sweep:360deg; } }
  /* 一周したあと、話し終わるまで点が輪を回る(回数は有限) */
  @property --dg-t { syntax:"<angle>"; inherits:false; initial-value:-90deg; }
  .dg-dot { position:absolute; width:18px; height:18px; margin:-9px 0 0 -9px; border-radius:50%; background:var(--acc); opacity:0;
    left:calc(50% + cos(var(--dg-t)) * (var(--rx) - 3px)); top:calc(50% + sin(var(--dg-t)) * (var(--ry) - 3px));
    animation:dg-turn var(--lap) linear var(--at) var(--laps); }
  @keyframes dg-turn { from { opacity:1; --dg-t:-90deg; } to { opacity:1; --dg-t:270deg; } }
  /* hub: 中心の丸から、まわりの要素へ線を伸ばす */
  .dg-center { position:absolute; left:calc(50% - 85px); top:calc(50% - 85px); box-sizing:border-box; width:170px; height:170px; border-radius:50%;
    padding:14px; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:4px; text-align:center;
    background:var(--acc); color:#fff; border:2px solid var(--acc); }
  .dg-center .dg-label { font-size:26px; }
  .dg-spoke { position:absolute; left:50%; top:50%; height:4px; margin-top:-2px; background:var(--acc); transform-origin:left center;
    --a:calc(-90deg + var(--i) * 360deg / var(--n)); --dx:calc(cos(var(--a)) * var(--rx)); --dy:calc(sin(var(--a)) * var(--ry));
    width:hypot(var(--dx), var(--dy)); rotate:atan2(var(--dy), var(--dx)); transform:scaleX(0); animation:dg-draw .4s ease-out var(--at) forwards; }
  /* layers: 上から順に積んだ層。下ほど幅を広げる。高さは層の数で分け合う(1 層 150px まで) */
  .dg-layers { position:absolute; inset:0; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:12px; }
  .dg-layer { box-sizing:border-box; width:calc(68% + 32% * var(--i) / max(var(--n) - 1, 1)); flex:1 1 0; max-height:150px; padding:16px 30px; display:flex; align-items:center; gap:28px;
    background:var(--card); border:2px solid var(--ln); border-left:12px solid var(--acc); border-radius:var(--rad); }
  .dg-layer .dg-label { flex:none; font-size:32px; }
  .dg-layer .dg-detail { font-size:24px; }
  /* matrix: 縦横の軸で 4 つに分ける。勧める升(pick)は最後に強調する */
  .dg-matrix { position:absolute; inset:0; display:grid; grid-template-columns:auto minmax(0, 1fr) minmax(0, 1fr); grid-template-rows:1fr 1fr auto; gap:12px; }
  .dg-axis { display:flex; justify-content:space-between; font-size:22px; font-weight:700; color:var(--acc); }
  .dg-axis-y { grid-column:1; grid-row:1 / 3; flex-direction:column; align-items:flex-end; padding-right:14px; border-right:4px solid var(--acc); }
  .dg-axis-x { grid-column:2 / 4; grid-row:3; padding-top:8px; border-top:4px solid var(--acc); }
  .dg-cell { box-sizing:border-box; padding:18px 26px; display:flex; flex-direction:column; justify-content:center; gap:8px;
    background:var(--card); border:2px solid var(--ln); border-radius:var(--rad); }
  .dg-cell .dg-label { font-size:30px; }
  .dg-cell .dg-detail { font-size:23px; }
  .dg-cell.pick { animation: dg-pop .5s ease-out var(--at) forwards, dg-active var(--per) ease-in-out var(--at), dg-pick .6s ease-out var(--end) forwards; }
  @keyframes dg-pick { to { background:var(--tint); border-color:var(--acc); box-shadow:inset 0 0 0 4px var(--acc); } }
  /* 子要素ごと出す(dg-show)と、その中の箱を光らせる(dg-hl)。--at・--per は親から受け継ぐ */
  .dg + .dg-note { margin-top:10px; }
  .dg-show { opacity:0; animation:dg-pop .5s ease-out var(--at) forwards; }
  .dg-hl { border:2px solid transparent; border-radius:var(--rad); animation:dg-active var(--per) ease-in-out var(--at); }
  /* flow: 左から右へ。矢印は次の要素の少し前に伸びる */
  .dg-flow { position:absolute; inset:0; display:flex; align-items:center; justify-content:center; }
  .dg-fnode { flex:1 1 0; max-width:270px; box-sizing:border-box; padding:22px 14px; display:flex; flex-direction:column; align-items:center; gap:6px; text-align:center;
    background:var(--card); border:2px solid var(--ln); border-radius:var(--rad); }
  .dg-arrow { flex:0 0 52px; height:4px; margin:0 6px; background:var(--acc); position:relative; transform-origin:left center; transform:scaleX(0);
    animation:dg-draw .35s ease-out var(--at) forwards; }
  .dg-arrow::after { content:""; position:absolute; right:-4px; top:-8px; border:10px solid transparent; border-left:14px solid var(--acc); border-right:0; }
  /* compare: 2 列。good は強調の色、bad は灰色の見出し */
  .dg-compare { position:absolute; inset:0; display:grid; grid-template-columns:1fr 1fr; gap:28px; align-items:center; }
  .dg-col { box-sizing:border-box; display:flex; flex-direction:column; background:var(--card); border:2px solid var(--ln); border-radius:var(--rad); overflow:hidden; }
  .dg-col-h { font-size:32px; font-weight:700; padding:16px 28px; color:#fff; background:color-mix(in srgb, var(--sub2) 85%, var(--card)); }
  .dg-col.tone-good .dg-col-h { background:var(--acc); }
  .dg-col.tone-neutral .dg-col-h { background:var(--tint); color:var(--acc); }
  .dg-col-list { padding:22px 28px 26px; display:flex; flex-direction:column; gap:16px; }
  .dg-col-i { font-size:30px; line-height:1.45; padding-left:30px; position:relative; }
  .dg-col-i::before { content:""; position:absolute; left:4px; top:.55em; width:12px; height:12px; border-radius:50%; background:var(--acc); }
  .dg-col.tone-bad .dg-col-i::before { background:var(--sub2); }
  /* cards: 横に並べた札 */
  .dg-fnode .dg-label { font-size:32px; }
  .dg-fnode .dg-detail { font-size:22px; }
  .dg-cards { position:absolute; inset:0; display:grid; grid-template-columns:repeat(var(--n), minmax(0, 1fr)); gap:24px; align-content:center; }
  .dg-card { box-sizing:border-box; min-height:300px; padding:28px 22px; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:12px; text-align:center;
    background:var(--card); border:2px solid var(--ln); border-top:10px solid var(--acc); border-radius:var(--rad); }
  .dg-card .dg-label { font-size:32px; }
  .dg-card .dg-detail { font-size:23px; }
  /* bars: 横棒。名前は左に右揃え、値は棒の右。棒は出るときに左から伸びる */
  .dg-bars { position:absolute; inset:0; display:flex; flex-direction:column; justify-content:center; gap:18px; }
  .dg-row { display:grid; grid-template-columns:minmax(0, 260px) minmax(0, 1fr); align-items:center; gap:18px; padding:4px 8px; border:2px solid transparent; border-radius:var(--rad);
    opacity:0; animation:dg-pop .4s ease-out var(--at) forwards, dg-active var(--per) ease-in-out var(--at); }
  .dg-row .dg-label { font-size:30px; text-align:right; }
  .dg-track { display:flex; align-items:center; gap:12px; min-width:0; }
  .dg-bar { height:44px; width:calc(var(--w) * (100% - 130px)); background:color-mix(in srgb, var(--sub2) 45%, var(--card)); transform-origin:left center; transform:scaleX(0);
    animation:dg-draw .6s ease-out var(--at) forwards; }
  .dg-row.hi .dg-bar { background:var(--acc); }
  .dg-val { font-size:30px; font-weight:700; white-space:nowrap; }
  .dg-row.hi .dg-val { color:var(--acc); }
  /* share: 1 本の横棒を区切る。区切りの間は地の色を見せる */
  .dg-share { position:absolute; inset:0; display:flex; align-items:center; gap:4px; padding-bottom:60px; }
  .dg-seg { flex:var(--v) 1 0; min-width:0; display:flex; flex-direction:column; gap:14px; opacity:0; animation:dg-pop .4s ease-out var(--at) forwards; }
  .dg-seg-bar { height:110px; background:color-mix(in srgb, var(--sub2) 45%, var(--card)); }
  .dg-seg.hi .dg-seg-bar { background:var(--acc); }
  .dg-seg-l { width:max-content; white-space:nowrap; border:2px solid transparent; border-radius:var(--rad); padding:2px 6px; animation:dg-active var(--per) ease-in-out var(--at); }
  .dg-seg-l .dg-label { font-size:24px; }
  .dg-seg-l .dg-val { font-size:30px; }
  .dg-seg.hi .dg-val { color:var(--acc); }
  .dg-seg:last-child .dg-seg-l { align-self:flex-end; text-align:right; }
  /* stats: 大きな数字を 3 つまで */
  .dg-stats { position:absolute; inset:0; display:flex; align-items:center; justify-content:center; gap:32px; }
  .dg-stat { flex:1 1 0; max-width:360px; box-sizing:border-box; padding:28px 20px; display:flex; flex-direction:column; align-items:center; gap:8px; text-align:center;
    background:var(--card); border:2px solid var(--ln); border-radius:var(--rad); }
  .dg-big { font-size:84px; font-weight:700; line-height:1.1; color:var(--acc); white-space:nowrap; }
  .dg-stat .dg-label { font-size:28px; }
  /* timeline: 横の線の上に出来事を等間隔に置く。時刻は線の上、名前は線の下 */
  .dg-tl { position:absolute; inset:0; display:grid; grid-template-columns:repeat(var(--n), minmax(0, 1fr)); }
  .dg-tl-line { position:absolute; left:4%; right:4%; top:calc(50% - 2px); height:4px; background:var(--acc); transform-origin:left center; transform:scaleX(0);
    animation:dg-draw var(--span) linear var(--at) forwards; }
  .dg-ev { display:grid; grid-template-rows:1fr auto 1fr; justify-items:center; text-align:center; position:relative; padding:0 8px; }
  .dg-when { align-self:end; padding-bottom:18px; font-size:32px; font-weight:700; color:var(--acc); }
  .dg-pt { width:22px; height:22px; border-radius:50%; background:var(--acc); border:4px solid var(--acc); }
  .dg-evb { align-self:start; margin-top:14px; padding:10px 12px; display:flex; flex-direction:column; gap:6px; }
  .dg-ev .dg-label { font-size:31px; }
  .dg-ev .dg-detail { font-size:22px; }
  .dg-ev.plan .dg-pt { background:var(--card); }
  .dg-ev.plan .dg-when, .dg-ev.plan .dg-label { color:var(--sub2); }
  /* tree: 親から子へ線を分ける(子の下に孫を縦に並べる) */
  .dg-tree { position:absolute; inset:0; display:flex; flex-direction:column; align-items:center; justify-content:center; --tl:color-mix(in srgb, var(--acc) 55%, transparent); }
  .dg-root { box-sizing:border-box; padding:12px 30px; display:flex; align-items:center; gap:12px; background:var(--acc); color:#fff; border:2px solid var(--acc); border-radius:var(--rad); }
  .dg-root .dg-label { font-size:30px; }
  .dg-kids { display:flex; justify-content:center; padding:34px 0 0; position:relative; width:100%; }
  .dg-kids::before { content:""; position:absolute; top:0; left:50%; height:34px; border-left:3px solid var(--tl); }
  .dg-kids > .dg-kid { flex:1 1 0; max-width:290px; padding:34px 10px 0; position:relative; display:flex; flex-direction:column; align-items:center; }
  .dg-kids > .dg-kid::before, .dg-kids > .dg-kid::after { content:""; position:absolute; top:0; right:50%; width:50%; height:34px; border-top:3px solid var(--tl); }
  .dg-kids > .dg-kid::after { right:auto; left:50%; border-left:3px solid var(--tl); }
  .dg-kids > .dg-kid:first-child::before, .dg-kids > .dg-kid:last-child::after { border-top:0; }
  .dg-kids > .dg-kid:only-child::before { border:0; }
  .dg-kbox { box-sizing:border-box; width:100%; padding:12px 10px; display:flex; flex-direction:column; align-items:center; gap:4px; text-align:center;
    background:var(--card); border:2px solid var(--ln); }
  .dg-kbox .dg-label { font-size:26px; }
  .dg-kbox .dg-detail { font-size:19px; }
  .dg-gk { padding:10px 0 0 18px; align-self:stretch; box-sizing:border-box; display:flex; flex-direction:column; gap:8px; border-left:3px solid var(--tl); margin-left:20px; }
  .dg-gbox { padding:6px 12px; background:var(--tint); border-radius:var(--rad); }
  .dg-gbox .dg-label { font-size:21px; font-weight:500; }
  /* bars の物差し: 目標線(target)と、2 本の差の札(diff)。線の位置は棒と同じ式で決める */
  .dg-barbox { position:relative; display:flex; flex-direction:column; gap:18px; }
  .dg-barbox.has-diff { margin-right:190px; }
  .dg-row.plan .dg-bar { background:var(--card); border:3px dashed color-mix(in srgb, var(--sub2) 70%, var(--card)); }
  .dg-row.plan.hi .dg-bar { border-color:var(--acc); }
  .dg-goal { position:absolute; opacity:0; animation:dg-fade .5s ease-out var(--at) forwards; color:var(--ink, inherit); }
  @keyframes dg-fade { to { opacity:1; } }
  .dg-goal-l { position:absolute; white-space:nowrap; font-size:23px; font-weight:700; line-height:1.3; }
  .dg-barbox .dg-goal { left:calc(288px + var(--w) * (100% - 428px)); top:-6px; bottom:-6px; border-left:3px dashed currentColor; }
  .dg-barbox .dg-goal-l { bottom:100%; left:0; transform:translateX(-50%); padding-bottom:4px; }
  .dg-barbox .dg-val { position:relative; z-index:1; paint-order:stroke; -webkit-text-stroke:8px var(--card); }
  .dg-diff { position:absolute; left:calc(100% + 6px); width:22px; border:3px solid var(--acc); border-left:0; opacity:0; animation:dg-fade .5s ease-out var(--at) forwards; }
  .dg-diff-l { position:absolute; left:calc(100% + 12px); top:50%; transform:translateY(-50%); width:140px; font-size:30px; font-weight:700; line-height:1.25; color:var(--acc); }
  /* timeline: 予定に入ったところから線を破線にする */
  .dg-tl-line.plan { background:repeating-linear-gradient(90deg, var(--acc) 0 12px, transparent 12px 22px); }
  /* tree: 子ごとの打ち手(action)を下にそろえる */
  .dg-act { margin-top:auto; padding-top:14px; width:100%; }
  .dg-actb { box-sizing:border-box; padding:10px 12px; border:3px solid var(--acc); border-radius:var(--rad); background:var(--card); color:var(--acc); font-size:23px; font-weight:700; line-height:1.35; text-align:center; }
  /* table: 横の罫線だけの表。推す行(hi)に薄い面、比べる基準の行(base)は灰色 */
  .dg-table { position:absolute; inset:0; display:flex; flex-direction:column; justify-content:center; }
  .dg-tr { box-sizing:border-box; display:grid; grid-template-columns:var(--cols); align-items:center; column-gap:8px; border-bottom:1.5px solid var(--ln); }
  .dg-tr.head { border-bottom:3px solid currentColor; }
  .dg-tr.body { flex:1 1 auto; min-height:64px; max-height:112px; opacity:0; animation:dg-pop .5s ease-out var(--at) forwards, dg-rowhl var(--per) ease-in-out var(--at); }
  @keyframes dg-rowhl { 10%, 90% { background:var(--tint); } }
  .dg-td { min-width:0; padding:8px 14px; font-size:26px; line-height:1.35; }
  .dg-td.num { text-align:right; font-variant-numeric:tabular-nums; }
  .dg-td.mk { text-align:center; }
  .dg-mark { font-size:40px; line-height:1; font-weight:700; }
  .dg-tr.head .dg-td { font-size:22px; font-weight:700; color:var(--sub2); align-self:end; }
  .dg-td.name { font-weight:700; }
  .dg-td.so { word-break:auto-phrase; padding-left:26px; font-size:25px; font-weight:700; }
  .dg-tr.base .dg-td { color:var(--sub2); font-weight:500; }
  .dg-tr.hi { background:var(--tint); box-shadow:inset 8px 0 0 var(--acc); }
  .dg-tr.hi .dg-td { font-weight:700; }
  .dg-tr.hi .name, .dg-tr.hi .so, .dg-tr.hi .dg-mark { color:var(--acc); }
  /* waterfall: 増減を階段でつなぐ。両端の合計は塗り、途中は増減のぶんだけ。y は 0〜1 の割合 */
  .dg-wf { position:absolute; inset:0; }
  .dg-wf-plot { position:absolute; left:0; right:0; top:52px; bottom:84px; border-bottom:3px solid currentColor; }
  .dg-wf-col { position:absolute; top:0; bottom:0; left:calc(var(--i) * 100% / var(--n)); width:calc(100% / var(--n)); }
  .dg-wf-bar { position:absolute; left:14%; right:14%; bottom:calc(var(--y0) * 100%); height:max(3px, calc(var(--h) * 100%)); box-sizing:border-box;
    background:color-mix(in srgb, var(--sub2) 45%, var(--card)); transform:scaleY(0); transform-origin:center var(--from); animation:dg-grow .6s ease-out var(--at) forwards; }
  @keyframes dg-grow { to { transform:none; } }
  .dg-wf-col.total .dg-wf-bar { background:color-mix(in srgb, var(--sub2) 85%, var(--card)); }
  .dg-wf-col.hi .dg-wf-bar { background:var(--acc); }
  .dg-wf-col.plan .dg-wf-bar { background:var(--card); border:3px dashed color-mix(in srgb, var(--sub2) 85%, var(--card)); }
  .dg-wf-col.plan.hi .dg-wf-bar { border-color:var(--acc); }
  .dg-wf-link { position:absolute; left:86%; width:28%; bottom:calc(var(--y) * 100%); border-top:2px solid var(--sub2); opacity:0; animation:dg-fade .3s ease-out var(--at) forwards; }
  .dg-wf-val { position:absolute; left:0; right:0; bottom:calc(var(--y) * 100% + 6px); text-align:center; font-size:30px; font-weight:700; line-height:1.3; white-space:nowrap;
    paint-order:stroke; -webkit-text-stroke:8px var(--card); z-index:1; opacity:0; animation:dg-fade .5s ease-out var(--at) forwards; }
  .dg-wf-col.hi .dg-wf-val { color:var(--acc); }
  .dg-wf-name { position:absolute; left:2px; right:2px; top:calc(100% + 8px); height:74px; text-align:center; opacity:0; animation:dg-fade .5s ease-out var(--at) forwards; }
  .dg-wf-name .dg-label { font-size:25px; }
  .dg-wf-plot .dg-goal, .dg-ln-plot .dg-goal { left:0; right:0; bottom:calc(var(--y) * 100%); border-top:3px dashed currentColor; }
  .dg-wf.has-goal .dg-wf-plot { right:120px; }
  .dg-wf-plot .dg-goal-l { left:calc(100% + 10px); top:0; transform:translateY(-50%); }
  /* line: 推移。線は左から引く。名前と最後の値は線の右端に直接置く */
  .dg-ln { position:absolute; inset:0; }
  .dg-ln-plot { position:absolute; left:84px; right:236px; top:34px; bottom:52px; border-bottom:3px solid currentColor; }
  .dg-ln-grid { position:absolute; left:0; right:0; bottom:calc(var(--y) * 100%); border-top:1px solid var(--ln); }
  .dg-ln-y { position:absolute; right:calc(100% + 12px); transform:translateY(-50%); font-size:20px; color:var(--sub2); white-space:nowrap; }
  .dg-ln-x { position:absolute; top:calc(100% + 10px); left:calc(var(--x) * 100%); transform:translateX(-50%); font-size:22px; white-space:nowrap; }
  .dg-ln-span { position:absolute; top:0; bottom:0; background:color-mix(in srgb, var(--sub2) 14%, transparent); opacity:0; animation:dg-fade .5s ease-out var(--at) forwards; }
  .dg-ln-span .dg-goal-l { left:50%; top:-32px; transform:translateX(-50%); font-size:21px; }
  .dg-ln-s { position:absolute; inset:0; clip-path:inset(-20px 100% -20px -20px); animation:dg-wipe 1s ease-out var(--at) forwards; color:color-mix(in srgb, var(--sub2) 60%, var(--card)); }
  @keyframes dg-wipe { to { clip-path:inset(-20px -20px -20px -20px); } }
  .dg-ln-s.hi { color:var(--acc); z-index:1; }
  .dg-ln-s svg { position:absolute; inset:0; width:100%; height:100%; overflow:visible; }
  .dg-ln-s path { fill:none; stroke:currentColor; stroke-width:4; vector-effect:non-scaling-stroke; stroke-linejoin:round; }
  .dg-ln-s.hi path { stroke-width:7; }
  .dg-ln-s path.plan { stroke-dasharray:12 10; }
  .dg-ln-p { position:absolute; left:calc(var(--x) * 100% - 8px); bottom:calc(var(--y) * 100% - 8px); width:16px; height:16px; box-sizing:border-box; border-radius:50%; background:currentColor; border:3px solid currentColor; }
  .dg-ln-p.plan { background:var(--card); }
  .dg-ln-v { position:absolute; left:calc(var(--x) * 100%); bottom:calc(var(--y) * 100% + 12px); font-size:26px; font-weight:700; white-space:nowrap; paint-order:stroke; -webkit-text-stroke:8px var(--card); }
  .dg-ln-end { position:absolute; left:calc(100% + 20px); width:214px; padding:5px 0; opacity:0; animation:dg-fade .5s ease-out var(--at) forwards; color:var(--sub2); display:flex; flex-wrap:wrap; align-items:baseline; column-gap:10px; }
  .dg-ln-end .dg-label { font-size:23px; }
  .dg-ln-end .dg-val { font-size:27px; line-height:1.3; }
  .dg-ln-end.hi { color:var(--acc); }
  .dg-ln-end.hi .dg-val { font-size:34px; }
  .dg-ln-end.goal { color:inherit; }
  /* roadmap: 時期の矢羽根 × 対象の行。塗りは済んだもの、破線の枠は予定 */
  .dg-rm { position:absolute; inset:0; display:flex; flex-direction:column; justify-content:center; }
  .dg-rm-r { flex:1 1 auto; min-height:66px; max-height:116px; display:grid; grid-template-columns:210px minmax(0, 1fr); align-items:stretch; border-bottom:1.5px solid var(--ln); }
  .dg-rm-r.head { flex:0 0 52px; min-height:0; border-bottom:0; margin-bottom:8px; }
  .dg-rm-r > .name { align-self:center; padding-right:14px; opacity:0; animation:dg-fade .5s ease-out var(--at) forwards; }
  .dg-rm-r > .name .dg-label { font-size:26px; }
  .dg-rm-key { align-self:center; font-size:18px; line-height:1.35; color:var(--sub2); display:flex; flex-direction:column; gap:2px; }
  .dg-rm-key span::before { content:""; display:inline-block; width:26px; height:12px; margin-right:8px; box-sizing:border-box; background:color-mix(in srgb, var(--sub2) 60%, var(--card)); }
  .dg-rm-key span + span::before { background:none; border:2px dashed var(--sub2); }
  .dg-rm-ps { display:grid; grid-template-columns:repeat(var(--n), minmax(0, 1fr)); }
  .dg-rm-p { display:flex; align-items:center; justify-content:center; font-size:23px; font-weight:700; background:var(--tint); color:var(--acc); margin-right:-10px;
    clip-path:polygon(0 0, calc(100% - 18px) 0, 100% 50%, calc(100% - 18px) 100%, 0 100%, 18px 50%); }
  .dg-rm-p:first-child { clip-path:polygon(0 0, calc(100% - 18px) 0, 100% 50%, calc(100% - 18px) 100%, 0 100%); }
  .dg-rm-p:last-child { margin-right:0; }
  .dg-rm-p.now { background:var(--acc); color:#fff; }
  .dg-rm-lane { position:relative; }
  .dg-rm-now { position:absolute; inset:0 auto 0 calc(var(--i) * 100% / var(--n)); width:calc(100% / var(--n)); background:color-mix(in srgb, var(--acc) 8%, transparent); }
  .dg-rm-it { position:absolute; top:9px; bottom:9px; left:calc(var(--i) * 100% / var(--n) + 5px); width:calc(var(--w) * 100% / var(--n) - 10px); box-sizing:border-box; padding:4px 10px;
    display:flex; align-items:center; justify-content:center; text-align:center; background:var(--card); border:3px dashed color-mix(in srgb, var(--sub2) 60%, var(--card)); border-radius:min(var(--rad), 8px);
    opacity:0; animation:dg-pop .5s ease-out var(--at) forwards; }
  .dg-rm-it .dg-label { font-size:22px; line-height:1.25; }
  .dg-rm-it.done { border-style:solid; border-color:transparent; background:color-mix(in srgb, var(--sub2) 26%, var(--card)); }
  .dg-rm-it.hi { border-color:var(--acc); color:var(--acc); }
  .dg-rm-it.done.hi { background:var(--acc); color:#fff; }
  /* plot: 2 軸の実数の位置。名前は PREPARE で、点や他の名前に重ならない側に置く */
  .dg-pl { position:absolute; inset:0; }
  .dg-pl-area { position:absolute; left:70px; right:30px; top:10px; bottom:62px; border-left:3px solid currentColor; border-bottom:3px solid currentColor; }
  .dg-pl-tick { position:absolute; font-size:20px; color:var(--sub2); white-space:nowrap; }
  .dg-pl-ax { position:absolute; font-size:23px; font-weight:700; white-space:nowrap; }
  .dg-pl-ax.x { left:50%; top:calc(100% + 14px); transform:translateX(-50%); }
  .dg-pl-ax.y { right:calc(100% + 14px); top:50%; writing-mode:vertical-rl; transform:translateY(-50%); }
  .dg-pl-zone { position:absolute; box-sizing:border-box; border:3px dashed var(--acc); background:color-mix(in srgb, var(--acc) 8%, transparent); border-radius:var(--rad); opacity:0; animation:dg-fade .5s ease-out var(--at) forwards; }
  .dg-pl-zl { position:absolute; left:12px; top:6px; font-size:22px; font-weight:700; color:var(--acc); white-space:nowrap; }
  .dg-pl-pt { position:absolute; left:calc(var(--x) * 100%); bottom:calc(var(--y) * 100%); width:0; height:0; opacity:0; animation:dg-fade .5s ease-out var(--at) forwards; }
  .dg-pl-dot { position:absolute; left:-12px; top:-12px; width:24px; height:24px; border-radius:50%; background:color-mix(in srgb, var(--sub2) 60%, var(--card)); }
  .dg-pl-name { position:absolute; width:max-content; max-width:300px; padding:2px 6px; border:2px solid transparent; border-radius:var(--rad); animation:dg-active var(--per) ease-in-out var(--at); }
  .dg-pl-name > div { paint-order:stroke; -webkit-text-stroke:6px var(--card); }
  .dg-pl-name .dg-label { font-size:25px; }
  .dg-pl-name .dg-detail { font-size:20px; }
  .dg-pl-pt.hi .dg-pl-dot { left:-17px; top:-17px; width:34px; height:34px; background:var(--acc); }
  .dg-pl-pt.hi .dg-label { color:var(--acc); }
  /* voices: 左に数字、右にその理由になる声 */
  .dg-vo { position:absolute; inset:0; display:grid; grid-template-columns:minmax(0, 34fr) minmax(0, 66fr); gap:44px; align-items:center; }
  .dg-vo-n { display:flex; flex-direction:column; gap:22px; }
  .dg-vo-n .dg-stat { flex:none; max-width:none; padding:20px 16px; }
  .dg-vo-q { display:flex; flex-direction:column; gap:20px; }
  .dg-q { box-sizing:border-box; padding:18px 26px 18px 30px; background:var(--card); border:2px solid var(--ln); border-left:10px solid var(--acc); border-radius:var(--rad); }
  .dg-q.tone-bad { border-left-color:color-mix(in srgb, var(--sub2) 70%, var(--card)); }
  .dg-q .dg-label { font-size:28px; line-height:1.45; font-weight:500; }
  .dg-q .dg-detail { margin-top:6px; font-size:21px; }
  `;
  document.head.insertAdjacentHTML("beforeend", `<style>${css}</style>`);
})();

// 要素を出す時刻と、光る長さ。原稿(say)の中で各要素の名前が出る位置を、字幕と同じく文字数の割合で時刻にする
// (字幕にその言葉が出たころに光る)。names[i] は名前の候補のリスト(最初に見つかったものを使う)。原稿を前から順に探すので、
// 要素は原稿の順に並べる。読点・句点で区切った中にほかの要素の名前も並ぶところ(「注文から発送までの流れです」のような前置き)は、
// ほかに出てくる場所がないときだけ使う。見つからない要素は前後の要素の時刻から補い、半分以上が見つからなければ声の長さを等分する
function dgTimes(names, T) {
  const plain = (x) => String(x ?? "").replace(/<[^>]*>/g, "").replace(/\s/g, "");
  const text = plain(T.say), n = names.length;
  const alts = names.map((x) => [].concat(x).map(plain).filter(Boolean));
  // 区切り(読点・句点まで)ごとの、そこに出てくる要素の数
  const clauses = [...text.matchAll(/[^、。,.!?！？]+[、。,.!?！？]?/g)].map((m) => ({ s: m.index, e: m.index + m[0].length, t: m[0] }));
  const listed = (k) => { const c = clauses.find((c) => c.s <= k && k < c.e); return c && alts.filter((a) => a.length && c.t.includes(a[0])).length >= 2; };
  let from = 0;
  const pos = alts.map((as) => {
    let loose = null;
    for (const a of as) {
      for (let k = text.indexOf(a, from); k >= 0; k = text.indexOf(a, k + 1)) {
        if (!listed(k)) { from = k + a.length; return k / text.length; }
        if (loose == null) loose = [k, a];
      }
    }
    if (loose) { from = loose[0] + loose[1].length; return loose[0] / text.length; }
    return null;
  });
  const found = pos.filter((x) => x != null).length;
  let r;
  if (!text || found < Math.ceil(n / 2)) r = names.map((_, i) => i / n);
  else r = pos.map((x, i) => {
    if (x != null) return x;
    let a = i - 1; while (a >= 0 && pos[a] == null) a--;
    let b = i + 1; while (b < n && pos[b] == null) b++;
    const lo = a >= 0 ? pos[a] : 0, hi = b < n ? pos[b] : 1;
    return lo + ((hi - lo) * (i - a)) / (b - a);
  });
  const at = r.map((x) => T.lead + T.voice * x), end = T.lead + T.voice;
  const per = at.map((x, i) => Math.max(0.8, (i + 1 < n ? at[i + 1] : end) - x));
  return { at: (i) => at[i], per: (i) => per[i], end };
}

const dgVars = (v) => Object.entries(v).map(([k, x]) => `--${k}:${typeof x === "number" ? +x.toFixed(3) + (["i", "n", "w", "v", "laps"].includes(k) ? "" : "s") : x}`).join(";");
const dgStep = (cls, v, inner = "") => `<div class="${cls}" style="${dgVars(v)}">${inner}</div>`;
// イラストはスタイルの mountIcons() が <i data-ico> を置き換える。ないイラストの名前なら出さない(PREPARE で消す)
const dgIco = (name, size, color) => (name ? `<div class="dg-ico"><i data-ico="${name}" data-s="${size}"${color ? ` data-c="${color}"` : ""}></i></div>` : "");
const dgText = (cls, x) => (x != null && x !== "" ? `<div class="${cls}">${x}</div>` : "");
const dgNodeInner = (item, size = 52) => dgIco(item.icon, size, item.c) + dgText("dg-label", item.label) + dgText("dg-detail", item.detail);

function dgNode(item, i, n, at, per) {
  return `<div class="dg-on" style="--i:${i};--n:${n}">` + dgStep("dg-node dg-step dg-b", { at, per }, dgNodeInner(item)) + "</div>";
}

function dgCycle(items, T) {
  const { at, per, end } = dgTimes(items.map((x) => x.label), T), n = items.length;
  const lap = 3, laps = Math.floor((T.nd - end) / lap);
  return '<div class="dg-orbit"><div class="dg-ring"></div>' +
    dgStep("dg-ring sweep", { at: at(0), span: Math.max(0.5, end - at(0)) }) +
    (laps >= 1 ? dgStep("dg-dot", { at: end, lap, laps }) : "") +
    items.map((x, i) => dgNode(x, i, n, at(i), per(i))).join("") + "</div>";
}

function dgHub(hub, T) {
  const n = hub.items.length, c = hub.center;
  const { at, per } = dgTimes([c.label, ...hub.items.map((x) => x.label)], T);
  return '<div class="dg-orbit">' +
    hub.items.map((_, i) => dgStep("dg-spoke", { at: Math.max(0, at(i + 1) - 0.3), i, n })).join("") +
    dgStep("dg-center dg-step dg-b", { at: at(0), per: per(0) }, dgIco(c.icon, 56, "#ffffff") + dgText("dg-label", c.label)) +
    hub.items.map((x, i) => dgNode(x, i, n, at(i + 1), per(i + 1))).join("") + "</div>";
}

function dgLayers(layers, T) {
  const n = layers.length, { at, per } = dgTimes(layers.map((x) => x.label), T);
  return '<div class="dg-layers">' +
    layers.map((x, i) => dgStep("dg-layer dg-step dg-b", { at: at(i), per: per(i), i, n }, dgText("dg-label", x.label) + dgText("dg-detail", x.detail))).join("") + "</div>";
}

// cells は左上・右上・左下・右下の順。pick があれば、4 つを話したあと、原稿で pick の名前がもう一度出たところで強調する
function dgMatrix(m, T) {
  const cells = m.cells.slice(0, 4), pick = cells.find((x) => x.pick);
  const { at, per, end } = dgTimes([...cells.map((x) => x.label), ...(pick ? [pick.label] : [])], T);
  const last = pick ? at(4) : end;
  return '<div class="dg-matrix">' +
    `<div class="dg-axis dg-axis-y dg-b"><span>${m.y.high}</span><span>${m.y.low}</span></div>` +
    `<div class="dg-axis dg-axis-x dg-b"><span>${m.x.low}</span><span>${m.x.high}</span></div>` +
    cells.map((x, i) => dgStep(x.pick ? "dg-cell dg-step dg-b pick" : "dg-cell dg-step dg-b", { at: at(i), per: per(i), end: last },
      dgText("dg-label", x.label) + dgText("dg-detail", x.text))).join("") + "</div>";
}

// flow: 始まりと終わりのある順番。左から右へ、矢印を伸ばしながら要素を出す
function dgFlow(items, T) {
  const { at, per } = dgTimes(items.map((x) => x.label), T);
  return '<div class="dg-flow">' + items.map((x, i) =>
    (i ? dgStep("dg-arrow", { at: Math.max(0, at(i) - 0.35) }) : "") + dgStep("dg-fnode dg-step dg-b", { at: at(i), per: per(i) }, dgNodeInner(x, 48))).join("") + "</div>";
}

// compare: 2 つの比較。列ごとに出す。tone は good(強調の色)/ bad(灰色)/ neutral
function dgCompare(cols, T) {
  const { at, per } = dgTimes(cols.map((c) => [c.heading, ...(c.items || [])]), T);
  return '<div class="dg-compare">' + cols.slice(0, 2).map((c, i) =>
    dgStep(`dg-col dg-step dg-b tone-${c.tone || "neutral"}`, { at: at(i), per: per(i) },
      `<div class="dg-col-h">${c.heading}</div><div class="dg-col-list">${(c.items || []).map((x) => `<div class="dg-col-i">${x}</div>`).join("")}</div>`)).join("") + "</div>";
}

// cards: 並列の特徴。横に並べた札を順に出す
function dgCards(cards, T) {
  const { at, per } = dgTimes(cards.map((x) => x.heading), T);
  return `<div class="dg-cards" style="--n:${cards.length}">` + cards.map((x, i) =>
    dgStep("dg-card dg-step dg-b", { at: at(i), per: per(i) }, dgIco(x.icon, 64, x.c) + dgText("dg-label", x.heading) + dgText("dg-detail", x.text))).join("") + "</div>";
}

const dgNum = (x) => +String(x).replace(/[^0-9.\-]/g, "") || 0;

// bars: 横棒。棒の長さは value の大きさ。見てほしい 1 本(hi)だけ強調の色にする。
// target は目標の線、diff は 2 本の差の札(from から to への差を計算する。text で上書きできる)
function dgBars(bars, slide, T) {
  const unit = slide.unit, goal = slide.target, diff = slide.diff, n = bars.length;
  const { at, per, end } = dgTimes([...bars.map((x) => x.label), ...(goal ? [goal.label] : [])], T), max = Math.max(...bars.map((x) => dgNum(x.value)), goal ? dgNum(goal.value) : 0, 1e-9);
  const ix = (l) => bars.findIndex((x) => String(x.label) === String(l)), a = diff ? ix(diff.from) : -1, b = diff ? ix(diff.to) : -1;
  const extra = (goal ? dgStep("dg-goal", { at: at(n), w: dgNum(goal.value) / max }, `<div class="dg-goal-l">${goal.label} ${dgFmt(dgNum(goal.value), unit)}</div>`) : "") +
    (diff ? `<div class="dg-diff" data-a="${a}" data-b="${b}" style="--at:${Math.min(Math.max(at(a), at(b)) + 0.6, end).toFixed(3)}s"><div class="dg-diff-l">${diff.text ?? dgFmt(dgNum(bars[b].value) - dgNum(bars[a].value), unit, true)}</div></div>` : "");
  return `<div class="dg-bars"><div class="dg-barbox${diff ? " has-diff" : ""}">` + extra + bars.map((x, i) => dgStep(`dg-row dg-b${x.hi ? " hi" : ""}${x.plan ? " plan" : ""}`, { at: at(i), per: per(i), w: dgNum(x.value) / max },
    `<div class="dg-label">${x.label}</div><div class="dg-track"><div class="dg-bar"></div><div class="dg-val">${x.text ?? `${x.value}${unit || ""}`}</div></div>`)).join("") + "</div></div>";
}

// share: 全体の中の割合。1 本の横棒を区切る(円グラフにしない)。区切りの下に名前と割合を置く
function dgShare(parts, T) {
  const { at, per } = dgTimes(parts.map((x) => x.label), T), sum = parts.reduce((a, x) => a + dgNum(x.value), 0) || 1;
  const pct = (x) => x.text ?? `${Math.round((dgNum(x.value) / sum) * 100)}%`;
  return '<div class="dg-share">' + parts.map((x, i) => dgStep(`dg-seg${x.hi ? " hi" : ""}`, { at: at(i), per: per(i), v: dgNum(x.value) / sum },
    `<div class="dg-seg-bar"></div><div class="dg-seg-l dg-b"><div class="dg-label">${x.label}</div><div class="dg-val">${pct(x)}</div></div>`)).join("") + "</div>";
}

// stats: 1 つの数字で言えること。大きな数字を 3 つまで並べる
function dgStats(stats, T) {
  const { at, per } = dgTimes(stats.map((x) => [x.label, x.value]), T);
  return '<div class="dg-stats">' + stats.map((x, i) => dgStep("dg-stat dg-step dg-b", { at: at(i), per: per(i) },
    `<div class="dg-big">${x.value}</div>` + dgText("dg-label", x.label) + dgText("dg-detail", x.note))).join("") + "</div>";
}

// timeline: 時の流れ。線を左から伸ばしながら出来事を出す。plan: true は予定(白抜きの点と薄い文字)
function dgTimeline(evs, T) {
  const { at, per, end } = dgTimes(evs.map((x) => [x.label, x.when]), T), n = evs.length;
  const p = evs.findIndex((x) => x.plan), cut = p > 0 ? ((p - 0.5) / n) * 100 : p === 0 ? 4 : 96, t0 = at(0), span = Math.max(0.5, end - t0), k = p > 0 ? Math.max(at(p) - t0, 0.2) : span;
  const line = (cls, l, r, a, s) => `<div class="dg-tl-line${cls}" style="left:${l}%;right:${r}%;${dgVars({ at: a, span: s })}"></div>`;
  return `<div class="dg-tl" style="--n:${n}">` + (p === 0 ? "" : line("", 4, 100 - cut, t0, k)) + (p >= 0 ? line(" plan", cut, 4, p ? t0 + k : t0, p ? Math.max(span - k, 0.3) : span) : "") + evs.map((x, i) =>
    dgStep(`dg-ev dg-show${x.plan ? " plan" : ""}`, { at: at(i), per: per(i) },
      `<div class="dg-when">${x.when}</div><div class="dg-pt"></div><div class="dg-evb dg-hl dg-b">${dgText("dg-label", x.label)}${dgText("dg-detail", x.detail)}</div>`)).join("") + "</div>";
}

// tree: 1 つの親から 2 段まで枝分かれする分解。親、子の順に出す(孫と打ち手 action は子と一緒に出る)
function dgTree(t, T) {
  const kids = t.children || [], { at, per } = dgTimes([t.label, ...kids.map((k) => k.label)], T);
  const sub = (k) => (k.children || []).length ? `<div class="dg-gk">${k.children.map((g) => `<div class="dg-gbox dg-b">${dgText("dg-label", g.label)}</div>`).join("")}</div>` : "";
  return '<div class="dg-tree">' + dgStep("dg-root dg-step dg-b", { at: at(0), per: per(0) }, dgIco(t.icon, 48, "#ffffff") + dgText("dg-label", t.label)) +
    `<div class="dg-kids">${kids.map((k, i) => `<div class="dg-kid dg-show" style="${dgVars({ at: at(i + 1), per: per(i + 1) })}"><div class="dg-kbox dg-hl dg-b">${dgNodeInner(k, 44)}</div>${sub(k)}${k.action ? `<div class="dg-act"><div class="dg-actb dg-b">${k.action}</div></div>` : ""}</div>`).join("")}</div></div>`;
}

// 数を 3 桁ごとに区切る。sign なら増減として符号を付ける
const dgFmt = (x, unit, sign) => (sign ? (x > 0 ? "+" : x < 0 ? "−" : "±") : x < 0 ? "−" : "") + (+Math.abs(x).toFixed(6)).toLocaleString("en-US") + (unit || "");

// table: 同じ観点で比べる表。so は行ごとに言えること(右端の列)。◎○△× だけの升は大きく出す
function dgTable(t, T) {
  const cols = t.columns, rows = t.rows, so = rows.some((r) => r.so);
  const { at, per } = dgTimes(rows.map((r) => r.label), T);
  const isMark = (x) => /^[◎○△×]$/.test(String(x ?? "").trim()), isNum = (x) => /^(?=.*\d).{1,10}$|^[—–-]?$/.test(String(x ?? "").trim());
  const cls = cols.map((_, i) => (rows.every((r) => isMark(r.cells[i]) || !r.cells[i]) ? "mk" : rows.every((r) => isNum(r.cells[i])) ? "num" : ""));
  const tpl = `minmax(0, 1.25fr) repeat(${cols.length}, minmax(0, 1fr))${so ? " minmax(0, 1.6fr)" : ""}`;
  const td = (c, x) => `<div class="dg-td dg-b ${c}">${isMark(x) ? `<span class="dg-mark">${x}</span>` : x ?? ""}</div>`;
  return `<div class="dg-table" style="--cols:${tpl}"><div class="dg-tr head">${td("", t.corner)}${cols.map((c, i) => td(cls[i], c)).join("")}${so ? td("so", t.so) : ""}</div>` +
    rows.map((r, i) => dgStep(`dg-tr body${r.hi ? " hi" : ""}${r.base ? " base" : ""}`, { at: at(i), per: per(i) },
      td("name", r.label) + cols.map((_, k) => td(cls[k], r.cells[k])).join("") + (so ? td("so", r.so) : ""))).join("") + "</div>";
}

// waterfall: 起点 → 増減 → 合計。合計の棒の高さは増減を足して決める(value を書いてあれば plan が食い違いを調べる)
function dgWaterfall(items, slide, T) {
  const n = items.length, goal = slide.target;
  let sum = 0;
  const bars = items.map((x, i) => {
    const total = i === 0 || x.total, prev = sum;
    sum = i === 0 ? dgNum(x.value) : x.total ? sum : sum + dgNum(x.value);
    return { x, total, lo: total ? 0 : Math.min(prev, sum), hi: total ? sum : Math.max(prev, sum), sum, down: !total && sum < prev };
  });
  const max = Math.max(...bars.map((b) => b.hi), goal ? dgNum(goal.value) : 0, 1e-9), y = (v) => (v / max).toFixed(4);
  const { at } = dgTimes([...items.map((x) => x.label), ...(goal ? [goal.label] : [])], T);
  return `<div class="dg-wf${goal ? " has-goal" : ""}"><div class="dg-wf-plot">` + (goal ? `<div class="dg-goal" style="--at:${at(n).toFixed(3)}s;--y:${y(dgNum(goal.value))}"><div class="dg-goal-l">${goal.label}<br>${dgFmt(dgNum(goal.value), slide.unit)}</div></div>` : "") +
    bars.map((b, i) => `<div class="dg-wf-col${b.total ? " total" : ""}${b.x.hi ? " hi" : ""}${b.x.plan ? " plan" : ""}" style="${dgVars({ i, n, at: at(i) })}">` +
      `<div class="dg-wf-bar" style="--y0:${y(b.lo)};--h:${y(b.hi - b.lo)};--from:${b.down ? "top" : "bottom"}"></div>` +
      (i + 1 < n ? `<div class="dg-wf-link" style="--y:${y(b.sum)};--at:${at(i + 1).toFixed(3)}s"></div>` : "") +
      `<div class="dg-wf-val" style="--y:${y(b.hi)}">${b.x.text ?? dgFmt(b.total ? b.sum : dgNum(b.x.value), slide.unit, !b.total)}</div>` +
      `<div class="dg-wf-name dg-b">${dgText("dg-label", b.x.label)}</div></div>`).join("") + "</div></div>";
}

// 目盛り: 上端がデータの最大以上になる、切りのよい 3〜5 本
function dgTicks(lo, hi) {
  const raw = (hi - lo) / 4 || 1, mag = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map((k) => k * mag).find((s) => s >= raw - 1e-9);
  const out = [];
  for (let v = lo; ; v += step) { out.push(+v.toFixed(6)); if (v >= hi - 1e-9) return out; }
}

// line: 推移。hi の線だけ強調の色。plan_from の時期からは予測として破線にする。値が null のところは線を切る
function dgLine(l, slide, T) {
  const xs = l.x.map(String), n = xs.length, goal = l.target, span = l.span, lo = dgNum(l.min ?? 0);
  const vals = l.series.flatMap((s) => s.values.filter((v) => v != null).map(dgNum));
  const ticks = dgTicks(lo, Math.max(...vals, goal ? dgNum(goal.value) : lo)), top = ticks[ticks.length - 1];
  const px = (i) => (n > 1 ? i / (n - 1) : 0), py = (v) => (dgNum(v) - lo) / (top - lo), pf = l.plan_from != null ? xs.indexOf(String(l.plan_from)) : n;
  const { at } = dgTimes([...l.series.map((s) => s.label), ...(span ? [span.label] : []), ...(goal ? [goal.label] : [])], T), m = l.series.length;
  const path = (s, from, to) => { let d = "", pen = false; for (let i = from; i <= to; i++) { const v = s.values[i]; if (v == null) { pen = false; continue; } d += `${pen ? "L" : "M"}${(px(i) * 1000).toFixed(1)} ${((1 - py(v)) * 1000).toFixed(1)}`; pen = true; } return d; };
  const pos = (i, v) => `--x:${px(i).toFixed(4)};--y:${py(v).toFixed(4)}`;
  return '<div class="dg-ln"><div class="dg-ln-plot">' +
    ticks.map((v) => `<div class="dg-ln-grid" style="--y:${py(v).toFixed(4)}"><div class="dg-ln-y">${dgFmt(v)}</div></div>`).join("") +
    xs.map((x, i) => `<div class="dg-ln-x" style="--x:${px(i).toFixed(4)}">${x}</div>`).join("") +
    (span ? `<div class="dg-ln-span" style="left:${px(xs.indexOf(String(span.from))) * 100}%;right:${(1 - px(xs.indexOf(String(span.to)))) * 100}%;--at:${at(m).toFixed(3)}s"><div class="dg-goal-l">${span.label}</div></div>` : "") +
    (goal ? `<div class="dg-goal" style="--at:${at(m + (span ? 1 : 0)).toFixed(3)}s;--y:${py(goal.value).toFixed(4)}"></div><div class="dg-ln-end goal dg-b" data-y="${py(goal.value).toFixed(4)}" style="--at:${at(m + (span ? 1 : 0)).toFixed(3)}s"><div class="dg-label">${goal.label} ${dgFmt(dgNum(goal.value), slide.unit)}</div></div>` : "") +
    l.series.map((s, k) => {
      const idx = s.values.map((v, i) => (v == null ? -1 : i)).filter((i) => i >= 0), a = idx[0], z = idx[idx.length - 1], cls = s.hi ? " hi" : "";
      return `<div class="dg-ln-s${cls}" style="--at:${at(k).toFixed(3)}s"><svg viewBox="0 0 1000 1000" preserveAspectRatio="none"><path d="${path(s, 0, Math.min(pf - 1, n - 1))}"/>${pf < n ? `<path class="plan" d="${path(s, Math.max(pf - 1, 0), n - 1)}"/>` : ""}</svg>` +
        idx.map((i) => `<div class="dg-ln-p${i >= pf ? " plan" : ""}" style="${pos(i, s.values[i])}"></div>`).join("") +
        (s.hi && a !== z ? `<div class="dg-ln-v" style="${pos(a, s.values[a])}">${dgFmt(dgNum(s.values[a]), slide.unit)}</div>` : "") + "</div>" +
        `<div class="dg-ln-end dg-b${cls}" data-y="${py(s.values[z]).toFixed(4)}" style="--at:${at(k).toFixed(3)}s">${dgText("dg-label", s.label)}<div class="dg-val">${dgFmt(dgNum(s.values[z]), slide.unit)}</div></div>`;
    }).join("") + "</div></div>";
}

// roadmap: 時期 × 対象の計画。done は済んだもの(塗り)、書かなければ予定(破線の枠)。now は今の時期
function dgRoadmap(r, T) {
  const ps = r.periods.map(String), n = ps.length, ix = (p) => ps.indexOf(String(p)), now = r.now != null ? ix(r.now) : -1;
  const { at } = dgTimes(r.rows.map((x) => [x.label, ...x.items.map((k) => k.label)]), T);
  const all = r.rows.flatMap((x) => x.items), key = all.some((x) => x.done) && all.some((x) => !x.done);
  return `<div class="dg-rm"><div class="dg-rm-r head"><div class="dg-rm-key">${key ? "<span>済み</span><span>予定</span>" : ""}</div><div class="dg-rm-ps" style="--n:${n}">` +
    ps.map((p, i) => `<div class="dg-rm-p${i === now ? " now" : ""}">${p}</div>`).join("") + "</div></div>" +
    r.rows.map((x, k) => `<div class="dg-rm-r" style="--at:${at(k).toFixed(3)}s"><div class="name dg-b">${dgText("dg-label", x.label)}</div><div class="dg-rm-lane">` +
      (now >= 0 ? `<div class="dg-rm-now" style="--i:${now};--n:${n}"></div>` : "") +
      x.items.map((it) => { const i = ix(it.from), j = ix(it.to ?? it.from); return `<div class="dg-rm-it dg-b${it.done ? " done" : ""}${it.hi ? " hi" : ""}" style="--i:${i};--w:${j - i + 1};--n:${n}">${dgText("dg-label", it.label)}</div>`; }).join("") +
      "</div></div>").join("") + "</div>";
}

// plot: 2 軸の実数の位置。zone は狙う範囲
function dgPlot(p, T) {
  const ax = (k) => { const a = p[k], vs = p.points.map((q) => dgNum(q[k])).concat((p.zone?.[k] || []).map(dgNum)), lo = dgNum(a.min ?? 0), tk = dgTicks(lo, Math.max(...vs)); const hi = a.max != null ? dgNum(a.max) : tk[tk.length - 1]; return { lo, hi, unit: a.unit || "", r: (v) => ((dgNum(v) - lo) / (hi - lo)).toFixed(4) }; };
  const X = ax("x"), Y = ax("y"), z = p.zone, { at, per } = dgTimes([...p.points.map((q) => q.label), ...(z ? [z.label] : [])], T), pc = (v) => `${v * 100}%`;
  return '<div class="dg-pl"><div class="dg-pl-area">' +
    `<div class="dg-pl-tick" style="left:0;top:calc(100% + 8px)">${dgFmt(X.lo, X.unit)}</div><div class="dg-pl-tick" style="right:0;top:calc(100% + 8px)">${dgFmt(X.hi, X.unit)}</div>` +
    `<div class="dg-pl-tick" style="right:calc(100% + 10px);bottom:0">${dgFmt(Y.lo)}</div><div class="dg-pl-tick" style="right:calc(100% + 10px);top:0">${dgFmt(Y.hi)}</div>` +
    `<div class="dg-pl-ax x">${p.x.label}</div><div class="dg-pl-ax y">${p.y.label}${Y.unit ? `(${Y.unit})` : ""}</div>` +
    (z ? `<div class="dg-pl-zone" style="left:${pc(X.r(z.x[0]))};right:${pc(1 - X.r(z.x[1]))};bottom:${pc(Y.r(z.y[0]))};top:${pc(1 - Y.r(z.y[1]))};--at:${at(p.points.length).toFixed(3)}s"><div class="dg-pl-zl">${z.label}</div></div>` : "") +
    p.points.map((q, i) => `<div class="dg-pl-pt${q.hi ? " hi" : ""}" style="--x:${X.r(q.x)};--y:${Y.r(q.y)};${dgVars({ at: at(i), per: per(i) })}"><div class="dg-pl-dot"></div><div class="dg-pl-name dg-b">${dgText("dg-label", q.label)}${dgText("dg-detail", q.detail)}</div></div>`).join("") + "</div></div>";
}

// voices: 数字と、その理由になる参加者の声
function dgVoices(v, T) {
  const st = v.stats, qs = v.quotes, { at, per } = dgTimes([...st.map((x) => [x.label, x.value]), ...qs.map((x) => [x.key, x.who, x.text])], T), m = st.length;
  return '<div class="dg-vo"><div class="dg-vo-n">' + st.map((x, i) => dgStep("dg-stat dg-step dg-b", { at: at(i), per: per(i) }, `<div class="dg-big">${x.value}</div>` + dgText("dg-label", x.label) + dgText("dg-detail", x.note))).join("") +
    '</div><div class="dg-vo-q">' + qs.map((x, i) => dgStep(`dg-q dg-show dg-b tone-${x.tone || "good"}`, { at: at(m + i), per: per(m + i) }, `<div class="dg-label">「${x.text}」</div>` + dgText("dg-detail", x.who))).join("") + "</div></div>";
}

// 測らないと決まらない位置: 差の札の上下、折れ線の名前の間隔、散布図の名前の向き
function dgPlace(root) {
  const df = root.querySelector(".dg-diff");
  if (df) {
    const rows = [...root.querySelectorAll(".dg-row")], mid = (i) => rows[i].offsetTop + rows[i].offsetHeight / 2, a = mid(+df.dataset.a), b = mid(+df.dataset.b);
    df.style.top = `${Math.min(a, b)}px`; df.style.height = `${Math.abs(a - b)}px`;
  }
  const ends = [...root.querySelectorAll(".dg-ln-end")].map((el) => ({ el, h: el.offsetHeight, y: (1 - el.dataset.y) * el.parentElement.clientHeight }));
  if (ends.length) {
    ends.sort((a, b) => a.y - b.y).forEach((x) => (x.t = x.y - x.h / 2));
    for (let k = 0; k < 200; k++) for (let i = 1; i < ends.length; i++) {  // 重なる隣どうしを、上下に半分ずつ離す
      const over = ends[i - 1].t + ends[i - 1].h - ends[i].t;
      if (over > 0) { ends[i - 1].t -= over / 2; ends[i].t += over / 2; }
    }
    let floor = ends[0].el.parentElement.clientHeight + 6;  // 横軸の文字に当たらないところまで上へ詰める
    for (let i = ends.length - 1; i >= 0; i--) { ends[i].t = Math.min(ends[i].t, floor - ends[i].h); floor = ends[i].t; }
    ends.forEach((x) => (x.el.style.top = `${x.t}px`));
  }
  const area = root.querySelector(".dg-pl-area");
  if (area) {
    const box = (el) => el.getBoundingClientRect(), A = box(area), used = [...area.querySelectorAll(".dg-pl-dot, .dg-pl-zl")].map(box);
    const hit = (r) => used.filter((u) => Math.min(r.right, u.right) - Math.max(r.left, u.left) > 0 && Math.min(r.bottom, u.bottom) - Math.max(r.top, u.top) > 0).length + (r.left < A.left || r.right > A.right + 20 || r.top < A.top || r.bottom > A.bottom ? 1 : 0);
    for (const el of area.querySelectorAll(".dg-pl-name")) {
      const w = el.offsetWidth, h = el.offsetHeight, g = el.parentElement.classList.contains("hi") ? 20 : 15;
      const tries = [[g, -h / 2], [-w - g, -h / 2], [-w / 2, -h - g], [-w / 2, g]].map(([x, y]) => { el.style.left = `${x}px`; el.style.top = `${y}px`; return { x, y, bad: hit(box(el)) }; });
      const best = tries.reduce((a, b) => (b.bad < a.bad ? b : a));
      el.style.left = `${best.x}px`; el.style.top = `${best.y}px`; used.push(box(el));
    }
  }
}

const DG_DRAW = {
  cycle: (s, T) => dgCycle(s.cycle, T), hub: (s, T) => dgHub(s.hub, T), layers: (s, T) => dgLayers(s.layers, T), matrix: (s, T) => dgMatrix(s.matrix, T),
  flow: (s, T) => dgFlow(s.flow, T), compare: (s, T) => dgCompare(s.columns, T), cards: (s, T) => dgCards(s.cards, T),
  bars: (s, T) => dgBars(s.bars, s, T), share: (s, T) => dgShare(s.share, T), stats: (s, T) => dgStats(s.stats, T),
  timeline: (s, T) => dgTimeline(s.timeline, T), tree: (s, T) => dgTree(s.tree, T),
  table: (s, T) => dgTable(s.table, T), waterfall: (s, T) => dgWaterfall(s.waterfall, s, T), line: (s, T) => dgLine(s.line, s, T),
  roadmap: (s, T) => dgRoadmap(s.roadmap, T), plot: (s, T) => dgPlot(s.plot, T), voices: (s, T) => dgVoices(s.voices, T),
};

// 図解の HTML を返し、window.PREPARE(digest.py がコマ撮りの前に待つ)を決める。
// q は slide.html の # の値: nd(スライドの長さ)、lead(声が始まる秒)、voice(声の長さ)、say(ナレーションの原稿)
function diagram(slide, q) {
  const nd = +q.nd || 8, lead = q.lead != null ? +q.lead : 0.4, voice = q.voice != null ? +q.voice : Math.max(nd - lead - 0.6, 1);
  const T = { nd, lead, voice: Math.max(voice, 1), say: q.say || "" };
  window.PREPARE = dgPrepare;
  return `<div class="dg">${DG_DRAW[slide.kind](slide, T)}</div>`;
}

const dgLoad = (src) => new Promise((r) => { const s = document.createElement("script"); s.src = src; s.onload = () => r(true); s.onerror = () => r(false); document.head.append(s); });

async function dgPrepare() {
  const root = document.querySelector(".dg");
  if (!root) return;
  // イラスト: スタイルの描画(pict.js / doodle.js / mono.js / pop.js のどれか。手描き風のスタイルは先に rough.js が要る)と、
  // 会議ごとの追加(icons.js)を読む。描けなかったイラストは消し、図解そのものは止めない
  if (root.querySelector("i[data-ico]")) {
    if (typeof ICONS === "undefined") {
      if (typeof rough === "undefined") await dgLoad("rough.js");
      for (const f of ["pict.js", "doodle.js", "mono.js", "pop.js"]) if (await dgLoad(f)) break;
    }
    if (typeof ICONS !== "undefined") await dgLoad("icons.js");
    root.querySelectorAll("i[data-ico]").forEach((el) => { if (typeof ICONS === "undefined" || !ICONS[el.dataset.ico]) el.closest(".dg-ico").remove(); });
    try { if (typeof mountIcons === "function") mountIcons(root); } catch (err) { console.error(err); }
    root.querySelectorAll("i[data-ico]").forEach((el) => el.closest(".dg-ico").remove());
  }
  await document.fonts.ready;
  // 楕円の大きさ: 要素の箱が図の枠からはみ出さない、いちばん大きい楕円にする
  const orbit = root.querySelector(".dg-orbit");
  if (orbit) {
    const nodes = [...orbit.querySelectorAll(".dg-on")];
    const w = Math.max(...nodes.map((x) => x.offsetWidth)), h = Math.max(...nodes.map((x) => x.offsetHeight));
    orbit.style.setProperty("--rx", `${Math.max(120, (orbit.clientWidth - w) / 2)}px`);
    orbit.style.setProperty("--ry", `${Math.max(90, (orbit.clientHeight - h) / 2)}px`);
  }
  dgPlace(root);
  window.READY = true;
}

// 全部の要素が出た最後の状態で、崩れを測って文の一覧で返す(digest.py が警告に出す)。
// 箱から文字があふれている・図が枠からはみ出している・箱どうしが重なっている、の 3 つを見る
function dgCheck() {
  const root = document.querySelector(".dg");
  if (!root) return [];
  const out = [], name = (el) => `「${(el.querySelector(".dg-label") || el).textContent.trim().slice(0, 12)}」`;
  const boxes = [...root.querySelectorAll(".dg-b:not(.dg-axis)")];
  for (const el of boxes) {
    if (el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1) out.push(`${name(el)}の箱から文字があふれている(文を短くする)`);
  }
  const frame = root.getBoundingClientRect();
  for (const el of root.querySelectorAll(".dg-b")) {
    const r = el.getBoundingClientRect();
    if (r.left < frame.left - 2 || r.top < frame.top - 2 || r.right > frame.right + 2 || r.bottom > frame.bottom + 2 || r.bottom > 756 || r.right > 1344) {
      out.push(`${name(el)}が図の枠からはみ出している(要素を減らすか、文を短くする)`);
    }
  }
  const rs = boxes.map((el) => el.getBoundingClientRect());
  for (let i = 0; i < rs.length; i++) {
    for (let j = i + 1; j < rs.length; j++) {
      const w = Math.min(rs[i].right, rs[j].right) - Math.max(rs[i].left, rs[j].left), h = Math.min(rs[i].bottom, rs[j].bottom) - Math.max(rs[i].top, rs[j].top);
      if (w > 2 && h > 2) out.push(`${name(boxes[i])}と${name(boxes[j])}が重なっている(要素を減らすか、文を短くする)`);
    }
  }
  return out;
}
