// 図解のスライド(cuts.yaml の kind: cycle / hub / layers / matrix)を描く。slide.html から diagram(slide, q) で使う。
// 要素を読み上げの順に 1 つずつ出し、その要素を話している間だけ光らせる。時刻は slide.html の #lead(声が始まる秒)と
// #voice(声の長さ)から決める(digest.py が渡す)。アニメーションはすべて有限にし、終わった形(全部の要素が出た状態)で止める。
// 色はスライド側の CSS 変数で決める: --dg-accent(強調)、--dg-tint(光らせる面)、--dg-line(線)、--dg-card(箱の地)、
// --dg-ink(文字)、--dg-sub(補足の文字)、--dg-mark / --dg-mark-bg(<mark> の文字と背景)、--dg-radius(箱の角丸)
const DIAGRAM_KINDS = ["cycle", "hub", "layers", "matrix", "flow", "compare", "cards", "bars", "share", "stats", "timeline", "tree"];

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

// bars: 横棒。棒の長さは value の大きさ。見てほしい 1 本(hi)だけ強調の色にする
function dgBars(bars, unit, T) {
  const { at, per } = dgTimes(bars.map((x) => x.label), T), max = Math.max(...bars.map((x) => dgNum(x.value)), 1e-9);
  return '<div class="dg-bars">' + bars.map((x, i) => dgStep(`dg-row dg-b${x.hi ? " hi" : ""}`, { at: at(i), per: per(i), w: dgNum(x.value) / max },
    `<div class="dg-label">${x.label}</div><div class="dg-track"><div class="dg-bar"></div><div class="dg-val">${x.text ?? `${x.value}${unit || ""}`}</div></div>`)).join("") + "</div>";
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
  return `<div class="dg-tl" style="--n:${n}">` + dgStep("dg-tl-line", { at: at(0), span: Math.max(0.5, end - at(0)) }) + evs.map((x, i) =>
    dgStep(`dg-ev dg-show${x.plan ? " plan" : ""}`, { at: at(i), per: per(i) },
      `<div class="dg-when">${x.when}</div><div class="dg-pt"></div><div class="dg-evb dg-hl dg-b">${dgText("dg-label", x.label)}${dgText("dg-detail", x.detail)}</div>`)).join("") + "</div>";
}

// tree: 1 つの親から 2 段まで枝分かれする分解。親、子の順に出す(孫は子と一緒に出る)
function dgTree(t, T) {
  const kids = t.children || [], { at, per } = dgTimes([t.label, ...kids.map((k) => k.label)], T);
  const sub = (k) => (k.children || []).length ? `<div class="dg-gk">${k.children.map((g) => `<div class="dg-gbox dg-b">${dgText("dg-label", g.label)}</div>`).join("")}</div>` : "";
  return '<div class="dg-tree">' + dgStep("dg-root dg-step dg-b", { at: at(0), per: per(0) }, dgIco(t.icon, 48, "#ffffff") + dgText("dg-label", t.label)) +
    `<div class="dg-kids">${kids.map((k, i) => `<div class="dg-kid dg-show" style="${dgVars({ at: at(i + 1), per: per(i + 1) })}"><div class="dg-kbox dg-hl dg-b">${dgNodeInner(k, 44)}</div>${sub(k)}</div>`).join("")}</div></div>`;
}

const DG_DRAW = {
  cycle: (s, T) => dgCycle(s.cycle, T), hub: (s, T) => dgHub(s.hub, T), layers: (s, T) => dgLayers(s.layers, T), matrix: (s, T) => dgMatrix(s.matrix, T),
  flow: (s, T) => dgFlow(s.flow, T), compare: (s, T) => dgCompare(s.columns, T), cards: (s, T) => dgCards(s.cards, T),
  bars: (s, T) => dgBars(s.bars, s.unit, T), share: (s, T) => dgShare(s.share, T), stats: (s, T) => dgStats(s.stats, T),
  timeline: (s, T) => dgTimeline(s.timeline, T), tree: (s, T) => dgTree(s.tree, T),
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
    if (r.left < frame.left - 2 || r.top < frame.top - 2 || r.right > frame.right + 2 || r.bottom > frame.bottom + 2 || r.bottom > innerHeight || r.right > innerWidth) {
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
