/* Technique card and one parametric SVG animation per movement pattern (records.PADROES).
   Content (muscles, steps, errors, foot positions, alerts) is data written by Claude in `tecnicas`; this file
   only draws it. Pure rendering: the app owns routing, the cadence write and the data. */

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const md = (t) => esc(t).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
const ddmm = (iso) => (iso ? `${String(iso).slice(8, 10)}/${String(iso).slice(5, 7)}/${String(iso).slice(0, 4)}` : '');
const semAcento = (s) => String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

// the assessor's name comes from the install's config (data/config.json, cached on the phone by app.js)
const avaliador = () => { try { return (JSON.parse(localStorage.getItem('config')) || {}).avaliador || null; } catch { return null; } };
const RODAPE_TXT = () => `Orientação geral. O professor e ${avaliador() ? esc(avaliador()) : 'quem faz a sua avaliação'} ajustam o que for diferente para você.`;
export const CADENCIAS = [['3-1-1-0', '3-1-1 hipertrofia'], ['2-0-1-0', '2-0-1 padrão'], ['4-2-1-0', '4-2-1 lento']];
const MIN_FASE = 0.35;  // a 0 s phase is still shown, briefly

/* "3-1-1-0" → [3, 1, 1, 0] (eccentric, pause stretched, concentric, top) */
export function cadencia(txt) {
  const v = String(txt || '').split('-').map(Number);
  return v.length === 4 && v.every((x) => Number.isFinite(x) && x >= 0) ? v : [3, 1, 1, 0];
}
export const duracoes = (cad) => cad.map((s) => Math.max(s, MIN_FASE));

/* the phase at time t (s) of a looping rep */
export function faseEm(t, cad) {
  const d = duracoes(cad), tot = d.reduce((a, b) => a + b, 0);
  let x = ((t % tot) + tot) % tot;
  for (let i = 0; i < 4; i++) {
    if (x < d[i]) return { i, f: x / d[i] };
    x -= d[i];
  }
  return { i: 3, f: 1 };
}

/* machine-specific drawing within a pattern, from the catalog name (seated vs lying curl, abductor vs adductor…) */
export function variante(nome) {
  const n = semAcento(nome);
  if (/adutora/.test(n)) return 'aducao';
  if (/deitad/.test(n)) return 'deitada';
  if (/hack|pendulo|agachamento/.test(n)) return 'agachamento';
  if (/inclinad/.test(n) && /supino/.test(n)) return 'inclinado';
  if (/inclinad/.test(n)) return 'inclinada';
  if (/frontal/.test(n)) return 'frontal';
  if (/em pe/.test(n)) return 'em_pe';
  if (/pelvica/.test(n)) return 'pelvica';
  if (/scott/.test(n)) return 'scott';
  if (/paralela/.test(n)) return 'paralela';
  return '';
}

/* phase names per pattern (the cadence is always eccentric-pause-concentric-top; the words follow the motion) */
const META = {
  empurrar_pernas: { f: ['Desce', 'Pausa', 'Sobe', 'Topo'], topo: 'sem travar o joelho', trava: true },
  extensao_joelho: { f: ['Desce', 'Pausa', 'Sobe', 'Topo'], topo: 'sem travar o joelho', trava: true },
  flexao_joelho: { f: ['Volta', 'Pausa', 'Flexiona', 'Pico'], topo: 'aperte o posterior' },
  puxada: { f: ['Sobe', 'Pausa', 'Puxa', 'Embaixo'], topo: 'peito alto, sem embalo' },
  remada: { f: ['Volta', 'Pausa', 'Puxa', 'Aperta'], topo: 'escápulas juntas' },
  supino: { f: ['Volta', 'Pausa', 'Empurra', 'Fim'], topo: 'sem travar o cotovelo', trava: true },
  desenvolvimento: { f: ['Desce', 'Pausa', 'Sobe', 'Topo'], topo: 'sem travar o cotovelo', trava: true },
  elevacao_braco: { f: ['Desce', 'Pausa', 'Sobe', 'Topo'], topo: 'até a linha do ombro' },
  abducao_aducao: { f: ['Fecha', 'Pausa', 'Abre', 'Aberto'], topo: 'segure aberto' },
  panturrilha: { f: ['Desce', 'Pausa', 'Sobe', 'Topo'], topo: 'na ponta dos pés' },
  abdominal: { f: ['Volta', 'Pausa', 'Contrai', 'Pico'], topo: 'aperte o abdômen' },
  elevacao_pernas: { f: ['Desce', 'Pausa', 'Sobe', 'Topo'], topo: 'sem embalo' },
  rosca: { f: ['Desce', 'Pausa', 'Sobe', 'Topo'], topo: 'aperte o bíceps' },
  triceps: { f: ['Volta', 'Pausa', 'Estende', 'Fim'], topo: 'sem travar o cotovelo', trava: true },
  extensao_quadril: { f: ['Volta', 'Pausa', 'Empurra', 'Pico'], topo: 'aperte o glúteo' },
};
export function meta(padrao, varia) {
  if (padrao === 'abducao_aducao' && varia === 'aducao') return { f: ['Abre', 'Pausa', 'Fecha', 'Fechado'], topo: 'segure fechado' };
  return META[padrao] || META.empurrar_pernas;
}
const CUE = ['controle o peso', 'alongado, sem quicar', 'solte o ar'];

/* ---------- drawing kit (viewBox 340×230, y down, angles in degrees from +x) ---------- */
const C = { corpo: '#aeaeb2', maq: '#3a3a3c', maq2: '#636366', piso: '#2c2c2e', acc: '#d4ff3a', acc2: '#c6e63a', ar: '#7cc8ff', av: '#ffd27a', sub: '#8e8e93' };
const P = (x, y) => ({ x, y });
const f1 = (v) => v.toFixed(1);
const rad = (g) => (g * Math.PI) / 180;
const lerp = (a, b, t) => a + (b - a) * t;
const mix = (a, b, t) => P(lerp(a.x, b.x, t), lerp(a.y, b.y, t));
const polar = (o, len, g) => P(o.x + len * Math.cos(rad(g)), o.y + len * Math.sin(rad(g)));
const lin = (a, b, w, c) => `<line x1="${f1(a.x)}" y1="${f1(a.y)}" x2="${f1(b.x)}" y2="${f1(b.y)}" stroke="${c}" stroke-width="${w}" stroke-linecap="round"/>`;
const bola = (p, r, c) => `<circle cx="${f1(p.x)}" cy="${f1(p.y)}" r="${r}" fill="${c}"/>`;
const piso = (y = 210) => lin(P(16, y), P(324, y), 2, C.piso);
/* the joint of a two-link chain from a to b; lado (+1/−1) picks the side it bends to */
function ik(a, b, l1, l2, lado) {
  const dx = b.x - a.x, dy = b.y - a.y;
  const d = Math.min(Math.max(Math.hypot(dx, dy), 1e-3), l1 + l2 - 0.01);
  const ang = Math.acos(Math.min(1, Math.max(-1, (l1 * l1 + d * d - l2 * l2) / (2 * l1 * d))));
  const base = Math.atan2(dy, dx);
  return P(a.x + l1 * Math.cos(base + lado * ang), a.y + l1 * Math.sin(base + lado * ang));
}
/* 1 = stretched (end of the eccentric), 0 = contracted (top); eased */
function prof(fase, i) {
  const d = i === 0 ? fase : i === 1 ? 1 : i === 2 ? 1 - fase : 0;
  return d * d * (3 - 2 * d);
}
const corDe = (i) => (i === 2 ? C.acc : C.acc2);  // the working limb: brightest while it contracts
const cabeca = (p) => bola(p, 13, C.corpo);
function rotulos(i, padrao, varia) {
  const m = meta(padrao, varia);
  const t = (x, y, txt, c, a = 'end') => `<text x="${x}" y="${y}" fill="${c}" font-size="13" text-anchor="${a}" font-family="-apple-system,system-ui,sans-serif">${txt}</text>`;
  const acao = i === 0 ? t(330, 224, 'controla', C.sub) : i === 1 ? t(330, 224, '● segura', C.acc)
    : i === 2 ? t(330, 224, m.f[2].toLowerCase(), C.acc) : m.trava ? t(330, 224, '✕ não trava', C.av) : t(330, 224, '● contrai', C.acc);
  const ar = i === 0 ? t(12, 20, 'inspira', C.ar, 'start') : i === 2 ? t(12, 20, 'solta o ar', C.ar, 'start') : '';
  return acao + ar;
}

/* ---------- one animation per pattern: ANIMACOES[padrao](svg, fase 0..1, faseIdx 0..3) ---------- */
function legPress(d, ac) {
  const hip = P(118, 170), dir = P(Math.cos(-Math.PI / 4), Math.sin(-Math.PI / 4));
  const ext = 150 - d * 72, foot = P(hip.x + dir.x * ext, hip.y + dir.y * ext), knee = ik(hip, foot, 78, 78, -1);
  const px = -dir.y, py = dir.x;
  const plate = lin(P(foot.x - px * 34 + dir.x * 6, foot.y - py * 34 + dir.y * 6), P(foot.x + px * 34 + dir.x * 6, foot.y + py * 34 + dir.y * 6), 8, C.maq2);
  return lin(P(165, 137), P(275, 27), 6, C.piso)
    + `<path d="M40 150 L100 190 L160 190" stroke="${C.maq}" stroke-width="10" fill="none" stroke-linecap="round"/>`
    + plate + lin(hip, P(62, 128), 12, C.corpo) + bola(P(50, 110), 14, C.corpo)
    + lin(hip, knee, 16, ac) + lin(knee, foot, 11, C.corpo);
}
function agachamento(d, ac) {
  const foot = P(205, 202), hip = mix(P(176, 98), P(140, 158), d), knee = ik(hip, foot, 62, 62, -1);
  const sh = polar(hip, 72, -110), hd = polar(hip, 93, -110);
  const pad = [polar(hip, 6, 160), polar(sh, 8, 160)];
  return piso() + lin(P(178, 208), P(240, 198), 8, C.maq2) + lin(P(102, 200), P(170, 20), 5, C.piso)
    + lin(...pad, 10, C.maq) + bola(sh, 8, C.maq2)
    + lin(hip, sh, 12, C.corpo) + cabeca(hd) + lin(hip, knee, 16, ac) + lin(knee, foot, 11, C.corpo);
}
function cadeira(hip, ang = -100) {  // seated torso + seat, returns {sh, svg}
  const sh = polar(hip, 72, ang), hd = polar(hip, 93, ang);
  return { sh, svg: lin(polar(hip, 14, ang + 180 - 20), polar(sh, 14, ang + 180 + 20 - 40), 10, C.maq)
    + lin(P(hip.x - 18, hip.y + 12), P(hip.x + 72, hip.y + 12), 10, C.maq) + lin(hip, sh, 12, C.corpo) + cabeca(hd) };
}

export const ANIMACOES = {
  empurrar_pernas(svg, fase, i) {
    const d = prof(fase, i), v = svg.dataset.v;
    svg.innerHTML = (v === 'agachamento' ? agachamento(d, corDe(i)) : legPress(d, corDe(i))) + rotulos(i, 'empurrar_pernas', v);
  },
  extensao_joelho(svg, fase, i) {
    const d = prof(fase, i), hip = P(120, 140), knee = P(194, 140), c = cadeira(hip);
    const ankle = polar(knee, 66, lerp(12, 100, d));
    svg.innerHTML = piso() + c.svg + lin(c.sh, P(150, 156), 7, C.corpo) + lin(P(150, 152), P(150, 205), 8, C.maq)
      + lin(hip, knee, 16, corDe(i)) + lin(knee, ankle, 11, C.corpo) + bola(polar(ankle, 9, lerp(12, 100, d) + 90), 8, C.maq2)
      + rotulos(i, 'extensao_joelho');
  },
  flexao_joelho(svg, fase, i) {
    const d = prof(fase, i), v = svg.dataset.v;
    if (v === 'deitada') {
      const hip = P(170, 138), knee = P(238, 138), ang = lerp(-100, -4, d), ankle = polar(knee, 64, ang);
      svg.innerHTML = piso() + lin(P(50, 156), P(250, 156), 10, C.maq) + lin(P(70, 160), P(70, 205), 8, C.maq) + lin(P(230, 160), P(230, 205), 8, C.maq)
        + cabeca(P(62, 128)) + lin(P(80, 136), hip, 13, C.corpo) + lin(P(96, 138), P(84, 156), 7, C.corpo)
        + lin(hip, knee, 16, corDe(i)) + lin(knee, ankle, 11, C.corpo) + bola(polar(ankle, 9, ang - 90), 8, C.maq2) + rotulos(i, 'flexao_joelho');
      return;
    }
    const hip = P(120, 140), knee = P(194, 140), c = cadeira(hip, -105), ang = lerp(118, 14, d), ankle = polar(knee, 66, ang);
    svg.innerHTML = piso() + c.svg + lin(P(160, 122), P(204, 122), 8, C.maq2) + lin(P(150, 152), P(150, 205), 8, C.maq)
      + lin(hip, knee, 16, corDe(i)) + lin(knee, ankle, 11, C.corpo) + bola(polar(ankle, 9, ang + 90), 8, C.maq2) + rotulos(i, 'flexao_joelho');
  },
  puxada(svg, fase, i) {
    const d = prof(fase, i), hip = P(150, 170), c = cadeira(hip, -95), sh = c.sh;
    const hand = P(sh.x + lerp(14, 10, d), sh.y + lerp(-8, -74, d));
    const elbow = P(sh.x + lerp(-8, 4, d), sh.y + 44 * Math.sin(rad(lerp(68, -84, d))));
    svg.innerHTML = piso() + c.svg + lin(P(168, 8), hand, 2, C.maq2) + bola(P(168, 8), 6, C.maq)
      + lin(hip, P(205, 168), 14, C.corpo) + lin(P(205, 168), P(210, 208), 11, C.corpo) + bola(P(206, 152), 8, C.maq2)
      + lin(sh, elbow, 12, corDe(i)) + lin(elbow, hand, 9, C.corpo) + bola(hand, 6, C.maq2) + rotulos(i, 'puxada');
  },
  remada(svg, fase, i) {
    const d = prof(fase, i), hip = P(150, 172), sh = P(172, 100), hd = P(178, 80);
    const elbow = mix(P(128, 116), P(216, 112), d), hand = mix(P(198, 118), P(276, 120), d);
    svg.innerHTML = piso() + lin(P(118, 184), P(176, 184), 10, C.maq) + lin(P(192, 92), P(192, 140), 12, C.maq2)
      + lin(hip, sh, 12, C.corpo) + cabeca(hd) + lin(hip, P(206, 164), 14, C.corpo) + lin(P(206, 164), P(226, 204), 11, C.corpo)
      + lin(P(226, 196), P(234, 214), 6, C.maq) + lin(hand, P(326, 120), 2, C.maq2)
      + lin(sh, elbow, 12, corDe(i)) + lin(elbow, hand, 9, C.corpo) + bola(hand, 6, C.maq2) + rotulos(i, 'remada');
  },
  supino(svg, fase, i) {
    const d = prof(fase, i), v = svg.dataset.v, a = v === 'inclinado' ? -32 : -2;  // the press line: flat or incline
    const hip = P(128, 165), c = cadeira(hip, v === 'inclinado' ? -112 : -100), sh = c.sh;
    const hand = polar(sh, lerp(100, 26, d), a), elbow = mix(polar(sh, 50, a + 6), P(sh.x - 40, sh.y + 14), d);
    svg.innerHTML = piso() + c.svg + lin(hip, P(190, 160), 14, C.corpo) + lin(P(190, 160), P(198, 206), 11, C.corpo)
      + lin(polar(hand, 14, a - 90), polar(hand, 14, a + 90), 7, C.maq2)
      + lin(sh, elbow, 12, corDe(i)) + lin(elbow, hand, 9, C.corpo) + rotulos(i, 'supino', v);
  },
  desenvolvimento(svg, fase, i) {
    const d = prof(fase, i), hip = P(128, 165), c = cadeira(hip, -92), sh = c.sh;
    const hand = mix(P(sh.x + 10, sh.y - 74), P(sh.x + 16, sh.y - 14), d), elbow = mix(P(sh.x + 8, sh.y - 38), P(sh.x + 14, sh.y + 24), d);
    svg.innerHTML = piso() + c.svg + lin(hip, P(190, 160), 14, C.corpo) + lin(P(190, 160), P(198, 206), 11, C.corpo)
      + lin(P(hand.x - 12, hand.y), P(hand.x + 12, hand.y), 7, C.maq2)
      + lin(sh, elbow, 12, corDe(i)) + lin(elbow, hand, 9, C.corpo) + rotulos(i, 'desenvolvimento');
  },
  elevacao_braco(svg, fase, i) {
    const d = prof(fase, i), v = svg.dataset.v, ac = corDe(i);
    if (v === 'frontal') {  // side view: the arm swings forward
      const hip = P(150, 168), c = cadeira(hip, -92), sh = c.sh, hand = polar(sh, 76, lerp(-2, 80, d));
      svg.innerHTML = piso() + c.svg + lin(hip, P(212, 162), 14, C.corpo) + lin(P(212, 162), P(218, 206), 11, C.corpo)
        + lin(sh, hand, 11, ac) + bola(hand, 8, C.maq2) + rotulos(i, 'elevacao_braco', v);
      return;
    }
    const a = lerp(84, 10, d), sL = P(146, 68), sR = P(194, 68);  // front view: arms open to the sides
    const hL = polar(sL, 74, 90 + a), hR = polar(sR, 74, 90 - a);
    svg.innerHTML = piso() + cabeca(P(170, 40)) + lin(P(170, 62), P(170, 132), 30, C.corpo)
      + lin(P(160, 136), P(156, 206), 13, C.corpo) + lin(P(180, 136), P(184, 206), 13, C.corpo)
      + lin(sL, hL, 11, ac) + lin(sR, hR, 11, ac) + bola(hL, 8, C.maq2) + bola(hR, 8, C.maq2) + rotulos(i, 'elevacao_braco', v);
  },
  abducao_aducao(svg, fase, i) {  // front view, seated
    const d = prof(fase, i), v = svg.dataset.v, ac = corDe(i);
    const s = v === 'aducao' ? lerp(4, 48, d) : lerp(44, 0, d);
    const kL = P(156 - s, 168), kR = P(184 + s, 168), fL = P(kL.x - s * 0.15, 206), fR = P(kR.x + s * 0.15, 206);
    const lado = v === 'aducao' ? 1 : -1;  // pads inside the knees (adductor) or outside (abductor)
    svg.innerHTML = piso() + lin(P(110, 152), P(230, 152), 10, C.maq) + lin(P(140, 50), P(200, 50), 30, C.maq)
      + cabeca(P(170, 36)) + lin(P(170, 58), P(170, 140), 30, C.corpo)
      + lin(P(150, 70), P(130, 146), 9, C.corpo) + lin(P(190, 70), P(210, 146), 9, C.corpo)
      + lin(P(160, 146), kL, 18, ac) + lin(P(180, 146), kR, 18, ac) + lin(kL, fL, 11, C.corpo) + lin(kR, fR, 11, C.corpo)
      + bola(P(kL.x + lado * 12, kL.y - 4), 8, C.maq2) + bola(P(kR.x - lado * 12, kR.y - 4), 8, C.maq2) + rotulos(i, 'abducao_aducao', v);
  },
  panturrilha(svg, fase, i) {
    const d = prof(fase, i), v = svg.dataset.v, a = rad(lerp(-30, 20, d));
    if (v === 'em_pe') {
      const B = P(200, 194), ankle = P(B.x - 28 * Math.cos(a), B.y + 28 * Math.sin(a) - 8);
      const heel = P(B.x - 36 * Math.cos(a), B.y + 36 * Math.sin(a)), knee = P(ankle.x - 2, ankle.y - 50), hip = P(knee.x - 2, knee.y - 50), sh = P(hip.x, hip.y - 54);
      svg.innerHTML = piso() + lin(P(190, 202), P(250, 202), 14, C.maq) + lin(P(sh.x - 22, sh.y - 4), P(sh.x + 22, sh.y - 4), 9, C.maq2)
        + lin(hip, sh, 13, C.corpo) + cabeca(P(sh.x, sh.y - 19)) + lin(knee, hip, 15, C.corpo)
        + lin(ankle, knee, 13, corDe(i)) + lin(heel, B, 8, C.corpo) + rotulos(i, 'panturrilha', v);
      return;
    }
    const B = P(232, 178), ankle = P(B.x - 28 * Math.cos(a), B.y + 28 * Math.sin(a) - 8), heel = P(B.x - 36 * Math.cos(a), B.y + 36 * Math.sin(a));
    const knee = P(ankle.x, ankle.y - 64), hip = P(120, 112);
    svg.innerHTML = piso() + lin(P(212, 188), P(250, 188), 14, C.maq) + lin(P(92, 124), P(170, 124), 10, C.maq)
      + lin(hip, P(118, 46), 12, C.corpo) + cabeca(P(118, 26)) + lin(hip, knee, 15, C.corpo)
      + lin(P(knee.x - 28, knee.y - 12), P(knee.x + 14, knee.y - 12), 8, C.maq2)
      + lin(knee, ankle, 13, corDe(i)) + lin(heel, B, 8, C.corpo) + rotulos(i, 'panturrilha', v);
  },
  abdominal(svg, fase, i) {
    const d = prof(fase, i), hip = P(140, 165), ang = lerp(-48, -96, d), sh = polar(hip, 72, ang), hd = polar(hip, 93, ang);
    svg.innerHTML = piso() + lin(P(118, 178), P(190, 178), 10, C.maq) + lin(hip, P(202, 160), 14, C.corpo) + lin(P(202, 160), P(206, 204), 11, C.corpo)
      + lin(sh, polar(hip, 50, ang + 28), 8, C.corpo) + bola(polar(sh, 12, ang + 90), 7, C.maq2)
      + lin(hip, sh, 13, corDe(i)) + cabeca(hd) + rotulos(i, 'abdominal');
  },
  elevacao_pernas(svg, fase, i) {
    const d = prof(fase, i), hip = P(140, 112), sh = P(140, 50), ta = lerp(4, 92, d);
    const knee = polar(hip, 50, ta), foot = polar(knee, 48, lerp(92, 94, d));
    svg.innerHTML = piso() + lin(P(126, 16), P(126, 124), 10, C.maq) + lin(P(128, 66), P(184, 66), 8, C.maq2) + lin(P(126, 124), P(126, 208), 8, C.maq)
      + lin(sh, P(144, 64), 9, C.corpo) + lin(P(144, 64), P(180, 62), 8, C.corpo)
      + lin(hip, sh, 13, corDe(i)) + cabeca(P(140, 30)) + lin(hip, knee, 15, C.corpo) + lin(knee, foot, 11, C.corpo) + rotulos(i, 'elevacao_pernas');
  },
  rosca(svg, fase, i) {
    const d = prof(fase, i), v = svg.dataset.v;
    let base = '', sh, elbow, ang;
    if (v === 'scott') {
      sh = P(150, 84); elbow = polar(sh, 48, 48); ang = lerp(-78, 52, d);
      base = lin(P(140, 100), P(196, 148), 10, C.maq) + lin(P(168, 140), P(168, 206), 8, C.maq)
        + lin(P(150, 84), P(136, 150), 13, C.corpo) + cabeca(P(148, 62)) + lin(P(136, 150), P(132, 206), 13, C.corpo);
    } else if (v === 'inclinada') {
      const hip = P(150, 166);
      sh = polar(hip, 72, -125); elbow = polar(sh, 48, 94); ang = lerp(-35, 92, d);
      base = lin(polar(hip, 12, 145), polar(sh, 12, 145), 10, C.maq) + lin(P(130, 178), P(200, 178), 10, C.maq)
        + lin(hip, sh, 12, C.corpo) + cabeca(polar(hip, 93, -125)) + lin(hip, P(214, 160), 14, C.corpo) + lin(P(214, 160), P(220, 206), 11, C.corpo);
    } else {
      sh = P(168, 64); elbow = polar(sh, 48, 92); ang = lerp(-62, 94, d);
      base = cabeca(P(156, 40)) + lin(P(156, 60), P(154, 132), 16, C.corpo) + lin(P(154, 132), P(152, 206), 13, C.corpo);
    }
    const hand = polar(elbow, 46, ang);
    svg.innerHTML = piso() + base + lin(sh, elbow, 12, corDe(i)) + lin(elbow, hand, 9, C.corpo)
      + lin(polar(hand, 9, ang + 90), polar(hand, 9, ang - 90), 7, C.maq2) + rotulos(i, 'rosca', v);
  },
  triceps(svg, fase, i) {
    const d = prof(fase, i), v = svg.dataset.v, hip = P(128, 165);
    if (v === 'paralela') {
      const c = cadeira(hip, -92), sh = c.sh, elbow = mix(P(sh.x + 26, sh.y + 40), P(sh.x - 30, sh.y + 16), d), hand = mix(P(sh.x + 30, sh.y + 82), P(sh.x + 26, sh.y + 34), d);
      svg.innerHTML = piso() + c.svg + lin(hip, P(190, 160), 14, C.corpo) + lin(P(190, 160), P(198, 206), 11, C.corpo)
        + lin(sh, elbow, 12, corDe(i)) + lin(elbow, hand, 9, C.corpo) + lin(P(hand.x - 4, hand.y), P(hand.x + 22, hand.y + 4), 7, C.maq2) + rotulos(i, 'triceps', v);
      return;
    }
    const c = cadeira(hip, -100), sh = c.sh, elbow = polar(sh, 46, -55), ang = lerp(292, 150, d), hand = polar(elbow, 44, ang);
    svg.innerHTML = piso() + c.svg + lin(hip, P(190, 160), 14, C.corpo) + lin(P(190, 160), P(198, 206), 11, C.corpo)
      + lin(polar(elbow, 8, 35), polar(polar(elbow, 8, 35), 30, 125), 8, C.maq)
      + lin(sh, elbow, 12, corDe(i)) + lin(elbow, hand, 9, C.corpo) + lin(polar(hand, 9, ang + 90), polar(hand, 9, ang - 90), 7, C.maq2) + rotulos(i, 'triceps', v);
  },
  extensao_quadril(svg, fase, i) {
    const d = prof(fase, i), v = svg.dataset.v, ac = corDe(i);
    if (v === 'pelvica') {
      const sh = P(100, 128), foot = P(236, 206), hip = mix(P(168, 130), P(164, 186), d), knee = ik(hip, foot, 62, 62, -1);
      svg.innerHTML = piso() + lin(P(56, 140), P(112, 140), 12, C.maq) + lin(P(84, 146), P(84, 206), 8, C.maq)
        + cabeca(P(80, 122)) + lin(sh, hip, 13, C.corpo) + bola(P(hip.x, hip.y - 10), 9, C.maq2)
        + bola(hip, 10, ac) + lin(hip, knee, 16, ac) + lin(knee, foot, 11, C.corpo) + rotulos(i, 'extensao_quadril', v);
      return;
    }
    const hip = P(160, 112), sh = polar(hip, 70, -152), ta = lerp(36, 132, d), knee = polar(hip, 52, ta), foot = polar(knee, 44, lerp(112, 96, d));
    svg.innerHTML = piso() + lin(P(86, 92), P(106, 112), 12, C.maq2) + lin(P(96, 112), P(96, 206), 8, C.maq)
      + lin(hip, sh, 13, C.corpo) + cabeca(polar(hip, 92, -152)) + lin(sh, P(98, 124), 8, C.corpo)
      + lin(hip, P(164, 160), 15, C.corpo) + lin(P(164, 160), P(160, 206), 11, C.corpo)
      + bola(polar(knee, 10, ta - 90), 8, C.maq2) + bola(hip, 10, ac) + lin(hip, knee, 16, ac) + lin(knee, foot, 11, C.corpo)
      + rotulos(i, 'extensao_quadril', v);
  },
};

/* ---------- muscle map: front and back silhouettes, regions lit by name ---------- */
const REGIOES = [  // [keywords, view (0 front, 1 back), shapes]
  [['quadr', 'vasto', 'reto femoral'], 0, ['M32 88 Q30 106 34 122 L43 122 Q45 104 44 88Z', 'M46 88 Q45 104 47 122 L56 122 Q60 106 58 88Z']],
  [['adut'], 0, ['M41 90 Q40 102 43 112 L45 112 L45 90Z', 'M49 90 L45 90 L45 112 L47 112 Q50 102 49 90Z']],
  [['peit'], 0, ['M30 32 h14 v16 h-10 q-5 0 -4 -6Z', 'M46 32 h14 q1 10 -4 16 h-10Z']],
  [['abdom', 'obliq', 'reto abdominal', 'core'], 0, ['M36 50 h18 v26 h-18Z']],
  [['bicep', 'braquial'], 0, ['M16 40 h8 v22 h-8Z', 'M66 40 h8 v22 h-8Z']],
  [['antebra', 'braquiorradial'], 0, ['M13 64 h8 v22 h-8Z', 'M69 64 h8 v22 h-8Z']],
  [['delt', 'ombro'], 0, ['M20 30 a7 7 0 1 0 0.1 0Z', 'M70 30 a7 7 0 1 0 0.1 0Z']],
  [['delt', 'ombro'], 1, ['M20 30 a7 7 0 1 0 0.1 0Z', 'M70 30 a7 7 0 1 0 0.1 0Z']],
  [['trap', 'romb', 'costas'], 1, ['M35 28 h20 v12 h-20Z']],
  [['dorsal', 'costas', 'latiss'], 1, ['M30 40 h14 v24 l-10 -6Z', 'M46 40 h14 l-4 18 l-10 6Z']],
  [['lombar', 'eretor'], 1, ['M38 62 h14 v14 h-14Z']],
  [['tricep'], 1, ['M16 40 h8 v22 h-8Z', 'M66 40 h8 v22 h-8Z']],
  [['antebra'], 1, ['M13 64 h8 v22 h-8Z', 'M69 64 h8 v22 h-8Z']],
  [['abdut', 'gluteo medio'], 1, ['M30 74 a6 6 0 1 0 0.1 0Z', 'M60 74 a6 6 0 1 0 0.1 0Z']],
  [['glut'], 1, ['M33 78 h12 v14 q-12 2 -12 -6Z', 'M45 78 h12 v8 q0 8 -12 6Z']],
  [['posterior', 'isquio', 'bicep femoral'], 1, ['M32 96 Q30 108 34 122 L43 122 Q45 108 44 96Z', 'M46 96 Q45 108 47 122 L56 122 Q60 108 58 96Z']],
  [['pantur', 'gastroc', 'soleo'], 1, ['M33 124 q-3 12 1 22 h8 q2 -12 0 -22Z', 'M48 124 q-2 10 0 22 h8 q4 -10 1 -22Z']],
];
function corpoBase() {
  return '<ellipse cx="45" cy="14" rx="10" ry="12"/><rect x="28" y="28" width="34" height="50" rx="12"/><rect x="14" y="32" width="11" height="56" rx="5"/><rect x="65" y="32" width="11" height="56" rx="5"/>'
    + '<rect x="31" y="76" width="28" height="16" rx="6"/><rect x="31" y="88" width="13" height="58" rx="6"/><rect x="46" y="88" width="13" height="58" rx="6"/>';
}
function mapa(musc) {
  const pri = (musc.principal || []).map(semAcento), sec = (musc.secundarios || []).map(semAcento);
  // "bíceps femoral" is a hamstring, not the arm; "glúteo médio" is the abductor region, not the whole glute
  const acha = (kw, lista) => lista.some((m) => kw.some((k) => m.includes(k)
    && !(k === 'bicep' && m.includes('femoral')) && !(k === 'glut' && m.includes('medio'))));
  let out = '';
  for (const v of [0, 1]) {
    let g = `<g transform="translate(${v * 96},0)"><g fill="#2c2c2e">${corpoBase()}</g>`;
    for (const [kw, vista, formas] of REGIOES) {
      if (vista !== v) continue;
      const c = acha(kw, pri) ? C.acc : acha(kw, sec) ? 'rgba(212,255,58,.38)' : null;
      if (c) g += formas.map((d) => `<path d="${d}" fill="${c}"/>`).join('');
    }
    out += `${g}<text x="45" y="158" fill="#636366" font-size="10" text-anchor="middle">${v ? 'costas' : 'frente'}</text></g>`;
  }
  return `<svg class="tc-mapa" viewBox="0 0 186 162" aria-hidden="true">${out}</svg>`;
}

/* ---------- screens ---------- */
const ETQ = { SEGURA: 'seg', PAUSA: 'seg', 'NÃO TRAVA': 'sol', INSPIRA: 'ar', 'SOLTA O AR': 'ar' };
function etiqueta(p, cad) {
  const e = String(p.etiqueta || '').toUpperCase();
  if (!e) return '';
  const s = p.segundos ?? (e === 'SEGURA' ? cad[0] : e === 'PAUSA' ? cad[1] : null);
  return `<span class="tc-k ${ETQ[e] || 'sol'}">${esc(e)}${s ? ` · ${esc(String(s).replace('.', ','))} s` : ''}</span><br>`;
}
const passoTexto = (p) => (typeof p === 'string' ? { texto: p } : p || {});

/* the group a position is suggested for matches today's workout (e.g. "Pernas", "Glúteos") */
export function sugeridaHoje(pos, grupoDoDia) {
  if (!pos.sugerida_para || !grupoDoDia) return false;
  const s = semAcento(pos.sugerida_para);
  return semAcento(grupoDoDia).split('/').map((x) => x.trim()).some((g) => g && (s.startsWith(g) || g.startsWith(s)));
}

function movimento(t, nome, notas) {
  const cad = cadencia(t.cadencia), cadTxt = cad.join('-');
  // the hold at the top belongs to the exercise (its steps say it): every tempo option keeps it
  const comTopo = CADENCIAS.map(([c, r]) => [`${c.split('-').slice(0, 3).join('-')}-${cad[3]}`, r]);
  const opcoes = comTopo.some(([c]) => c === cadTxt) ? comTopo : [[cadTxt, cad.slice(0, 3).join('-')], ...comTopo];
  const m = t.musculos || {}, pri = m.principal || [], sec = m.secundarios || [];
  const passos = (t.passos || []).map(passoTexto);
  const pos = t.posicoes || [];
  const pegada = pos.length && !pos[0].pes && pos[0].pegada;
  return `<div class="tc-card tc-anim">
      <svg class="tc-svg" viewBox="0 0 340 230" role="img" aria-label="Animação do movimento"></svg>
      <div class="tc-fase"><b class="tc-lbl"></b><span class="tc-cue"></span></div>
      <div class="tc-barra"></div>
    </div>
    <div class="tc-seg" role="group" aria-label="Cadência">${opcoes.map(([c, r]) => `<button data-a="cadencia" data-ex="${esc(nome)}" data-c="${c}" class="${c === cadTxt ? 'on' : ''}">${esc(r)}</button>`).join('')}</div>
    ${pri.length || sec.length ? `<div class="gh">Músculos</div>
    <div class="tc-musc">${mapa(m)}<div class="min"><div class="tc-tags">${pri.map((x) => `<span class="p">${esc(x)}</span>`).join('')}${sec.map((x) => `<span class="s">${esc(x)}</span>`).join('')}</div>
      <div class="tc-cap">Principal em verde${sec.length ? ', secundários em verde claro' : ''}.${pos.length ? ` A posição ${pegada ? 'da pegada' : 'dos pés'} muda o peso entre eles.` : ''}</div></div></div>` : ''}
    ${passos.length ? `<div class="gh">Execução</div><div class="tc-card">${passos.map((p, k) => `<div class="tc-passo"><div class="n">${k + 1}</div><div class="t">${etiqueta(p, cad)}${md(p.texto)}</div></div>`).join('')}</div>` : ''}
    ${(t.erros || []).length ? `<div class="gh">Erros comuns</div><div class="tc-card tc-warn">${t.erros.map((e) => `<div>• ${md(e)}</div>`).join('')}</div>` : ''}
    <div class="grp" style="margin-top:22px">
      ${pos.length ? `<button class="row" data-a="tecVista" data-ex="${esc(nome)}" data-v="pes"><div class="min"><div class="l">${pegada ? 'Pegada' : 'Onde pôr os pés'}</div><div class="s">${pos.length} posições, cada uma com o músculo em foco</div></div><div class="r"><span class="cv">›</span></div></button>` : ''}
      <button class="row" data-a="tecVista" data-ex="${esc(nome)}" data-v="notas"><div class="min"><div class="l">Suas notas</div><div class="s">${notas.length ? `${notas.length} ${notas.length === 1 ? 'nota' : 'notas'} desta máquina` : 'Nada anotado ainda'}${t.ajuste_maquina ? ' · ajuste salvo' : ''}</div></div><div class="r"><span class="cv">›</span></div></button>
    </div>
    <div class="tc-rod">${RODAPE_TXT()}</div>`;
}

function htmlPosicoes(t, sel, grupoDoDia) {
  const pos = t.posicoes || [], p = pos[sel] || {};
  const pontos = (q) => q.pes || q.pegada || [];
  const pe = (x, y, cheio, k) => (cheio
    ? `<rect x="${x - 17}" y="${y - 28}" width="34" height="56" rx="16" fill="${C.acc}"/>`
    : `<rect x="${x - 17}" y="${y - 28}" width="34" height="56" rx="16" fill="none" stroke="#48484a" stroke-dasharray="4 4" data-pos="${k}" style="cursor:pointer"/>`);
  let desenho = '';
  pos.forEach((q, k) => { if (k !== sel) pontos(q).forEach(([x, y]) => { desenho += pe(x, y, false, k); }); });
  pontos(p).forEach(([x, y]) => { desenho += pe(x, y, true); });
  const musc = p.musculos || {};
  return `<div class="tc-card" style="padding:12px"><svg viewBox="0 0 300 260" class="tc-placa"><rect x="30" y="10" width="240" height="240" rx="18" fill="#2c2c2e"/>${desenho}</svg></div>
    <div class="tc-seg">${pos.map((q, k) => `<button data-pos="${k}" class="${k === sel ? 'on' : ''}">${esc(q.nome)}</button>`).join('')}</div>
    <div class="tc-card tc-info">
      <div class="tc-cap" style="margin:0">${p.pes ? 'Pés' : 'Pegada'} · ${esc(String(p.nome || '').toLowerCase())}${sugeridaHoje(p, grupoDoDia) ? ' · <span class="acc">sugerido hoje</span>' : ''}</div>
      <div class="tc-foco">${esc(p.foco)}</div>
      <div class="tc-txt">${md(p.texto)}</div>
      ${(musc.principal || []).length || (musc.secundarios || []).length ? `<div class="tc-tags">${(musc.principal || []).map((x) => `<span class="p">${esc(x)}</span>`).join('')}${(musc.secundarios || []).map((x) => `<span class="s">${esc(x)}</span>`).join('')}</div>` : ''}
    </div>
    ${p.alerta ? `<div class="tc-card"><div class="tc-at">Atenção</div><div class="tc-txt" style="color:var(--fg)">${md(p.alerta)}</div></div>` : ''}
    <div class="tc-rod">${RODAPE_TXT()}</div>`;
}

function htmlNotas(t, notas) {
  const alertas = ((t && t.posicoes) || []).filter((p) => p.alerta);
  const anexos = notas.filter((n) => n.anexo_id);
  return `${notas.length ? notas.map((n) => `<div class="tc-card tc-mine"><div class="tc-cap" style="margin:0">${esc(ddmm(n.data))}</div><div class="tc-txt" style="color:var(--fg)">${md(n.texto)}</div>${n.anexo_id ? `<a class="tc-anexo" href="/api/anexo/${esc(n.anexo_id)}" target="_blank" rel="noopener">▶ Abrir anexo</a>` : ''}</div>`).join('')
    : '<div class="tc-card tc-mine"><div class="tc-txt">Nada anotado ainda. Conte no chat o que sentiu nesta máquina e fica salvo aqui.</div></div>'}
    ${alertas.map((p) => `<div class="tc-card"><div class="tc-at">Atenção · ${p.pes ? 'pés' : 'pegada'} · ${esc(String(p.nome).toLowerCase())}</div><div class="tc-txt" style="color:var(--fg)">${md(p.alerta)}</div></div>`).join('')}
    <div class="tc-card"><div class="tc-cap" style="margin:0">Ajuste da máquina</div><div class="tc-txt" style="color:var(--fg)">${t && t.ajuste_maquina ? md(t.ajuste_maquina) : 'Ainda sem ajuste salvo.'}</div><div class="tc-cap">Diga no chat (ex.: encosto no furo 3) e fica salvo.</div></div>
    ${anexos.length ? '' : '<div class="tc-card tc-video"><div class="pl">▶</div><div class="tc-txt">Seu vídeo de execução (opcional). Grave uma série e mande no chat: fica aqui para comparar.</div></div>'}
    <div class="tc-rod">${RODAPE_TXT()}</div>`;
}

/* ---------- the animation loop: stops by itself when the screen is gone ---------- */
function animar(el, padrao, cad) {
  const svg = el.querySelector('.tc-svg');
  if (!svg) return;
  const desenhar = ANIMACOES[padrao] || ANIMACOES.empurrar_pernas;
  const m = meta(padrao, svg.dataset.v);
  const lbl = el.querySelector('.tc-lbl'), cue = el.querySelector('.tc-cue'), barra = el.querySelector('.tc-barra');
  const dur = duracoes(cad);
  barra.innerHTML = m.f.map((n, k) => `<div style="flex:${dur[k]} 1 0">${esc(n)}</div>`).join('');  // seconds: in the cue line
  const segs = [...barra.children];
  let ultimo = -1;
  const quadro = (fase, i) => {
    desenhar(svg, fase, i);
    if (i === ultimo) return;
    ultimo = i;
    lbl.textContent = m.f[i];
    cue.textContent = (i === 3 ? m.topo : CUE[i]) + (cad[i] ? `, ${cad[i]} s` : '');
    segs.forEach((s, k) => s.classList.toggle('on', k === i));
  };
  if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    quadro(0.5, 0);  // static at mid-descent
    return;
  }
  const t0 = performance.now();
  const passo = (agora) => {
    if (!svg.isConnected) return;
    const p = faseEm((agora - t0) / 1000, cad);
    quadro(p.f, p.i);
    requestAnimationFrame(passo);
  };
  requestAnimationFrame(passo);
}

/* T1–T2 (vista 'movimento'), T3 ('pes'), T4 ('notas') into el. tecnica may be null (no card yet). */
export function renderTecnica(el, tecnica, notas, grupoDoDia, { vista = 'movimento', exercicio = '' } = {}) {
  const t = tecnica, nome = (t && t.exercicio) || exercicio;
  notas = notas || [];
  if (vista === 'notas') { el.innerHTML = htmlNotas(t, notas); return; }
  if (!t) {
    el.innerHTML = `<div class="tc-card tc-mine"><div class="tc-txt">Esta máquina ainda não tem ficha de técnica. Peça no chat: “escreve a ficha do ${esc(nome)}”.</div></div>
      <div class="grp" style="margin-top:22px"><button class="row" data-a="tecVista" data-ex="${esc(nome)}" data-v="notas"><div class="min"><div class="l">Suas notas</div><div class="s">${notas.length || 'Nenhuma'} ${notas.length === 1 ? 'nota' : 'notas'}</div></div><div class="r"><span class="cv">›</span></div></button></div>
      <div class="tc-rod">${RODAPE_TXT()}</div>`;
    return;
  }
  if (vista === 'pes') {
    const pos = t.posicoes || [];
    let sel = Math.max(0, pos.findIndex((p) => sugeridaHoje(p, grupoDoDia)));
    const desenhar = () => { el.innerHTML = htmlPosicoes(t, sel, grupoDoDia); };
    el.addEventListener('click', (e) => {
      const alvo = e.target.closest('[data-pos]');
      if (!alvo) return;
      sel = +alvo.dataset.pos;
      desenhar();
    });
    desenhar();
    return;
  }
  el.innerHTML = movimento(t, nome, notas);
  const svg = el.querySelector('.tc-svg');
  svg.dataset.v = variante(nome);
  animar(el, t.padrao, cadencia(t.cadencia));
}
