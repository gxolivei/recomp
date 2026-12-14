/* The app's screens (direction C · Noite). Each screen returns {html, montar?, cta?, mic?}; actions are
   [data-a] attributes handled in app.js. Layout and copy follow the approved mockup (completo.html, tab C). */
import { montarDial, fmt } from './dial.js';
import { renderTecnica } from './tecnica.js';

export const ICONES = {
  progresso: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 17l5-5 4 3 7-8"/><path d="M15 7h5v5"/></svg>',
  hoje: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M6.5 6.5v11M17.5 6.5v11M3.5 9v6M20.5 9v6M6.5 12h11"/></svg>',
  treinos: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="4" y="5" width="16" height="15" rx="3.5"/><path d="M4 10h16M9 3v4M15 3v4"/></svg>',
  maquinas: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="4" y="4" width="6.5" height="6.5" rx="2"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="2"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="2"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="2"/></svg>',
  claude: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M12 3.5l1.9 5.1 5.1 1.9-5.1 1.9L12 17.5l-1.9-5.1L5 10.5l5.1-1.9z"/><path d="M18.5 16l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z"/></svg>',
};
export const MIC = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg>';
const SETA = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V5M5 12l7-7 7 7"/></svg>';
const LUPA = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5 20 20"/></svg>';

/* ---------- helpers ---------- */
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const kg = (v) => (v == null ? '—' : Number.isFinite(+v) ? esc(fmt(+v)) : esc(v));
const n = (v) => (v == null ? '?' : esc(fmt(v)));
const ddmm = (iso) => (iso ? esc(`${String(iso).slice(8, 10)}/${String(iso).slice(5, 7)}`) : '');
const hhmm = (ms) => { const d = new Date(ms); return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`; };
export const relogio = (s) => { s = Math.ceil(s); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
const nav = (esq, dir = '') => `<div class="nav">${esq || '<span class="vz"></span>'}${dir || '<span class="vz"></span>'}</div>`;
const voltarBtn = (rotulo = 'Hoje', a = 'voltar') => `<button data-a="${a}"><span class="ch">‹</span>${esc(rotulo)}</button>`;
const carregando = (msg = 'Carregando…') => `<div class="vazio">${msg}</div>`;
const md = (t) => esc(t).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/`([^`]+)`/g, '$1').replace(/\n/g, '<br>');
/* ?treino=<workout of the plan>: a machine in two workouts has one next load per workout */
export const qTreino = (M) => (M.E.plano && M.E.plano.treino ? `?treino=${encodeURIComponent(M.E.plano.treino)}` : '');
/* a workout name ("Costas/bíceps/ombro" style) may break after each slash: it never runs off a narrow screen */
const nomeT = (t) => esc(t).replace(/\//g, '/<wbr>');
const ds = (o) => Object.entries(o).map(([k, v]) => ` data-${k}="${esc(v)}"`).join('');

/* "150 × 10 · 10 · 130 × 12": consecutive sets at the same load share it */
export function resumo(series) {
  const out = [];
  let ant;
  for (const s of series) {
    const r = s.reps != null ? n(s.reps) : esc(s.reps_texto || '?');
    if (s.carga_kg !== ant) { out.push(`${kg(s.carga_kg)} × ${r}`); ant = s.carga_kg; } else out.push(r);
  }
  return out.join(' · ');
}

/* "Mantenha 160 kg. 7 reps, dentro da faixa (6–10)." → ["Mantenha 160 kg", "7 reps, dentro da faixa (6–10)."] */
function partes(texto) {
  const m = /^(.*?)[.:]\s+(.+)$/.exec(texto || '');
  if (!m) return [(texto || '').replace(/\.$/, ''), ''];
  return [m[1], m[2][0].toUpperCase() + m[2].slice(1)];
}

/* the load at the top of the dial arc: a bit over today's load, on the machine's step */
function topoArco(x, carga) {
  const p = x.passo_kg || 2.5, base = Math.max(carga || 0, x.carga || 0);
  return Math.max(p * 8, Math.ceil((base * 1.6) / p) * p, 20);
}

function pilulas(x, prox, interativo) {
  const f = x.feitas.map((s, i) => {
    const cls = `${s.pendente ? 'pe ' : ''}${s.falha ? '' : 'nf'}`;
    const txt = `${kg(s.carga_kg)} × ${n(s.reps)}`;
    return interativo ? `<button class="num ${cls}" data-a="serieFeita" data-i="${i}">${txt}</button>` : `<span class="num ${cls}">${txt}</span>`;
  });
  const total = Math.max(x.series_previstas, prox.n);
  for (let i = prox.n; i <= total; i++) f.push(`<span class="${i === prox.n ? 'c' : 'f'}">${i}</span>`);
  return `<div class="pills">${f.join('')}</div>`;
}

function aguardando(x) {
  const p = x.feitas.filter((s) => s.pendente).length;
  return p ? `<div class="queue" style="text-align:center;margin-top:10px">${p} ${p === 1 ? 'série aguardando' : 'séries aguardando'} envio ao PC</div>` : '';
}

export function chaveDa(r) {
  if (r.tela === 'fimex' || r.tela === 'hist' || r.tela === 'tec') return `ex:${r.args[0]}`;
  if (r.tela === 'ocupada') return `alt:${r.args[0]}`;
  if (r.tela === 'maquinas') return 'maquinas';
  if (r.tela === 'progresso') return 'progresso';
  if (r.tela === 'treinos') return 'treinos';
  if (r.tela === 'ficha' && r.args[0]) return `ficha:${r.args[0]}`;
  if (r.tela === 'treino') return `treino:${r.args[0]}`;
  if (r.tela === 'fim') return 'fim';
  return null;
}

/* cached GET for a screen; fetched once per screen visit while missing */
function dados(M, chave, url) {
  const c = M.E.cache[chave];
  if (!c) { M.buscar(chave, url); return { carregando: true }; }
  return c;
}

/* ---------- 1 · Hoje ---------- */
function hoje(M) {
  const { E } = M;
  if (!E.plano) return { html: nav('') + carregando(E.pc === 'off' ? 'Sem conexão com o PC.' : 'Carregando o treino de hoje…'), cta: false };
  if (!E.plano.treino) {
    if (!(E.plano.treinos || []).length) return boasVindas();
    return { html: `${nav('')}<div class="vazio"><b>Sem treino na rotação</b>Conte ao Claude o que vai treinar hoje.</div>`, cta: false };
  }
  const xs = M.lista(), x = M.atual();
  const total = xs.reduce((a, y) => a + y.series_previstas, 0);
  const feitas = xs.reduce((a, y) => a + Math.min(y.feitas.length, y.series_previstas), 0);
  const algum = xs.some((y) => y.feitas.length);
  let agora = '';
  if (x) {
    const p = M.proxSerie(x);
    const extra = p.sug && p.sug.acao === 'subir' && x.feitas.length
      ? ` · <span class="up">subiu ${kg(p.carga - x.feitas[x.feitas.length - 1].carga_kg)} kg</span>` : '';
    const semCarga = !p.carga;
    agora = `<div class="agora" data-a="irSerie" data-ex="${esc(x.exercicio)}" role="button">
      <div class="k"><span>Agora</span><button data-a="ocupada" data-ex="${esc(x.exercicio)}">Ocupada?</button></div>
      <div class="n">${esc(x.exercicio)}</div>
      ${semCarga ? '<div class="g esc">Escolha a carga</div>' : `<div class="g num">${kg(p.carga)}<small>kg</small></div>`}
      <div class="i num">série ${esc(p.n)} de ${esc(x.series_previstas)}${p.alvo && !x.calibracao ? ` · alvo ${esc(p.alvo)}` : ''}${extra}</div>
      ${x.calibracao ? '<div class="sb2 acc">calibração · vá até a falha</div>' : semCarga ? '<div class="sb2">sem histórico · vá até a falha</div>' : ''}
      ${x.substitui ? `<div class="sb2">no lugar de ${esc(x.substitui)}</div>` : ''}
    </div>`;
  }
  const seguir = xs.filter((y) => y !== x && !M.completo(y));
  const feitos = xs.filter((y) => M.completo(y));
  const dots = (y) => `<span class="dots">${Array.from({ length: y.series_previstas }, (_, i) => `<i class="${i < y.feitas.length ? (y.feitas[i].pendente ? 'pe' : 'on') : ''}"></i>`).join('')}</span>`;
  const html = `${nav(algum ? '<button data-a="fimTreino">Encerrar</button>' : '')}
    <div class="corpo">
      <div class="hj-top">${E.planoDia
        ? `<div class="k num" style="color:var(--warn2)">Plano salvo de ${E.planoDia === '?' ? 'outro dia' : ddmm(E.planoDia)}${E.planoPrevisto ? ' · previsto para hoje' : ''} · ${feitas} de ${total}</div>`
        : `<div class="k num">Hoje · ${feitas} de ${total} séries</div>`}
        <button class="ttl" data-a="trocarTreino">${nomeT(E.plano.treino)}<span class="cv">⌄</span></button>
        ${E.confirmarTreino ? '<button class="rej" data-a="trocarTreino" style="margin:12px 0 0;width:100%"><b>Qual treino é hoje?</b><span>O PC não respondeu e este é o último plano salvo. Toque para escolher o treino.</span></button>' : ''}
        <div class="barra"><i style="width:${total ? (feitas / total) * 100 : 0}%"></i></div></div>
      ${E.rejeitadas.length ? `<button class="rej" data-a="rejeitadas"><b>${E.rejeitadas.length} ${E.rejeitadas.length === 1 ? 'série não aceita' : 'séries não aceitas'} pelo PC</b><span>Toque para tentar de novo, descartar ou mandar ao Claude</span></button>` : ''}
      ${agora}
      ${seguir.length ? `<div class="gh">A seguir</div><div class="grp">${seguir.map((y) => `<button class="row" data-a="irSerie" data-ex="${esc(y.exercicio)}">
        <div class="min"><div class="l">${esc(y.exercicio)}</div>${y.feitas.length ? dots(y) : `<div class="s">${esc(y.series_previstas)} séries${y.calibracao ? ' · calibração' : y.reps_alvo ? ` · alvo ${esc(y.reps_alvo)}` : ''}</div>`}</div>
        <div class="r"><b class="num">${y.carga ? kg(M.proxSerie(y).carga) : '—'}</b></div></button>`).join('')}</div>` : ''}
      ${feitos.length ? `<div class="gh">Feito</div><div class="grp">${feitos.map((y) => `<button class="row dim" data-a="irSerie" data-ex="${esc(y.exercicio)}">
        <div class="min"><div class="l">${esc(y.exercicio)}</div><div class="s num">${resumo(y.feitas)}</div></div><div class="r">${y.feitas.some((s) => s.pendente) ? '<span class="queue">aguardando</span>' : '<span class="acc">✓</span>'}</div></button>`).join('')}</div>` : ''}
    </div>
    ${x ? `<button class="cta" data-a="continuar">${feitas ? 'Continuar' : 'Começar'} · série ${M.proxSerie(x).n}</button>` : '<button class="cta" data-a="fimTreino">Concluir treino</button>'}`;
  return { html };
}

/* ---------- first use: no workout yet, so the app asks for the ficha ---------- */
function boasVindas() {
  return { html: `${nav('')}<div class="corpo"><div class="ttl">Bem-vindo</div>
    <div class="sub">Para montar o treino do dia, o app precisa da sua ficha: os treinos, os exercícios de cada um e quantas séries.</div>
    <div class="bv">
      <button class="bv-op" data-a="fichaFoto"><b>Fotografar minha ficha</b><span>O Claude lê a foto, cadastra as máquinas e monta as fichas. Você confere depois.</span></button>
      <button class="bv-op" data-a="fichaNova"><b>Montar à mão</b><span>Crie cada treino e escolha os exercícios. Funciona sem o Claude.</span></button>
    </div></div>`, cta: false };
}

/* ---------- Ficha (pushed): the workout template, edited in memory (E.ficha) and saved at once ---------- */
function ficha(M, nome) {
  const { E } = M;
  const novo = !nome;
  if (!novo && (!E.ficha || E.ficha.de !== nome)) {
    const c = dados(M, `ficha:${nome}`, `/api/ficha/${encodeURIComponent(nome)}`);
    if (!c.dados) return { html: `${nav(voltarBtn('Voltar'))}<div class="corpo"><div class="ttl">${nomeT(nome)}</div>${c.erro ? `<div class="box">${esc(c.erro)}</div>` : carregando()}</div>`, cta: false, mic: false };
    E.ficha = { de: nome, treino: nome, origem: c.dados.origem, exercicios: c.dados.exercicios.map((x) => ({ ...x })) };
  }
  if (novo && (!E.ficha || E.ficha.de !== '')) E.ficha = { de: '', treino: '', origem: 'nova', exercicios: [] };
  const f = E.ficha;
  if (f.salva) {
    return { html: `${nav(voltarBtn('Treinos', 'voltarTreinos'))}<div class="corpo"><div class="ttl">${nomeT(f.treino)}</div>
      <div class="box"><b>Ficha salva.</b> ${f.exercicios.length} ${f.exercicios.length === 1 ? 'exercício' : 'exercícios'}, ${f.exercicios.reduce((a, x) => a + (x.series || 3), 0)} séries.</div>
      <div class="cta2" style="margin-top:22px"><button data-a="fichaNova">Adicionar outro treino</button></div></div>
      <button class="cta" data-a="voltarHoje">Começar</button>`, mic: false };
  }
  const origem = f.origem === 'sessao' ? '<div class="sub">Começa igual à última sessão deste treino. Ao salvar, o plano passa a seguir esta ficha.</div>' : '';
  // two bands on one grid: name and the row tools (↑ ↓ ✕) on top, sets and starting load below
  const linhas = f.exercicios.map((x, i) => `<div class="row fx">
      <div class="fx-top"><div class="min"><div class="l">${esc(x.exercicio)}</div><div class="s">${esc(x.grupo || '')}</div></div>
        <div class="fx-ord"><button data-a="fichaMover" data-i="${i}" data-d="-1" aria-label="Subir"${i === 0 ? ' disabled' : ''}>↑</button><button data-a="fichaMover" data-i="${i}" data-d="1" aria-label="Descer"${i === f.exercicios.length - 1 ? ' disabled' : ''}>↓</button><button class="x" data-a="fichaRemover" data-i="${i}" aria-label="Remover">✕</button></div></div>
      <div class="fx-ctl"><span class="pm"><button data-a="fichaSeries" data-i="${i}" data-d="-1" aria-label="Menos uma série">−</button><b class="num">${n(x.series || 3)} ${(x.series || 3) === 1 ? 'série' : 'séries'}</b><button data-a="fichaSeries" data-i="${i}" data-d="1" aria-label="Mais uma série">+</button></span>
        <label class="kgin"><input inputmode="decimal" data-i="${i}" class="fx-kg num" placeholder="carga" value="${x.carga_kg != null ? esc(fmt(x.carga_kg)) : ''}"><span>kg</span></label></div></div>`).join('');
  const html = `${nav(voltarBtn('Voltar'))}<div class="corpo"><div class="ttl">${novo ? 'Novo treino' : nomeT(f.treino)}</div>${origem}
    ${novo ? `<label class="busca fx-nome"><input id="fx-nome" placeholder="Nome do treino, ex.: A · Peito e tríceps" value="${esc(f.treino)}" autocomplete="off"></label>` : ''}
    <div class="gh">Exercícios</div>${linhas ? `<div class="grp">${linhas}</div>` : '<div class="box">Nenhum exercício ainda.</div>'}
    <div class="cta2" style="margin-top:14px"><button data-a="fichaAdd">+ Adicionar exercício</button></div></div>
    <button class="cta" data-a="fichaSalvar"${f.exercicios.length && (f.treino || '').trim() ? '' : ' disabled'}>Salvar ficha</button>`;
  const montar = (raiz) => {
    raiz.querySelectorAll('.fx-kg').forEach((el) => el.addEventListener('input', () => {
      const v = el.value.trim().replace(',', '.');
      f.exercicios[+el.dataset.i].carga_kg = v === '' || !Number.isFinite(+v) ? null : +v;
    }));
    const nomeEl = raiz.querySelector('#fx-nome');
    if (nomeEl) nomeEl.addEventListener('input', () => {
      f.treino = nomeEl.value;
      const b = raiz.querySelector('.rodape .cta, .cta');
      if (b) b.disabled = !(f.exercicios.length && f.treino.trim());
    });
  };
  return { html, montar, mic: false };
}

/* the add-exercise sheet: search the catalog, or create a new machine */
export function folhaExercicio(M, novo = false) {
  const { E } = M;
  if (novo) {
    const grupos = (E.cache.grupos && E.cache.grupos.dados) || [];
    if (!grupos.length) {  // first time: fill the buttons in once the groups arrive, only if this sheet is still open
      M.buscar('grupos', '/api/grupos').then(() => {
        const nomeEl = document.querySelector('#camada #nx-nome');
        if (!nomeEl || !(E.cache.grupos && E.cache.grupos.dados)) return;
        const digitado = nomeEl.value;
        folhaExercicio(M, true);
        const novoEl = document.querySelector('#camada #nx-nome');
        if (novoEl) novoEl.value = digitado;
      });
    }
    M.abrirFolha(`<h3>Novo exercício</h3>
      <label class="busca"><input id="nx-nome" placeholder="Nome da máquina ou exercício" autocomplete="off"></label>
      <div class="gh" style="padding-left:4px">Grupo muscular</div>
      <div class="chips">${grupos.map((g) => `<button class="chip" data-a="fichaGrupo" data-g="${esc(g)}">${esc(g)}</button>`).join('') || carregando()}</div>
      <label class="busca"><input id="nx-passo" inputmode="decimal" placeholder="Passo de carga em kg (opcional)" autocomplete="off"></label>
      <div class="acoes"><button data-a="fecharCamada">Cancelar</button><button class="pri" data-a="fichaCriarEx">Criar</button></div>`,
    (folha) => folha.querySelector('#nx-nome').focus());
    return;
  }
  const c = E.cache.maquinas;
  if (!c || !c.dados) {  // the list fills in once the catalog arrives
    M.buscar('maquinas', '/api/maquinas').then(() => {
      const el = document.getElementById('fx-lista'), b = document.getElementById('fx-busca');
      if (el) el.innerHTML = lista(b ? b.value : '');
    });
  }
  const ja = new Set((E.ficha && E.ficha.exercicios || []).map((x) => x.exercicio));
  const lista = (q) => {
    const g = (E.cache.maquinas && E.cache.maquinas.dados) || [];
    const itens = g.flatMap((x) => x.exercicios.map((e) => ({ e, g: x.grupo })))
      .filter((x) => !ja.has(x.e) && (!q || x.e.toLowerCase().includes(q.toLowerCase())));
    return itens.length ? itens.map((x) => `<button class="row" data-a="fichaEscolher" data-ex="${esc(x.e)}" data-g="${esc(x.g)}"><div class="min"><div class="l">${esc(x.e)}</div><div class="s">${esc(x.g)}</div></div></button>`).join('')
      : `<div class="row"><div class="s">${g.length ? 'Nenhuma máquina com esse nome.' : 'Nenhuma máquina cadastrada ainda.'}</div></div>`;
  };
  M.abrirFolha(`<h3>Adicionar exercício</h3>
    <label class="busca">${LUPA}<input id="fx-busca" type="search" placeholder="Buscar máquina" autocomplete="off"></label>
    <div class="grp" id="fx-lista">${lista('')}</div>
    <div class="acoes"><button class="pri" data-a="fichaNovoEx">Novo exercício</button></div>`,
  (folha) => {
    const b = folha.querySelector('#fx-busca');
    b.addEventListener('input', () => { folha.querySelector('#fx-lista').innerHTML = lista(b.value); });
  });
}

/* ---------- Treinos (tab): every workout of the rotation, next first. Fresh from the PC (/api/treinos); with the
   PC off, rebuilt from the plans saved on the phone, so it may lag behind what was logged elsewhere ---------- */
const hojeEh = (M, nome) => {  // the workout the day is on: chosen, previsto offline, or today's fresh plan
  const { E } = M;
  return !!E.plano && nome === E.plano.treino && (!E.planoDia || M.D.treino === nome || E.planoPrevisto === nome);
};
function treinos(M) {
  const { E } = M;
  const topo = `${nav('')}<div class="corpo"><div class="ttl">Treinos</div>`;
  const c = E.pc === 'off' ? {} : dados(M, 'treinos', '/api/treinos');
  let lista = c.dados;
  if (!lista && E.plano) {
    const ps = M.planos();
    lista = (E.plano.treinos || []).map((t) => {
      const p = (ps[t] && ps[t].plano) || (t === E.plano.treino ? E.plano : null);
      if (!p) return { nome: t, semPlano: true, exercicios: [], series: 0 };
      const feito = p.data === M.hojeISO() && p.exercicios.some((x) => x.feitas && x.feitas.length);
      return { nome: t, ultima: p.ultima, feito_hoje: feito, exercicios: p.exercicios.map((x) => x.exercicio),
        series: p.exercicios.reduce((a, x) => a + (x.series_previstas || 0), 0) };
    });
  }
  if (!lista) return { html: `${topo}${c.erro ? `<div class="box">${esc(c.erro)}</div>` : carregando(E.pc === 'off' ? 'Sem conexão com o PC.' : 'Carregando os treinos…')}</div>`, cta: false };
  const semPlano = (t) => E.pc === 'off' && !M.temPlano(t.nome);
  const algumHoje = lista.some((t) => hojeEh(M, t.nome));  // one lime tag: "próximo" goes grey beside "hoje"
  const cards = lista.map((t, i) => {
    const tag = hojeEh(M, t.nome) ? '<span class="tag on">hoje</span>' : t.feito_hoje ? '<span class="tag">feito hoje</span>'
      : E.planoDia && t.nome === E.planoPrevisto ? '<span class="tag on">previsto</span>'
      : i === 0 && !E.planoDia ? `<span class="tag${algumHoje ? '' : ' on'}">próximo</span>` : t.ultima ? `<span class="tag">${ddmm(t.ultima)}</span>` : '';
    const xs = t.exercicios || [];
    const info = semPlano(t) || t.semPlano ? 'sem plano salvo neste iPhone'
      : `${xs.length} ${xs.length === 1 ? 'exercício' : 'exercícios'} · ${t.series} séries`;
    return `<button class="row tcard${semPlano(t) || t.semPlano ? ' dim' : ''}" data-a="abrirTreino" data-t="${esc(t.nome)}">
      <div class="min"><div class="tcard-h"><div class="l">${nomeT(t.nome)}</div>${tag}</div><div class="s">${info}</div>
        ${xs.length ? `<div class="s tcard-ex">${xs.map(esc).join(' · ')}</div>` : ''}</div><span class="cv">›</span></button>`;
  }).join('');
  return { html: `${topo}${lista.length ? `<div class="sub">${lista.length} treinos na rotação · o próximo primeiro</div>
    <div style="height:14px"></div><div class="grp">${cards}</div>` : '<div class="box">Nenhum treino ainda. Monte o primeiro abaixo, ou mande ao Claude uma foto da sua ficha.</div>'}
    <div class="cta2" style="margin-top:14px"><button data-a="fichaNova">+ Novo treino</button></div></div>`, cta: false };
}

/* ---------- Treino (pushed from Treinos): the workout's plan before switching to it ---------- */
function treino(M, nome) {
  const { E } = M;
  const salvo = M.planos()[nome];
  const c = E.pc === 'off' ? {} : dados(M, `treino:${nome}`, `/api/treino/hoje?treino=${encodeURIComponent(nome)}`);
  const p = c.dados || (salvo && salvo.plano) || null;
  const hojeT = hojeEh(M, nome);
  let corpo;
  if (!p) corpo = c.erro ? `<div class="box">${esc(c.erro)}</div>` : c.carregando ? carregando() : '<div class="box">Sem plano salvo deste treino neste iPhone.</div>';
  else {
    const series = p.exercicios.reduce((a, x) => a + (x.series_previstas || 0), 0);
    corpo = `<div class="sub">${p.exercicios.length} exercícios · ${series} séries${p.ultima ? ` · última vez ${ddmm(p.ultima)}` : ''}</div>
      <div style="height:14px"></div><div class="grp">${p.exercicios.map((x, i) => `<div class="row"><div class="min"><div class="l">${esc(x.exercicio)}</div>
        <div class="s">${i + 1}º · ${n(x.series_previstas)} séries${x.reps_alvo ? ` · ${n(x.reps_alvo)} reps` : ''}</div></div>
        <div class="r"><b class="num">${x.carga ? `${kg(x.carga)} kg` : '—'}</b></div></div>`).join('')}</div>`;
  }
  const cta = hojeT ? '<button class="cta" data-a="voltarHoje">Ir para hoje</button>'
    : p ? `<button class="cta" data-a="escolherTreino" data-t="${esc(nome)}">Treinar este hoje</button>` : '';
  return { html: `${nav(voltarBtn('Treinos', 'voltarTreinos'), E.pc === 'off' ? '' : `<button data-a="fichaEditar" data-t="${esc(nome)}">Editar ficha</button>`)}<div class="corpo"><div class="ttl">${nomeT(nome)}</div>${corpo}</div>${cta}` };
}

export function folhaRejeitadas(M) {
  const rs = M.E.rejeitadas;
  if (!rs.length) return;
  M.abrirFolha(`<h3>Não aceitas pelo PC</h3><div class="sub">Ficam guardadas aqui até você decidir</div>
    ${rs.map((r) => { const c = r.corpo; return `<div class="grp rj"><div class="row"><div class="min"><div class="l">${esc(c.exercicio)}</div>
      <div class="s num">${kg(c.carga_kg)} kg × ${n(c.reps)} · ${ddmm(c.data)} · ${nomeT(c.nome)}</div><div class="s queue">${esc(r.erro)}</div></div></div>
      ${r.enviada_claude ? '<div class="s" style="padding:0 16px 10px;color:var(--acc)">enviada ao Claude</div>' : ''}
      <div class="rj-acoes">${r.enviada_claude ? '' : `<button data-a="reenviar"${ds({ id: r.cliente_id })}>Tentar de novo</button>`}<button data-a="mandarClaude"${ds({ id: r.cliente_id })}>Mandar ao Claude</button><button class="x" data-a="descartar"${ds({ id: r.cliente_id })}>Descartar</button></div></div>`; }).join('')}`);
}

/* ---------- 2 · Série (with 3 · ajuste fino in dial.js and the keypad) ---------- */
function serie(M, nome) {
  const x = M.porNome(nome);
  if (!x) return { html: `${nav(voltarBtn())}<div class="vazio"><b>Fora do plano de hoje</b>${esc(nome || '')}</div>`, cta: false };
  const p = M.proxSerie(x);
  const r = M.E.rascunho[nome] || (M.E.rascunho[nome] = { carga: p.carga || 0, reps: p.reps0 || 10, falha: true });
  if (r.max == null) r.max = topoArco(x, r.carga);
  const extra = p.n > x.series_previstas;
  const linha = x.calibracao ? '<span class="acc">calibração · vá até a falha</span>'
    : !x.carga && !x.feitas.length ? 'escolha a carga · vá até a falha'
      : p.alvo ? `alvo ${esc(p.alvo)}` : 'até a falha';
  const html = `${nav(voltarBtn(), `<button data-a="hist" data-ex="${esc(nome)}">Histórico</button>`)}
    <div class="corpo">
      <div class="se-top"><div class="k">${extra ? `Série extra ${esc(p.n)}` : `Série ${esc(p.n)} de ${esc(x.series_previstas)}`} · ${linha}</div>
        <div class="n">${esc(nome)}<button class="info" data-a="tecnica" data-ex="${esc(nome)}" aria-label="Técnica">i</button></div>
        ${x.substitui ? `<div class="k" style="font-size:13px;margin-top:2px">no lugar de ${esc(x.substitui)}</div>` : ''}</div>
      <div class="dials"><div class="dial" id="dkg"></div><div class="dial" id="drp"></div></div>
      ${pilulas(x, p, true)}
      ${aguardando(x)}
      <button class="tgl" data-a="falha"><span>Parei antes da falha</span><span class="sw${r.falha === false ? ' on' : ''}"></span></button>
      <div class="links"><button data-a="ocupada" data-ex="${esc(nome)}">Máquina ocupada?</button></div>
    </div>
    <button class="cta" data-a="registrar">Registrar</button>`;
  const montar = (raiz) => {
    const dk = montarDial(raiz.querySelector('#dkg'), {
      valor: r.carga, min: 0, max: r.max, teto: 999, passo: x.passo_kg || 2.5, fino: true, unidade: 'KG', rotulo: 'carga',
      aoMudar: (v) => { r.carga = v; }, aoGirar: (b) => M.girando(b),
      aoTocar: () => teclado('carga', r.carga, true, x.passo_kg, (v) => dk.definir(v), x.carga),
    });
    const dr = montarDial(raiz.querySelector('#drp'), {
      valor: r.reps, min: 1, max: 30, teto: 100, passo: 1, unidade: 'REPS', rotulo: 'reps',
      aoMudar: (v) => { r.reps = v; }, aoGirar: (b) => M.girando(b),
      aoTocar: () => teclado('reps', r.reps, false, 1, (v) => dr.definir(v)),
    });
  };
  return { html, montar };
}

/* tap on a dial number: a full-screen field with the numeric keyboard (focused inside the tap, for iOS) */
function teclado(rotulo, valor, decimal, passo, aplicar, base = 0) {
  const c = document.getElementById('camada');
  c.innerHTML = `<div class="teclado"><div class="nav"><button data-a="fecharCamada">Cancelar</button><button id="tok"><b>OK</b></button></div>
    <div class="k">${rotulo === 'carga' ? 'Carga · digite' : 'Repetições · digite'}</div>
    <input id="tin" class="num" type="text" inputmode="${decimal ? 'decimal' : 'numeric'}" ${decimal ? '' : 'pattern="[0-9]*"'} autocomplete="off" value="${esc(fmt(valor))}">
    <div class="u">${rotulo === 'carga' ? 'kg' : 'reps'}</div><div class="d" id="tdica"></div></div>`;
  const inp = c.querySelector('#tin'), dica = c.querySelector('#tdica');
  inp.focus();
  inp.select();
  const ler = () => parseFloat(inp.value.replace(',', '.'));
  const atualizar = () => {
    const v = ler();
    const q = (v - base) / passo;  // machine steps counted from the planned load
    dica.textContent = decimal && v > 0 && passo && Math.abs(q - Math.round(q)) > 1e-6
      ? 'Fora do degrau da máquina (anilha extra)' : '';
  };
  inp.addEventListener('input', atualizar);
  const ok = () => {
    const v = ler();
    if (!(v >= (decimal ? 0 : 1))) { inp.focus(); return; }
    aplicar(decimal ? Math.round(v * 100) / 100 : Math.round(v));
    c.innerHTML = '';
  };
  c.querySelector('#tok').addEventListener('click', ok);
  inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') ok(); });
}

export function folhaSerie(M, nome, i) {
  const x = M.porNome(nome), s = x && x.feitas[i];
  if (!s) return;
  M.abrirFolha(`<h3>Série ${i + 1}</h3><div class="sub">${esc(nome)}${s.pendente ? ' · <span class="queue">aguardando envio</span>' : ''}</div>
    <div class="campos"><label>Carga (kg)<input name="carga" class="num" inputmode="decimal" value="${esc(fmt(s.carga_kg))}"></label>
      <label>Reps<input name="reps" class="num" inputmode="numeric" pattern="[0-9]*" value="${n(s.reps)}"></label></div>
    <button class="tgl" style="margin:18px 0 0;width:100%" data-a="swFolha"><span>Parei antes da falha</span><span class="sw${s.falha ? '' : ' on'}"></span></button>
    <div class="acoes"><button data-a="fecharCamada">Cancelar</button><button class="ok" data-a="salvarSerie"${ds({ ex: nome, i })}>Salvar</button></div>
    <button class="perigo" data-a="apagarSerie"${ds({ ex: nome, i })}>Apagar série</button>`);
}

/* ---------- 4 · Sugestão ao vivo + descanso ---------- */
function cartaoSug(x, p) {
  const ult = x.feitas[x.feitas.length - 1];
  let h, d;
  const neutra = !p.sug || !p.sug.texto || p.sug.neutra;
  if (!neutra) [h, d] = partes(p.sug.texto);
  else { h = ult ? `${fmt(ult.carga_kg)} × ${fmt(ult.reps)} ${ult.pendente ? 'guardada' : 'registrada'}` : 'Série registrada'; d = 'Sugestão quando o PC voltar.'; }
  return `<div class="sug"><div class="h${neutra ? ' neu' : p.sug.acao === 'reduzir' ? ' red' : ''}">${esc(h)}</div>${d ? `<div class="d">${esc(d)}</div>` : ''}
    ${ult && ult.pendente ? `<div class="o">aguardando envio ao PC${neutra ? '' : ' · sugestão do plano salvo'}</div>` : ''}</div>`;
}

function descanso(M) {
  const d = M.E.descanso, x = d && M.porNome(d.exercicio);
  if (!d || !x) {
    return { html: `${nav(voltarBtn())}<div class="vazio"><b>Sem descanso em curso</b>Registre uma série para começar.</div><button class="cta" data-a="continuar">Continuar</button>` };
  }
  const p = M.proxSerie(x), fim = M.completo(x);
  const html = `${nav(voltarBtn(), `<button data-a="hist" data-ex="${esc(x.exercicio)}">Histórico</button>`)}
    <div class="corpo">
      <button class="rel" data-a="anel" style="display:block;width:100%"><div class="k">Descanso · ${fim ? 'próximo exercício a seguir' : `série ${esc(p.n)} a seguir`}</div><div class="t num" data-rel>${relogio(M.restante())}</div></button>
      ${cartaoSug(x, p)}
      ${pilulas(x, p, true)}
      ${aguardando(x)}
    </div>
    <div class="cta2"><button data-a="mais30">+30 s</button><button data-a="pularDescanso">Pular descanso</button></div>
    <button class="cta" data-a="proximaSerie">${fim ? 'Próximo exercício' : `Série ${esc(p.n)}`}</button>`;
  return { html };
}

/* ---------- 5 · Descanso em tela cheia ---------- */
function anel(M) {
  const d = M.E.descanso, x = d && M.porNome(d.exercicio);
  if (!d || !x) return descanso(M);
  const p = M.proxSerie(x), L = 2 * Math.PI * 136;
  const html = `<div class="corpo">
      <button class="anel" data-a="voltar" aria-label="Voltar"><svg viewBox="0 0 290 290"><circle cx="145" cy="145" r="136" fill="none" stroke="#1c1c1e" stroke-width="12"/>
        <circle data-anel cx="145" cy="145" r="136" fill="none" stroke="#d4ff3a" stroke-width="12" stroke-linecap="round" stroke-dasharray="${L} ${L}" stroke-dashoffset="0"/></svg>
        <div class="in"><div class="t num" data-rel>${relogio(M.restante())}</div><small>descanso</small></div></button>
      <div class="anel-prox">${M.completo(x) ? 'Próximo exercício' : `Série ${esc(p.n)}`}${p.carga ? ` · <b class="num">${kg(p.carga)} kg</b>` : ''}</div>
    </div>
    <div class="cta2"><button data-a="mais30">+30 s</button></div>
    <button class="cta" data-a="pularDescanso">Pular</button>`;
  return { html, mic: false };
}

/* ---------- 6 · Fim do exercício ---------- */
const ACAO = {
  subir: (c) => `<span class="up">sobe para ${kg(c.carga)} kg</span>`,
  manter: (c) => `mantém ${kg(c.carga)}${c.reps_alvo ? `, busca ${esc(c.reps_alvo)}` : ''}`,
  reduzir: (c) => `<span class="dn">volta para ${kg(c.carga)}</span>`,
};

function fimex(M, nome) {
  const x = M.porNome(nome);
  const c = dados(M, `ex:${nome}`, `/api/exercicio/${encodeURIComponent(nome)}${qTreino(M)}`);
  const h = c.dados;
  const prox = x && M.proximoDepois(nome);
  let corpo = carregando();
  if (h) {
    const pr = h.proxima;
    const cen = (pr && pr.cenarios) || [];
    corpo = `${pr ? `<div class="prox"><div class="k">Próxima vez (${nomeT(M.E.plano.treino)})</div>
        <div class="g num"><span>${kg(pr.carga)} kg</span>${pr.reps_alvo ? ` × ${esc(pr.reps_alvo)}` : ''}</div>
        <div class="d">${esc(pr.motivo || '')}</div></div>` : ''}
      ${cen.length ? `<div class="gh">O que acontece se</div><div class="grp">${cen.map((s) => `<div class="row"><div class="l" style="font-size:16px">${esc(s.se)}</div><div class="r">${(ACAO[s.acao] || ACAO.manter)(s)}</div></div>`).join('')}</div>` : ''}
      <div class="kv"><div>Força est. (1RM)<b class="num">${h.e1rm ? esc(Math.round(h.e1rm)) : '—'}${h.e1rm_sd ? ` <small>±${esc(Math.round(h.e1rm_sd))}</small>` : ''}</b></div>
        <div>Tendência<b class="num ${h.tendencia_pct_sem > 0 ? 'up' : h.tendencia_pct_sem < 0 ? 'dn' : ''}">${h.tendencia_pct_sem == null ? '—' : `${h.tendencia_pct_sem > 0 ? '+' : ''}${esc(fmt(Math.round(h.tendencia_pct_sem * 10) / 10))}%`}${h.tendencia_pct_sem == null ? '' : ' <small>/sem</small>'}</b></div>
        <div>Recorde<b class="num">${h.recorde_carga ? kg(h.recorde_carga.carga) : '—'}</b></div></div>`;
  } else if (c.erro) corpo = `<div class="box">${esc(c.erro)} A próxima carga aparece quando o PC responder.</div>`;
  const html = `${nav(voltarBtn('Hoje', 'irHoje'), `<button data-a="hist" data-ex="${esc(nome)}">Histórico</button>`)}
    <div class="corpo">
      <div style="padding:8px var(--gx) 0"><div class="acc" style="font-weight:600">Feito</div><div class="ttl" style="padding:0">${esc(nome)}</div>
        ${x ? `<div class="sub num" style="padding:4px 0 0">${resumo(x.feitas)}</div>` : ''}</div>
      ${corpo}
    </div>
    ${prox ? `<button class="cta" data-a="proximoEx" data-ex="${esc(nome)}">Próximo: ${esc(prox.exercicio)}</button>` : '<button class="cta" data-a="fimTreino">Fim do treino</button>'}`;
  return { html };
}

/* ---------- 7 · Histórico da máquina ---------- */
function grafico(sessoes, prox, hojeISO) {
  const pts = sessoes.slice(0, 7).reverse().map((s) => ({
    v: Math.max(...s.series.map((x) => x.carga_kg || 0)), r: s.data === hojeISO ? 'hoje' : ddmm(s.data) }));
  if (prox && prox.carga) pts.push({ v: prox.carga, r: 'próx.', prox: true });
  if (!pts.length) return '';
  const W = 353, H = 160, px = 24;
  const vs = pts.map((p) => p.v), lo0 = Math.min(...vs), hi = Math.max(...vs), lo = lo0 - Math.max((hi - lo0) * 0.25, 5);
  const x = (i) => (pts.length === 1 ? W / 2 : px + (i * (W - 2 * px)) / (pts.length - 1));
  const y = (v) => 124 - ((v - lo) / ((hi - lo) || 1)) * 96;
  const reais = pts.filter((p) => !p.prox);
  const nr = reais.length;
  let svg = `<svg viewBox="0 0 ${W} ${H}"><line x1="0" y1="136" x2="${W}" y2="136" stroke="#2c2c2e"/>`;
  if (nr > 1) svg += `<polyline points="${reais.map((p, i) => `${x(i)},${y(p.v)}`).join(' ')}" fill="none" stroke="#fff" stroke-width="2" stroke-linejoin="round"/>`;
  if (pts.length > nr && nr) svg += `<line x1="${x(nr - 1)}" y1="${y(reais[nr - 1].v)}" x2="${x(nr)}" y2="${y(pts[nr].v)}" stroke="#8e8e93" stroke-width="2" stroke-dasharray="4 4"/>`;
  pts.forEach((p, i) => {
    svg += `<circle cx="${x(i)}" cy="${y(p.v)}" r="5" fill="${p.prox ? '#000' : '#d4ff3a'}" stroke="${p.prox ? '#8e8e93' : 'none'}" stroke-width="2"/>`
      + `<text x="${x(i)}" y="${y(p.v) - 12}" font-size="12" text-anchor="middle" fill="#8e8e93">${kg(p.v)}</text>`
      + `<text x="${x(i)}" y="154" font-size="11" text-anchor="middle" fill="#8e8e93">${p.r}</text>`;
  });
  return `<div class="grafico">${svg}</svg></div>`;
}

function grupoDe(M, nome) {
  const x = M.porNome(nome);
  if (x && x.grupo) return x.grupo;
  const m = M.E.cache.maquinas && M.E.cache.maquinas.dados;
  const g = m && m.find((g) => g.exercicios.includes(nome));
  return g ? g.grupo : '';
}

function hist(M, nome) {
  const c = dados(M, `ex:${nome}`, `/api/exercicio/${encodeURIComponent(nome)}${qTreino(M)}`);
  const h = c.dados;
  let corpo = carregando();
  if (h) {
    const ses = h.sessoes;
    corpo = `<div class="sub">${[grupoDe(M, nome), h.passo_kg ? `degrau ${kg(h.passo_kg)} kg` : '', `${ses.length} ${ses.length === 1 ? 'sessão' : 'sessões'}`].filter(Boolean).join(' · ')}</div>
      ${grafico(ses, h.proxima, M.hojeISO())}
      ${ses.length ? `<div class="gh">Sessões</div><div class="grp">${ses.map((s) => {
        const sel = JSON.stringify({ data: s.data, treino: s.treino, exercicio: nome, resumo: resumo(s.series) });
        const toque = s.anexo_id ? ` data-a="print" data-anexo="${esc(s.anexo_id)}" data-s="${esc(sel)}"` : '';
        return `<${s.anexo_id ? 'button' : 'div'} class="row"${toque}>
          ${s.anexo_id ? `<div class="shot"><img loading="lazy" src="/api/anexo/${esc(s.anexo_id)}" alt=""></div>` : '<div class="shot vz"></div>'}
          <div class="min"><div class="l num" style="font-size:16px">${resumo(s.series)}</div>
          <div class="s">${s.data === M.hojeISO() ? 'hoje' : ddmm(s.data)} · ${nomeT(s.treino)}${s.anexo_id ? ' · print' : ''}</div></div>
          ${s.anexo_id ? '<div class="r"><span class="cv">›</span></div>' : ''}</${s.anexo_id ? 'button' : 'div'}>`;
      }).join('')}</div>` : '<div class="box">Nenhuma sessão registrada ainda.</div>'}
      ${h.notas && h.notas.length ? `<div class="gh">Suas notas</div><div class="grp">${h.notas.map((t) => `<div class="row"><div class="nota">${esc(t.texto)}<small>${ddmm(t.data)}</small></div></div>`).join('')}</div>` : ''}`;
  } else if (c.erro) corpo = `<div class="box">${esc(c.erro)}</div>`;
  const html = `${nav(voltarBtn('Voltar'), `<button class="info" data-a="tecnica" data-ex="${esc(nome)}" aria-label="Técnica" style="color:var(--acc);border-color:var(--acc);height:30px;padding:0">i</button>`)}
    <div class="corpo"><div class="ttl s">${esc(nome)}</div>${corpo}</div>`;
  return { html, cta: false };
}

/* ---------- Ficha de técnica (T1–T4, drawn by tecnica.js): vista '' = movimento + passos, 'pes', 'notas' ---------- */
function tec(M, nome, vista = '') {
  const c = dados(M, `ex:${nome}`, `/api/exercicio/${encodeURIComponent(nome)}${qTreino(M)}`);
  const h = c.dados;
  const x = M.porNome(nome);
  const grupoDoDia = x && M.E.plano ? M.E.plano.treino : '';  // only today's workout suggests a position
  const titulo = vista === 'pes' ? ((h && h.tecnica && (h.tecnica.posicoes || [])[0] || {}).pegada ? 'Pegada' : 'Onde pôr os pés')
    : vista === 'notas' ? 'Suas notas' : nome;
  const sub = vista === 'pes' ? 'Toque numa posição' : vista === 'notas' ? 'Do que você contou no chat'
    : [grupoDe(M, nome), 'como executar'].filter(Boolean).join(' · ');
  const html = `${nav(voltarBtn(vista ? 'Técnica' : 'Voltar'), vista ? '' : `<button data-a="editarTecnica" data-ex="${esc(nome)}">Editar</button>`)}
    <div class="corpo"><div class="ttl s">${esc(titulo)}</div><div class="sub">${esc(sub)}</div>
      <div class="tc">${h ? '' : c.erro ? `<div class="box">${esc(c.erro)}</div>` : carregando()}</div></div>`;
  return { html, cta: false, montar: h ? (sec) => renderTecnica(sec.querySelector('.tc'), h.tecnica, h.notas, grupoDoDia,
    { vista: vista || 'movimento', exercicio: nome }) : null };
}

/* ---------- 8 · Print original (pinch to zoom) ---------- */
function print(M, anexo) {
  const s = M.E.printSel || {};
  const html = `<div class="prt">
      <div class="nav">${voltarBtn('Fechar')}<span>${s.data ? `${ddmm(s.data)} · ${nomeT(s.treino)}` : 'Print'}</span><a href="/api/anexo/${esc(anexo)}" target="_blank" rel="noopener" aria-label="Abrir original">↗</a></div>
      <div class="vista"><img src="/api/anexo/${esc(anexo)}" alt="Print do app da academia" draggable="false"><div class="msg" hidden>Não deu para abrir o arquivo.</div></div>
      <div class="leg">${s.resumo ? `Registrado deste print: <b>${esc(s.exercicio)} ${esc(s.resumo)}</b>` : 'Toque duas vezes ou use a pinça para ampliar.'}</div>
    </div>`;
  return { html, cta: false, mic: false, montar: (raiz) => zoom(raiz.querySelector('.vista')) };
}

function zoom(vista) {
  const img = vista.querySelector('img');
  let s = 1, tx = 0, ty = 0, ini = null, ultimoToque = 0;
  const pts = new Map();
  img.addEventListener('error', () => { img.hidden = true; vista.querySelector('.msg').hidden = false; });
  const limitar = () => {
    const vw = vista.clientWidth, vh = vista.clientHeight, iw = img.offsetWidth * s, ih = img.offsetHeight * s;
    tx = iw <= vw ? (vw - iw) / 2 : Math.min(0, Math.max(vw - iw, tx));
    ty = ih <= vh ? 0 : Math.min(0, Math.max(vh - ih, ty));
  };
  const aplicar = (anim) => {
    limitar();
    img.style.transition = anim ? 'transform .25s ease-out' : 'none';
    img.style.transform = `translate(${tx}px,${ty}px) scale(${s})`;
  };
  const foto = () => {
    const r = vista.getBoundingClientRect(), p = [...pts.values()];
    if (p.length >= 2) {
      const cx = (p[0].x + p[1].x) / 2 - r.left, cy = (p[0].y + p[1].y) / 2 - r.top;
      ini = { d: Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y), cx, cy, s, tx, ty };
    } else if (p.length === 1) ini = { x: p[0].x, y: p[0].y, tx, ty };
    else ini = null;
  };
  const zoomEm = (ns, cx, cy, base) => {
    const qx = (cx - base.tx) / base.s, qy = (cy - base.ty) / base.s;  // image point under the fingers
    s = Math.min(6, Math.max(1, ns));
    tx = cx - qx * s;
    ty = cy - qy * s;
  };
  vista.addEventListener('pointerdown', (e) => {
    try { vista.setPointerCapture(e.pointerId); } catch { /* ended pointer */ }
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    foto();
    const agora = Date.now();
    if (pts.size === 1 && agora - ultimoToque < 300) {  // double tap: 2.5x there, or back to fit
      const r = vista.getBoundingClientRect();
      if (s > 1) { s = 1; tx = 0; ty = 0; } else zoomEm(2.5, e.clientX - r.left, e.clientY - r.top, { s, tx, ty });
      aplicar(true);
      ultimoToque = 0;
    } else ultimoToque = agora;
  });
  vista.addEventListener('pointermove', (e) => {
    if (!pts.has(e.pointerId) || !ini) return;
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const p = [...pts.values()];
    if (p.length >= 2 && ini.d) {
      const r = vista.getBoundingClientRect();
      const cx = (p[0].x + p[1].x) / 2 - r.left, cy = (p[0].y + p[1].y) / 2 - r.top;
      zoomEm(ini.s * Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y) / ini.d, ini.cx, ini.cy, ini);
      tx += cx - ini.cx;
      ty += cy - ini.cy;
    } else if (p.length === 1 && ini.x != null) {
      tx = ini.tx + (p[0].x - ini.x);
      ty = ini.ty + (p[0].y - ini.y);
    }
    aplicar(false);
  });
  const fim = (e) => { pts.delete(e.pointerId); foto(); aplicar(true); };
  vista.addEventListener('pointerup', fim);
  vista.addEventListener('pointercancel', fim);
  if (img.complete) aplicar(false); else img.addEventListener('load', () => aplicar(false));
}

/* ---------- 9 · Chat ---------- */
function htmlMsgs(M) {
  const { E } = M;
  if (!E.chat.length) {
    return '<div class="chat-vazio">Fale ou escreva: uma série, uma dor, uma foto da máquina. O Claude no seu PC responde e grava pelo recomp.</div>';
  }
  return `<div class="msgs">${E.chat.map((m) => {
    if (m.de === 'eu') {
      const fotos = (m.fotos || []).map((u) => `<div class="foto img"><img src="${esc(u)}" alt=""></div>`).join('')
        || (m.nfotos ? `<div class="foto">${m.nfotos === 1 ? 'foto' : `${m.nfotos} fotos`}</div>` : '');
      return `${fotos}<div class="bu eu">${md(m.texto)}</div>`;
    }
    const corpo = m.texto ? md(m.texto) : m.carregando ? '<span class="digitando"><i></i><i></i><i></i></span>' : '';
    const erro = m.erro ? `${corpo ? '<br><br>' : ''}<span>${esc(m.erro)}</span>` : '';
    const regs = (m.registros || []).map((r) => `<div class="done"><i>✓</i> ${esc(r)}</div>`).join('');
    const conferir = m.fichas && !m.carregando ? '<div><button class="lnk" data-a="aba" data-aba="treinos">Conferir fichas ›</button></div>' : '';
    return `<div class="bu ai${m.erro && !m.texto ? ' err' : ''}">${corpo}${erro}${regs}${conferir}${m.carregando && m.texto ? '<div><span class="digitando"><i></i><i></i><i></i></span></div>' : ''}</div>`;
  }).join('')}</div>`;
}

export function atualizarChat(M) {
  const el = document.getElementById('msgs');
  if (!el) return;
  el.innerHTML = htmlMsgs(M);
  el.scrollTop = el.scrollHeight;
  botaoEnviar(M);
}

export function atualizarAnexos(M) {
  const el = document.getElementById('anexos');
  if (!el) return;
  el.hidden = !M.E.anexos.length;
  el.innerHTML = M.E.anexos.map((a, i) => `<div>${/\.pdf$/i.test(a.nome || '') ? 'PDF' : `<img src="${esc(a.url)}" alt="">`}${a.caminho ? '' : '<span style="position:absolute;inset:0;background:rgba(0,0,0,.5)"></span>'}<button data-a="tirarAnexo" data-i="${i}" aria-label="Remover">×</button></div>`).join('');
}

function botaoEnviar(M) {
  const b = document.getElementById('enviar'), campo = document.getElementById('msg');
  if (!b || !campo) return;
  const tem = !!campo.value.trim();
  b.dataset.a = tem ? 'enviar' : 'microfone';
  b.innerHTML = tem ? SETA : MIC;
  b.disabled = M.E.chatOcupado && tem;
}

function chat(M) {
  const off = M.E.pc === 'off';
  const html = `<div class="chat" style="display:flex;flex-direction:column;flex:1;min-height:0">
      ${nav(voltarBtn('Voltar'), '<span style="color:var(--sub);font-size:15px;padding-right:6px">Claude</span>')}
      <div class="corpo" id="msgs">${htmlMsgs(M)}</div>
      ${off ? '<div class="chat-off">O chat com o Claude volta quando o PC estiver ligado e o Tailscale ativo.</div>' : ''}
      <div class="anexos" id="anexos" hidden></div>
      <div class="inbar"><button class="c" data-a="foto" aria-label="Foto">＋</button>
        <input type="file" id="arquivo" accept="image/*,application/pdf" hidden>
        <textarea id="msg" rows="1" placeholder="Mensagem" enterkeyhint="send"></textarea>
        <button class="c p" id="enviar" data-a="microfone" aria-label="Enviar">${MIC}</button></div>
    </div>`;
  const montar = (raiz) => {
    const campo = raiz.querySelector('#msg'), lista = raiz.querySelector('#msgs');
    lista.scrollTop = lista.scrollHeight;
    campo.value = M.E.chatRascunho || '';
    campo.addEventListener('input', () => {
      M.E.chatRascunho = campo.value;
      campo.style.height = '';
      campo.style.height = `${Math.min(120, campo.scrollHeight)}px`;
      botaoEnviar(M);
    });
    campo.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); M.E.chatRascunho = ''; M.enviarChat(); }
    });
    raiz.querySelector('#arquivo').addEventListener('change', (e) => {
      for (const f of e.target.files) M.enviarFoto(f);
      e.target.value = '';
    });
    atualizarAnexos(M);
    botaoEnviar(M);
  };
  return { html, montar, mic: false, cta: false };
}

/* ---------- 10 · Máquinas ---------- */
const semAcento = (s) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
function listaMaquinas(M, grupos) {
  const q = semAcento((M.E.busca || '').trim());
  if (q) {
    const achadas = grupos.flatMap((g) => g.exercicios.filter((e) => semAcento(e).includes(q)).map((e) => [e, g.grupo]));
    if (!achadas.length) return '<div class="vazio">Nenhuma máquina com esse nome.</div>';
    return `<div class="grp">${achadas.map(([e, g]) => `<button class="row" data-a="hist" data-ex="${esc(e)}"><div class="min"><div class="l">${esc(e)}</div><div class="s">${esc(g)}</div></div><div class="r"><span class="cv">›</span></div></button>`).join('')}</div>`;
  }
  return `<div class="grp">${grupos.map((g) => {
    const aberto = M.E.grupoAberto === g.grupo;
    return `<button class="row${aberto ? ' aberto' : ''}" data-a="grupo" data-g="${esc(g.grupo)}"><div class="min"><div class="l">${esc(g.grupo)}</div>${aberto ? '' : `<div class="s sub-l">${g.exercicios.map(esc).join(' · ')}</div>`}</div><div class="r num">${g.exercicios.length} <span class="cv">›</span></div></button>${
      aberto ? g.exercicios.map((e) => `<button class="row filho" data-a="hist" data-ex="${esc(e)}"><div class="min"><div class="l" style="font-size:16px">${esc(e)}</div></div><div class="r"><span class="cv">›</span></div></button>`).join('') : ''}`;
  }).join('')}</div>`;
}

function maquinas(M) {
  const c = dados(M, 'maquinas', '/api/maquinas');
  const g = c.dados;
  const total = g ? g.reduce((a, x) => a + x.exercicios.length, 0) : 0;
  if (g && !total) {  // a new install: the machines come in with the first ficha
    return { html: `${nav('')}<div class="corpo"><div class="ttl">Máquinas</div>
      <div class="box">Nenhuma máquina cadastrada ainda. Elas entram quando você monta uma ficha, ou quando manda ao Claude uma foto da sua.</div>
      <div class="cta2" style="margin-top:14px"><button data-a="fichaNova">+ Montar uma ficha</button></div></div>`, cta: false };
  }
  const html = `${nav('')}
    <div class="corpo"><div class="ttl">Máquinas</div>${g ? `<div class="sub">${total} máquinas em ${g.length} grupos</div>` : ''}
      <label class="busca">${LUPA}<input id="busca" type="search" placeholder="Buscar máquina" value="${esc(M.E.busca || '')}" autocomplete="off"></label>
      <div style="height:14px"></div>
      <div id="lista">${g ? listaMaquinas(M, g) : c.erro ? `<div class="box">${esc(c.erro)}</div>` : carregando()}</div></div>`;
  const montar = (raiz) => {
    raiz.querySelector('#busca').addEventListener('input', (e) => {
      M.E.busca = e.target.value;
      if (g) raiz.querySelector('#lista').innerHTML = listaMaquinas(M, g);
    });
  };
  return { html, montar, cta: false };
}

/* ---------- 11 · Máquina ocupada ---------- */
function ocupada(M, nome) {
  const c = dados(M, `alt:${nome}`, `/api/alternativas/${encodeURIComponent(nome)}${qTreino(M)}`);
  const x = M.porNome(nome);
  const orig = (x && x.substitui) || nome;
  const grupo = (x && x.grupo) || grupoDe(M, nome);
  let alts = carregando();
  if (c.dados) {
    const noPlano = new Set(M.lista().map((y) => y.exercicio));
    const ordem = [...c.dados.filter((a) => !noPlano.has(a.exercicio)), ...c.dados.filter((a) => noPlano.has(a.exercicio))];
    alts = ordem.length ? `<div class="grp">${ordem.map((a) => `<button class="row" data-a="trocar"${ds({ ex: a.exercicio, orig })}>
        <div class="min"><div class="l">${esc(a.exercicio)}</div><div class="s num">${noPlano.has(a.exercicio) ? 'já está no treino de hoje' : a.ultima ? `última ${resumo(a.ultima.series)}` : 'sem histórico · escolha a carga'}</div></div>
        <div class="r"><b class="num">${a.carga ? kg(a.carga) : '—'}</b></div></button>`).join('')}</div>`
      : '<div class="box">Nenhuma outra máquina deste grupo no catálogo. Peça ao Claude para cadastrar uma.</div>';
  } else if (c.erro) alts = `<div class="box">${esc(c.erro)}</div>`;
  const html = `${nav(voltarBtn())}
    <div class="corpo"><div class="ttl s">Máquina ocupada?</div><div class="sub">${esc(nome)}: troque por outra do mesmo grupo, ou faça depois</div>
      <div class="gh">Mesmo grupo${grupo ? ` · ${esc(grupo)}` : ''}</div>${alts}
      <div class="gh">Ou</div><div class="grp"><button class="row" data-a="depois"${ds({ ex: nome })}><div class="l lnk">Fazer depois (vai para o fim)</div></button>
        <button class="row" data-a="pular"${ds({ ex: orig })}><div class="l lnk">Pular hoje</div></button></div>
      <div class="box" style="margin-top:22px;font-size:14px">A troca conta no volume${grupo ? ` de ${esc(grupo)}` : ' do grupo'}. A progressão de ${esc(orig)} não muda: volta no próximo ${nomeT(M.E.plano ? M.E.plano.treino : 'treino')}.</div>
    </div>`;
  return { html, cta: false };
}

/* ---------- 12 · Fim do treino ---------- */
/* one record: a load above every earlier one, or more reps than ever at a load used before */
function linhaRecorde(r, comData) {
  const valor = r.tipo === 'reps' ? `${kg(r.carga_kg)} kg × ${n(r.reps)}` : `${kg(r.carga_kg)} kg`;
  const antes = r.tipo === 'reps' ? `antes × ${n(r.anterior_reps)}` : `antes ${kg(r.anterior_kg)} kg`;
  return `<div class="row rec"><div class="min"><div class="l">${esc(r.exercicio)}</div>${comData ? `<div class="s">${ddmm(r.data)}</div>` : ''}</div>
    <div class="r"><b class="num acc">${valor}</b><div class="s num">${antes}</div></div></div>`;
}

/* body-fat curve: the assessments (measured) as a line, today's estimate apart, dashed, with its ± bar */
function curvaGordura(avs, est) {
  const pts = avs.map((a) => ({ t: Date.parse(a.data), v: a.gord_pct }));
  const e = est && est.bf_pct != null ? { t: Date.parse(est.data), v: est.bf_pct, sd: 1.96 * (est.bf_sd || 0) } : null;  // 95% band, as on the PC dashboard
  const todos = e ? [...pts, e] : pts;
  if (todos.length < 2) return '';
  const W = 340, H = 120, px = 14, py = 14;
  const t0 = Math.min(...todos.map((p) => p.t)), t1 = Math.max(...todos.map((p) => p.t));
  const lo = Math.min(...todos.map((p) => p.v - (p.sd || 0))), hi = Math.max(...todos.map((p) => p.v + (p.sd || 0)));
  const X = (t) => px + ((t - t0) / Math.max(1, t1 - t0)) * (W - 2 * px);
  const Y = (v) => py + ((hi - v) / Math.max(0.1, hi - lo)) * (H - 2 * py);
  const linha = pts.map((p) => `${X(p.t).toFixed(1)},${Y(p.v).toFixed(1)}`).join(' ');
  const ult = pts[pts.length - 1];
  return `<svg class="curva" viewBox="0 0 ${W} ${H}" role="img" aria-label="Gordura corporal por avaliação">
    <polyline points="${linha}" fill="none" stroke="var(--acc)" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>
    ${pts.map((p) => `<circle cx="${X(p.t).toFixed(1)}" cy="${Y(p.v).toFixed(1)}" r="4" fill="var(--acc)"/>`).join('')}
    ${e && ult ? `<line x1="${X(ult.t).toFixed(1)}" y1="${Y(ult.v).toFixed(1)}" x2="${X(e.t).toFixed(1)}" y2="${Y(e.v).toFixed(1)}" stroke="var(--sub)" stroke-width="1.5" stroke-dasharray="4 4"/>
      <line x1="${X(e.t).toFixed(1)}" y1="${Y(e.v + e.sd).toFixed(1)}" x2="${X(e.t).toFixed(1)}" y2="${Y(e.v - e.sd).toFixed(1)}" stroke="var(--sub)" stroke-width="1.5"/>
      <circle cx="${X(e.t).toFixed(1)}" cy="${Y(e.v).toFixed(1)}" r="4" fill="var(--bg)" stroke="var(--sub)" stroke-width="1.5"/>` : ''}
  </svg>`;
}

/* ---------- Progresso (tab): only what was won ---------- */
function progresso(M) {
  const c = dados(M, 'progresso', '/api/progresso'), p = c.dados;
  const topo = `${nav('')}<div class="corpo"><div class="ttl">Progresso</div>`;
  if (!p) return { html: `${topo}${c.erro ? `<div class="box">${esc(c.erro)}</div>` : carregando()}</div>`, cta: false };
  const pct = (v) => `${esc(fmt(Math.round(v * 10) / 10))}%`;
  const sinal = (v) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${esc(fmt(Math.abs(Math.round(v * 10) / 10)))}`;
  let html = topo;
  if (p.corpo) {
    const dg = p.corpo.ate.gord_kg - p.corpo.de.gord_kg, dm = p.corpo.ate.muscular_kg - p.corpo.de.muscular_kg;
    html += `<div class="sub">${ddmm(p.corpo.de.data)} → ${ddmm(p.corpo.ate.data)} · ${M.E.avaliador ? `avaliações do ${esc(M.E.avaliador)}` : 'avaliações'}</div>
      <div class="ganho"><div><b class="num${dg < 0 ? ' acc' : ''}">${sinal(dg)}<small> kg</small></b>de gordura</div>
        <div><b class="num${dm > 0 ? ' acc' : ''}">${sinal(dm)}<small> kg</small></b>de músculo</div></div>`;
  }
  const curva = curvaGordura(p.avaliacoes || [], p.estimativa);
  if (curva) {
    const e = p.estimativa;
    html += `<div class="gh">Gordura corporal</div><div class="box curva-box">${curva}
      <div class="legenda num">${(p.avaliacoes || []).length ? `${pct(p.avaliacoes[0].gord_pct)} → ${pct(p.avaliacoes[p.avaliacoes.length - 1].gord_pct)} medido` : ''}${e && e.bf_pct != null
        ? ` · hoje ~${pct(e.bf_pct)} ±${esc(fmt(Math.round(1.96 * e.bf_sd * 10) / 10))}${e.preliminar ? ' (estimativa preliminar)' : ' (estimativa)'}` : ''}</div></div>`;
  }
  html += `<div class="gh">Recordes · 30 dias</div>${p.recordes.length
    ? `<div class="grp">${p.recordes.map((r) => linhaRecorde(r, true)).join('')}</div>`
    : '<div class="box">Nenhum recorde nos últimos 30 dias.</div>'}`;
  const [atual, antes] = p.semana || [];
  if (atual) {
    const vs = (a, b, u = '') => (b == null ? '' : `<small> antes ${esc(fmt(b))}${u}</small>`);
    html += `<div class="gh">Semana</div><div class="kv"><div>Treinos<b class="num">${n(atual.treinos)}${vs(atual.treinos, antes && antes.treinos)}</b></div>
      <div>Volume<b class="num">${esc(fmt(atual.volume_t))} t${vs(atual.volume_t, antes && antes.volume_t, ' t')}</b></div></div>`;
  }
  if (p.forca && p.forca.subindo > 0) {
    html += `<div class="box"><b>${n(p.forca.subindo)} de ${n(p.forca.total)} exercícios</b> com a força subindo acima da margem de erro.</div>`;
  }
  return { html: `${html}</div>`, cta: false };
}

function fim(M) {
  const { E, D } = M;
  const tid = E.plano && E.plano.treino_id;
  const xs = M.lista();
  const sets = xs.flatMap((x) => x.feitas);
  // ended: the Hoje tab lands here for the rest of the day; the Treinos tab opens the workout picker, and a choice goes back to logging
  const html0 = (corpo) => `${nav('')}<div class="corpo">${corpo}</div>`;  // the tab bar's Hoje is the way back
  if (!sets.length) return { html: html0(`<div class="vazio"><b>Nenhuma série hoje</b>Registre a primeira série para começar.</div>`), cta: false, mic: false };
  const c = tid ? dados(M, 'fim', `/api/fim/${tid}`) : { erro: 'offline' };
  const f = c.dados;
  const hm = (t) => (!t ? null : esc(t.length === 5 ? t : String(t).slice(11, 16)));
  const aMin = (t) => +t.slice(0, 2) * 60 + +t.slice(3, 5);
  const inicio = f && f.inicio ? hm(f.inicio) : D.inicio ? hhmm(D.inicio) : null;
  const fimEm = D.fim || Date.now();
  const termino = f && f.fim ? hm(f.fim) : hhmm(fimEm);
  const min = f && f.inicio && f.fim ? aMin(hm(f.fim)) - aMin(hm(f.inicio))
    : D.inicio ? Math.max(1, Math.round((fimEm - D.inicio) / 60000)) : null;
  const volume = f ? f.volume_kg : sets.reduce((a, s) => a + (s.carga_kg || 0) * (s.reps || 0), 0);
  const vol = volume >= 1000 ? `${fmt(Math.round(volume / 100) / 10)} t` : `${Math.round(volume)} kg`;
  const SIMB = { subir: '<span class="up">↑</span>', manter: '<span class="muted">=</span>', reduzir: '<span class="dn">↓</span>' };
  let resto = '';
  if (f) {
    // achievements first: today's records, else how many exercises moved up; nothing when neither
    const conquista = f.recordes.length
      ? `<div class="gh">Recordes de hoje</div><div class="grp">${f.recordes.map((r) => linhaRecorde(r, false)).join('')}</div>`
      : f.progresso && f.progresso.n ? `<div class="box"><b>Progrediu em ${n(f.progresso.n)} de ${n(f.progresso.de)} exercícios</b></div>` : '';
    const STATUS = { baixo: 'abaixo da faixa', alto: 'acima da faixa', ok: 'na faixa' };
    const vs = f.volume_semana.map((v) => `${esc(v.grupo)} na semana: ${esc(fmt(v.series))} ${v.series < 2 ? 'série' : 'séries'}, ${STATUS[v.status] || ''} (${esc(v.faixa[0])}–${esc(v.faixa[1])}).`).join(' ');
    resto = `${conquista}${f.proximas.length ? `<div class="gh">Para a próxima vez</div><div class="grp">${f.proximas.map((p) => `<div class="row"><div class="l">${esc(p.exercicio)}</div><div class="r"><b class="num">${kg(p.carga)}</b> ${SIMB[p.acao] || ''}</div></div>`).join('')}</div>` : ''}
      <div class="box" style="font-size:14.5px">${vs} FC e kcal entram quando você importar o Apple Health.</div>`;
  } else if (c.carregando) resto = carregando();
  else resto = '<div class="box">As próximas cargas aparecem quando o PC responder.</div>';
  const corpo = `<div class="eye" style="margin-top:10px">Treino concluído${inicio ? ` · ${inicio}–${termino}` : ''}</div><div class="ttl">${nomeT(E.plano.treino)}</div>
    <div class="kv" style="margin-top:20px"><div>Séries<b class="num">${esc(f ? f.series : sets.length)}</b></div><div>Duração<b class="num">${min != null ? `${min} min` : '—'}</b></div><div>Volume<b class="num">${vol}</b></div></div>
    ${resto}`;
  return { html: html0(corpo), cta: false, mic: false };
}

/* ---------- 13 · PC desligado (opening with the PC off; the banner covers the rest) ---------- */
function pcoff(M) {
  const { E } = M;
  const p = E.plano;
  const em = E.planoSalvoEm ? new Date(E.planoSalvoEm) : null;
  const html = `<div class="corpo"><div class="pcoff"><div class="ic"></div><h2>PC desligado</h2>
      <p>O app não alcança o PC. Dá para registrar mesmo assim: as séries ficam no iPhone e sobem sozinhas quando ele voltar.</p></div>
      ${p && p.treino ? `<div class="gh">${E.planoDia ? `Último plano salvo (${E.planoDia === '?' ? 'outro dia' : ddmm(E.planoDia)})` : `Plano de hoje salvo${em ? ` · ${hhmm(em)}` : ''}`}</div>
        <div class="grp"><div class="row"><div class="l" style="font-weight:600">${nomeT(p.treino)}</div>${E.planoPrevisto ? '<div class="r">previsto para hoje</div>' : E.confirmarTreino ? '<div class="r">escolha o treino</div>' : ''}</div>${p.exercicios.map((x) => `<div class="row"><div class="min"><div class="l" style="font-size:16px">${esc(x.exercicio)}</div><div class="s">${esc(x.series_previstas)} séries</div></div><div class="r"><b class="num">${x.carga ? kg(x.carga) : '—'}</b></div></div>`).join('')}</div>
        <div class="box" style="font-size:13.5px">A sugestão de cada série continua: o plano salvo traz a tabela de decisão. O chat com o Claude volta quando o PC estiver ligado e o Tailscale ativo.</div>`
    : '<div class="box">Nenhum plano salvo neste iPhone ainda. Abra o app uma vez com o PC ligado.</div>'}
    </div>
    ${p && p.treino ? '<div class="cta2"><button data-a="tentar">Tentar de novo</button></div><button class="cta" data-a="mesmoAssim">Registrar mesmo assim</button>'
    : '<button class="cta" data-a="tentar">Tentar de novo</button>'}`;
  return { html, mic: false };
}

export const telas = { hoje, treinos, treino, ficha, serie, descanso, anel, fimex, hist, tec, print, chat, maquinas, progresso, ocupada, fim, pcoff };
