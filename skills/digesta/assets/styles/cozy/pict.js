// cozy スタイルの部品。生成りの紙に、太い黒の線で縁取ったフラットな絵(塗りは章の色と白)。絵の右上に「ピッ」と光る 3 本線を添える。
// ピクトグラムの形は civic(business 系の pict.js)と同じで、描き方だけを変えている: 線はいつも黒、閉じた形の 1 つ目を章の色、2 つ目からを白で塗る。
// doodle スタイルと同じ関数名(ICONS / icon / mountIcons / mountBoxes / mountArrows / PAL)を持ち、cards.html / frame.html / grareco.html から同じ書き方で使える。
// 会議ごとの追加ピクトグラムは digest/icons.js に Object.assign(ICONS, { 名前(p) { ... } }) の形で書く。p.rect(x, y, w, h, r, "#塗り") のように塗りを渡すと、その色で塗る(null で塗りなし)。
const NS = "http://www.w3.org/2000/svg";
const INK = "#1a1a1a";
// 章の色。hex は面の塗り(黒い線と黒い文字を載せる)、tint は薄い面。on はその色の面に載せる文字の色。
// episode.yaml の章の color(coral / magenta / orange / teal / blue / purple / green)は、cozy の配色に読み替える: orange が黄、teal がミント、blue が紺。
// yellow / sky / navy はピクトグラムの塗り(data-c)に使える
const PAL = {
  orange: { hex: "#f7c623", tint: "#fdf1c8", on: INK }, teal: { hex: "#74d3c3", tint: "#dcf4ef", on: INK }, blue: { hex: "#1d4fb0", tint: "#dbe6fa", on: "#ffffff" },
  coral: { hex: "#f59a8b", tint: "#fde4df", on: INK }, green: { hex: "#9fd78a", tint: "#e6f4df", on: INK }, purple: { hex: "#b9a6ee", tint: "#ece6fb", on: INK }, magenta: { hex: "#eea6cf", tint: "#f9e6f3", on: INK },
  yellow: { hex: "#f7c623", tint: "#fdf1c8", on: INK }, sky: { hex: "#9ec3f2", tint: "#e2edfc", on: INK }, navy: { hex: "#173c8c", tint: "#d6e0f4", on: "#ffffff" },
};
const C = new Proxy({ ink: INK, gray: "#6b6b6b", light: "#d9d3c7", white: "#ffffff", accent: "#1d4fb0", warn: "#e0533d", ok: "#2f9e8a" }, { get: (o, k) => (k in o ? o[k] : undefined) });

class Pen {
  // fill: 閉じた形の 1 つ目の塗り。2 つ目からは白で塗る
  constructor(svg, fill) { this.svg = svg; this.fill = fill || PAL.yellow.hex; this.n = 0; this.color = INK; }
  add(el) { this.svg.appendChild(el); return el; }
  auto(closed, fill) {
    if (fill !== undefined) return fill || "none";
    if (!closed) return "none";
    return this.n++ === 0 ? this.fill : "#ffffff";
  }
  mk(tag, attrs, fill) {
    const el = document.createElementNS(NS, tag);
    for (const k in attrs) el.setAttribute(k, attrs[k]);
    el.setAttribute("stroke", INK); el.setAttribute("stroke-width", attrs["stroke-width"] || 4.5);
    el.setAttribute("stroke-linecap", "round"); el.setAttribute("stroke-linejoin", "round");
    el.setAttribute("fill", fill || "none");
    return this.add(el);
  }
  rect(x, y, w, h, r, fill) { return this.mk("rect", { x, y, width: w, height: h, rx: Math.max(r || 0, 5) }, this.auto(true, fill)); }
  circ(cx, cy, r, fill) { return this.mk("circle", { cx, cy, r }, this.auto(true, fill)); }
  line(x1, y1, x2, y2, w) { return this.mk("line", { x1, y1, x2, y2, "stroke-width": w || 4.5 }); }
  path(d, fill, w) { return this.mk("path", { d, "stroke-width": w || 4.5 }, this.auto(/Z\s*$/i.test(d), fill)); }
  poly(pts, fill) { return this.mk("polygon", { points: pts.map((p) => p.join(",")).join(" ") }, this.auto(true, fill)); }
  dot(cx, cy, r) { const d = this.mk("circle", { cx, cy, r: r || 3 }, INK); d.setAttribute("stroke", "none"); return d; }
  // doodle スタイルの icons.js(会議ごとの追加イラスト)も動くようにする互換メソッド
  rr(x, y, w, h, r, fill) { return this.rect(x, y, w, h, r, fill); }
  ell(cx, cy, w, h, fill) { return this.mk("ellipse", { cx, cy, rx: w / 2, ry: h / 2 }, this.auto(true, fill)); }
  curve(pts) { return this.path("M" + pts.map((q) => q.join(" ")).join(" L"), null); }
  sparkle(x, y, s) { return this.path(`M${x} ${y - s} L${x} ${y + s} M${x - s} ${y} L${x + s} ${y}`, null, 3); }
  steam(x, y) { return this.path(`M${x} ${y} Q${x - 4} ${y - 7} ${x + 3} ${y - 13} T${x - 2} ${y - 20}`, null, 3); }
  // 「ピッ」と光る 3 本線(絵の右上の外)
  ticks(x, y) { [-105, -60, -15].forEach((a) => { const r = (a * Math.PI) / 180; this.line(x + 9 * Math.cos(r), y + 9 * Math.sin(r), x + 19 * Math.cos(r), y + 19 * Math.sin(r), 4.5); }); }
  text(x, y, s, size, weight) {
    const t = document.createElementNS(NS, "text");
    t.setAttribute("x", x); t.setAttribute("y", y); t.setAttribute("font-size", size || 14); t.setAttribute("fill", INK);
    t.setAttribute("text-anchor", "middle"); t.setAttribute("font-family", "Noto Sans JP, sans-serif"); t.setAttribute("font-weight", typeof weight === "number" ? weight : 900); t.setAttribute("stroke", "none");
    t.textContent = s; return this.add(t);
  }
}

const ICONS = {
  // 会議全般
  calendar(p) { p.rect(14, 22, 72, 66, 4); p.line(14, 40, 86, 40); p.line(32, 12, 32, 30); p.line(68, 12, 68, 30); [[30, 54], [50, 54], [70, 54], [30, 72], [50, 72]].forEach(([x, y]) => p.dot(x, y, 3.5)); },
  check(p) { p.circ(50, 50, 38); p.path("M30 52 L44 66 L72 36", null, 6); },
  bulb(p) { p.path("M50 10 Q26 10 26 36 Q26 50 38 60 V70 H62 V60 Q74 50 74 36 Q74 10 50 10 Z"); p.line(40, 80, 60, 80); p.line(44, 90, 56, 90); },
  target(p) { p.circ(50, 50, 38); p.circ(50, 50, 24); p.dot(50, 50, 7); },
  chart(p) { p.line(14, 12, 14, 88); p.line(14, 88, 90, 88); p.rect(26, 56, 12, 32, 0); p.rect(46, 40, 12, 48, 0); p.rect(66, 24, 12, 64, 0); },
  trend(p) { p.line(14, 12, 14, 88); p.line(14, 88, 90, 88); p.path("M22 74 L40 56 L56 64 L84 28"); p.path("M70 28 H84 V42"); },
  people(p) { p.circ(34, 34, 12); p.circ(66, 34, 12); p.path("M12 86 Q12 58 34 58 Q46 58 52 66"); p.path("M48 66 Q54 58 66 58 Q88 58 88 86"); },
  person(p) { p.circ(50, 32, 16); p.path("M20 90 Q20 60 50 60 Q80 60 80 90"); },
  clock(p) { p.circ(50, 50, 38); p.path("M50 28 V50 L66 60"); },
  flag(p) { p.line(22, 10, 22, 92); p.path("M22 16 H80 L68 36 L80 56 H22"); },
  warning(p) { p.path("M50 12 L92 84 H8 Z"); p.line(50, 40, 50, 62, 6); p.dot(50, 74, 4); },
  question(p) { p.rect(12, 14, 76, 56, 6); p.path("M28 70 L22 90 L46 70"); p.text(50, 54, "?", 36); },
  note(p) { p.path("M20 10 H66 L82 26 V90 H20 Z"); p.path("M66 10 V26 H82"); [40, 54, 68].forEach((y) => p.line(32, y, 70, y)); },
  rocket(p) { p.path("M50 8 Q70 28 68 64 H32 Q30 28 50 8 Z"); p.circ(50, 38, 8); p.path("M32 50 L18 70 H32"); p.path("M68 50 L82 70 H68"); p.path("M42 64 L50 90 L58 64"); },
  doc(p) { p.path("M22 10 H64 L78 24 V90 H22 Z"); [36, 50, 64, 78].forEach((y, i) => p.line(34, y, i === 3 ? 54 : 66, y)); },
  gear(p) { p.circ(50, 50, 14); for (let i = 0; i < 8; i++) { const a = (i * Math.PI) / 4; p.line(50 + 26 * Math.cos(a), 50 + 26 * Math.sin(a), 50 + 38 * Math.cos(a), 50 + 38 * Math.sin(a), 8); } p.circ(50, 50, 28); },
  cloud(p) { p.path("M26 74 Q8 74 10 56 Q12 42 28 42 Q32 20 54 22 Q72 22 76 40 Q92 40 90 58 Q90 74 74 74 Z"); },
  server(p) { p.rect(16, 14, 68, 22, 3); p.rect(16, 40, 68, 22, 3); p.rect(16, 66, 68, 22, 3); [25, 51, 77].forEach((y) => p.dot(28, y, 3.5)); },
  laptop(p) { p.rect(20, 20, 60, 42, 3); p.path("M10 74 H90 L84 84 H16 Z"); },
  phone(p) { p.rect(30, 8, 40, 84, 6); p.line(44, 80, 56, 80); },
  mail(p) { p.rect(10, 22, 80, 56, 4); p.path("M10 26 L50 56 L90 26"); },
  chat(p) { p.rect(10, 14, 56, 40, 6); p.path("M20 54 L16 70 L36 54"); p.path("M46 46 H90 V84 H78 L72 94 L66 84 H46 Z"); },
  search(p) { p.circ(42, 42, 26); p.line(62, 62, 88, 88, 7); },
  money(p) { p.rect(8, 26, 84, 50, 4); p.circ(50, 51, 12); p.dot(22, 51, 3); p.dot(78, 51, 3); },
  home(p) { p.path("M12 50 L50 14 L88 50"); p.path("M22 44 V88 H78 V44"); p.rect(42, 62, 16, 26, 0); },
  wrench(p) { p.path("M62 10 Q84 12 86 34 L46 74 L26 94 L6 74 L26 54 L66 14 Z"); p.circ(72, 26, 7); },
  shield(p) { p.path("M50 8 L86 22 Q86 70 50 92 Q14 70 14 22 Z"); p.path("M34 50 L46 62 L68 38", null, 5); },
  arrow(p) { p.line(12, 50, 84, 50, 6); p.path("M62 28 L86 50 L62 72", null, 6); },
  cycle(p) { p.path("M78 40 A30 30 0 0 0 24 34"); p.path("M22 60 A30 30 0 0 0 76 66"); p.path("M22 22 V36 H36"); p.path("M78 78 V64 H64"); },
  thermo(p) { p.rect(38, 8, 24, 56, 12); p.circ(50, 76, 16); p.line(50, 30, 50, 70, 8); },
  pin(p) { p.path("M50 92 Q22 60 22 40 Q22 12 50 12 Q78 12 78 40 Q78 60 50 92 Z"); p.circ(50, 40, 10); },
  mic(p) { p.rect(36, 8, 28, 46, 14); p.path("M24 44 Q24 70 50 70 Q76 70 76 44"); p.line(50, 70, 50, 86); p.line(34, 88, 66, 88); },
  list(p) { [24, 50, 76].forEach((y) => { p.dot(20, y, 5); p.line(34, y, 84, y); }); },
  numbered(p) { p.rect(10, 12, 80, 76, 4); [32, 50, 68].forEach((y, i) => { p.text(24, y + 6, String(i + 1), 16); p.line(36, y, 78, y); }); },
  // cozy で足した絵(色を固定する部分は PAL の色を直接渡す)
  robot(p) { p.rect(22, 30, 56, 46, 12); p.line(50, 30, 50, 16); p.circ(50, 12, 5, PAL.yellow.hex); p.circ(38, 50, 6, "#ffffff"); p.circ(62, 50, 6, "#ffffff"); p.line(40, 66, 60, 66); p.line(16, 46, 16, 60, 6); p.line(84, 46, 84, 60, 6); },
  book(p) { p.path("M50 24 Q32 14 12 18 V80 Q32 76 50 86 Z"); p.path("M50 24 Q68 14 88 18 V80 Q68 76 50 86 Z", "#ffffff"); [36, 50].forEach((y) => p.line(60, y, 78, y - 3, 3.5)); },
  network(p) { p.line(50, 30, 22, 74); p.line(50, 30, 78, 74); p.line(22, 74, 78, 74); p.circ(50, 26, 13); p.circ(22, 74, 13, PAL.teal.hex); p.circ(78, 74, 13, PAL.sky.hex); },
  browser(p) { p.rect(8, 16, 84, 68, 10, "#ffffff"); p.path("M8 34 V26 Q8 16 18 16 H82 Q92 16 92 26 V34 Z"); [20, 31, 42].forEach((x) => p.dot(x, 25, 3.5)); p.rect(20, 46, 26, 26, 4, PAL.sky.hex); [52, 62].forEach((y) => p.line(56, y, 80, y, 4)); },
  building(p) { p.rect(22, 12, 56, 78, 6); [28, 46, 64].forEach((y) => [34, 50, 66].forEach((x) => p.rect(x - 5, y - 5, 10, 10, 2, "#ffffff"))); p.rect(42, 72, 16, 18, 2, "#ffffff"); },
  plane(p) { p.path("M50 8 Q58 8 58 20 V40 L90 58 V68 L58 58 V78 L68 86 V92 L50 86 L32 92 V86 L42 78 V58 L10 68 V58 L42 40 V20 Q42 8 50 8 Z"); },
  train(p) { p.rect(22, 10, 56, 68, 14); p.rect(30, 22, 40, 22, 4, "#ffffff"); p.dot(34, 62, 5); p.dot(66, 62, 5); p.line(32, 78, 22, 92); p.line(68, 78, 78, 92); },
  suitcase(p) { p.rect(14, 30, 72, 54, 8); p.path("M38 30 V20 H62 V30", null); p.line(14, 52, 86, 52); },
  parcel(p) { p.path("M50 12 L88 30 V72 L50 90 L12 72 V30 Z"); p.path("M12 30 L50 48 L88 30", null); p.line(50, 48, 50, 90); p.path("M31 21 L69 39", null, 5); },
  stamp(p) { p.path("M38 12 H62 V44 H80 Q86 44 86 52 V62 H14 V52 Q14 44 20 44 H38 Z"); p.rect(10, 62, 80, 12, 4, "#ffffff"); p.line(20, 88, 80, 88, 5); },
  layers(p) { p.path("M50 62 L90 74 L50 88 L10 74 Z", PAL.sky.hex); p.path("M50 44 L90 56 L50 70 L10 56 Z", PAL.teal.hex); p.path("M50 26 L90 38 L50 52 L10 38 Z", "#ffffff"); },
  puzzle(p) { p.path("M12 34 H32 Q30 20 42 20 Q54 20 52 34 H70 V52 Q82 50 82 62 Q82 74 70 72 V88 H12 Z", PAL.blue.hex); p.path("M52 12 H88 V48 H70 V34 H52 Z", PAL.yellow.hex); },
  filter(p) { p.path("M10 14 H90 L60 50 V82 L40 92 V50 Z"); },
  cubes(p) { p.rect(36, 10, 30, 30, 4, PAL.yellow.hex); p.rect(16, 42, 30, 30, 4, PAL.teal.hex); p.rect(54, 42, 30, 30, 4, PAL.sky.hex); },
  scale(p) { p.line(50, 14, 50, 82); p.line(20, 26, 80, 26); p.line(30, 88, 70, 88); p.path("M8 58 L20 26 L32 58", null, 3); p.path("M68 58 L80 26 L92 58", null, 3); p.path("M6 58 H34 Q34 72 20 72 Q6 72 6 58 Z", PAL.teal.hex); p.path("M66 58 H94 Q94 72 80 72 Q66 72 66 58 Z", PAL.sky.hex); p.circ(50, 14, 5, INK); },
  image(p) { p.rect(10, 18, 80, 64, 8, "#ffffff"); p.path("M14 76 L40 48 L58 66 L68 56 L86 76 Z", PAL.teal.hex); p.circ(68, 36, 8, PAL.yellow.hex); },
  summit(p) { p.path("M6 88 L40 30 L56 56 L66 44 L94 88 Z", PAL.teal.hex); p.path("M32 44 L40 30 L48 44 L42 40 L36 46 Z", "#ffffff"); p.line(40, 30, 40, 8); p.path("M40 8 H62 L56 15 L62 22 H40", PAL.yellow.hex); },
  clipboard(p) { p.rect(16, 16, 68, 76, 8, "#ffffff"); p.rect(34, 8, 32, 16, 5); [[42, 0], [62, 1]].forEach(([y, i]) => { p.rect(26, y - 7, 14, 14, 3, PAL.yellow.hex); p.line(48, y, 74, y); }); p.line(48, 80, 74, 80); },
  star(p) { const pts = []; for (let i = 0; i < 10; i++) { const r = i % 2 ? 18 : 42, a = -Math.PI / 2 + (i * Math.PI) / 5; pts.push([50 + r * Math.cos(a), 54 + r * Math.sin(a)]); } p.poly(pts); },
};

// color は 1 つ目の面の塗り(章の色)。tint を渡すと、絵の後ろに薄い色の丸を敷く。spark が真なら右上に 3 本線を添える
function icon(name, size, _seed, color, tint, spark) {
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 100 100"); svg.setAttribute("width", size); svg.setAttribute("height", size);
  svg.classList.add("ico"); svg.style.overflow = "visible";
  if (tint) { const b = document.createElementNS(NS, "circle"); b.setAttribute("cx", 54); b.setAttribute("cy", 56); b.setAttribute("r", 44); b.setAttribute("fill", tint); svg.appendChild(b); }
  const p = new Pen(svg, color && color !== INK ? color : PAL.yellow.hex);
  (ICONS[name] || ICONS.doc)(p);
  if (spark) p.ticks(96, 6);
  return svg;
}

// 人物(胸から上)。黒い縁取りのフラットな線画で、2 人(mina: 肩までの髪、ミントの服 / taku: 短い髪、水色の服)× 3 つのしぐさ(point: 指さす、think: あごに手、cheer: 両手を上げる)。
// viewBox は 0 0 200 220 で、下端は服の途中で切れる(画面や札の下端から上半身がのぞく置き方を想定)
const SKIN = "#ffffff", HAIR = { mina: "#2b2522", taku: "#4a3426" }, SHIRT = { mina: PAL.teal.hex, taku: PAL.sky.hex };
function person(who, pose, size) {
  who = HAIR[who] ? who : "mina"; pose = ["point", "think", "cheer"].includes(pose) ? pose : "point";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 200 220"); svg.setAttribute("width", size * 200 / 220); svg.setAttribute("height", size);
  svg.classList.add("person"); svg.style.overflow = "visible";
  const p = new Pen(svg), W = 5, sh = SHIRT[who], hc = HAIR[who];
  const arm = (d, hx, hy) => { p.path(d, sh, W); p.circ(hx, hy, 13, SKIN).setAttribute("stroke-width", W); };
  // 後ろの髪(mina は肩まで)
  if (who === "mina") p.path("M52 104 Q46 40 100 38 Q154 40 148 104 L150 140 Q132 150 124 132 L76 132 Q68 150 50 140 Z", hc, W);
  // 上げた腕は体の後ろ
  if (pose === "cheer") { arm("M56 182 L22 74 L44 66 L82 172 Z", 32, 62); arm("M144 182 L178 74 L156 66 L118 172 Z", 168, 62); }
  // 体と首
  p.path("M26 222 Q26 156 100 152 Q174 156 174 222 Z", sh, W);
  p.path(who === "mina" ? "M80 156 Q100 176 120 156" : "M78 154 L100 176 L122 154", null, W);
  p.rect(88, 126, 24, 30, 4, SKIN).setAttribute("stroke-width", W);
  // 顔
  p.mk("ellipse", { cx: 100, cy: 92, rx: 41, ry: 44, "stroke-width": W }, SKIN);
  if (who !== "mina") { p.mk("ellipse", { cx: 58, cy: 98, rx: 7, ry: 10, "stroke-width": W }, SKIN); p.mk("ellipse", { cx: 142, cy: 98, rx: 7, ry: 10, "stroke-width": W }, SKIN); }
  // 前髪
  if (who === "mina") p.path("M58 92 Q56 48 100 46 Q146 48 142 92 Q122 84 110 64 Q96 86 58 92 Z", hc, W);
  else { p.path("M58 88 Q54 44 100 42 Q148 44 142 88 Q136 70 120 68 Q112 58 100 66 Q86 56 76 70 Q62 70 58 88 Z", hc, W); p.path("M104 42 Q110 26 124 28", null, W); }
  // 目と口(think は上を見る)
  const ey = pose === "think" ? 92 : 98;
  if (pose === "cheer") { p.path("M82 98 Q87 92 92 98", null, W); p.path("M108 98 Q113 92 118 98", null, W); p.path("M88 112 Q100 128 112 112 Z", "#ffffff", W); }
  else { p.dot(87, ey, 4.5); p.dot(113, ey, 4.5); p.path(pose === "think" ? "M95 117 Q101 119 107 116" : "M88 112 Q100 122 112 112", null, W); }
  p.mk("ellipse", { cx: 76, cy: 110, rx: 7, ry: 4, stroke: "none" }, "#f6b3a8").setAttribute("stroke", "none");
  p.mk("ellipse", { cx: 124, cy: 110, rx: 7, ry: 4 }, "#f6b3a8").setAttribute("stroke", "none");
  // 前に出す腕
  if (pose === "point") { arm("M150 222 L152 176 Q160 150 178 128 L194 138 Q180 160 176 222 Z", 186, 128); p.path("M190 118 L202 98", null, 7); }
  if (pose === "think") arm("M98 222 Q100 184 108 146 L128 146 Q124 184 126 222 Z", 118, 140);
  // 「ピッ」の線
  if (pose === "think") p.ticks(160, 40); else if (pose === "cheer") p.ticks(146, 30); else p.ticks(40, 46);
  return svg;
}

// <i data-ico="名前" data-s="大きさ" data-c="塗りの色" data-bg="丸の色" data-spark="none"> を置き換える。
// 3 本線は 56px 以上の絵に付く(data-spark="none" で消す、"on" で小さい絵にも付ける)。人物(face)は描かない
function mountIcons(root) {
  // <i data-person="mina:point" data-s="高さ"> を人物に置き換える
  (root || document).querySelectorAll("i[data-person]").forEach((el) => {
    const [who, pose] = el.dataset.person.split(":"), svg = person(who, pose, +el.dataset.s || 240);
    svg.setAttribute("class", "person " + el.className);
    if (el.getAttribute("style")) svg.setAttribute("style", svg.getAttribute("style") + ";" + el.getAttribute("style"));
    el.replaceWith(svg);
  });
  (root || document).querySelectorAll("i[data-ico]").forEach((el) => {
    if (el.dataset.ico === "face" || el.dataset.ico === "sloth") { el.remove(); return; }
    const pal = PAL[el.dataset.c], size = +el.dataset.s || 48;
    const tint = !el.dataset.bg || el.dataset.bg === "none" ? null : PAL[el.dataset.bg] ? PAL[el.dataset.bg].tint : el.dataset.bg;
    const spark = el.dataset.spark === "on" || (el.dataset.spark !== "none" && size >= 56);
    const svg = icon(el.dataset.ico, size, 0, el.dataset.c ? (pal ? pal.hex : el.dataset.c) : null, tint, spark);
    svg.setAttribute("class", "ico " + el.className);
    if (el.getAttribute("style")) svg.setAttribute("style", svg.getAttribute("style") + ";" + el.getAttribute("style"));
    el.replaceWith(svg);
  });
}

// data-box="塗り,線" の要素に、太い黒の角丸の枠を付ける(doodle と同じ属性名で、CSS の枠に変換する)。塗りの色名は薄い面(tint)、線は黒が基本
function mountBoxes(root) {
  (root || document).querySelectorAll("[data-box]").forEach((el) => {
    const [fill, stroke, kind] = el.dataset.box.split(",");
    const f = fill === "none" ? "transparent" : PAL[fill] ? PAL[fill].tint : fill === "pink" ? "#fde4df" : fill === "beige" ? "#f5ecdc" : fill;
    const s = stroke === "none" ? "transparent" : stroke && PAL[stroke] ? PAL[stroke].hex : stroke || INK;
    el.style.background = f;
    if (kind === "under") el.style.borderBottom = `3px solid ${s}`;
    else { el.style.border = `${el.dataset.sw ? Math.min(+el.dataset.sw, 4) : 3}px solid ${s}`; el.style.borderRadius = (el.dataset.r ? Math.min(+el.dataset.r, 24) : 16) + "px"; }
  });
}

// <svg data-pts="x,y x,y"> に黒い矢印を描く
function mountArrows(root) {
  (root || document).querySelectorAll("svg[data-pts]").forEach((svg) => {
    const pts = svg.dataset.pts.split(" ").map((s) => s.split(",").map(Number));
    const p = new Pen(svg), w = +(svg.dataset.sw || 3.5);
    p.path("M" + pts.map((q) => q.join(" ")).join(" L"), null, w);
    const L = +(svg.dataset.head || 12);
    if (L > 0) {
      const [x2, y2] = pts[pts.length - 1], [x1, y1] = pts[pts.length - 2], a = Math.atan2(y2 - y1, x2 - x1);
      p.path(`M${x2 - L * Math.cos(a + 0.5)} ${y2 - L * Math.sin(a + 0.5)} L${x2} ${y2} L${x2 - L * Math.cos(a - 0.5)} ${y2 - L * Math.sin(a - 0.5)}`, null, w);
    }
  });
}

// 別系統のスタイル(pict.js と doodle.js 系)の名前でも描けるようにする別名。スタイルを切り替えても同じ意味の絵が出る
for (const [a, b] of [["checklist", "clipboard"], ["doc", "docs"], ["list", "checklist"], ["numbered", "checklist"], ["money", "coin"], ["person", "standing"],
  ["phone", "tablet"], ["pin", "map"], ["trend", "chart"]]) {
  if (!ICONS[a] && ICONS[b]) ICONS[a] = ICONS[b];
  if (!ICONS[b] && ICONS[a]) ICONS[b] = ICONS[a];
}
