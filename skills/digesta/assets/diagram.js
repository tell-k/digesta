// 図解のスライド(cuts.yaml の kind: cycle / hub / layers / matrix)を描く。slide.html から diagram(slide, q) で使う。
// 要素を読み上げの順に 1 つずつ出し、その要素を話している間だけ光らせる。時刻は slide.html の #lead(声が始まる秒)と
// #voice(声の長さ)から決める(digest.py が渡す)。アニメーションはすべて有限にし、終わった形(全部の要素が出た状態)で止める。
// 色はスライド側の CSS 変数で決める: --dg-accent(強調)、--dg-tint(光らせる面)、--dg-line(線)、--dg-card(箱の地)、
// --dg-ink(文字)、--dg-sub(補足の文字)、--dg-mark / --dg-mark-bg(<mark> の文字と背景)、--dg-radius(箱の角丸)
const DIAGRAM_KINDS = ["cycle", "hub", "layers", "matrix"];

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
  `;
  document.head.insertAdjacentHTML("beforeend", `<style>${css}</style>`);
})();

// 要素を count 個に分けて、声の長さを等分に当てる。i 番目は at(i) に出て per 秒光る
function dgPace(count, lead, voice) {
  const per = Math.max(voice, 1) / count;
  return { at: (i) => lead + i * per, per, end: lead + count * per };
}

const dgVars = (v) => Object.entries(v).map(([k, x]) => `--${k}:${typeof x === "number" ? +x.toFixed(2) + (k === "i" || k === "n" ? "" : "s") : x}`).join(";");
const dgStep = (cls, v, inner = "") => `<div class="${cls}" style="${dgVars(v)}">${inner}</div>`;
// イラストはスタイルの mountIcons() が <i data-ico> を置き換える。ないイラストの名前なら出さない(PREPARE で消す)
const dgIco = (name, size, color) => (name ? `<div class="dg-ico"><i data-ico="${name}" data-s="${size}"${color ? ` data-c="${color}"` : ""}></i></div>` : "");
const dgText = (cls, x) => (x ? `<div class="${cls}">${x}</div>` : "");

function dgNode(item, i, n, at, per) {
  return `<div class="dg-on" style="--i:${i};--n:${n}">` +
    dgStep("dg-node dg-step", { at, per }, dgIco(item.icon, 52, item.c) + dgText("dg-label", item.label) + dgText("dg-detail", item.detail)) + "</div>";
}

function dgCycle(items, lead, voice, nd) {
  const { at, per, end } = dgPace(items.length, lead, voice);
  const lap = 3, laps = Math.floor((nd - end) / lap);
  return '<div class="dg-orbit"><div class="dg-ring"></div>' +
    dgStep("dg-ring sweep", { at: at(0), per, span: end - at(0) }) +
    (laps >= 1 ? dgStep("dg-dot", { at: end, lap, laps }) : "") +
    items.map((x, i) => dgNode(x, i, items.length, at(i), per)).join("") + "</div>";
}

function dgHub(hub, lead, voice) {
  const n = hub.items.length, { at, per } = dgPace(n + 1, lead, voice);
  const c = hub.center;
  return '<div class="dg-orbit">' +
    hub.items.map((_, i) => dgStep("dg-spoke", { at: Math.max(0, at(i + 1) - 0.3), per, i, n })).join("") +
    dgStep("dg-center dg-step", { at: at(0), per }, dgIco(c.icon, 56, "#ffffff") + dgText("dg-label", c.label)) +
    hub.items.map((x, i) => dgNode(x, i, n, at(i + 1), per)).join("") + "</div>";
}

function dgLayers(layers, lead, voice) {
  const n = layers.length, { at, per } = dgPace(n, lead, voice);
  return '<div class="dg-layers">' +
    layers.map((x, i) => dgStep("dg-layer dg-step", { at: at(i), per, i, n }, dgText("dg-label", x.label) + dgText("dg-detail", x.detail))).join("") + "</div>";
}

// cells は左上・右上・左下・右下の順。pick があれば、4 つを話したあとの区間で強調する
function dgMatrix(m, lead, voice) {
  const pick = m.cells.some((x) => x.pick), { at, per } = dgPace(pick ? 5 : 4, lead, voice);
  return '<div class="dg-matrix">' +
    `<div class="dg-axis dg-axis-y"><span>${m.y.high}</span><span>${m.y.low}</span></div>` +
    `<div class="dg-axis dg-axis-x"><span>${m.x.low}</span><span>${m.x.high}</span></div>` +
    m.cells.slice(0, 4).map((x, i) => dgStep(x.pick ? "dg-cell dg-step pick" : "dg-cell dg-step", { at: at(i), per, end: at(4) },
      dgText("dg-label", x.label) + dgText("dg-detail", x.text))).join("") + "</div>";
}

// 図解の HTML を返し、window.PREPARE(digest.py がコマ撮りの前に待つ)を決める
function diagram(slide, q) {
  const nd = +q.nd || 8, lead = q.lead != null ? +q.lead : 0.4, voice = q.voice != null ? +q.voice : Math.max(nd - lead - 0.6, 1);
  const kind = slide.kind;
  const inner = kind === "cycle" ? dgCycle(slide.cycle, lead, voice, nd)
    : kind === "hub" ? dgHub(slide.hub, lead, voice)
    : kind === "layers" ? dgLayers(slide.layers, lead, voice)
    : dgMatrix(slide.matrix, lead, voice);
  window.PREPARE = dgPrepare;
  return `<div class="dg">${inner}</div>`;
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
  const boxes = [...root.querySelectorAll(".dg-node, .dg-center, .dg-layer, .dg-cell")];
  for (const el of boxes) {
    if (el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1) out.push(`${name(el)}の箱から文字があふれている(文を短くする)`);
  }
  const frame = root.getBoundingClientRect();
  for (const el of [...boxes, ...root.querySelectorAll(".dg-axis")]) {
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
