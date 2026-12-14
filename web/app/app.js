/* Gym app: state, routing, API, offline queue, rest timer, chat stream. Rendering lives in telas.js, the dial
   in dial.js. The suggestion rule lives only in Python: online the server answers it after every set, offline
   the app reads `tabela` of the plan and never recomputes it. */
import * as T from './telas.js';

/* ---------- small helpers ---------- */
const $ = (s, r = document) => r.querySelector(s);
const hojeISO = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};
const LS = {
  get(k, padrao) { try { const v = localStorage.getItem(k); return v == null ? padrao : JSON.parse(v); } catch { return padrao; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* full or private mode */ } },
};
const uuid = () => (crypto.randomUUID ? crypto.randomUUID()
  : 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (crypto.getRandomValues(new Uint8Array(1))[0] & 15);
    return (c === 'x' ? r : (r & 3) | 8).toString(16);
  }));
const DESCANSO_PADRAO = 120;
const DESFAZER_MS = 10000;
const PING_MS = 15000;

/* ---------- state ---------- */
export const E = {
  plano: null, planoCache: false, planoSalvoEm: null,
  pc: '?',              // 'ok' | 'off' | '?'
  aceitouOff: false,    // "registrar mesmo assim" on the PC-off screen
  fila: [],             // queued sets (IndexedDB `fila`)
  rejeitadas: [],       // sets the PC refused with 400 (IndexedDB `rejeitadas`)
  sugLocal: {},         // offline suggestion per exercise: {n: sets when computed, s: tabela entry}
  rascunho: {},         // dial values per exercise while on the set screen
  descanso: LS.get('descanso', null),  // {fim, total, exercicio, serie}
  desfazer: null,       // {id | cliente_id, exercicio, carga, reps, falha, ate}
  cache: {},            // history, machines, alternatives, end of workout
  chat: [], anexos: [], chatOcupado: false,
  girando: false,
};
let D = LS.get('dia', null);  // day-scoped choices: {data, treino, troca, depois, inicio, fim}
// fim: the workout was ended (Encerrar / Concluir); Hoje then shows the end screen until a new set reopens it
if (!D || D.data !== hojeISO()) D = { data: hojeISO(), treino: null, troca: {}, depois: [], inicio: null };
const salvarDia = () => LS.set('dia', D);
const chatSalvo = LS.get('chat', null);
if (chatSalvo && chatSalvo.data === hojeISO()) E.chat = chatSalvo.msgs;
E.avaliador = (LS.get('config', {}) || {}).avaliador || null;
const salvarChat = () => LS.set('chat', { data: hojeISO(), msgs: E.chat.map((m) => ({ ...m, fotos: undefined })) });

/* ---------- API ---------- */
export class Offline extends Error {}
class ErroApi extends Error { constructor(status, msg) { super(msg); this.status = status; } }

async function api(metodo, caminho, corpo, { prazo = 8000 } = {}) {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), prazo);
  const op = { method: metodo, signal: ctl.signal, headers: {} };
  if (metodo !== 'GET') {  // every write: JSON content type, even a DELETE without body (else 415)
    op.headers['Content-Type'] = 'application/json';
    if (corpo !== undefined) op.body = JSON.stringify(corpo);
  }
  let r;
  try {
    r = await fetch(caminho, op);
  } catch {
    marcarPc(false);
    throw new Offline('sem conexão');
  } finally {
    clearTimeout(t);
  }
  if ([502, 503, 504].includes(r.status)) {  // tailscale serve answers 502 when the server is down
    marcarPc(false);
    throw new Offline('PC sem servidor');
  }
  let dados = null;
  try { dados = await r.json(); } catch { /* empty body */ }
  if (!r.ok) throw new ErroApi(r.status, (dados && dados.erro) || `erro ${r.status}`);
  if (r.headers.get('X-Do-Cache')) {
    marcarPc(false);
    if (dados) dados.__cache = true;
  } else {
    marcarPc(true);
  }
  return dados;
}

/* ---------- PC status, banner, queue ---------- */
function marcarPc(ok) {
  const novo = ok ? 'ok' : 'off';
  if (E.pc === novo) return;
  const antes = E.pc;
  E.pc = novo;
  atualizarFaixa();
  if (ok && antes === 'off') setTimeout(voltouPc, 0);
}

async function voltouPc() {
  await descarregar();
  if (E.planoCache || !E.plano) await carregarPlano();
  if (rota().tela === 'pcoff') ir('hoje', { substituir: true });
  else if (!E.girando && !document.querySelector('.folha, .teclado')) render();
}

function atualizarFaixa() {
  const f = $('#faixa');
  const recusado = E.pc !== 'off' && E.fila.length && E.erroEnvio;
  const off = (E.pc === 'off' || recusado) && rota().tela !== 'pcoff';
  document.body.classList.toggle('off', !!off);
  f.hidden = !off;
  if (recusado && off) {
    const login = [401, 403].includes(E.erroEnvio.status);
    f.innerHTML = `<div class="ic"></div><div><b>${login ? 'O PC recusou o envio' : 'O PC não aceitou o envio, tentando de novo'}</b><small>${E.fila.length} ${E.fila.length === 1
      ? 'série guardada' : 'séries guardadas'} no iPhone${login ? ` · ${T.esc(E.erroEnvio.msg)} (${E.erroEnvio.status}) · confira o login do Tailscale` : ''}</small></div>`;
    requestAnimationFrame(() => document.documentElement.style.setProperty('--faixa-h', `${f.offsetHeight + 12}px`));
  } else if (off) {
    requestAnimationFrame(() => document.documentElement.style.setProperty('--faixa-h', `${f.offsetHeight + 12}px`));
    const n = E.fila.length;
    f.innerHTML = `<div class="ic"></div><div><b>Sem conexão com o PC</b><small>${n
      ? `${n} ${n === 1 ? 'série guardada' : 'séries guardadas'} no iPhone · sobem quando voltar`
      : 'Continue registrando: as séries ficam no iPhone'}</small></div>`;
  }
}

/* two stores: `fila` (sets waiting for the PC) and `rejeitadas` (sets the PC refused as invalid: kept until
   the user retries, discards or hands them to Claude; health data is never dropped silently) */
const idb = new Promise((ok, erro) => {
  const r = indexedDB.open('academia', 2);
  r.onupgradeneeded = () => {
    for (const nome of ['fila', 'rejeitadas']) {
      if (!r.result.objectStoreNames.contains(nome)) r.result.createObjectStore(nome, { keyPath: 'cliente_id' });
    }
  };
  r.onsuccess = () => ok(r.result);
  r.onerror = () => erro(r.error);
});
async function tx(loja, modo, fn) {
  const db = await idb;
  return new Promise((ok, erro) => {
    const t = db.transaction(loja, modo);
    const req = fn(t.objectStore(loja));
    t.oncomplete = () => ok(req && req.result);
    t.onerror = () => erro(t.error);
  });
}
const todos = async (loja) => ((await tx(loja, 'readonly', (s) => s.getAll())) || [])
  .sort((a, b) => (a.criado_em < b.criado_em ? -1 : 1));
const filaTodos = () => todos('fila');
const filaPor = (item) => tx('fila', 'readwrite', (s) => s.put(item));
const filaDel = (id) => tx('fila', 'readwrite', (s) => s.delete(id));
const rejeitadasTodas = () => todos('rejeitadas');
const rejeitar = async (item, erro) => {
  await tx('rejeitadas', 'readwrite', (s) => s.put({ ...item, erro, rejeitada_em: new Date().toISOString() }));
  await filaDel(item.cliente_id);
};
const rejeitadaDel = (id) => tx('rejeitadas', 'readwrite', (s) => s.delete(id));

/* the one failure policy for set writes (registering now, and flushing the queue): a 400 means the PC read the
   set and refused it, so it is kept aside for the user; anything else (no network, timeout, 403 from a wrong
   Tailscale login, 413, 429, 5xx, a broken answer) is transient and the set waits in the queue. The cliente_id
   makes every retry safe. Returns {r} (the server's answer), {rejeitada: msg} or {fila: error}. */
async function enviarSerie(corpo) {
  try {
    const r = await api('POST', '/api/serie', corpo);
    if (!r || typeof r.id !== 'number') throw new Error('resposta sem id');
    E.erroEnvio = null;
    return { r };
  } catch (e) {
    if (e instanceof ErroApi && e.status === 400) return { rejeitada: e.message };
    if (e instanceof ErroApi) E.erroEnvio = { status: e.status, msg: e.message };  // the PC answers but refuses
    return { fila: e };
  }
}

let descarregando = false;
async function descarregar() {
  if (descarregando) return;
  descarregando = true;
  let mudou = false;
  try {
    for (const it of await filaTodos()) {
      const res = await enviarSerie(it.corpo);
      if (res.fila) break;  // transient: stop and keep the queue as it is
      if (res.rejeitada) {
        await rejeitar(it, res.rejeitada);
        toast('Uma série não foi aceita pelo PC. Veja em Hoje.');
      } else {
        await filaDel(it.cliente_id);
      }
      mudou = true;
    }
  } finally {
    E.fila = await filaTodos();
    E.rejeitadas = await rejeitadasTodas();
    descarregando = false;
    atualizarFaixa();
  }
  if (mudou) {
    if (!E.fila.length) E.sugLocal = {};
    await carregarPlano();
    if (!E.girando && !document.querySelector('.folha, .teclado')) render();
  }
}

async function ping() {
  try {
    await api('GET', '/api/saude', undefined, { prazo: 4000 });
    E.fila = await filaTodos();  // the store is the truth (another tab may have queued too)
    if (E.fila.length) await descarregar();
  } catch { /* marcarPc already flagged it */ }
}

/* ---------- plan ---------- */
/* Saved plans, one per workout name ({treino: {em, plano}}), plus the name of the last fresh one. Each holds
   the server's `data`: a copy from another day is shown as such, never as today's. */
const planosSalvos = () => LS.get('planos', {});
function salvarPlano(p) {
  if (!p.treino) return;
  const ps = planosSalvos();
  ps[p.treino] = { em: Date.now(), plano: p };
  LS.set('planos', ps);
  LS.set('plano', { treino: p.treino, em: Date.now() });
}

async function carregarPlano() {
  const q = D.treino ? `?treino=${encodeURIComponent(D.treino)}` : '';
  let p = null;
  try {
    p = await api('GET', `/api/treino/hoje${q}`, undefined, { prazo: 7000 });
  } catch (e) {
    if (!(e instanceof Offline)) { toast(e.message); return; }
  }
  if (p && !p.__cache) {
    aplicarPlanoServidor(p);
    preCarregar(p);
    return;
  }
  // the PC did not answer: the saved copy, unless the service worker's copy is all there is
  if (!planoOffline() && p) { E.planoCache = true; definirPlano(p); }
}

/* the one way a fresh plan from the server enters the app (load, and every set write's answer): saved, so the
   copy on the phone always holds today's sets, then applied as today's plan */
function aplicarPlanoServidor(p) {
  E.planoCache = false;
  salvarPlano(p);
  definirPlano(p, { fresco: true });
}

/* offline: today's saved plan if there is one; on a new day, the workout that should come next in the rotation
   (from the last plan: its workout if it had no sets, else the one trained longest ago after it), shown as
   "previsto" with that workout's last saved plan */
function planoOffline() {
  const ps = planosSalvos(), ult = LS.get('plano', null);
  if (!ult || !ps[ult.treino]) return false;
  E.planoCache = true;
  if (D.treino && ps[D.treino]) {
    E.planoSalvoEm = ps[D.treino].em;
    definirPlano(ps[D.treino].plano);
    return true;
  }
  const base = ps[ult.treino].plano;
  if (base.data === hojeISO()) {
    E.planoSalvoEm = ps[ult.treino].em;
    definirPlano(base);
    return true;
  }
  const treinou = base.exercicios.some((x) => x.feitas.length);
  const previsto = treinou ? (base.treinos || []).find((t) => t !== base.treino) : base.treino;
  const alvo = previsto && ps[previsto] ? ps[previsto] : null;
  E.planoSalvoEm = (alvo || ps[ult.treino]).em;
  definirPlano((alvo || ps[ult.treino]).plano, { previsto: alvo ? previsto : null, confirmar: !alvo });
  return true;
}

/* another workout's fresh plan, stored without touching the "last plan" pointer */
function guardarPlano(p) {
  if (!p || !p.treino || p.__cache) return;
  const ps = planosSalvos();
  ps[p.treino] = { em: Date.now(), plano: p };
  LS.set('planos', ps);
}

/* once a day, with the PC up: save every workout's plan, so a new day offline still has the right exercises */
let preCarregando = false;
async function preCarregar(p) {
  if (LS.get('preCarregado', null) === hojeISO() || preCarregando) return;
  preCarregando = true;
  try {
    for (const t of p.treinos || []) {
      if (t === p.treino) continue;
      const outro = await api('GET', `/api/treino/hoje?treino=${encodeURIComponent(t)}`, undefined, { prazo: 7000 });
      if (!outro || outro.__cache) return;  // the PC dropped: try again on the next fresh plan
      guardarPlano(outro);
    }
    LS.set('preCarregado', hojeISO());  // only once every workout is saved
  } catch { /* PC dropped: the flag stays unset, so the next fresh plan retries */ } finally {
    preCarregando = false;
  }
}

/* the plan, plus the sets still in the queue. Only a fresh plan for today may fix today's workout (D.treino);
   a saved plan from another day loses its sets and is flagged (E.planoDia) */
function definirPlano(p, { fresco = false, previsto = null, confirmar = false } = {}) {
  p = JSON.parse(JSON.stringify(p));
  const dia = p.data || null;
  E.planoDia = dia === hojeISO() ? null : dia || '?';
  E.planoPrevisto = previsto;
  E.confirmarTreino = confirmar;
  if (E.planoDia) {  // a plan saved on another day: its sets belong to that day
    p.exercicios.forEach((x) => { x.feitas = []; x.sugestao = null; });
    p.treino_id = null;
  }
  for (const it of E.fila) {
    const c = it.corpo;
    if (c.data !== hojeISO() || c.nome !== p.treino) continue;
    let ex = p.exercicios.find((x) => x.exercicio === c.exercicio);
    if (!ex && c.substitui) {
      const i = p.exercicios.findIndex((x) => x.exercicio === c.substitui);
      const t = D.troca[c.substitui];
      if (i >= 0) {
        ex = t ? JSON.parse(JSON.stringify(t)) : { ...p.exercicios[i], exercicio: c.exercicio, substitui: c.substitui };
        ex.feitas = [...p.exercicios[i].feitas];
        p.exercicios[i] = ex;
      }
    }
    if (!ex) {
      ex = { exercicio: c.exercicio, grupo: '', ordem: p.exercicios.length + 1, series_previstas: 1, carga: c.carga_kg,
        reps_alvo: null, piso: null, passo_kg: 2.5, calibracao: false, motivo: '', substitui: c.substitui || null,
        feitas: [], sugestao: null, tabela: {} };
      p.exercicios.push(ex);
    }
    ex.feitas.push({ id: null, cliente_id: c.cliente_id, ordem: c.ordem, carga_kg: c.carga_kg, reps: c.reps,
      falha: !!c.falha, pendente: true });
    ex.series_previstas = Math.max(ex.series_previstas, ex.feitas.length);
  }
  if (fresco && !E.planoDia && p.treino && D.treino !== p.treino) { D.treino = p.treino; salvarDia(); }
  E.plano = p;
  for (const k of Object.keys(E.cache)) if (k !== 'maquinas') delete E.cache[k];  // derived from the sets
}

/* exercises in today's order: local swaps not yet logged, and "do it later" moved to the end */
export function lista() {
  if (!E.plano) return [];
  let xs = E.plano.exercicios.map((x) => {
    const t = D.troca[x.exercicio];
    return t && !x.feitas.length && !x.substitui ? t : x;
  });
  const dep = D.depois.filter((n) => xs.some((x) => x.exercicio === n));
  xs = [...xs.filter((x) => !dep.includes(x.exercicio)), ...dep.map((n) => xs.find((x) => x.exercicio === n))];
  return xs;
}
export const porNome = (n) => lista().find((x) => x.exercicio === n);
export const completo = (x) => x.feitas.length >= x.series_previstas;
/* "Agora": the exercise of the last set while it is unfinished, else the first unfinished in order */
export const atual = () => {
  const xs = lista();
  const ult = D.ultimoEx && xs.find((x) => x.exercicio === D.ultimoEx);
  return (ult && !completo(ult) ? ult : xs.find((x) => !completo(x))) || null;
};
export const proximoDepois = (n) => {
  const xs = lista();
  const i = xs.findIndex((x) => x.exercicio === n);
  return xs.slice(i + 1).find((x) => !completo(x)) || xs.find((x) => !completo(x) && x.exercicio !== n) || null;
};

/* what to do on the next set of an exercise: the server's suggestion, or the offline table */
export function proxSerie(x) {
  const f = x.feitas, ult = f[f.length - 1];
  let sug = null;
  if (ult && ult.pendente) {
    const l = E.sugLocal[x.exercicio];
    sug = l && l.n === f.length ? l.s : sugOffline(x, ult.carga_kg, ult.reps, ult.falha, f.length >= x.series_previstas);
  } else if (ult) sug = x.sugestao;
  const carga = sug && sug.carga ? sug.carga : (ult ? ult.carga_kg : x.carga);
  const alvo = sug ? sug.reps_alvo ?? x.reps_alvo : x.reps_alvo;
  return { n: f.length + 1, carga, alvo, sug, reps0: ult ? ult.reps : (alvo || 10) };
}

const NEUTRA = 'Sugestão quando o PC voltar.';
/* offline: read the tables the server sent with the plan, never recompute the rule. They hold the outcome at
   the plan's load only; at any other load (or without history) the app says it will answer when the PC is back */
function sugOffline(x, carga, reps, falha, ultima) {
  const neutra = { acao: 'manter', carga, reps_alvo: x.reps_alvo, texto: NEUTRA, neutra: true };
  if (!x.carga || carga !== x.carga) return neutra;
  if (!falha) return x.sem_falha || neutra;
  const t = (ultima ? x.tabela_ultima : x.tabela) || {};
  return t[String(Math.min(30, Math.max(1, Math.round(reps))))] || neutra;
}

/* ---------- routing ---------- */
export function rota() {
  const h = location.hash.replace(/^#\/?/, '');
  const [tela, ...args] = h.split('/');
  return { tela: tela || 'hoje', args: args.map((a) => decodeURIComponent(a)) };
}
const caminho = (...partes) => partes.map((p, i) => (i ? encodeURIComponent(p) : p)).join('/');
export function ir(c, { substituir = false, volta = false } = {}) {
  const n = (history.state && history.state.n) || 0;
  if (substituir) history.replaceState({ n }, '', `#/${c}`);
  else history.pushState({ n: n + 1 }, '', `#/${c}`);
  render(volta);
}
function voltar(padrao = 'hoje') {
  if (history.state && history.state.n > 0) history.back();
  else ir(padrao, { substituir: true, volta: true });
}
window.addEventListener('popstate', () => { fecharCamada(); render(true); });

const SEM_MIC = new Set(['chat', 'print', 'pcoff', 'fim', 'ocupada', 'hoje', 'maquinas', 'progresso', 'treinos', 'ficha']);
/* top-level screens carry the tab bar (the Claude tab stands in for the mic); pushed screens keep their own back */
const COM_ABAS = new Set(['hoje', 'fim', 'maquinas', 'progresso', 'treinos']);
const ABAS = [['hoje', 'Hoje'], ['treinos', 'Treinos'], ['maquinas', 'Máquinas'], ['progresso', 'Progresso'], ['claude', 'Claude']];
const abaAtiva = (tela) => (['maquinas', 'progresso', 'treinos'].includes(tela) ? tela : 'hoje');
function barraAbas(tela) {
  const ativa = abaAtiva(tela);
  return `<nav class="abas" aria-label="Navegação">${ABAS.map(([k, rot]) =>
    `<button data-a="aba" data-aba="${k}"${k === ativa ? ' aria-current="page"' : ''}>${T.ICONES[k]}<span>${rot}</span></button>`).join('')}</nav>`;
}
let roPe = null;
let ultimaTela = null;
export function render(volta = false) {
  if (roPe) { roPe.disconnect(); roPe = null; }
  document.querySelectorAll('.giro').forEach((g) => g.remove());  // a dial overlay never outlives its screen
  E.girando = false;
  let r = rota();
  if (r.tela === 'hoje' && D.fim) { history.replaceState(history.state, '', '#/fim'); r = rota(); }  // an ended workout stays ended
  if (r.tela !== 'chat') E.rejeitadaNoChat = null;  // the hand-off to Claude only holds while in the chat
  if (r.tela !== 'ficha' && E.ficha && E.ficha.salva) E.ficha = null;  // a saved ficha is done: back never reopens it
  const fn = T.telas[r.tela] || T.telas.hoje;
  const out = fn(M, ...r.args);
  const tela = $('#tela');
  document.body.appendChild($('#toast'));  // out of the old screen before it is replaced
  const chaveTela = location.hash;  // same route as the last render: an update, not a new screen
  const mesma = chaveTela === ultimaTela;
  ultimaTela = chaveTela;
  tela.innerHTML = `<section class="scr${mesma ? ' mesma' : ''} t-${r.tela}">${out.html}</section>`;
  const sec = tela.firstElementChild;
  // bottom actions live in a footer of their own: the content scrolls above it, never under it
  const cta = sec.querySelector(':scope > .cta'), cta2 = sec.querySelector(':scope > .cta2');
  const mic = !SEM_MIC.has(r.tela) && out.mic !== false;
  const abas = COM_ABAS.has(r.tela);
  if (cta || cta2 || mic || abas) {
    const pe = document.createElement('footer');
    pe.className = 'rodape';
    if (cta2 || mic) {
      const linha = document.createElement('div');
      linha.className = 'linha';
      linha.innerHTML = '<span class="lado"></span>';
      if (cta2) linha.appendChild(cta2); else linha.insertAdjacentHTML('beforeend', '<span class="meio"></span>');
      linha.insertAdjacentHTML('beforeend', mic
        ? `<button class="mic" data-a="microfone" aria-label="Falar com o Claude">${T.MIC}</button>` : '<span class="lado"></span>');
      pe.appendChild(linha);
    }
    if (cta) pe.appendChild(cta);
    if (abas) { pe.classList.add('com-abas'); if (cta) pe.classList.add('com-cta'); pe.insertAdjacentHTML('beforeend', barraAbas(r.tela)); }
    sec.appendChild(pe);
    // with the bar the footer floats over the content (the glass shows what scrolls under it): the content's bottom
    // padding follows the footer's height, so the last row still scrolls clear of the CTA and the capsule
    if (abas) { roPe = new ResizeObserver(() => sec.style.setProperty('--pe', `${pe.offsetHeight}px`)); roPe.observe(pe); }
    // the capsule shrinks while scrolling down and comes back when scrolling up or at the top
    const corpo = abas && sec.querySelector(':scope > .corpo'), cap = abas && pe.querySelector('.abas');
    if (corpo && cap) {
      // a direction counts only after a deliberate run (40 px down, 20 px up), so small wobbles never toggle it
      let ancora = corpo.scrollTop;
      corpo.addEventListener('scroll', () => {
        const y = corpo.scrollTop, min = cap.classList.contains('min');
        if (y < 40) { cap.classList.remove('min'); ancora = y; return; }
        if (min ? y > ancora : y < ancora) ancora = y;  // follow the run that keeps the current state
        if (!min && y - ancora > 40) { cap.classList.add('min'); ancora = y; }
        else if (min && ancora - y > 20) { cap.classList.remove('min'); ancora = y; }
      }, { passive: true });
    }
  }
  posicionarToast();
  out.montar && out.montar(sec);
  atualizarFaixa();
  tique();
}

/* ---------- overlays ---------- */
export function abrirFolha(html, montar) {
  fecharCamada();
  const c = $('#camada');
  c.innerHTML = `<div class="veu" data-a="fecharCamada"></div><div class="folha"><div class="gr"></div>${html}</div>`;
  montar && montar(c.querySelector('.folha'));
}
function fecharCamada() { $('#camada').innerHTML = ''; }

let toastT = null;
/* the toast lives in the screen's flow (top of the footer, above the chat bar, or at the bottom): the content
   shrinks above it and nothing is covered. The print viewer covers the screen, so there it floats. */
function posicionarToast() {
  const t = $('#toast'), sec = $('#tela > .scr');
  if (!sec || sec.querySelector('.prt')) { document.body.appendChild(t); return; }
  const pe = sec.querySelector(':scope > .rodape'), bar = sec.querySelector('.inbar');
  if (pe) pe.prepend(t); else if (bar) bar.before(t); else sec.appendChild(t);
}

export function toast(msg, acao) {
  const t = $('#toast');
  posicionarToast();
  clearTimeout(toastT);
  t.hidden = false;
  t.innerHTML = `<span>${T.esc(msg)}</span>${acao ? `<button data-a="${acao.a}">${acao.rotulo}</button>` : ''}`;
  if (!acao) toastT = setTimeout(() => { t.hidden = true; }, 3500);
}

/* ---------- sound (WebAudio; iOS has no vibration API) ---------- */
let audio = null, bipes = [];
function desbloquearAudio() {
  try {
    audio = audio || new (window.AudioContext || window.webkitAudioContext)();
    if (audio.state === 'suspended') audio.resume();
    const s = audio.createBufferSource();  // a silent buffer inside the tap unlocks iOS audio
    s.buffer = audio.createBuffer(1, 1, 22050);
    s.connect(audio.destination);
    s.start(0);
  } catch { /* no audio */ }
}
function agendarBipe(segundos) {
  cancelarBipe();
  if (!audio) return;
  const t0 = audio.currentTime + Math.max(0.05, segundos);
  for (const [dt, f] of [[0, 880], [0.28, 880], [0.56, 1320]]) {
    const o = audio.createOscillator(), g = audio.createGain();
    o.type = 'sine';
    o.frequency.value = f;
    g.gain.setValueAtTime(0.0001, t0 + dt);
    g.gain.exponentialRampToValueAtTime(0.4, t0 + dt + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, t0 + dt + 0.22);
    o.connect(g).connect(audio.destination);
    o.start(t0 + dt);
    o.stop(t0 + dt + 0.25);
    bipes.push(g);
  }
}
function cancelarBipe() { bipes.forEach((g) => { try { g.disconnect(); } catch { /* gone */ } }); bipes = []; }

/* ---------- rest ---------- */
const descansoDe = (ex) => LS.get(`descanso:${ex}`, DESCANSO_PADRAO);
function iniciarDescanso(ex, serie) {
  const total = descansoDe(ex);
  E.descanso = { inicio: Date.now(), fim: Date.now() + total * 1000, total, exercicio: ex, serie };
  LS.set('descanso', E.descanso);
  agendarBipe(total);
}
/* ending a rest by going to the next set: the time actually rested becomes that exercise's default
   (rounded to 15 s, 30 s-10 min), so it can go down as well as up */
function aprenderDescanso() {
  const d = E.descanso;
  if (!d || !d.inicio) return;
  const s = Math.round((Date.now() - d.inicio) / 15000) * 15;
  LS.set(`descanso:${d.exercicio}`, Math.min(600, Math.max(30, s)));
}
function pararDescanso() {
  E.descanso = null;
  LS.set('descanso', null);
  cancelarBipe();
}
export function restante() {
  return E.descanso ? Math.max(0, (E.descanso.fim - Date.now()) / 1000) : 0;
}

/* every 250 ms: clocks, ring, the rest pill and the undo countdown, without re-rendering */
function tique() {
  const d = E.descanso, r = restante(), tela = rota().tela;
  const txt = T.relogio(r);
  document.querySelectorAll('[data-rel]').forEach((el) => { el.textContent = txt; });
  document.querySelectorAll('[data-anel]').forEach((el) => {
    const L = +el.getAttribute('stroke-dasharray').split(' ')[0];
    el.setAttribute('stroke-dashoffset', d ? L * (1 - r / d.total) : L);
  });
  document.querySelectorAll('.rel, .anel').forEach((el) => el.classList.toggle('fim', !!d && r <= 0));
  const p = $('#pilula');
  const mostra = d && !['descanso', 'anel', 'chat', 'print', 'pcoff'].includes(tela);
  p.hidden = !mostra;
  if (mostra) {
    p.textContent = r > 0 ? `Descanso ${txt}` : 'Descanso terminou';
    p.classList.toggle('fim', r <= 0);
  }
  if (d && r <= 0 && Date.now() - d.fim > 90000) pararDescanso();  // a finished rest fades out after 90 s
  const u = E.desfazer;
  if (u) {
    const s = Math.ceil((u.ate - Date.now()) / 1000);
    const b = $('#toast [data-a="desfazer"]');
    if (s <= 0) {
      E.desfazer = null;
      if (b) $('#toast').hidden = true;
    } else if (b) b.textContent = `Desfazer · ${s}`;
  }
}
setInterval(tique, 250);

/* ---------- actions on the set ---------- */
async function registrar(nome, carga, reps, falha) {
  desbloquearAudio();
  const x = porNome(nome);
  if (!x || !E.plano) return;
  const corpo = { nome: E.plano.treino, data: hojeISO(), exercicio: nome,
    ordem: Math.max(0, ...x.feitas.map((f) => f.ordem || 0)) + 1, carga_kg: carga, reps, falha: falha ? 1 : 0,
    cliente_id: uuid() };
  if (x.substitui) corpo.substitui = x.substitui;
  if (!D.inicio) D.inicio = Date.now();
  D.fim = null;  // a new set reopens an ended workout
  D.ultimoEx = nome;
  salvarDia();
  let id = null;
  const item = { cliente_id: corpo.cliente_id, corpo, criado_em: new Date().toISOString() };
  const res = await enviarSerie(corpo);
  if (res.rejeitada) {  // kept in the rejected list on Hoje (fix it or hand it to Claude)
    await rejeitar(item, res.rejeitada);
    E.rejeitadas = await rejeitadasTodas();
    toast(`O PC não aceitou a série: ${res.rejeitada}. Veja em Hoje.`);
    render();
    return;
  }
  if (res.r) {
    id = res.r.id;
    if (res.r.plano) aplicarPlanoServidor(res.r.plano);
    else {  // the set is saved but the PC could not build the plan: reload it, and show the set meanwhile
      await carregarPlano();
      const y = porNome(nome);
      if (y && !y.feitas.some((f) => f.id === id)) y.feitas.push({ id, ordem: corpo.ordem, carga_kg: carga, reps, falha });
    }
  } else {
    await filaPor(item);
    E.fila = await filaTodos();
    atualizarFaixa();
    x.feitas.push({ id: null, cliente_id: corpo.cliente_id, ordem: corpo.ordem, carga_kg: carga, reps, falha, pendente: true });
    E.sugLocal[nome] = { n: x.feitas.length, s: sugOffline(x, carga, reps, falha, x.feitas.length >= x.series_previstas) };
    if (D.troca[x.substitui]) {  // the swap now lives in the queued set
      const i = E.plano.exercicios.findIndex((y) => y.exercicio === x.substitui);
      if (i >= 0) E.plano.exercicios[i] = x;
      delete D.troca[x.substitui];
      salvarDia();
    }
  }
  delete E.rascunho[nome];
  E.desfazer = { id, cliente_id: corpo.cliente_id, exercicio: nome, carga, reps, falha, ate: Date.now() + DESFAZER_MS };
  const y = porNome(nome);
  iniciarDescanso(nome, y ? y.feitas.length + 1 : 1);
  ir(y && completo(y) ? caminho('fimex', nome) : 'descanso');
  toast('Série registrada', { a: 'desfazer', rotulo: 'Desfazer · 10' });
}

async function desfazer() {
  const u = E.desfazer;
  if (!u) return;
  E.desfazer = null;
  $('#toast').hidden = true;
  if (u.id) {
    try {
      const r = await api('DELETE', `/api/serie/${u.id}`);
      aplicarPlanoServidor(r.plano);
    } catch (e) {
      toast(e instanceof Offline ? 'Sem conexão: não deu para desfazer agora' : e.message);
      return;
    }
  } else {
    await filaDel(u.cliente_id);
    E.fila = await filaTodos();
    const x = porNome(u.exercicio);
    if (x) x.feitas = x.feitas.filter((f) => f.cliente_id !== u.cliente_id);
    delete E.sugLocal[u.exercicio];
  }
  pararDescanso();
  E.rascunho[u.exercicio] = { carga: u.carga, reps: u.reps, falha: u.falha };
  ir(caminho('serie', u.exercicio), { substituir: true, volta: true });
}

async function salvarSerie(nome, f, carga, reps, falha) {
  if (f.pendente) {
    const it = E.fila.find((i) => i.cliente_id === f.cliente_id);
    if (it) {
      Object.assign(it.corpo, { carga_kg: carga, reps, falha: falha ? 1 : 0 });
      await filaPor(it);
      E.fila = await filaTodos();
    }
    Object.assign(f, { carga_kg: carga, reps, falha });
    delete E.sugLocal[nome];
  } else {
    try {
      const r = await api('PATCH', `/api/serie/${f.id}`, { carga_kg: carga, reps, falha: falha ? 1 : 0 });
      aplicarPlanoServidor(r.plano);
    } catch (e) {
      toast(e instanceof Offline ? 'Sem conexão: edite quando o PC voltar' : e.message);
      return;
    }
  }
  fecharCamada();
  render();
}

async function apagarSerie(nome, f) {
  if (f.pendente) {
    await filaDel(f.cliente_id);
    E.fila = await filaTodos();
    const x = porNome(nome);
    if (x) x.feitas = x.feitas.filter((g) => g !== f);
    delete E.sugLocal[nome];
  } else {
    try {
      const r = await api('DELETE', `/api/serie/${f.id}`);
      aplicarPlanoServidor(r.plano);
    } catch (e) {
      toast(e instanceof Offline ? 'Sem conexão: apague quando o PC voltar' : e.message);
      return;
    }
  }
  fecharCamada();
  render();
  toast('Série apagada');
}

/* ---------- data for the other screens ---------- */
export async function buscar(chave, caminhoApi) {
  if (E.cache[chave] && E.cache[chave].carregando) return;
  E.cache[chave] = { carregando: true, dados: E.cache[chave] && E.cache[chave].dados };
  try {
    E.cache[chave] = { dados: await api('GET', caminhoApi) };
    if (chave.startsWith('treino:')) guardarPlano(E.cache[chave].dados);  // a workout seen online stays usable offline
  } catch (e) {
    E.cache[chave] = { erro: e instanceof Offline ? 'Precisa do PC ligado.' : e.message, dados: E.cache[chave].dados };
  }
  const r = rota();
  if (T.chaveDa(r) === chave && !E.girando) render();
}

/* ---------- chat ---------- */
const NOMES = { serie: ['série', 'a'], treino: ['treino', 'o'], nota: ['nota', 'a'], tecnica: ['técnica', 'a'],
  exercicio: ['exercício', 'o'], refeicao: ['refeição', 'a'], peso: ['peso', 'o'], dose: ['dose', 'a'],
  sono: ['sono', 'o'], produto: ['produto', 'o'], estoque: ['estoque', 'o'], pulo: ['pulo', 'o'],
  avaliacao: ['avaliação', 'a'], exame: ['exame', 'o'], meta: ['meta', 'a'], atividade: ['atividade', 'a'],
  rotina: ['rotina', 'a'], protocolo: ['protocolo', 'o'], ficha: ['ficha', 'a'] };
export function descreverRegistro(cmd) {
  const m = /recomp\s+(add|edit|rm)\s+(\w+)/.exec(cmd || '');
  if (!m) return 'Banco atualizado';
  const [nome, g] = NOMES[m[2]] || [m[2], 'o'];
  const verbo = { add: 'registrad', edit: 'editad', rm: 'apagad' }[m[1]] + g;
  let extra = '';
  const j = /'(\{.*\})'/.exec(cmd);
  if (j) { try { const d = JSON.parse(j[1]); extra = d.exercicio || d.treino ? ` · ${d.exercicio || d.treino}` : ''; } catch { /* not JSON */ } }
  return `${nome[0].toUpperCase()}${nome.slice(1)} ${verbo}${extra}`;
}

async function enviarChat() {
  const campo = $('#msg');
  const texto = (campo && campo.value.trim()) || '';
  if (!texto || E.chatOcupado) return;
  if (E.pc === 'off') { toast('O chat precisa do PC ligado.'); return; }
  const anexos = E.anexos.filter((a) => a.caminho);
  if (E.anexos.some((a) => !a.caminho)) { toast('Aguarde a foto terminar de enviar.'); return; }
  E.chat.push({ de: 'eu', texto, fotos: anexos.map((a) => a.url), nfotos: anexos.length });
  const ai = { de: 'ai', texto: '', registros: [], carregando: true };
  E.chat.push(ai);
  E.anexos = [];
  E.chatOcupado = true;
  // a rejected set handed to Claude: marked as sent; removed once Claude records a set (add serie / importar)
  const rejeitada = E.rejeitadaNoChat || null;
  E.rejeitadaNoChat = null;
  if (rejeitada) {
    const it = E.rejeitadas.find((r) => r.cliente_id === rejeitada);
    if (it) { await tx('rejeitadas', 'readwrite', (st) => st.put({ ...it, enviada_claude: true })); E.rejeitadas = await rejeitadasTodas(); }
  }
  campo.value = '';
  campo.style.height = '';
  E.chatRascunho = '';
  T.atualizarAnexos(M);
  T.atualizarChat(M);
  try {
    const r = await fetch('/api/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mensagem: texto, anexos: anexos.map((a) => a.caminho) }) });
    if (!r.ok) {
      const d = await r.json().catch(() => ({}));
      throw new Error(d.erro || `erro ${r.status}`);
    }
    const leitor = r.body.getReader(), dec = new TextDecoder();
    let buf = '';
    for (;;) {
      const { value, done } = await leitor.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n\n')) >= 0) {
        const bloco = buf.slice(0, i);
        buf = buf.slice(i + 2);
        for (const linha of bloco.split('\n')) {
          if (!linha.startsWith('data: ')) continue;
          let ev;
          try { ev = JSON.parse(linha.slice(6)); } catch { continue; }
          if (ev.tipo === 'texto') ai.texto += (ai.texto ? '\n\n' : '') + ev.texto;
          else if (ev.tipo === 'registro') {
            ai.registros.push(descreverRegistro(ev.comando));
            if (/recomp\s+(add|edit)\s+ficha\b/.test(ev.comando || '')) ai.fichas = true;  // offer to review them
            if (/recomp\s+importar\b/.test(ev.comando || '')) ai.importou = true;  // may hold fichas: checked at the end
            if (rejeitada && /recomp\s+(add\s+serie|importar)\b/.test(ev.comando || '')) {  // the set itself was recorded
              await rejeitadaDel(rejeitada);
              E.rejeitadas = await rejeitadasTodas();
            }
          }
          else if (ev.tipo === 'ocupado') ai.erro = 'O Claude está respondendo outra mensagem. Tente de novo em instantes.';
          else if (ev.tipo === 'erro') ai.erro = `Não consegui responder: ${ev.erro}`;
          else if (ev.tipo === 'fim') {
            carregarPlano();
            if (ai.importou && !ai.fichas) {  // an import: offer the review when the workouts now have fichas
              api('GET', '/api/treinos').then((ts) => { if ((ts || []).some((t) => t.tem_ficha)) { ai.fichas = true; T.atualizarChat(M); } }).catch(() => {});
            }
          }
          T.atualizarChat(M);
        }
      }
    }
  } catch (e) {
    ai.erro = e instanceof TypeError ? 'Sem conexão com o PC.' : e.message;
  } finally {
    ai.carregando = false;
    E.chatOcupado = false;
    salvarChat();
    T.atualizarChat(M);
  }
}

async function enviarFoto(arquivo) {
  const a = { url: URL.createObjectURL(arquivo), nome: arquivo.name, caminho: null };
  E.anexos.push(a);
  T.atualizarAnexos(M);
  try {
    const r = await fetch('/api/upload', { method: 'POST', body: arquivo,
      headers: { 'Content-Type': arquivo.type || 'image/jpeg', 'X-Nome': encodeURIComponent(arquivo.name || 'foto.jpg') } });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.erro || `erro ${r.status}`);
    a.caminho = d.caminho;
  } catch (e) {
    E.anexos = E.anexos.filter((x) => x !== a);
    toast(e instanceof TypeError ? 'Sem conexão: a foto não foi enviada.' : e.message);
  }
  T.atualizarAnexos(M);
}

/* ---------- the action table (every [data-a] in the screens) ---------- */
const A = {
  voltar: () => voltar(),
  voltarTreinos: () => voltar('treinos'),  // the workout detail, even when the app reopened on it
  fecharCamada,
  irHoje: () => ir('hoje', { volta: true }),
  irSerie: (d) => ir(caminho('serie', d.ex)),
  continuar: () => { const x = atual(); if (x) ir(caminho('serie', x.exercicio)); else A.fimTreino(); },
  irDescanso: () => ir('descanso'),
  anel: () => ir('anel'),
  /* the one way a workout ends (Encerrar, Concluir treino, Fim do treino, last exercise): it stays ended for the day */
  fimTreino: () => {
    if (!D.fim && lista().some((x) => x.feitas.length)) { D.fim = Date.now(); salvarDia(); }
    pararDescanso();
    ir('fim', { substituir: true });
  },
  hist: (d) => ir(caminho('hist', d.ex)),
  ocupada: (d) => ir(caminho('ocupada', d.ex)),
  tecnica: (d) => window.abrirTecnica(d.ex),
  tecVista: (d) => ir(caminho('tec', d.ex, d.v)),
  editarTecnica: (d) => {
    E.chatRascunho = `Na ficha de técnica do ${d.ex}, quero corrigir: `;
    ir('chat');
    const campo = $('#msg');
    if (campo) campo.focus();
  },
  cadencia: async (d, el) => {
    if (el.classList.contains('on')) return;
    const c = E.cache[`ex:${d.ex}`], t = c && c.dados && c.dados.tecnica;
    if (!t) return;
    const antes = t.cadencia;
    t.cadencia = d.c;  // the animation follows at once; the PC keeps it per machine
    render();
    try {
      E.cache[`ex:${d.ex}`] = { dados: await api('PATCH', `/api/tecnica/${encodeURIComponent(d.ex)}${T.qTreino(M)}`, { cadencia: d.c }) };
    } catch (e) {
      t.cadencia = antes;
      toast(e instanceof Offline ? 'Sem conexão: a cadência não foi salva.' : e.message);
    }
    if (rota().tela === 'tec') render();
  },
  trocarTreino: () => ir('treinos', { substituir: true }),  // like the tab: the history holds pushes only
  abrirTreino: (d) => ir(caminho('treino', d.t)),
  voltarHoje: () => ir('hoje', { substituir: true, volta: true }),  // from a pushed screen with no tab bar
  /* ---- the ficha form (E.ficha holds the draft until it is saved) ---- */
  // an unsaved draft of the same workout survives leaving the form; a saved one starts over
  fichaNova: () => { if (!E.ficha || E.ficha.de !== '' || E.ficha.salva) E.ficha = null; ir('ficha'); },
  fichaEditar: (d) => {
    if (!E.ficha || E.ficha.de !== d.t || E.ficha.salva) { E.ficha = null; delete E.cache[`ficha:${d.t}`]; }
    ir(caminho('ficha', d.t));
  },
  fichaFoto: () => {
    // the chat, with the request written and the photo picker open in the same tap (iOS needs the gesture)
    E.chatRascunho = 'Esta é a minha ficha de treino: cadastre as máquinas que faltam e uma ficha por treino.';
    ir('chat');
    const a = $('#arquivo');
    if (a) a.click();
  },
  fichaAdd: () => T.folhaExercicio(M),
  fichaNovoEx: () => { E.novoGrupo = null; T.folhaExercicio(M, true); },
  fichaGrupo: (d, el) => {
    E.novoGrupo = d.g;
    el.parentElement.querySelectorAll('.chip').forEach((c) => c.classList.toggle('on', c === el));
  },
  fichaCriarEx: async () => {
    const nome = ($('#nx-nome') && $('#nx-nome').value.trim()) || '';
    const passo = (($('#nx-passo') && $('#nx-passo').value.trim()) || '').replace(',', '.');
    if (!nome) { toast('Dê um nome ao exercício.'); return; }
    if (!E.novoGrupo) { toast('Escolha o grupo muscular.'); return; }
    try {
      await api('POST', '/api/exercicio', { nome, grupo: E.novoGrupo, ...(passo ? { passo_kg: passo } : {}) });
    } catch (e) { toast(e instanceof Offline ? 'Precisa do PC ligado.' : e.message); return; }
    delete E.cache.maquinas;
    A.fichaEscolher({ ex: nome, g: E.novoGrupo });
  },
  fichaEscolher: (d) => {
    fecharCamada();
    if (!E.ficha) return;
    E.ficha.exercicios.push({ exercicio: d.ex, grupo: d.g, series: 3, carga_kg: null });
    render();
  },
  fichaSeries: (d) => {
    const x = E.ficha && E.ficha.exercicios[+d.i];
    if (!x) return;
    x.series = Math.min(10, Math.max(1, (x.series || 3) + +d.d));
    render();
  },
  fichaMover: (d) => {
    const xs = E.ficha && E.ficha.exercicios, i = +d.i, j = i + +d.d;
    if (!xs || j < 0 || j >= xs.length) return;
    [xs[i], xs[j]] = [xs[j], xs[i]];
    render();
  },
  fichaRemover: (d) => { if (E.ficha) { E.ficha.exercicios.splice(+d.i, 1); render(); } },
  fichaSalvar: async (d, el) => {
    const f = E.ficha;
    if (!f || el.disabled) return;
    const treino = (f.treino || '').trim();
    if (!treino || !f.exercicios.length) return;
    el.disabled = true;
    try {
      await api('POST', `/api/ficha/${encodeURIComponent(treino)}`, { novo: f.de === '',  // a new workout never overwrites one
        exercicios: f.exercicios.map(({ exercicio, series, carga_kg }) => ({ exercicio, series, carga_kg })) });
    } catch (e) {
      el.disabled = false;
      toast(e instanceof Offline ? 'Precisa do PC ligado para salvar a ficha.' : e.message);
      return;
    }
    f.treino = treino.split(/\s+/).join(' ');
    f.salva = true;
    for (const k of Object.keys(E.cache)) if (k !== 'maquinas') delete E.cache[k];  // plans and lists changed
    LS.set('preCarregado', null);  // save every workout's plan again
    await carregarPlano();
    render();
  },
  /* tabs replace the route, so a pushed screen's back returns to the tab it left */
  aba: (d) => {
    if (d.aba === 'claude') return A.microfone();  // the keyboard (and its dictation key) opens in the same tap
    const tela = rota().tela;
    if (d.aba === abaAtiva(tela) && !(tela === 'fim' && !D.fim)) return;  // the active tab does nothing; Hoje on an ended day is the summary
    ir(d.aba, { substituir: true });
  },
  escolherTreino: async (d) => {
    fecharCamada();
    // already the day's open workout: go there, keeping the swaps and the reorder (an ended one reopens below)
    if (!D.fim && D.treino === d.t && E.plano && E.plano.treino === d.t) return ir('hoje', { substituir: true, volta: true });
    if (E.pc === 'off' && !planosSalvos()[d.t]) { toast('Sem plano salvo deste treino neste iPhone.'); return; }
    D.treino = d.t;  // an explicit choice fixes today's workout
    D.troca = {};
    D.depois = [];
    D.fim = null;  // choosing a workout (the same one too) starts logging again
    salvarDia();
    await carregarPlano();
    if (rota().tela !== 'hoje') ir('hoje', { substituir: true, volta: true }); else render();  // a choice from the summary or another tab lands on that workout
  },
  falha: (d, el) => {
    el.classList.toggle('on');
    const n = rota().args[0];
    E.rascunho[n] = { ...(E.rascunho[n] || {}), falha: !el.classList.contains('on') };
  },
  registrar: (d, el) => {
    if (el.disabled) return;
    el.disabled = true;
    const n = rota().args[0], r = E.rascunho[n] || {};
    registrar(n, r.carga, r.reps, r.falha !== false).finally(() => { el.disabled = false; });
  },
  serieFeita: (d) => T.folhaSerie(M, rota().args[0], +d.i),
  salvarSerie: (d, el) => {
    const f = el.closest('.folha');
    const x = porNome(d.ex), s = x && x.feitas[+d.i];
    if (!s) return;
    const carga = parseFloat(f.querySelector('[name=carga]').value.replace(',', '.'));
    const reps = parseInt(f.querySelector('[name=reps]').value, 10);
    if (!(carga >= 0) || !(reps >= 1)) { toast('Confira carga e reps.'); return; }
    salvarSerie(d.ex, s, carga, reps, !f.querySelector('.sw').classList.contains('on'));
  },
  apagarSerie: (d) => { const x = porNome(d.ex), s = x && x.feitas[+d.i]; if (s) apagarSerie(d.ex, s); },
  desfazer,
  swFolha: (d, el) => el.querySelector('.sw').classList.toggle('on'),
  mais30: () => {
    if (!E.descanso) return;
    E.descanso.total += 30;  // this rest only; the default learns from the rest actually taken
    E.descanso.fim = Math.max(E.descanso.fim, Date.now()) + 30000;
    LS.set('descanso', E.descanso);
    agendarBipe(restante());
    tique();
  },
  pularDescanso: () => {
    const d = E.descanso;
    aprenderDescanso();
    pararDescanso();
    const x = d && porNome(d.exercicio);
    if (x && !completo(x)) ir(caminho('serie', x.exercicio), { substituir: true });
    else A.continuar();
  },
  proximaSerie: () => {
    const d = E.descanso, x = d && porNome(d.exercicio);
    aprenderDescanso();
    pararDescanso();
    if (x && !completo(x)) ir(caminho('serie', x.exercicio), { substituir: true });
    else A.continuar();
  },
  proximoEx: (d) => {
    const y = proximoDepois(d.ex);
    if (y) ir(caminho('serie', y.exercicio), { substituir: true });
    else A.fimTreino();
  },
  print: (d) => { E.printSel = JSON.parse(d.s); ir(caminho('print', d.anexo)); },
  grupo: (d) => { E.grupoAberto = E.grupoAberto === d.g ? null : d.g; render(); },
  trocar: async (d) => {
    const orig = d.orig;
    try {
      const sub = await api('POST', '/api/treino/trocar', { treino: E.plano.treino, original: orig, substituta: d.ex });
      D.troca[orig] = sub;
      salvarDia();
      ir(caminho('serie', sub.exercicio), { substituir: true });
    } catch (e) { toast(e instanceof Offline ? 'Trocar precisa do PC ligado.' : e.message); }
  },
  depois: (d) => {
    D.depois = [...D.depois.filter((n) => n !== d.ex), d.ex];
    salvarDia();
    ir('hoje', { substituir: true, volta: true });
  },
  pular: async (d) => {
    try {
      await api('POST', '/api/treino/pular', { treino: E.plano.treino, exercicio: d.ex });
      await carregarPlano();
      ir('hoje', { substituir: true, volta: true });
      toast(`${d.ex}: pulado hoje`);
    } catch (e) { toast(e instanceof Offline ? 'Pular precisa do PC ligado.' : e.message); }
  },
  chat: () => ir('chat'),
  microfone: () => {
    // iOS dictation lives on the keyboard: open the chat and focus the field inside this same tap
    if (rota().tela !== 'chat') ir('chat');
    const c = $('#msg');
    if (c) c.focus();
  },
  foto: () => $('#arquivo') && $('#arquivo').click(),
  enviar: () => enviarChat(),
  tirarAnexo: (d) => { E.anexos.splice(+d.i, 1); T.atualizarAnexos(M); },
  rejeitadas: () => T.folhaRejeitadas(M),
  reenviar: async (d) => {
    const it = E.rejeitadas.find((r) => r.cliente_id === d.id);
    if (!it) return;
    await filaPor({ cliente_id: it.cliente_id, corpo: it.corpo, criado_em: it.criado_em });
    await rejeitadaDel(it.cliente_id);
    E.fila = await filaTodos();
    E.rejeitadas = await rejeitadasTodas();
    fecharCamada();
    await descarregar();
    render();
  },
  descartar: async (d) => {
    await rejeitadaDel(d.id);
    E.rejeitadas = await rejeitadasTodas();
    fecharCamada();
    render();
    toast('Série descartada');
  },
  mandarClaude: (d) => {
    const it = E.rejeitadas.find((r) => r.cliente_id === d.id);
    if (!it) return;
    const c = it.corpo;
    E.rejeitadaNoChat = it.cliente_id;
    E.chatRascunho = `O PC não aceitou esta série (${it.erro}): ${c.exercicio}, ${String(c.carga_kg).replace('.', ',')} kg × ${c.reps}`
      + `${c.falha ? '' : ' (parei antes da falha)'}, treino ${c.nome} de ${c.data}. Pode registrar?`;
    fecharCamada();
    ir('chat');
    const campo = $('#msg');
    if (campo) campo.focus();
  },
  mesmoAssim: () => { E.aceitouOff = true; ir('hoje', { substituir: true }); },
  tentar: async () => { await ping(); if (E.pc === 'ok') await voltouPc(); else toast('O PC ainda não respondeu.'); },
};
document.addEventListener('click', (e) => {
  const el = e.target.closest('[data-a]');
  if (!el || !A[el.dataset.a]) return;
  A[el.dataset.a](el.dataset, el, e);
});

window.abrirTecnica = (ex) => ir(caminho('tec', ex));  // every ⓘ (set, history) and links from elsewhere

/* what the screens may read and call */
export const M = {
  E, get D() { return D; }, lista, porNome, completo, atual, proximoDepois, proxSerie, restante, buscar, rota,
  caminho, descansoDe, temPlano: (t) => !!planosSalvos()[t], planos: () => planosSalvos(), abrirFolha, fecharCamada, toast, enviarFoto, enviarChat, hojeISO,
  girando(b) { E.girando = b; },
};

/* ---------- start ---------- */
async function iniciar() {
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/app/sw.js', { scope: '/app/' }).catch(() => {});
  try { E.fila = await filaTodos(); E.rejeitadas = await rejeitadasTodas(); } catch { E.fila = []; }
  if (!history.state) history.replaceState({ n: 0 }, '', location.hash || '#/hoje');
  planoOffline();  // draw the saved plan at once; the PC's answer replaces it
  render();
  await ping();
  api('GET', '/api/config').then((c) => {  // the assessor's name (data/config.json); kept for offline use
    if (c && !c.__cache) { LS.set('config', c); E.avaliador = c.avaliador || null; }
  }).catch(() => {});
  await carregarPlano();
  if (E.pc === 'off' && !E.aceitouOff && rota().tela === 'hoje') ir('pcoff', { substituir: true });
  else if (E.pc === 'ok' && rota().tela === 'pcoff') ir('hoje', { substituir: true });
  else render();
  if (E.descanso) agendarBipe(restante());
  setInterval(ping, PING_MS);
  window.addEventListener('online', ping);
  window.addEventListener('resize', atualizarFaixa);  // the banner wraps differently: remeasure its height
  window.addEventListener('orientationchange', atualizarFaixa);
  window.addEventListener('offline', () => marcarPc(false));
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) return;
    ping();
    if (audio && audio.state === 'suspended') audio.resume();
  });
  // after a reload the audio context needs a gesture again: the first touch unlocks it and re-arms the beep
  document.addEventListener('pointerdown', () => { desbloquearAudio(); if (E.descanso) agendarBipe(restante()); },
    { once: true, capture: true });
}
iniciar();
