"""Fat / muscle estimator and projection (extended Kalman filter, stdlib).

Parametrized by the anthropometric assessments (skinfolds, four compartments):
weight = fat + muscle + bone + residual, with bone fixed and residual a fixed fraction of weight
(both read from the assessments). Muscle is the trained compartment; fat absorbs the energy balance.

"""
import math
from dataclasses import dataclass

from recomp import dates
from recomp.body import weighins
from recomp.food import day_totals, is_food_day
from recomp.targets import target_for

RHO_FM, RHO_LEAN = 9440.0, 1816.0   # kcal/kg (Hall); muscle and residual (water, organs) as lean tissue
OSSEO_PADRAO, RESIDUAL_PADRAO = None, 0.241   # Würch: male residual = 24,1% of weight
FORBES_C = 10.4         # kg (Forbes): lean share of a weight change grows as fat falls, dFFM/dFM = C / FM
K_FFM, K_FM = 22.0, 3.2  # kcal/day per kg of lean / fat tissue (Hall): expenditure follows body mass
SD_PESO = 0.7
# The assessment is the reference scale (same examiner, same method): it pins the state on its day
# and the model only fills the days between assessments.
SD_AVAL_PESO, SD_AVAL_GORD = 0.05, 0.05
SD_E_LOGGED = 150.0     # kcal/day, logging noise (bias is absorbed by T)
SD_E_UNKNOWN = 2500.0   # kcal/day iid ≈ an unknown *persistent* balance: ±1,4 kg of fat per month
SD_T_WALK = 15.0        # kcal/day per day
SD_G_WALK = 0.002       # kg/day per day: the muscle drift can change in weeks (medication, training block)
SD_MM_WALK = 0.05       # kg/day: muscle the drift does not explain, so a scale change is not all fat
HORIZONTE = 120         # days, at most; the projection stops 30 days after the last target
APOS_ALVO = 30
ALVOS = (15.0, 12.0)
JANELA_PRONTO, MIN_DIAS = 28, 14


# ---------- tiny linear algebra (4x4) ----------
def _mm(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(len(b))) for j in range(len(b[0]))] for i in range(len(a))]


def _t(a):
    return [list(r) for r in zip(*a)]


def _add(a, b):
    return [[a[i][j] + b[i][j] for j in range(len(a[0]))] for i in range(len(a))]


def _diag(v):
    return [[v[i] if i == j else 0.0 for j in range(len(v))] for i in range(len(v))]


def _inv(a):
    """Gauss–Jordan inverse with partial pivoting."""
    n = len(a)
    m = [list(r) + [1.0 if i == j else 0.0 for j in range(n)] for i, r in enumerate(a)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[piv] = m[piv], m[c]
        d = m[c][c]
        m[c] = [v / d for v in m[c]]
        for r in range(n):
            if r != c and m[r][c]:
                f = m[r][c]
                m[r] = [m[r][k] - f * m[c][k] for k in range(2 * n)]
    return [r[n:] for r in m]


# ---------- model ----------
@dataclass
class Comp:
    """Compartment constants from the assessments."""
    osseo: float          # kg, fixed
    residual: float       # fraction of body weight

    @property
    def c(self):  # weight = (fat + muscle + bone) / c
        return 1 - self.residual

    def peso(self, x):
        return (x[0] + x[1] + self.osseo) / self.c

    @property
    def h_peso(self):
        return [1 / self.c, 1 / self.c, 0, 0]


def _comp(avs) -> "Comp":
    with_bone = [a for a in avs if a["ossea_kg"] is not None]
    with_res = [a for a in avs if a["residual_kg"] is not None and a["peso_kg"]]
    if with_bone:
        osseo = with_bone[-1]["ossea_kg"]
    else:  # no bone estimate: back it out of the first assessment with the standard residual fraction
        a = avs[0]
        osseo = a["peso_kg"] * (1 - RESIDUAL_PADRAO) - a["gord_kg"] - (a["muscular_kg"] or 0.4 * a["peso_kg"])
    res = with_res[-1]["residual_kg"] / with_res[-1]["peso_kg"] if with_res else RESIDUAL_PADRAO
    return Comp(osseo, res)


def _f(x, intake, comp):
    """One day. Muscle moves by its own drift g plus the Forbes share of the energy balance; residual follows
    weight; expenditure follows the tissue gained or lost.

    Non-drift lean change ΔFFM = max(C/FM, k)·ΔFM (Forbes; the residual alone already gives k·ΔFM), so
    E = ρF·ΔFM + ρL·(ΔMM + ΔRes) gives ΔFM = (E − ρL·(1+k)·g) / (ρF + ρL·max(C/FM, k)), k = res/(1 − res).
    With plenty of fat the deficit costs no muscle; as fat falls, fat loss slows and lean takes a share."""
    fm, mm, t, g = x
    e = (intake - t) if intake is not None else 0.0
    k = comp.residual / comp.c
    ratio = max(FORBES_C / max(fm, 0.5), k)
    dfm = (e - RHO_LEAN * g * (1 + k)) / (RHO_FM + RHO_LEAN * ratio)
    dmm = g + (ratio - k) / (1 + k) * dfm
    dffm = dmm + k * (dfm + dmm)  # muscle + residual
    return [fm + dfm, mm + dmm, t + K_FFM * dffm + K_FM * dfm, g]


def _de_gain(x, intake, comp):
    """How one kcal of energy balance moves each state (noise input for the filter)."""
    base = intake if intake is not None else x[2]
    lo, hi = _f(x, base, comp), _f(x, base + 1.0, comp)
    return [hi[i] - lo[i] for i in range(4)]


def _jacobian(x, intake, comp):
    base, eps, cols = _f(x, intake, comp), [1e-4, 1e-4, 1e-2, 1e-6], []
    for i in range(4):
        xp = list(x)
        xp[i] += eps[i]
        fp = _f(xp, intake, comp)
        cols.append([(fp[k] - base[k]) / eps[i] for k in range(4)])
    return _t(cols)


def _predict(x, P, intake, comp, with_f=False):
    F = _jacobian(x, intake, comp)
    sd_e = SD_E_LOGGED if intake is not None else SD_E_UNKNOWN
    b = _de_gain(x, intake, comp)
    Q = _add([[b[i] * b[j] * sd_e ** 2 for j in range(4)] for i in range(4)],
             _diag([0.0, SD_MM_WALK ** 2, SD_T_WALK ** 2, SD_G_WALK ** 2]))
    xp, Pp = _f(x, intake, comp), _add(_mm(_mm(F, P), _t(F)), Q)
    return (xp, Pp, F) if with_f else (xp, Pp)


def _smooth(steps):
    """Rauch–Tung–Striebel pass: later assessments and weigh-ins also correct earlier days.

    steps: [(data, x_filtered, P_filtered, F, x_pred_next, P_pred_next)]; the last has F=None."""
    d, xs, Ps = steps[-1][0], steps[-1][1], steps[-1][2]
    out = [(d, xs, Ps)]
    for d, xf, Pf, F, xp, Pp in reversed(steps[:-1]):
        C = _mm(_mm(Pf, _t(F)), _inv(Pp))
        dx = [xs[i] - xp[i] for i in range(4)]
        xs = [xf[i] + sum(C[i][k] * dx[k] for k in range(4)) for i in range(4)]
        dP = [[Ps[i][j] - Pp[i][j] for j in range(4)] for i in range(4)]
        Ps = _add(Pf, _mm(_mm(C, dP), _t(C)))
        out.append((d, xs, Ps))
    return list(reversed(out))


def _update(x, P, h, z, sd):
    """Scalar observation z = h·x + noise(sd)."""
    ph = [sum(P[i][k] * h[k] for k in range(4)) for i in range(4)]
    s = sum(h[i] * ph[i] for i in range(4)) + sd ** 2
    k = [v / s for v in ph]
    r = z - sum(h[i] * x[i] for i in range(4))
    x = [x[i] + k[i] * r for i in range(4)]
    P = [[P[i][j] - k[i] * ph[j] for j in range(4)] for i in range(4)]
    return x, P


# ---------- data ----------
def _avaliacoes(conn):
    return [dict(r) for r in conn.execute(
        "SELECT data, peso_kg, gord_kg, magra_kg, muscular_kg, ossea_kg, residual_kg FROM avaliacoes"
        " WHERE gord_kg IS NOT NULL AND peso_kg IS NOT NULL ORDER BY data")]


def _active_mean(conn, ate):
    r = conn.execute("SELECT avg(kcal_ativas) FROM atividade WHERE data BETWEEN ? AND ? AND kcal_ativas > 0",
                     (dates.shift(ate, -30), ate)).fetchone()[0]
    return r if r is not None else 600.0


def _readiness(conn, hoje):
    days = dates.span(dates.shift(hoje, -(JANELA_PRONTO - 1)), hoje)
    pesos = len(weighins(conn, days[0], hoje))
    comida = sum(1 for d in days[:-1] if is_food_day(conn, d))
    return {"dias_comida": comida, "pesagens": pesos, "janela": JANELA_PRONTO, "minimo": MIN_DIAS,
            "pronto": comida >= MIN_DIAS and pesos >= MIN_DIAS}


def _lin(a, P):
    """Standard deviation of a·x."""
    return math.sqrt(max(sum(a[i] * a[j] * P[i][j] for i in range(4) for j in range(4)), 0.0))


def _row(d, x, P, comp):
    c = comp.c
    w = comp.peso(x)
    ffm = w - x[0]  # lean = muscle + bone + residual
    bf_grad = [(w - x[0] / c) / w ** 2, -(x[0] / c) / w ** 2, 0, 0]  # d(FM/W)
    return {"data": d, "fm": round(x[0], 2), "fm_sd": round(_lin([1, 0, 0, 0], P), 2),
            "mm": round(x[1], 2), "mm_sd": round(_lin([0, 1, 0, 0], P), 2),
            "ffm": round(ffm, 2), "ffm_sd": round(_lin([1 / c - 1, 1 / c, 0, 0], P), 2),
            "peso": round(w, 2), "peso_sd": round(_lin(comp.h_peso, P), 2),
            "bf_pct": round(100 * x[0] / w, 2), "bf_sd": round(100 * _lin(bf_grad, P), 2)}


def estimar(conn, hoje: str) -> dict | None:
    """Filter from the first assessment through this morning, then project HORIZONTE days at the target."""
    avs = [a for a in _avaliacoes(conn) if a["data"] <= hoje]
    if not avs:
        return None
    comp = _comp(avs)
    first = avs[0]
    fm0 = first["gord_kg"]
    mm0 = first["peso_kg"] * comp.c - fm0 - comp.osseo
    t0 = (370 + 21.6 * (first["peso_kg"] - fm0)) * 1.1 + _active_mean(conn, first["data"])
    x = [fm0, mm0, t0, 0.0]
    P = _diag([SD_AVAL_GORD ** 2, SD_AVAL_GORD ** 2, 400.0 ** 2, 0.01 ** 2])
    P[0][1] = P[1][0] = -0.9 * SD_AVAL_GORD ** 2  # muscle is weight minus fat: errors are opposite
    by_date = {a["data"]: a for a in avs}
    pesos = {r["data"]: r["kg"] for r in conn.execute("SELECT data, kg FROM pesos WHERE data BETWEEN ? AND ?",
                                                      (first["data"], hoje))}
    off = comp.osseo / comp.c

    steps = []
    for d in dates.span(first["data"], hoje):
        a = by_date.get(d)
        if a and d != first["data"]:
            x, P = _update(x, P, comp.h_peso, a["peso_kg"] - off, SD_AVAL_PESO)
            x, P = _update(x, P, [1, 0, 0, 0], a["gord_kg"], SD_AVAL_GORD)
        elif d in pesos and not a:
            x, P = _update(x, P, comp.h_peso, pesos[d] - off, SD_PESO)
        if d == hoje:
            steps.append((d, x, P, None, None, None))
            break
        intake = day_totals(conn, d)["kcal"] if is_food_day(conn, d) else None
        xp, Pp, F = _predict(x, P, intake, comp, with_f=True)
        steps.append((d, x, P, F, xp, Pp))
        x, P = xp, Pp
    serie = [_row(d, xs, Ps, comp) for d, xs, Ps in _smooth(steps)]

    estado = dict(serie[-1], tdee=round(x[2]), tdee_sd=round(math.sqrt(P[2][2])),
                  g_kg_mes=round(x[3] * 30, 2), g_sd=round(math.sqrt(P[3][3]) * 30, 2))
    meta = target_for(conn, hoje)
    kcal = None
    if meta and meta["kcal_min"]:
        kcal = (meta["kcal_min"] + (meta["kcal_max"] or meta["kcal_min"])) / 2
    futuro, alvos = [], []
    if kcal:
        xf, Pf = list(x), [list(r) for r in P]
        for i in range(1, HORIZONTE + 1):
            xf, Pf = _predict(xf, Pf, kcal, comp)
            futuro.append(_row(dates.shift(hoje, i), xf, Pf, comp))
        for alvo in ALVOS:
            hit = lambda key: next((f["data"] for f in futuro if key(f) <= alvo), None)
            alvos.append({"bf_pct": alvo, "data": hit(lambda f: f["bf_pct"]),
                          "cedo": hit(lambda f: f["bf_pct"] - 1.96 * f["bf_sd"]),
                          "tarde": hit(lambda f: f["bf_pct"] + 1.96 * f["bf_sd"])})
        # Holding the deficit past the goal is not a forecast: stop 30 days after the last target (late edge).
        last = alvos[-1]
        if last["data"]:
            fim = max(dates.shift(last["data"], APOS_ALVO), last["tarde"] or "")
            futuro = [f for f in futuro if f["data"] <= fim]
    return {"estado": estado, "serie": serie, "futuro": futuro, "alvos": alvos, "kcal_projecao": kcal,
            "parametros": {"osseo_kg": comp.osseo, "residual_frac": round(comp.residual, 4)},
            "leitura": _leitura(serie[-1], futuro[29] if len(futuro) >= 30 else None),
            "dados": _readiness(conn, hoje)}


def _leitura(agora, em30):
    if not em30:
        return {"nivel": "sem_dados", "texto": "Sem meta de kcal para projetar."}
    dfm, dmm = em30["fm"] - agora["fm"], em30["mm"] - agora["mm"]
    sfm = math.sqrt(max(em30["fm_sd"] ** 2 - agora["fm_sd"] ** 2, 0))
    smm = math.sqrt(max(em30["mm_sd"] ** 2 - agora["mm_sd"] ** 2, 0))
    txt = f"Em 30 dias na meta: gordura {dfm:+.1f} kg, músculo {dmm:+.1f} kg".replace(".", ",")
    if dfm + 1.96 * sfm >= 0:
        return {"nivel": "atencao", "texto": txt + " — perda de gordura ainda incerta."}
    if dmm - 1.96 * smm > 0:
        return {"nivel": "bom", "texto": txt + " — recomposição."}
    if dmm + 1.96 * smm < 0:
        return {"nivel": "atencao", "texto": txt + " — perdendo gordura e músculo."}
    return {"nivel": "bom", "texto": txt + " — perdendo gordura; músculo estável dentro da incerteza."}
