/* Recomposição dashboard — renders /api/dashboard. */

/* ---------- helpers ---------- */
const $ = (s) => document.querySelector(s);
const fmt = (v, d = 1) => v.toLocaleString('pt-BR', { minimumFractionDigits: d, maximumFractionDigits: d });
const pd = (s) => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); };
const fdate = (d) => d.toLocaleDateString('pt-BR', { day: '2-digit', month: 'short' }).replace('.', '');
const fdateLong = (d) => d.toLocaleDateString('pt-BR', { weekday: 'short', day: '2-digit', month: 'short' }).replace(/\./g, '');
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const nn = (a) => a.filter(v => v != null);
const NS = 'http://www.w3.org/2000/svg';
function el(tag, attrs = {}, parent) { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (parent) parent.appendChild(e); return e; }
function h(tag, cls, text, parent) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; if (parent) parent.appendChild(e); return e; }
function bold(text) { return Object.assign(document.createElement('b'), { textContent: text }); }
function empty(box, msg) { box.replaceChildren(); h('p', 'empty', msg, box); }
function niceRange(min, max, ticks = 4) {
  const span = max - min || 1; const step0 = span / ticks; const mag = Math.pow(10, Math.floor(Math.log10(step0)));
  const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => s >= step0);
  return { lo: Math.floor(min / step) * step, hi: Math.ceil(max / step) * step, step };
}
const hm = (x) => `${Math.floor(x)} h ${String(Math.round((x % 1) * 60)).padStart(2, '0')}`;
const NIVEL_IC = { bom: ['good', '●'], atencao: ['warn', '▲'], critico: ['crit', '▲'], sem_dados: ['', '○'] };

let P = null;          // last payload
let PERIOD = 30;
let SEL = null;        // selected exercise

/* ---------- tooltip ---------- */
function makeTip(container) { return h('div', 'tip', null, container); }
function showTip(tip, container, x, y, title, rows, extra) {
  tip.replaceChildren();
  h('div', 't', title, tip);
  rows.forEach(r => {
    const row = h('div', 'r', null, tip);
    const i = h('i', null, null, row); i.style.background = r.color;
    if (r.shape === 'rect') { i.style.height = '8px'; i.style.width = '8px'; i.style.borderRadius = '2px'; }
    h('b', null, r.value, row); h('span', null, r.name, row);
  });
  if (extra) { const e = h('div', 'extra', null, tip); typeof extra === 'string' ? (e.textContent = extra) : e.append(extra); }
  tip.classList.add('on');
  const cw = container.clientWidth, tw = tip.offsetWidth;
  let left = x + 14; if (left + tw > cw) left = x - tw - 14;
  tip.style.left = Math.max(0, left) + 'px'; tip.style.top = Math.max(0, y - 20) + 'px';
}
const hideTip = (tip) => tip.classList.remove('on');

/* ---------- line chart ---------- */
function lineChart(box, opt) {
  box.replaceChildren();
  const W = box.clientWidth, H = opt.height || 240, m = { t: 14, r: opt.rightPad || 16, b: 26, l: 40 };
  const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, height: H, role: 'img', 'aria-label': opt.label }, box);
  const tip = makeTip(box);
  const xs = opt.xs;
  const x0 = xs[0].getTime(), x1 = xs[xs.length - 1].getTime();
  const X = (d) => m.l + (x1 === x0 ? 0.5 : (d.getTime() - x0) / (x1 - x0)) * (W - m.l - m.r);
  const allY = nn(opt.series.flatMap(s => [...s.values, ...(s.lo || []), ...(s.hi || [])])).concat(opt.band ? opt.band : []);
  const nr = niceRange(Math.min(...allY) - (opt.pad || 0), Math.max(...allY) + (opt.pad || 0));
  const Y = (v) => m.t + (1 - (v - nr.lo) / (nr.hi - nr.lo)) * (H - m.t - m.b);
  for (let v = nr.lo; v <= nr.hi + 1e-9; v += nr.step) {
    el('line', { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v), stroke: v === nr.lo ? 'var(--axis)' : 'var(--grid)', 'stroke-width': 1 }, svg);
    el('text', { x: m.l - 8, y: Y(v) + 4, 'text-anchor': 'end' }, svg).textContent = fmt(v, nr.step % 1 ? 1 : 0);
  }
  const nt = Math.min(6, xs.length); let lastX = -1e9; const ticks = [];
  for (let k = 0; k < nt; k++) ticks.push(Math.round(k * (xs.length - 1) / (nt - 1 || 1)));
  ticks.forEach((i, k) => {
    const xx = X(xs[i]); if (xx - lastX < 64) return;
    lastX = xx;
    el('text', { x: xx, y: H - 6, 'text-anchor': xs.length === 1 ? 'middle' : k === 0 ? 'start' : k === nt - 1 ? 'end' : 'middle' }, svg).textContent = fdate(xs[i]);
  });
  if (opt.band) el('rect', { x: m.l, width: W - m.l - m.r, y: Y(opt.band[1]), height: Math.max(1, Y(opt.band[0]) - Y(opt.band[1])), fill: 'var(--good)', opacity: .07 }, svg);
  const rowEnd = [];  // stack labels that would collide into rows
  (opt.events || []).filter(ev => ev.d >= xs[0] && ev.d <= xs[xs.length - 1]).sort((a, b) => a.d - b.d).forEach(ev => {
    const xx = X(ev.d);
    el('line', { x1: xx, x2: xx, y1: m.t, y2: H - m.b, stroke: 'var(--axis)', 'stroke-width': 1, 'stroke-dasharray': '3 3' }, svg);
    const t = el('text', { x: xx + 4, y: 0, 'text-anchor': 'start', style: 'font-size:10px' }, svg); t.textContent = ev.label;
    let w = t.getComputedTextLength(), x = xx + 4;
    if (x + w > W - m.r + (opt.rightPad || 16) - 2) { x = xx - 4 - w; }
    let r = rowEnd.findIndex(end => x > end + 6); if (r < 0) { r = rowEnd.length; }
    rowEnd[r] = x + w;
    t.setAttribute('x', x); t.setAttribute('y', m.t + 8 + r * 13);
  });
  opt.series.forEach(s => {
    const pts = s.values.map((v, i) => v == null ? null : [X(xs[i]), Y(v)]).filter(Boolean);
    if (!pts.length) return;
    if (s.lo && s.hi) {  // per-point uncertainty band
      const idx = s.values.map((v, i) => v != null && s.lo[i] != null && s.hi[i] != null ? i : null).filter(i => i != null);
      if (idx.length > 1) {
        const d = 'M' + idx.map(i => `${X(xs[i])},${Y(s.hi[i])}`).join(' L') + ' L' + [...idx].reverse().map(i => `${X(xs[i])},${Y(s.lo[i])}`).join(' L') + ' Z';
        el('path', { d, fill: s.color, opacity: .12 }, svg);
      }
    }
    if (s.area && pts.length > 1) {
      const d = `M${pts[0][0]},${H - m.b} ` + pts.map(p => `L${p[0]},${p[1]}`).join(' ') + ` L${pts[pts.length - 1][0]},${H - m.b} Z`;
      el('path', { d, fill: s.color, opacity: .1 }, svg);
    }
    if (s.line !== false && pts.length > 1) {
      const p = el('path', { d: 'M' + pts.map(p => p.join(',')).join(' L'), fill: 'none', stroke: s.color, 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }, svg);
      if (s.dash) p.setAttribute('stroke-dasharray', s.dash);
      else {
        const len = p.getTotalLength(); p.style.strokeDasharray = len; p.style.strokeDashoffset = len;
        p.getBoundingClientRect(); p.style.transition = 'stroke-dashoffset 1s cubic-bezier(.2,.8,.2,1)'; p.style.strokeDashoffset = 0;
      }
    }
    if (s.dots || pts.length === 1) pts.forEach(pt => el('circle', { cx: pt[0], cy: pt[1], r: s.dotR || 4, fill: s.dotColor || s.color, stroke: 'var(--surface)', 'stroke-width': 2 }, svg));
    if (s.endLabel) {
      const last = pts[pts.length - 1];
      el('text', { x: last[0] + 8, y: last[1] + 4, 'font-weight': 600, style: 'fill:var(--ink-2);font-size:12px' }, svg).textContent = s.endLabel;
    }
  });
  const hl = el('g', { opacity: 0 }, svg);
  const xh = el('line', { y1: m.t, y2: H - m.b, stroke: 'var(--ink-2)', 'stroke-width': 1 }, hl);
  const hovering = opt.series.filter(s => s.hoverDot !== false);
  const hoverDots = hovering.map(s => el('circle', { r: 5, fill: s.color, stroke: 'var(--surface)', 'stroke-width': 2 }, hl));
  const hit = el('rect', { x: m.l, y: 0, width: W - m.l - m.r, height: H, fill: 'transparent', tabindex: 0 }, svg);
  function off() { hl.setAttribute('opacity', 0); hideTip(tip); }
  function at(i) {
    const ys = nn(opt.series.map(s => s.values[i]));
    if (!ys.length) return off();
    const xx = X(xs[i]); hl.setAttribute('opacity', 1); xh.setAttribute('x1', xx); xh.setAttribute('x2', xx);
    hovering.forEach((s, k) => { const v = s.values[i], c = hoverDots[k]; c.setAttribute('opacity', v == null ? 0 : 1); if (v != null) { c.setAttribute('cx', xx); c.setAttribute('cy', Y(v)); } });
    const rows = opt.series.filter(s => s.values[i] != null).map(s => ({ color: s.keyColor || s.color, value: s.format(s.values[i]), name: s.name }));
    showTip(tip, box, xx, Y(Math.max(...ys)), fdateLong(xs[i]), rows, opt.extra ? opt.extra(i) : null);
  }
  function nearest(px) { let best = 0, bd = Infinity; xs.forEach((d, i) => { const dd = Math.abs(X(d) - px); if (dd < bd) { bd = dd; best = i; } }); return best; }
  let cur = xs.length - 1;
  hit.addEventListener('pointermove', e => { const r = svg.getBoundingClientRect(); cur = nearest((e.clientX - r.left) * W / r.width); at(cur); });
  hit.addEventListener('pointerleave', off);
  hit.addEventListener('focus', () => at(cur));
  hit.addEventListener('blur', off);
  hit.addEventListener('keydown', e => { if (e.key === 'ArrowLeft') cur = Math.max(0, cur - 1); else if (e.key === 'ArrowRight') cur = Math.min(xs.length - 1, cur + 1); else return; at(cur); e.preventDefault(); });
}

/* ---------- bar chart ---------- */
function barChart(box, opt) {
  box.replaceChildren();
  const W = box.clientWidth, H = opt.height || 200, m = { t: 12, r: 12, b: 26, l: 40 };
  const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, height: H, role: 'img', 'aria-label': opt.label }, box);
  const tip = makeTip(box);
  const n = opt.values.length;
  const nr = niceRange(0, Math.max(...nn(opt.values), opt.target || 0, opt.band ? opt.band[1] : 0) * 1.05);
  const Y = (v) => m.t + (1 - v / nr.hi) * (H - m.t - m.b);
  for (let v = 0; v <= nr.hi + 1e-9; v += nr.step) {
    el('line', { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v), stroke: v === 0 ? 'var(--axis)' : 'var(--grid)' }, svg);
    el('text', { x: m.l - 8, y: Y(v) + 4, 'text-anchor': 'end' }, svg).textContent = fmt(v, nr.step % 1 ? 1 : 0);
  }
  if (opt.band) el('rect', { x: m.l, width: W - m.l - m.r, y: Y(opt.band[1]), height: Y(opt.band[0]) - Y(opt.band[1]), fill: 'var(--good)', opacity: .08 }, svg);
  if (opt.target) el('line', { x1: m.l, x2: W - m.r, y1: Y(opt.target), y2: Y(opt.target), stroke: 'var(--good)', 'stroke-width': 1 }, svg);
  const slot = (W - m.l - m.r) / n, bw = Math.min(24, Math.max(2, slot - 2));
  opt.values.forEach((v, i) => {
    if (v == null) return;
    const x = m.l + i * slot + (slot - bw) / 2, y = Y(v), hgt = Y(0) - y, r = Math.min(4, bw / 2, hgt);
    const d = `M${x},${Y(0)} L${x},${y + r} Q${x},${y} ${x + r},${y} L${x + bw - r},${y} Q${x + bw},${y} ${x + bw},${y + r} L${x + bw},${Y(0)} Z`;
    const p = el('path', { d, fill: opt.color, opacity: opt.partial && opt.partial(i) ? .45 : 1 }, svg);
    p.style.transformOrigin = `0 ${Y(0)}px`; p.style.transform = 'scaleY(0)'; p.style.transition = `transform .7s cubic-bezier(.2,.8,.2,1) ${i * 8}ms`;
    requestAnimationFrame(() => requestAnimationFrame(() => p.style.transform = 'scaleY(1)'));
    const hit = el('rect', { x: m.l + i * slot, y: m.t, width: slot, height: H - m.t - m.b, fill: 'transparent' }, svg);
    hit.addEventListener('pointerenter', () => { p.style.filter = 'brightness(1.15)'; showTip(tip, box, x + bw / 2, y, fdateLong(opt.xs[i]), [{ color: opt.color, shape: 'rect', value: opt.format(v), name: opt.name }], opt.extra ? opt.extra(i) : null); });
    hit.addEventListener('pointerleave', () => { p.style.filter = ''; hideTip(tip); });
  });
  const nt = Math.min(6, n); for (let k = 0; k < nt; k++) { const i = Math.round(k * (n - 1) / (nt - 1 || 1)); el('text', { x: m.l + i * slot + slot / 2, y: H - 6, 'text-anchor': k === 0 ? 'start' : k === nt - 1 ? 'end' : 'middle' }, svg).textContent = fdate(opt.xs[i]); }
}

/* ---------- sparkline ---------- */
function spark(svgEl, raw, color, w = 200, hgt = 36) {
  svgEl.replaceChildren(); svgEl.setAttribute('viewBox', `0 0 ${w} ${hgt}`); svgEl.setAttribute('preserveAspectRatio', 'none');
  const vals = nn(raw);
  if (vals.length < 2) return;
  const lo = Math.min(...vals), hi = Math.max(...vals), Y = v => 3 + (1 - (v - lo) / ((hi - lo) || 1)) * (hgt - 6);
  const pts = vals.map((v, i) => [i * w / (vals.length - 1), Y(v)]);
  el('path', { d: `M0,${hgt} L` + pts.map(p => p.join(',')).join(' L') + ` L${w},${hgt} Z`, fill: color, opacity: .1 }, svgEl);
  el('path', { d: 'M' + pts.map(p => p.join(',')).join(' L'), fill: 'none', stroke: color, 'stroke-width': 2, 'vector-effect': 'non-scaling-stroke', 'stroke-linejoin': 'round' }, svgEl);
}

/* ---------- sections ---------- */
function renderTop() {
  const d = pd(P.hoje.data);
  $('#top-date').textContent = d.toLocaleDateString('pt-BR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
  $('#today-sub').textContent = `Atualizado às ${new Date().toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })}`;
  const pr = P.proposta_pendente, b = $('#proposal');
  b.hidden = !pr; b.replaceChildren();
  if (pr) {
    const delta = pr.kcal_min - (P.hoje.meta ? P.hoje.meta.kcal_min : pr.kcal_min);
    b.append(bold('Proposta de ajuste de meta: '), `${delta > 0 ? '+' : ''}${delta} kcal → ${pr.kcal_min}–${pr.kcal_max} kcal/dia. ${pr.motivo} `,
      h('span', 'sub', 'Responda “ok” ou “não” na conversa.'));
  }
}

function renderHero() {
  const v = P.veredito;
  $('#verdict').textContent = v.titulo;
  $('#verdict-detail').textContent = v.detalhe;
  const lista = $('#acoes-lista'); lista.replaceChildren();
  P.acoes.forEach(a => { const li = h('li', null, null, lista); h('div', 'acao-titulo', a.titulo, li); h('div', 'acao-motivo', a.motivo, li); });
  $('#acoes-vazio').hidden = P.acoes.length > 0;
  const chips = $('#chips'); chips.replaceChildren();
  v.chips.forEach(c => { const el_ = h('span', 'chip', null, chips); const [k, ic] = NIVEL_IC[c.nivel] || NIVEL_IC.sem_dados; h('span', 'ic ' + k, ic, el_); el_.append(c.texto); if (c.detalhe) el_.title = c.detalhe; });
}

const range = (lo, hi, unit) => `${lo.toLocaleString('pt-BR')}${hi && hi !== lo ? `–${hi.toLocaleString('pt-BR')}` : ''} ${unit}`;
function shortName(it) {  // "Marmitas X — frango com amêndoas e tomate seco, purê…" → "Marmita frango com amêndoas e tomate seco"
  let n = it.nome.replace(/^.*? — /, '').replace(/\s*\(.*\)$/, '').split(',')[0];
  if (n.length > 30) n = n.slice(0, 30).replace(/\s+\S*$/, '') + '…';
  return it.papel === 'refeicao' ? `Marmita ${n}` : n;
}

function renderRings() {
  const svg = $('#rings'); svg.replaceChildren();
  const t = P.hoje.totais, meta = P.hoje.meta;
  const rings = [
    { name: 'Proteína', v: t.prot_g, lo: meta && meta.prot_min, hi: meta && meta.prot_max, unit: 'g', color: 'var(--s1)' },
    { name: 'Calorias', v: t.kcal, lo: meta && meta.kcal_min, hi: meta && meta.kcal_max, unit: 'kcal', color: 'var(--s2)', capped: true },
    { name: 'Gordura', v: t.gord_g, lo: meta && meta.gord_min, hi: null, unit: 'g', color: 'var(--s3)', floor: true },
  ];
  const C = 80, SW = 11, GAP = 4;
  rings.forEach((r, k) => {
    const rad = C - SW / 2 - k * (SW + GAP), c = 2 * Math.PI * rad;
    const f = r.v != null && r.lo ? Math.min(1, r.v / r.lo) : 0;
    r.over = r.capped && r.hi && r.v > r.hi;
    const col = r.over ? 'var(--critical)' : r.color;
    el('circle', { cx: C, cy: C, r: rad, fill: 'none', stroke: r.color, 'stroke-opacity': .14, 'stroke-width': SW }, svg);
    const arc = el('circle', { cx: C, cy: C, r: rad, fill: 'none', stroke: col, 'stroke-width': SW, 'stroke-linecap': 'round', 'stroke-dasharray': c, 'stroke-dashoffset': c, transform: `rotate(-90 ${C} ${C})` }, svg);
    requestAnimationFrame(() => requestAnimationFrame(() => arc.setAttribute('stroke-dashoffset', c * (1 - f))));
    el('title', {}, arc).textContent = `${r.name}: ${r.v != null ? Math.round(r.v) : '—'} de ${r.lo ?? '—'} ${r.unit}`;
  });
  const kc = rings[1], left = kc.lo ? Math.max(0, Math.round(kc.lo - kc.v)) : null;
  const big = el('text', { x: C, y: C + 2, 'text-anchor': 'middle', class: 'rc-big' }, svg);
  big.textContent = left == null ? '—' : left ? left.toLocaleString('pt-BR') : '✓';
  el('text', { x: C, y: C + 19, 'text-anchor': 'middle', class: 'rc-cap' }, svg).textContent = left ? 'kcal faltam' : kc.over ? 'acima da meta' : 'meta de kcal';

  const lg = $('#ring-legend'); lg.replaceChildren();
  rings.forEach(r => {
    const row = h('div', 'rl', null, lg); h('i', null, null, row).style.background = r.color;
    h('span', 'n', r.name, row);
    const v = h('div', 'v', null, row);
    v.append(r.v == null ? '—' : Math.round(r.v).toLocaleString('pt-BR'));
    h('small', null, ` ${r.unit}`, v);
    h('div', 'gl', r.lo ? `${r.floor ? 'mínimo' : 'meta'} ${range(r.lo, r.hi, r.unit)}` : 'sem meta', row);
    let st, cls;
    if (!r.lo || r.v == null) { st = ''; }
    else if (r.over) { st = `+${Math.round(r.v - r.hi).toLocaleString('pt-BR')} ${r.unit} acima`; cls = 'bad'; }
    else if (r.v < r.lo) { st = `faltam ${Math.round(r.lo - r.v).toLocaleString('pt-BR')} ${r.unit}`; cls = 'todo'; }
    else { st = 'na meta'; cls = 'ok'; }
    if (st) h('span', `st ${cls}`, st, row);
  });

  const sl = $('#sleep-line'); sl.replaceChildren();
  const sh = P.hoje.sono_h;
  sl.append(h('span', 'n', 'Sono da noite', null));
  sl.append(bold(sh != null ? hm(sh) : '—'));
  if (P.hoje.sono_nota != null) sl.append(h('span', 'muted', ` · nota ${Math.round(P.hoje.sono_nota)}`, null));
  if (meta && meta.sono_h && sh != null) sl.append(h('span', sh >= meta.sono_h ? 'st ok' : 'st todo', sh >= meta.sono_h ? 'na meta' : `meta ${fmt(meta.sono_h, 0)} h`, null));

  const nx = $('#next'); nx.replaceChildren();
  const fe = P.hoje.fechamento;
  if (!meta || !fe) { nx.textContent = 'Sem meta definida.'; return; }
  const out = () => { if (fe.sem_estoque && fe.sem_estoque.length) h('div', 'nx-out', `Sem ${fe.sem_estoque.map(k => SEM_LABEL[k]).join(', ')} em casa — está na lista de compras`, nx); };
  if (!fe.itens.length) {
    const nada = fe.sem_estoque && fe.sem_estoque.length;
    nx.append(bold(nada ? 'Nada em casa para fechar o dia.' : left ? 'Sem sugestão que caiba na meta.' : 'Metas do dia atingidas.'));
    out();
    return;
  }
  h('div', 'nx-t', 'Para fechar o dia', nx);
  const ul = h('ul', 'nx-list', null, nx);
  fe.itens.forEach(it => {
    const li = h('li', null, null, ul);
    h('b', 'q', `${fmt(it.porcoes, 0)}×`, li); h('span', 'nm', shortName(it), li);
    h('span', 'muted', `${Math.round(it.prot_g)} g prot · ${Math.round(it.kcal)} kcal`, li);
  });
  const pj = fe.projecao, fd = fe.falta_depois;
  const end = h('div', 'nx-end', null, nx);
  end.append('Fecha em ', bold(`${Math.round(pj.kcal).toLocaleString('pt-BR')} kcal`), ` · ${Math.round(pj.prot_g)} g proteína · ${Math.round(pj.gord_g)} g gordura`);
  const rest = [fd.prot_g && `${fd.prot_g} g proteína`, fd.kcal && `${fd.kcal} kcal`, fd.gord_g && `${fd.gord_g} g gordura`].filter(Boolean);
  if (rest.length) end.append(` · ainda faltariam ${rest.join(', ')}`);
  out();
}

function tile(id, label, value, unit, delta, deltaClass, series, color) {
  const t = $(id); t.replaceChildren();
  h('div', 'label', label, t);
  const v = h('div', 'value', value, t); if (unit) h('small', null, unit, v);
  const d = h('div', 'delta', null, t);
  if (delta) { h('span', deltaClass, delta, d); d.append(' vs período anterior'); } else d.textContent = value === '—' ? 'sem dados ainda' : 'sem período anterior';
  spark(el('svg', {}, t), series, color);
}
function renderTiles() {
  const T = P.tiles, sign = (x) => x > 0 ? '+' : x < 0 ? '−' : '';
  const both = (o) => o.atual != null && o.anterior != null;
  const w = T.peso, dw = both(w) ? w.atual - w.anterior : null;
  tile('#t-weight', 'Peso · média 7 dias', w.atual != null ? fmt(w.atual) : '—', w.atual != null ? 'kg' : '',
    dw != null ? `${sign(dw)}${fmt(Math.abs(dw))} kg` : null, dw != null && dw <= 0 ? 'down-good' : 'bad', w.serie, css('--ink'));
  const p = T.proteina, dp = both(p) ? p.atual - p.anterior : null;
  tile('#t-protein', 'Proteína · média', p.atual != null ? fmt(p.atual) : '—', p.atual != null ? 'g/kg' : '',
    dp != null ? `${sign(dp)}${fmt(Math.abs(dp))} g/kg` : null, dp >= 0 ? 'up-good' : 'bad', p.serie, css('--s1'));
  const k = T.calorias, dk = both(k) ? k.atual - k.anterior : null;
  tile('#t-kcal', 'Calorias · média', k.atual != null ? Math.round(k.atual).toLocaleString('pt-BR') : '—', k.atual != null ? 'kcal' : '',
    dk != null ? `${sign(dk)}${Math.abs(Math.round(dk))} kcal` : null, '', k.serie, css('--s2'));
  const s = T.sono, ds = both(s) ? s.atual - s.anterior : null;
  tile('#t-sleep', 'Sono · média', s.atual != null ? hm(s.atual) : '—', '',
    ds != null ? `${sign(ds)}${Math.round(Math.abs(ds) * 60)} min` : null, ds >= 0 ? 'up-good' : 'bad', s.serie, css('--s3'));
}

function renderWeight() {
  const box = $('#c-weight'), stats = $('#w-stats'); stats.replaceChildren();
  const today = P.hoje.data, ws = P.peso.filter(x => x.kg != null), lastW = ws[ws.length - 1];
  const avs = P.composicao.filter(c => c.peso_kg != null), lastA = avs[avs.length - 1];
  const media = P.peso.map(x => x.media7), lastM = nn(media).pop();
  const wk = P.peso.filter(x => x.kg != null && x.data > dates7(today)).length;
  const stat = (label, value, sub, cls) => {
    const d = h('div', 'ws', null, stats); h('div', 'l', label, d); h('div', 'v', value, d); if (sub) h('div', `s ${cls || ''}`, sub, d);
  };
  stat('Última pesagem', lastW ? `${fmt(lastW.kg)} kg` : '—', lastW ? (lastW.data === today ? 'hoje' : fdate(pd(lastW.data))) : 'mande o peso da manhã');
  stat('Média 7 dias', lastM != null ? `${fmt(lastM)} kg` : '—', lastM != null ? 'o número que importa' : `faltam ${Math.max(0, 3 - wk)} de 3 pesagens na semana`, lastM != null ? '' : 'todo');
  if (lastW && lastA) {
    const d = (lastM ?? lastW.kg) - lastA.peso_kg;
    stat('Desde a avaliação', `${d > 0 ? '+' : d < 0 ? '−' : ''}${fmt(Math.abs(d))} kg`, `${fmt(lastA.peso_kg)} kg em ${fdate(pd(lastA.data))} · ${lastM != null ? 'média' : 'pesagem única'}`);
  }
  const aval = Object.fromEntries(avs.map(c => [c.data, c.peso_kg]));
  if (ws.length < 2) {
    return empty(box, 'O gráfico aparece a partir de 2 pontos. Pesando todo dia de manhã, a média de 7 dias começa no 3º dia.');
  }
  lineChart(box, {
    label: 'Peso diário e média de 7 dias', xs: P.peso.map(x => pd(x.data)), pad: 0.3, height: 240, rightPad: 52,
    events: P.eventos.map(e => ({ d: pd(e.data), label: e.label })),
    series: [
      { name: 'Pesagem', values: P.peso.map(x => aval[x.data] == null ? x.kg : null), color: 'var(--ink-2)', line: false, dots: true, dotR: PERIOD > 60 ? 2.5 : 3.5, format: v => `${fmt(v)} kg`, hoverDot: false, endLabel: lastM == null && lastW ? fmt(lastW.kg) : null },
      { name: 'Avaliação', values: P.peso.map(x => aval[x.data] ?? null), color: 'var(--s1)', line: false, dots: true, dotR: 4, format: v => `${fmt(v)} kg` },
      { name: 'Média 7 dias', values: media, color: 'var(--ink)', format: v => `${fmt(v)} kg`, endLabel: lastM != null ? fmt(lastM) : null },
    ],
    extra: (i) => { const d = P.dias[i]; return d && d.treinou ? `Treino · ${fmt(d.volume_kg / 1000)} t de volume` : 'Sem treino registrado'; },
  });
}
const dates7 = (iso) => { const d = pd(iso); d.setDate(d.getDate() - 7); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };

const pm = (v, sd, d = 1) => `${fmt(v, d)} ±${fmt(1.96 * sd, d)}`;
const fdateY = (iso) => pd(iso).toLocaleDateString('pt-BR', { day: '2-digit', month: 'short', year: 'numeric' }).replace(/\./g, '');

function renderProjection() {
  const R = P.projecao, sec = $('#proj');
  if (!R) { sec.hidden = true; return; }
  sec.hidden = false;
  const e = R.estado, dd = R.dados;
  const badge = $('#proj-badge'); badge.className = `st ${dd.pronto ? 'ok' : 'todo'}`;
  badge.textContent = dd.pronto ? 'dados suficientes' : `preliminar · ${dd.dias_comida}/${dd.minimo} dias de comida · ${dd.pesagens}/${dd.minimo} pesagens`;
  $('#proj-sub').textContent = `Filtro de Kalman com pesagens, comida registrada e as avaliações antropométricas (osso ${fmt(R.parametros.osseo_kg, 2)} kg fixo, residual ${fmt(100 * R.parametros.residual_frac)}% do peso). Projeção comendo ${R.kcal_projecao ? Math.round(R.kcal_projecao).toLocaleString('pt-BR') : '—'} kcal/dia (meio da meta). Faixas de 95%.`;
  const st = $('#proj-stats'); st.replaceChildren();
  const stat = (l, v, s) => { const d = h('div', 'ws', null, st); h('div', 'l', l, d); h('div', 'v', v, d); h('div', 's', s, d); };
  stat('Gordura agora', `${pm(e.fm, e.fm_sd)} kg`, `${pm(e.bf_pct, e.bf_sd)}% do peso`);
  stat('Músculo agora', `${pm(e.mm, e.mm_sd)} kg`, `massa magra ${fmt(e.ffm)} kg = músculo + osso + residual`);
  stat('Gasto efetivo', `${Math.round(e.tdee).toLocaleString('pt-BR')} ±${Math.round(1.96 * e.tdee_sd)}`, 'kcal/dia, relativo ao registrado');
  stat('Tendência de músculo', `${e.g_kg_mes >= 0 ? '+' : '−'}${fmt(Math.abs(e.g_kg_mes))} ±${fmt(1.96 * e.g_sd)}`, 'kg/mês, aprendida das avaliações');
  const lt = $('#proj-read'); lt.replaceChildren();
  const [cls, ic] = NIVEL_IC[R.leitura.nivel] || ['', '○'];
  h('span', `ic ${cls}`, ic, lt); lt.append(' ', R.leitura.texto);

  const all = [...R.serie, ...R.futuro], xs = all.map(r => pd(r.data)), nH = R.serie.length;
  const avs = Object.fromEntries(P.composicao.map(c => [c.data, c]));
  const chart = (box, key, color, name, avKey) => lineChart($(box), {
    label: `${name}: histórico e projeção`, xs, pad: 0.3, height: 220, rightPad: 56,
    events: [{ d: pd(P.hoje.data), label: 'hoje' }],
    series: [
      { name, values: all.map((r, i) => i < nH ? r[key] : null), color, format: v => `${fmt(v)} kg`, lo: all.map((r, i) => i < nH ? Math.max(0, r[key] - 1.96 * r[key + '_sd']) : null), hi: all.map((r, i) => i < nH ? r[key] + 1.96 * r[key + '_sd'] : null) },
      { name: 'Projeção', values: all.map((r, i) => i >= nH - 1 ? r[key] : null), color, dash: '5 5', format: v => `${fmt(v)} kg`, lo: all.map((r, i) => i >= nH - 1 ? Math.max(0, r[key] - 1.96 * r[key + '_sd']) : null), hi: all.map((r, i) => i >= nH - 1 ? r[key] + 1.96 * r[key + '_sd'] : null), endLabel: `${fmt(all[all.length - 1][key])} kg` },
      { name: 'Avaliação', values: all.map(r => avs[r.data] ? avs[r.data][avKey] : null), color: 'var(--ink)', line: false, dots: true, dotR: 3.5, format: v => `${fmt(v)} kg`, hoverDot: false },
    ],
    extra: (i) => { const r = all[i]; return `±${fmt(1.96 * r[key + '_sd'])} kg · ${fmt(r.bf_pct)}% de gordura`; },
  });
  chart('#c-proj-fm', 'fm', 'var(--s2)', 'Gordura', 'gord_kg');
  chart('#c-proj-mm', 'mm', 'var(--s1)', 'Músculo', 'muscular_kg');

  const tg = $('#proj-targets'); tg.replaceChildren();
  const lim = fdateY(R.futuro[R.futuro.length - 1].data);
  R.alvos.forEach(a => {
    const d = h('div', 'tg', null, tg);
    h('div', 'l', `${fmt(a.bf_pct, 0)}% de gordura`, d);
    h('div', 'v', a.data ? fdateY(a.data) : `depois de ${lim}`, d);
    h('div', 's', a.cedo ? `faixa: ${fdateY(a.cedo)} a ${a.tarde ? fdateY(a.tarde) : `depois de ${lim}`}` : `fora do horizonte de ${R.futuro.length} dias`, d);
  });
}

function renderComp() {
  const C = P.composicao, box = $('#c-comp');
  if (!C.length) return empty(box, 'Nenhuma avaliação registrada.');
  const first = C[0], last = C[C.length - 1];
  $('#comp-sub').textContent = `Quanto músculo e gordura mudaram desde a 1ª avaliação (${fdate(pd(first.data))}) · ${P.avaliador ? `avaliações do ${P.avaliador}` : 'avaliações'}`;
  const dl = (v, b) => v == null || b == null ? null : v - b;
  const sg = (v) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${fmt(Math.abs(v), 2)} kg`;
  lineChart(box, {
    label: 'Músculo e gordura nas avaliações', xs: C.map(c => pd(c.data)), height: 260, pad: 0.5, rightPad: 64,
    series: [
      { name: 'Músculo', values: C.map(c => dl(c.muscular_kg, first.muscular_kg)), color: 'var(--s1)', dots: true, format: sg, endLabel: last.muscular_kg != null ? `${fmt(last.muscular_kg)} kg` : null },
      { name: 'Gordura', values: C.map(c => dl(c.gord_kg, first.gord_kg)), color: 'var(--s2)', dots: true, format: sg, endLabel: last.gord_kg != null ? `${fmt(last.gord_kg)} kg` : null },
    ],
    extra: (i) => compTip(C[i], i ? first : null),
  });
}

/* What the body weighed that day, split in compartments: one bar, one row per part. */
function compTip(c, base) {
  if (c.peso_kg == null || c.gord_kg == null || c.muscular_kg == null) return null;
  const resto = c.peso_kg - c.gord_kg - c.muscular_kg;
  const bresto = base && base.peso_kg - base.gord_kg - base.muscular_kg;
  const parts = [
    { name: 'Gordura', kg: c.gord_kg, d: base && c.gord_kg - base.gord_kg, good: -1, color: 'var(--s2)' },
    { name: 'Músculo', kg: c.muscular_kg, d: base && c.muscular_kg - base.muscular_kg, good: 1, color: 'var(--s1)' },
    { name: 'Osso e resto', kg: resto, d: base && resto - bresto, good: 0, color: 'var(--muted)',
      note: 'órgãos e água: a fórmula calcula pelo peso' },
  ];
  const box = h('div', 'ctip');
  const bar = h('div', 'cbar', null, box);
  parts.forEach(p => { const s = h('i', null, null, bar); s.style.width = `${100 * p.kg / c.peso_kg}%`; s.style.background = p.color; });
  parts.forEach(p => {
    const r = h('div', 'crow', null, box);
    const i = h('i', null, null, r); i.style.background = p.color;
    const n = h('span', 'cn', p.name, r); if (p.note) h('small', null, p.note, n);
    h('b', null, `${fmt(p.kg)} kg`, r);
    h('span', 'cp', `${fmt(100 * p.kg / c.peso_kg, 0)}%`, r);
    if (p.d != null) {
      const ok = p.good === 0 ? '' : Math.sign(p.d) === p.good ? 'up' : Math.abs(p.d) < 0.05 ? '' : 'dn';
      h('span', `cd ${ok}`, `${p.d > 0 ? '+' : p.d < 0 ? '−' : ''}${fmt(Math.abs(p.d))}`, r);
    }
  });
  const foot = h('div', 'cfoot', `Peso ${fmt(c.peso_kg)} kg`, box);
  if (base) {
    foot.append(` · última coluna: kg desde ${fdate(pd(base.data))}, `);
    h('span', 'cd up', 'verde', foot); foot.append(' = a favor da meta');
  }
  return box;
}

const kg = (v) => `${fmt(v, v % 1 ? 1 : 0)} kg`;
const repsTxt = (s) => s.reps_texto ? s.reps_texto.replace(/\*/g, '·') : s.reps != null ? fmt(s.reps, 0) : '—';
let OPEN = null;       // muscle groups the viewer expanded

/* ---------- set-by-set load chart ---------- */
const repsNum = (s) => s.reps_texto ? s.reps_texto.split(/[*x]/).reduce((a, x) => a + (Number(x) || 0), 0) : s.reps;
const ACAO_COR = { subir: 'var(--good)', reduzir: 'var(--critical)', manter: 'var(--ink-2)' };
const ACAO_IC = { subir: '▲', reduzir: '▼', manter: '●' };
const proximas = (pr) => pr ? [...pr.prescricoes].reverse().map(p => ({ ...p.proxima, treino: p.treino })) : [];  // the rep prescription trained last comes first
function setChart(box, opt) {
  box.replaceChildren();
  const noLoad = opt.sessoes.every(t => t.series.every(s => !s.carga_kg));
  const val = (s) => noLoad ? repsNum(s) : s.carga_kg;
  const fv = (v) => noLoad ? `${fmt(v, 0)} reps` : kg(v);
  const GAP = .7, W = box.clientWidth, H = 260, m = { t: 30, r: 12, b: 48, l: 40 };
  const slots = []; let u = 0;
  opt.sessoes.forEach((t, k) => { if (k) u += GAP; t.series.forEach((s, i) => { if (val(s) != null) slots.push({ u, t, s, i, k, v: val(s) }); u += 1; }); });
  const nxs = opt.proximas.filter(nx => noLoad ? nx.reps_alvo : nx.carga), NX_W = 72;
  const nxPx = NX_W * nxs.length;  // each next session keeps its own column, so its labels never meet the last session's
  nxs.forEach((nx, j) => slots.push({ nx, j, v: noLoad ? nx.reps_alvo : nx.carga, k: opt.sessoes.length }));
  if (!slots.length) return empty(box, 'Sem carga nem reps registradas neste exercício.');
  const unit = Math.min(72, (W - m.l - m.r - nxPx) / (u || 1)), x0 = m.l + (W - m.l - m.r - nxPx - unit * u) / 2;
  const X = (sl) => sl.nx ? x0 + unit * u + NX_W * (sl.j + .5) : x0 + (sl.u + .5) * unit;
  const vals = slots.map(sl => sl.v), span = Math.max(...vals) - Math.min(...vals), pad = Math.max(1, span * .12);
  const nr = niceRange(Math.max(0, Math.min(...vals) - pad), Math.max(...vals) + pad);
  const Y = (v) => m.t + (1 - (v - nr.lo) / (nr.hi - nr.lo)) * (H - m.t - m.b);
  const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, height: H, role: 'img', 'aria-label': opt.label }, box);
  const tip = makeTip(box);
  for (let v = nr.lo; v <= nr.hi + 1e-9; v += nr.step) {
    el('line', { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v), stroke: v === nr.lo ? 'var(--axis)' : 'var(--grid)', 'stroke-width': 1 }, svg);
    el('text', { x: m.l - 8, y: Y(v) + 4, 'text-anchor': 'end' }, svg).textContent = fmt(v, nr.step % 1 ? 1 : 0);
  }
  el('text', { x: m.l - 8, y: m.t - 14, 'text-anchor': 'end' }, svg).textContent = noLoad ? 'reps' : 'kg';
  const done = slots.filter(sl => !sl.nx), lastK = opt.sessoes.length - 1, last = done.filter(sl => sl.k === lastK);
  const path = (pts, attrs) => pts.length > 1 && el('path', { d: 'M' + pts.map(sl => `${X(sl)},${Y(sl.v)}`).join(' L'), fill: 'none', 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round', ...attrs }, svg);
  const before = done.filter(sl => sl.k < lastK);
  path(last.length ? [...before, last[0]] : before, { stroke: 'var(--muted)' });
  path(last, { stroke: 'var(--s1)' });
  const nxSlots = slots.filter(sl => sl.nx), prevSlot = done[done.length - 1];
  if (nxSlots.length && prevSlot) path([prevSlot, nxSlots[0]], { stroke: ACAO_COR[nxSlots[0].nx.acao], 'stroke-dasharray': '4 5' });
  done.forEach(sl => el('circle', { cx: X(sl), cy: Y(sl.v), r: sl.k === lastK ? 5 : 4, fill: sl.k === lastK ? 'var(--s1)' : 'var(--muted)', stroke: 'var(--surface)', 'stroke-width': 2 }, svg));
  nxSlots.forEach(sl => el('circle', { cx: X(sl), cy: Y(sl.v), r: 6, fill: 'var(--surface)', stroke: ACAO_COR[sl.nx.acao], 'stroke-width': 2 }, svg));
  const lbl = (x, y, text, strong) => { const t = el('text', { x, y, 'text-anchor': 'middle', style: strong ? 'fill:var(--ink);font-weight:650;font-size:12px' : 'fill:var(--ink-2)' }, svg); t.textContent = text; return t; };
  opt.sessoes.forEach((t, k) => {  // one load label per session, over its heaviest sets; one date below it
    const ss = done.filter(sl => sl.k === k); if (!ss.length) return;
    const top = Math.max(...ss.map(sl => sl.v)), at = ss.filter(sl => sl.v === top);
    const cx = (X(at[0]) + X(at[at.length - 1])) / 2, wide = unit * ss.length >= 38;
    if (wide || k === lastK) lbl(cx, Y(top) - 12, fv(top), k === lastK);
    const dc = (X(ss[0]) + X(ss[ss.length - 1])) / 2;
    if (unit * ss.length >= 40 || k === lastK || k === 0) el('text', { x: dc, y: H - 6, 'text-anchor': 'middle' }, svg).textContent = fdate(pd(t.data));
  });
  if (!noLoad) {
    if (unit >= 14) {
      el('text', { x: m.l - 8, y: H - m.b + 20, 'text-anchor': 'end' }, svg).textContent = 'reps';
      done.forEach(sl => { el('text', { x: X(sl), y: H - m.b + 20, 'text-anchor': 'middle', style: `fill:var(--ink-2)${unit < 18 ? ';font-size:10px' : ''}` }, svg).textContent = sl.s.reps_texto && unit >= 52 ? repsTxt(sl.s) : fmt(repsNum(sl.s), 0); });
    }
    nxSlots.forEach(sl => { if (sl.nx.reps_alvo) el('text', { x: X(sl), y: H - m.b + 20, 'text-anchor': 'middle', style: 'fill:var(--ink)' }, svg).textContent = `meta ${sl.nx.reps_alvo}`; });
  }
  nxSlots.forEach(sl => {
    lbl(X(sl), Y(sl.v) + (sl.nx.acao === 'reduzir' ? 22 : -13), `${ACAO_IC[sl.nx.acao]} ${fv(sl.v)}`, true);  // below when the dashed line comes from above
    el('text', { x: X(sl), y: H - 6, 'text-anchor': 'middle', style: 'fill:var(--ink)' }, svg).textContent = 'próximo';
  });
  const hl = el('g', { opacity: 0 }, svg);
  const xh = el('line', { y1: m.t, y2: H - m.b, stroke: 'var(--ink-2)', 'stroke-width': 1 }, hl);
  const hit = el('rect', { x: m.l, y: 0, width: W - m.l - m.r, height: H, fill: 'transparent', tabindex: 0 }, svg);
  const off = () => { hl.setAttribute('opacity', 0); hideTip(tip); };
  const at = (i) => {
    const sl = slots[i], xx = X(sl);
    hl.setAttribute('opacity', 1); xh.setAttribute('x1', xx); xh.setAttribute('x2', xx);
    if (sl.nx) {
      const p = sl.nx.previsao_reps != null ? `Previsão até a falha: ~${sl.nx.previsao_reps} reps (${sl.nx.previsao_min}–${sl.nx.previsao_max})` : null;
      return showTip(tip, box, xx, Y(sl.v), nxs.length > 1 ? `Próximo treino ${sl.nx.treino}` : 'Próximo treino', [{ color: ACAO_COR[sl.nx.acao], value: `${fv(sl.v)}${!noLoad && sl.nx.reps_alvo ? ` × ${sl.nx.reps_alvo}` : ''}`, name: 'meta' }], p);
    }
    const c = sl.s.carga_kg && !sl.s.reps_texto && sl.s.reps ? sl.s.carga_kg * (1 + sl.s.reps / 30) : null;
    const extra = [c && `1RM estimado ${fmt(c, 0)} kg`, sl.s.carga_kg && `volume ${fmt(sl.s.carga_kg * repsNum(sl.s), 0)} kg`, sl.t.sono_h != null && `dormiu ${hm(sl.t.sono_h)}`, sl.s.obs].filter(Boolean).join(' · ');
    showTip(tip, box, xx, Y(sl.v), `${fdateLong(pd(sl.t.data))} · série ${sl.i + 1} de ${sl.t.series.length}`, [{ color: sl.k === lastK ? 'var(--s1)' : 'var(--muted)', value: noLoad ? `${repsTxt(sl.s)} reps` : `${kg(sl.s.carga_kg)} × ${repsTxt(sl.s)}`, name: '' }], extra || null);
  };
  let cur = slots.length - 1;
  const nearest = (px) => { let best = 0, bd = Infinity; slots.forEach((sl, i) => { const d = Math.abs(X(sl) - px); if (d < bd) { bd = d; best = i; } }); return best; };
  hit.addEventListener('pointermove', e => { const r = svg.getBoundingClientRect(); cur = nearest((e.clientX - r.left) * W / r.width); at(cur); });
  hit.addEventListener('pointerleave', off);
  hit.addEventListener('focus', () => at(cur));
  hit.addEventListener('blur', off);
  hit.addEventListener('keydown', e => { if (e.key === 'ArrowLeft') cur = Math.max(0, cur - 1); else if (e.key === 'ArrowRight') cur = Math.min(slots.length - 1, cur + 1); else return; at(cur); e.preventDefault(); });
}

const EVO = { progressao: ['▲', 'Progressão', 'ok'], reducao: ['▼', 'Redução', 'bad'], manteve: ['●', 'Manteve', 'todo'], primeira: ['○', '1º treino', 'idle'] };
const sinal = (v, d = 0) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${fmt(Math.abs(v), v % 1 ? 1 : d)}`;
function evoCurto(e) {  // what changed, for the list and the history table
  if (e.status === 'primeira') return '1º treino';
  if (e.delta_kg) return `${sinal(e.delta_kg)} kg`;
  return e.delta_reps ? `${sinal(e.delta_reps)} reps` : 'igual';
}
function evoFrase(e) {  // the same, spelled out for the panel's headline
  if (e.status === 'primeira') return 'Ainda sem treino anterior para comparar.';
  const quando = e.data_ant ? ` desde ${fdate(pd(e.data_ant))}` : '';
  const reps = (v) => `${fmt(v, v % 1 ? 1 : 0)} reps`;
  if (e.delta_kg) return `${sinal(e.delta_kg)} kg${quando}: ${kg(e.carga_ant)} × ${reps(e.reps_ant)} → ${kg(e.carga)} × ${reps(e.reps)}.`;
  if (e.delta_reps) return `${sinal(e.delta_reps)} reps na mesma carga${quando}: ${reps(e.reps_ant)} → ${reps(e.reps)} com ${kg(e.carga)}.`;
  return `Mesma carga e mesmas reps${quando}: ${kg(e.carga)} × ${reps(e.reps)}.`;
}
function cenarioTxt(c, nx) {
  const reps = c.reps_alvo && c.reps_alvo !== nx.reps_alvo ? `, buscar ${c.reps_alvo} reps` : '';
  return { subir: `subir para ${kg(c.carga)}`, manter: `manter ${kg(c.carga)}${reps}`, reduzir: `descer para ${kg(c.carga)}` }[c.acao];
}
function seriesTxt(series) {  // identical sets in a row become one entry: "82 kg × 10 (6×)"
  const runs = [];
  series.forEach(s => {
    const txt = `${s.carga_kg != null ? kg(s.carga_kg) : '—'} × ${repsTxt(s)}`, r = runs[runs.length - 1];
    if (r && r.txt === txt) r.n += 1; else runs.push({ txt, n: 1 });
  });
  return runs.map(r => r.n > 1 ? `${r.txt} (${r.n}×)` : r.txt).join('  ·  ');
}
function diasDesde(data) {
  const n = Math.round((pd(P.hoje.data) - pd(data)) / 864e5);
  return n === 0 ? 'hoje' : n === 1 ? 'ontem' : `há ${n} dias`;
}

function renderStrength() {
  const G = P.forca, list = $('#ex-list'), chart = $('#c-ex'), log = $('#ex-log');
  const detail = $('#ex-detail'), places = [list, detail].map(e => [e, e.scrollTop]);  // a re-render (period, resize) keeps the viewer's place
  const markScroll = () => list.classList.toggle('scrolls', list.scrollHeight > list.clientHeight);
  list.replaceChildren(); log.replaceChildren();
  const all = G.flatMap(g => g.exercicios);
  if (!all.length) {
    $('#ex-big').textContent = ''; $('#ex-cap').replaceChildren();
    return empty(chart, 'Nenhum treino com carga no período. Mande os prints do app da academia.');
  }
  const prog = (nome) => (P.progressao.exercicios || []).find(x => x.exercicio === nome);
  if (!all.find(f => f.exercicio === SEL)) SEL = all[0].exercicio;
  if (!OPEN) OPEN = new Set([G.find(g => g.exercicios.some(f => f.exercicio === SEL)).grupo]);
  G.forEach(g => {
    const det = h('details', 'grp', null, list); det.open = OPEN.has(g.grupo);
    det.addEventListener('toggle', () => { det.open ? OPEN.add(g.grupo) : OPEN.delete(g.grupo); markScroll(); });
    const sm = h('summary', null, null, det); h('span', 'gn', g.grupo, sm);
    const vol = (P.progressao.volume || []).find(v => v.grupo === g.grupo);
    if (vol) { const c = h('span', `st ${vol.status === 'ok' ? 'ok' : 'todo'}`, `${fmt(vol.series, 0)} séries/sem`, sm); c.title = `Média dos últimos ${vol.janela_dias} dias. Referência para hipertrofia: ${vol.faixa[0]}–${vol.faixa[1]} séries por semana`; }
    g.exercicios.forEach(f => {
      const b = h('button', 'ex', null, det); b.setAttribute('role', 'option'); b.setAttribute('aria-selected', f.exercicio === SEL);
      const lt = f.treinos[f.treinos.length - 1], top = lt.series.reduce((a, s) => (s.carga_kg || 0) > (a.carga_kg || 0) ? s : a, lt.series[0]);
      const pr = prog(f.exercicio), nxs = proximas(pr), e = lt.evolucao;
      const left = h('div', null, null, b); h('div', 'nm', f.exercicio, left);
      const bs = h('div', 'bs', `${top.carga_kg ? kg(top.carga_kg) : 'sem carga'} × ${repsTxt(top)} · `, left);
      bs.append(e.status === 'primeira' ? `${f.treinos.length} treino${f.treinos.length > 1 ? 's' : ''}` : `${EVO[e.status][0]} ${evoCurto(e)}`);
      spark(el('svg', {}, b), f.treinos.map(t => Math.max(...t.series.map(s => s.carga_kg || 0))), e.status === 'reducao' ? css('--critical') : e.status === 'progressao' ? css('--good') : css('--muted'), 48, 24);
      const dl = h('div', `dl ${nxs.length ? nxs[0].acao : ''}`, nxs.length ? nxs.map(nx => `${ACAO_IC[nx.acao]} ${nx.carga ? kg(nx.carga) : nx.reps_alvo ? `${nx.reps_alvo} reps` : '—'}`).join('\n') : '—', b);
      dl.title = nxs.map(nx => `Próximo treino${nxs.length > 1 ? ` ${nx.treino}` : ''}: ${nx.motivo}`).join('\n');
      b.addEventListener('click', () => {
        SEL = f.exercicio; OPEN.add(g.grupo); renderStrength(); detail.scrollTop = 0;
        (getComputedStyle(detail).overflowY === 'visible' ? $('#ex-pane') : detail).scrollIntoView({ block: 'nearest' });  // the selection is always on screen
      });
    });
  });
  const f = all.find(x => x.exercicio === SEL), pr = prog(f.exercicio);
  const lt = f.treinos[f.treinos.length - 1], e = pr ? pr.evolucao : lt.evolucao, nxs = proximas(pr);
  const vis = f.treinos.slice(chart.clientWidth < 520 ? -5 : -8);
  $('#ex-big').textContent = f.exercicio;
  const cap = $('#ex-cap'); cap.replaceChildren();
  h('span', `st ${EVO[e.status][2]}`, `${EVO[e.status][0]} ${EVO[e.status][1]}`, cap);
  h('span', null, e.status === 'primeira' && nxs.length > 1 ? 'Primeiro treino com essas reps; as outras seguem à parte.' : evoFrase(e), cap);
  setChart(chart, { label: `Carga por série em ${f.exercicio}`, sessoes: vis, proximas: nxs });
  const lg = h('div', 'legend ex-legend', null, log);
  const key = (style, text) => { const sp = h('span', null, null, lg); const i = h('i', null, null, sp); Object.assign(i.style, style); sp.append(text); };
  if (vis.length > 1) key({ background: 'var(--muted)' }, f.treinos.length > vis.length ? `Treinos anteriores (mostrando os últimos ${vis.length})` : 'Treinos anteriores');
  key({ background: 'var(--s1)' }, 'Último treino');
  if (nxs.some(nx => nx.carga || nx.reps_alvo)) { const sp = h('span', null, null, lg); h('i', 'dot ring', null, sp); sp.append('Próximo treino (recomendação)'); }
  const ACAO = { subir: '▲ Subir', manter: '● Manter', reduzir: '▼ Reduzir' };
  nxs.forEach(nx => {
    const box = h('div', `next-set ${nx.acao}`, null, log), top = h('div', 'ns-top', null, box);
    h('span', 'ns-acao', ACAO[nx.acao], top);
    h('b', 'ns-carga', `${nx.carga ? kg(nx.carga) : ''}${nx.carga && nx.reps_alvo ? ' × ' : ''}${nx.reps_alvo ? `${nx.reps_alvo}${nx.carga ? '' : ' reps'}` : ''}`, top);
    h('span', 'ns-lbl', nxs.length > 1 ? `treino ${nx.treino}` : 'próximo treino', top);
    if (nx.previsao_reps != null) h('div', 'ns-prev', `Previsão até a falha nessa carga: ~${nx.previsao_reps} reps (faixa ${nx.previsao_min}–${nx.previsao_max})`, box);
    h('div', 'ns-why', nx.motivo, box);
    if (nx.cenarios.length) {
      h('div', 'ns-h', 'Depois desse treino, se você fizer…', box);
      const sc = h('div', 'ns-sc', null, box);
      nx.cenarios.forEach(c => { h('span', null, c.se, sc); const r = h('span', `ns-sc-r ${c.acao}`, null, sc); r.append(`${ACAO_IC[c.acao]} ${cenarioTxt(c, nx)}`); });
    }
  });
  if (pr) {
    const facts = h('div', 'ex-facts', null, log);
    const fact = (label, value, sub) => { const d = h('div', null, null, facts); h('div', 'fl', label, d); h('div', 'fv', value, d); if (sub) h('div', 'fs', sub, d); };
    fact('Último treino', diasDesde(pr.ultima.data), `${pr.sessoes} treino${pr.sessoes > 1 ? 's' : ''} registrado${pr.sessoes > 1 ? 's' : ''}`);
    if (pr.recorde_carga) fact('Recorde de carga', kg(pr.recorde_carga.carga), fdate(pd(pr.recorde_carga.data)));
    if (pr.e1rm != null) fact('Força estimada (1RM)', `${fmt(pr.e1rm, 0)} kg`, `±${fmt(1.96 * pr.e1rm_sd, 0)} kg`);
    const seguidas = pr.prescricoes[pr.prescricoes.length - 1].sessoes;  // strength trends only within a rep prescription
    fact('Tendência', seguidas >= 3 && pr.tendencia_pct_sem != null ? `${sinal(pr.tendencia_pct_sem, 1)}%/sem` : '—', seguidas >= 3 ? `força estimada, ±${fmt(1.96 * pr.tendencia_sd, 1)}` : 'a partir de 3 treinos');
    const vol = (P.progressao.volume || []).find(v => v.grupo === pr.grupo);
    if (vol) fact(`${pr.grupo} por semana`, `${fmt(vol.series, 0)} séries`, `média de ${vol.janela_dias} dias · ${vol.status === 'ok' ? 'dentro de' : vol.status === 'alto' ? 'acima de' : 'abaixo de'} ${vol.faixa[0]}–${vol.faixa[1]}`);
    if (!(pr.passo_fonte === 'padrao' && !pr.recorde_carga)) fact('Salto da máquina', kg(pr.passo_kg), pr.passo_fonte === 'catalogo' ? 'informado' : pr.passo_fonte === 'historico' ? 'do histórico' : 'padrão: informe o real');
  }
  const wrap = h('div', 'table-scroll', null, log), tb = h('table', 'ex-tab', null, wrap), hr = h('tr', null, null, h('thead', null, null, tb));
  [['Data'], ['Séries (carga × reps)'], ['Evolução'], ['Volume', 'num'], ['Sono', 'num']].forEach(([t, c]) => h('th', c || null, t, hr));
  const body = h('tbody', null, null, tb);
  [...f.treinos].reverse().forEach(t => {
    const r = h('tr', null, null, body);
    h('td', 'nw', fdateLong(pd(t.data)), r);
    h('td', null, seriesTxt(t.series), r);
    const ev = h('td', 'nw', null, r); h('span', `st ${EVO[t.evolucao.status][2]}`, t.evolucao.status === 'primeira' ? '○ 1º' : `${EVO[t.evolucao.status][0]} ${evoCurto(t.evolucao)}`, ev);
    h('td', 'num', `${fmt(t.volume_kg, 0)} kg`, r);
    h('td', 'num', t.sono_h != null ? hm(t.sono_h) : '—', r);
  });
  places.forEach(([e, top]) => { e.scrollTop = top; });
  markScroll();
}

function renderBars() {
  const meta = P.hoje.meta, xs = P.proteina.map(p => pd(p.data)), today = P.hoje.data;
  $('#prot-sub').textContent = meta ? `Meta ${meta.prot_min}–${meta.prot_max} g` : 'Sem meta definida';
  $('#sleep-sub').textContent = meta ? `Horas por noite · meta ${fmt(meta.sono_h, 0)} h` : 'Horas por noite';
  if (!nn(P.proteina.map(p => p.prot_g)).length) empty($('#c-prot'), 'Sem refeições registradas no período.');
  else barChart($('#c-prot'), {
    label: 'Proteína por dia', xs, values: P.proteina.map(p => p.prot_g), band: meta ? [meta.prot_min, meta.prot_max] : null, name: 'Proteína',
    color: 'var(--s1)', partial: (i) => P.proteina[i].data === today, format: v => `${fmt(v, 0)} g`,
    extra: (i) => { const p = P.proteina[i]; return p.data === today ? 'Parcial, dia em andamento' : `${Math.round(p.kcal).toLocaleString('pt-BR')} kcal no dia` + (p.prot_gkg != null ? ` · ${fmt(p.prot_gkg)} g/kg` : ''); },
  });
  if (!nn(P.sono.map(s => s.horas)).length) empty($('#c-sleep'), 'Sem noites registradas. Mande o print do sono ao acordar.');
  else barChart($('#c-sleep'), {
    label: 'Sono por noite', xs: P.sono.map(s => pd(s.data)), values: P.sono.map(s => s.horas), target: meta ? meta.sono_h : null, name: 'Sono',
    color: 'var(--s3)', format: v => hm(v),
    extra: (i) => { const s = P.sono[i], d = P.dias[i]; return [s.nota != null && `Qualidade ${s.nota}`, d && d.treinou ? `treinou · ${fmt(d.volume_kg / 1000)} t` : 'sem treino'].filter(Boolean).join(' · '); },
  });
}

function renderWeeks() {
  const t = $('#weeks'); t.replaceChildren();
  if (!P.semanas.length) { h('td', 'empty', 'As semanas aparecem a partir do primeiro peso ou refeição registrados.', h('tr', null, null, h('tbody', null, null, t))); return; }
  const tr = h('tr', null, null, h('thead', null, null, t));
  [['Semana', ''], ['Peso médio', 'num'], ['Δ', 'num'], ['Calorias', 'num'], ['Proteína', 'num'], ['Sono', 'num'], ['Treinos', 'num'], ['Volume', 'num'], ['Força', 'num'], ['Leitura', '']]
    .forEach(([x, c]) => h('th', c, x, tr));
  const tb = h('tbody', null, null, t), dash = '—';
  const steps = ['#cde2fb', '#9ec5f4', '#6da7ec', '#3987e5', '#256abf'];
  P.semanas.forEach(r => {
    const row = h('tr', null, null, tb);
    const wtd = h('td', null, `${fdate(pd(r.ini))} – ${fdate(pd(r.fim))}`, row);
    if (r.em_andamento) { h('span', 'tag', 'em andamento', wtd).title = 'Calorias e proteína contam só os dias já encerrados; hoje entra amanhã.'; }
    h('td', 'num', r.peso_medio != null ? `${fmt(r.peso_medio)} kg` : dash, row);
    const dtd = h('td', 'num', r.delta != null ? `${r.delta > 0 ? '+' : ''}${fmt(r.delta)}` : dash, row);
    if (r.delta != null) dtd.style.color = r.delta <= 0 ? css('--good-text') : css('--ink-2');
    h('td', 'num', r.kcal != null ? Math.round(r.kcal).toLocaleString('pt-BR') : dash, row);
    const ptd = h('td', 'num', r.prot_gkg == null ? dash : null, row);
    if (r.prot_gkg != null) {
      const hs = h('span', 'heat', `${fmt(r.prot_gkg)} g/kg`, ptd);
      const idx = Math.max(0, Math.min(4, Math.round((r.prot_gkg - 1.5) / 0.15)));
      hs.style.background = steps[idx]; hs.style.color = idx >= 3 ? '#fff' : '#0b0b0b';
    }
    const std = h('td', 'num', r.sono_h != null ? `${fmt(r.sono_h)} h` : dash, row); if (r.sono_h != null && r.sono_h < 6.5) std.style.color = css('--critical');
    h('td', 'num', String(r.treinos), row);
    h('td', 'num', `${fmt(r.volume_t)} t`, row);
    h('td', 'num', r.forca_n ? `${r.forca_up}/${r.forca_n} ↑` : dash, row);
    const sp = h('span', 'wstatus', null, h('td', null, null, row)); const [k, ic] = NIVEL_IC[r.leitura.nivel];
    h('span', 'ic ' + k, ic, sp); sp.append(r.leitura.texto);
  });
}

const MEAL_LABEL = { cafe: 'café', almoco: 'almoço', jantar: 'jantar', lanche: 'lanche', pos_treino: 'pós-treino', pre_treino: 'pré-treino' };
function renderMeals() {
  const m = $('#meals'); m.replaceChildren();
  if (!P.hoje.itens.length) return empty(m, 'Nada registrado hoje ainda.');
  P.hoje.itens.forEach(it => {
    const row = h('div', 'meal', null, m);
    h('div', 'tm', it.hora || MEAL_LABEL[it.refeicao] || it.refeicao || '—', row); h('div', 'pin', null, row);
    const d = h('div', 'ds', it.item, row);
    if (it.origem === 'rotina') h('span', 'tag', 'rotina', d);
    if (it.fonte === 'estimativa' || it.confianca === 'baixa') h('span', 'tag', 'estimado', d);
    const small = [it.qtd, it.nota].filter(Boolean).join(' · ');
    if (small) h('small', null, small, d);
    const v = h('div', 'mv', null, row);
    v.append(bold(`${fmt(it.prot_g || 0, 0)} g`), ` · ${Math.round(it.kcal || 0)} kcal`);
  });
}

function renderProto() {
  const p = $('#proto'); p.replaceChildren();
  if (!P.protocolo.length) return empty(p, 'Nada registrado.');
  P.protocolo.forEach(it => {
    const r = h('div', 'pe', null, p); h('div', 'w', fdate(pd(it.data)), r);
    const d = h('div', 'x', it.titulo, r); if (it.tag) h('span', 'tag', it.tag, d); if (it.detalhe) h('small', null, it.detalhe, d);
  });
}

/* ---------- em casa (estoque) ---------- */
const SEM_LABEL = { refeicao: 'marmita', lanche: 'lanche de proteína', proteina: 'ovos', gordura: 'azeite' };
const EST_CAT = [['marmitas', 'Marmitas'], ['lanches', 'Lanches'], ['proteina', 'Proteína'], ['gordura', 'Gordura'], ['rotina', 'Rotina e suplementos'], ['outros', 'Outros']];
const EST_COLOR = { acabou: '--critical', acabando: '--warning', ok: '--s1', parado: '--muted' };
const EST_RANK = { acabou: 0, acabando: 1, ok: 2, parado: 3 };
const EST_DIAS = 14, EST_AVISO = 3;
const capFirst = (t) => t ? t[0].toUpperCase() + t.slice(1) : t;
const num = (v) => fmt(v, v % 1 ? 1 : 0);
const diasTxt = (d) => d == null ? 'sem consumo recente' : `~${num(d)} ${d < 2 ? 'dia' : 'dias'}`;
const singular = (u) => u.replace(/^(\S+)/, w => w.replace(/ções$/, 'ção').replace(/res$/, 'r').replace(/s$/, ''));
const unitFor = (n, u) => n === 1 ? singular(u) : u;
const sabor = (nome) => nome.replace(/^.*? — /, '').replace(/\s*\(.*\)$/, '');
function qtdTxt(x) {
  let t = `${num(x.saldo)} ${unitFor(x.saldo, x.unidade || 'porções')}`;
  if (x.porcoes_embalagem > 1 && x.embalagem_desc) t += ` · ~${fmt(x.saldo / x.porcoes_embalagem, 1)} ${x.embalagem_desc}`;
  return t;
}
function estRow(parent, x, card, tip) {
  const row = h('div', 'est-row', null, parent);
  h('span', 'nm', x.grupo ? 'Todas as marmitas' : capFirst(x.nome_curto), row);
  h('span', 'q', qtdTxt(x), row);
  const bar = h('div', 'bar', null, row), fill = h('i', null, null, bar); h('b', null, null, bar);
  fill.style.background = `var(${EST_COLOR[x.status]})`;
  const w = x.dias == null ? 0 : Math.min(x.dias, EST_DIAS) / EST_DIAS * 100;
  requestAnimationFrame(() => requestAnimationFrame(() => { fill.style.width = `${w}%`; }));
  const d = h('div', 'd', null, row);
  h('span', null, x.status === 'acabou' ? 'acabou' : diasTxt(x.dias), d);
  const st = { acabou: ['bad', 'comprar'], acabando: ['warn', `acaba em ≤ ${EST_AVISO} dias`], parado: ['idle', 'parado'] }[x.status];
  if (st) h('span', `st ${st[0]}`, st[1], d);
  if (x.sabores) {
    const fl = h('ul', 'fl', null, row), em = x.sabores.filter(f => f.saldo > 0).sort((a, b) => b.saldo - a.saldo);
    if (!em.length) h('li', null, 'nenhum sabor em casa', fl);
    em.forEach(f => { const li = h('li', null, null, fl); h('b', null, `${num(f.saldo)}×`, li); li.append(` ${sabor(f.nome)}`); li.title = sabor(f.nome); });
  }
  const unit = x.unidade || 'porções';
  const rows = [{ name: `${unit}/dia (base ${EST_DIAS} dias)`, value: num(x.ritmo), color: `var(${EST_COLOR[x.status]})` }];
  const extra = [];
  if (x.ultima_compra) extra.push(`última compra ${fdate(pd(x.ultima_compra))}`);
  if (x.ultima_contagem) extra.push(`contado ${fdate(pd(x.ultima_contagem))}`);
  if (x.inconsistente || (x.sabores && x.sabores.some(f => f.inconsistente))) extra.push('consumo maior que o estoque: conte de novo');
  const show = (e) => { const r = card.getBoundingClientRect(); showTip(tip, card, e.clientX - r.left, e.clientY - r.top, x.grupo ? 'Marmitas' : capFirst(x.nome_curto), rows, extra.join(' · ') || null); };
  row.addEventListener('mousemove', show); row.addEventListener('click', show);
  row.addEventListener('mouseleave', () => hideTip(tip));
}
function renderEstoque() {
  const E = P.estoque, card = $('#estoque'), sub = $('#est-sub'), buy = $('#est-buy'), box = $('#est-groups');
  buy.replaceChildren(); box.replaceChildren(); card.querySelectorAll('.tip').forEach(t => t.remove());
  const base = 'Estoque estimado pelo que você comprou e comeu';
  if (!E.itens.length && !E.grupos.length) {
    sub.textContent = base; buy.hidden = true;
    return empty(box, 'Nada contado ainda. Mande o que tem em casa pela conversa.');
  }
  sub.textContent = E.contado_em ? `${base} · contado em ${fdate(pd(E.contado_em))}` : base;
  buy.hidden = !E.lista_compras.length;
  if (E.lista_compras.length) h('span', 'lbl', 'Comprar', buy);
  E.lista_compras.forEach(c => {
    const crit = c.status !== 'acabando', chip = h('span', `chip ${crit ? 'crit' : 'warn'}`, null, buy);
    h('span', `ic ${crit ? 'crit' : 'warn'}`, '●', chip);
    chip.append(bold(capFirst(c.nome)), ` ${c.status === 'acabando' ? diasTxt(c.dias) : c.status === 'acabou' ? 'acabou' : 'em falta'}`);
    if (c.sugerido) h('span', 'muted', `· levar ${c.sugerido} ${c.unidade}`, chip);
  });
  const tip = makeTip(card);
  const cats = { marmitas: E.grupos.slice() };
  E.itens.forEach(i => (cats[i.categoria] = cats[i.categoria] || []).push(i));
  const order = (a, b) => EST_RANK[a.status] - EST_RANK[b.status] || (a.dias ?? Infinity) - (b.dias ?? Infinity);
  EST_CAT.forEach(([k, label]) => {
    const xs = (cats[k] || []).sort(order);
    if (!xs.length) return;
    const g = h('div', 'est-g', null, box); h('h3', null, label, g);
    xs.forEach(x => estRow(g, x, card, tip));
  });
}

function renderAll() {
  if (!P) return;
  renderTop(); document.documentElement.style.setProperty('--top-h', `${$('.top').offsetHeight}px`); renderHero(); renderRings(); renderEstoque(); renderTiles(); renderWeight(); renderComp(); renderProjection(); renderStrength(); renderBars(); renderWeeks(); renderMeals(); renderProto();
}

async function load() {
  const grid = document.querySelector('.grid');
  grid.classList.add('loading');
  try {
    const r = await fetch(`/api/dashboard?periodo=${PERIOD}`);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    P = await r.json();
    renderAll();
  } catch (e) {
    $('#verdict').textContent = 'Não consegui carregar os dados.';
    $('#verdict-detail').replaceChildren(h('span', 'err', String(e)));
  } finally {
    grid.classList.remove('loading');
  }
}

document.querySelectorAll('.seg button').forEach(b => b.addEventListener('click', () => {
  document.querySelectorAll('.seg button').forEach(x => x.setAttribute('aria-pressed', x === b));
  PERIOD = +b.dataset.p; load();
}));
$('#theme').addEventListener('click', () => {
  const r = document.documentElement; const dark = r.dataset.theme ? r.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
  r.dataset.theme = dark ? 'light' : 'dark';
  try { localStorage.setItem('recomp-theme', r.dataset.theme); } catch (e) { /* storage unavailable */ }
  renderAll();
});
try { const t = localStorage.getItem('recomp-theme'); if (t) document.documentElement.dataset.theme = t; } catch (e) { /* storage unavailable */ }
let rt; addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(renderAll, 150); });
load();
