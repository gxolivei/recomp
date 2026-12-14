/* The rotary dial of screens 2-3: 20° of drag = one machine step; a 1 s press switches the load to the 2.5 kg
   fine step (a loose plate); a tap on the number asks for the keyboard. While the finger is on it, a big copy
   of the dial covers the screen (screen 3) and goes away on release. */

export const fmt = (v) => String(Math.round(v * 100) / 100).replace('.', ',');

const GRAUS = 20;
const FINO = 2.5;
const SEGURAR_MS = 1000;
const MOVEU_PX = 8;

/* svg + number + knob of a dial of side W; returns the update function */
function desenho(el, W, unidade) {
  const R = W / 2 - 10, c = W / 2, L = 2 * Math.PI * R;
  el.innerHTML = `<svg viewBox="0 0 ${W} ${W}"><circle cx="${c}" cy="${c}" r="${R}" fill="none" stroke="#1c1c1e" stroke-width="10"/>`
    + `<circle class="arc" cx="${c}" cy="${c}" r="${R}" fill="none" stroke="#d4ff3a" stroke-width="10" stroke-linecap="round" transform="rotate(-90 ${c} ${c})"/></svg>`
    + `<div class="v num"><span></span><small>${unidade}</small></div><div class="knob"></div>`;
  const arc = el.querySelector('.arc'), knob = el.querySelector('.knob'), num = el.querySelector('.v span'),
    box = el.querySelector('.v');
  return (v, frac) => {
    frac = Math.min(1, Math.max(0, frac));
    arc.setAttribute('stroke-dasharray', `${frac * L} ${L}`);
    const a = frac * Math.PI * 2 - Math.PI / 2;
    knob.style.left = `${c + R * Math.cos(a)}px`;
    knob.style.top = `${c + R * Math.sin(a)}px`;
    num.textContent = fmt(v);
    box.classList.toggle('l2', fmt(v).length > 4);
  };
}

/* o: {valor, min, max (top of the arc), passo, unidade 'KG'|'REPS', rotulo, fino (allows the 2.5 kg step),
       aoMudar(v), aoTocar(), aoGirar(bool)} */
export function montarDial(el, o) {
  let valor = o.valor;
  const desenhar = desenho(el, el.clientWidth || 160, o.unidade);
  const frac = (v) => (v - o.min) / ((o.max - o.min) || 1);
  desenhar(valor, frac(valor));

  let ultimo = null, acum = 0, x0 = 0, y0 = 0, t0 = 0, moveu = false, fino = false, relogio = null, tocou = false;
  let grande = null, desenharGrande = null;

  const angulo = (e) => {
    const r = el.getBoundingClientRect();
    return Math.atan2(e.clientY - (r.top + r.height / 2), e.clientX - (r.left + r.width / 2)) * 180 / Math.PI;
  };
  const dica = () => (fino
    ? `<span class="fino">Passo fino · ${fmt(FINO)} kg</span>`
    : `Um clique = ${fmt(o.passo)}${o.unidade === 'KG' ? ' kg' : ' rep'}${o.fino ? `<br><span>Segure 1 s</span> para passo fino de ${fmt(FINO)} kg` : ''}`);
  const abrirGrande = () => {
    if (grande || !el.isConnected) return;  // the screen was re-rendered under the finger
    grande = document.createElement('div');
    grande.className = 'giro';
    grande.innerHTML = `<div class="k">Girando · ${o.rotulo}</div><div class="dial"></div><div class="d"></div>`;
    document.body.appendChild(grande);
    desenharGrande = desenho(grande.querySelector('.dial'), 260, o.unidade);
    desenharGrande(valor, frac(valor));
    grande.querySelector('.d').innerHTML = dica();
    o.aoGirar?.(true);
  };
  const fecharGrande = () => {
    if (!grande) return;
    grande.remove();
    grande = desenharGrande = null;
    o.aoGirar?.(false);
  };
  const definir = (v) => {
    v = Math.max(o.min, Math.round(v * 100) / 100);
    if (o.teto != null) v = Math.min(o.teto, v);
    if (v === valor) return;
    valor = v;
    desenhar(valor, frac(valor));
    desenharGrande?.(valor, frac(valor));
    o.aoMudar?.(valor);
  };

  el.addEventListener('pointerdown', (e) => {
    ultimo = angulo(e); acum = 0; x0 = e.clientX; y0 = e.clientY; t0 = Date.now(); moveu = false; fino = false; tocou = false;
    try { el.setPointerCapture(e.pointerId); } catch { /* synthetic or ended pointer */ }
    clearTimeout(relogio);
    if (o.fino) {
      relogio = setTimeout(() => {
        if (moveu) return;
        fino = true;
        abrirGrande();
        grande.querySelector('.d').innerHTML = dica();
      }, SEGURAR_MS);
    }
  });
  el.addEventListener('pointermove', (e) => {
    if (ultimo === null) return;
    if (!moveu && Math.hypot(e.clientX - x0, e.clientY - y0) > MOVEU_PX) {
      moveu = true;
      clearTimeout(relogio);
      abrirGrande();
    }
    if (!moveu) return;
    const a = angulo(e);
    let da = a - ultimo;
    if (da > 180) da -= 360;
    if (da < -180) da += 360;
    ultimo = a;
    acum += da;
    const passo = fino ? FINO : o.passo;
    while (Math.abs(acum) >= GRAUS) {
      const s = Math.sign(acum);
      acum -= s * GRAUS;
      definir(valor + s * passo);
    }
  });
  const soltar = () => {
    if (ultimo === null) return;
    clearTimeout(relogio);
    tocou = !moveu && !fino && Date.now() - t0 < 600;
    ultimo = null;
    fecharGrande();
  };
  el.addEventListener('pointerup', soltar);
  el.addEventListener('pointercancel', () => { tocou = false; soltar(); });
  // the keyboard opens from the click (a user gesture iOS accepts for focus), only after a plain tap
  el.addEventListener('click', () => { if (tocou) { tocou = false; o.aoTocar?.(); } });

  return {
    get valor() { return valor; },
    definir(v) { definir(v); },
  };
}
