"""One-shot (repeatable) import of an Apple Health export: nightly sleep, workouts, daily activity.

Never overwrites what is already recorded (prints logged by Claude win); re-importing adds only what is missing.
"""
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timedelta

from recomp import dates, records

SRC = {"fonte": "apple_health", "confianca": "alta"}
NOTA = "importado da exportação do Apple Health"
WORKOUT_NAMES = {
    "FunctionalStrengthTraining": "Musculação", "TraditionalStrengthTraining": "Musculação",
    "Walking": "Caminhada", "Running": "Corrida", "Cycling": "Ciclismo", "Swimming": "Natação",
    "UnderwaterDiving": "Mergulho",
}
STRENGTH = {"FunctionalStrengthTraining", "TraditionalStrengthTraining"}


def _ts(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S %z").astimezone(dates.TZ)


def _night(end: datetime) -> str:
    """Noon-to-noon window: sleep ending before noon of day D (or after noon of D-1) belongs to D."""
    return ((end - timedelta(hours=12)).date() + timedelta(days=1)).isoformat()


def _union_minutes(spans) -> float:
    total, cur_s, cur_e = 0.0, None, None
    for s, e in sorted(spans):
        if cur_e is None or s > cur_e:
            if cur_e is not None:
                total += (cur_e - cur_s).total_seconds()
            cur_s, cur_e = s, e
        else:
            cur_e = max(cur_e, e)
    if cur_e is not None:
        total += (cur_e - cur_s).total_seconds()
    return total / 60


def _parse(path):
    sleep = defaultdict(lambda: defaultdict(list))  # night -> source -> [(start, end)]
    workouts, activity = [], []
    for _, el in ET.iterparse(path, events=("end",)):
        if el.tag == "Record":
            if el.get("type") == "HKCategoryTypeIdentifierSleepAnalysis" and "Asleep" in (el.get("value") or ""):
                s, e = _ts(el.get("startDate")), _ts(el.get("endDate"))
                sleep[_night(e)][el.get("sourceName") or ""].append((s, e))
            el.clear()
        elif el.tag == "Workout":
            kind = (el.get("workoutActivityType") or "").removeprefix("HKWorkoutActivityType")
            w = {"kind": kind, "start": _ts(el.get("startDate")),
                 "dur": float(el.get("duration") or 0) * (60 if el.get("durationUnit") == "hr" else 1)}
            for st in el.findall("WorkoutStatistics"):
                if st.get("type") == "HKQuantityTypeIdentifierHeartRate":
                    w["fc_media"], w["fc_max"] = float(st.get("average")), float(st.get("maximum"))
                elif st.get("type") == "HKQuantityTypeIdentifierActiveEnergyBurned":
                    w["kcal"] = float(st.get("sum"))
            workouts.append(w)
            el.clear()
        elif el.tag == "ActivitySummary":
            activity.append(dict(el.attrib))
            el.clear()
    return sleep, workouts, activity


def _import_sleep(conn, sleep) -> int:
    n = 0
    for night, by_src in sorted(sleep.items()):
        if night > dates.today() or conn.execute("SELECT 1 FROM sono WHERE data=?", (night,)).fetchone():
            continue
        watch = [sp for src, v in by_src.items() if "Watch" in src for sp in v]
        spans = watch or [sp for v in by_src.values() for sp in v]  # prefer the Watch; others only if it has nothing
        records.add(conn, "sono", {"data": night, "minutos": round(_union_minutes(spans)),
                                   "deitou": min(s for s, _ in spans).strftime("%H:%M"),
                                   "acordou": max(e for _, e in spans).strftime("%H:%M"), **SRC, "nota": NOTA})
        n += 1
    return n


def _import_workouts(conn, workouts) -> int:
    n = 0
    for w in workouts:
        data, inicio = w["start"].date().isoformat(), w["start"].strftime("%H:%M")
        vals = {"inicio": inicio, "duracao_min": round(w["dur"], 2),
                "fc_media": round(w["fc_media"]) if "fc_media" in w else None,
                "fc_max": round(w["fc_max"]) if "fc_max" in w else None,
                "kcal_ativas": round(w["kcal"]) if "kcal" in w else None}
        if conn.execute("SELECT 1 FROM treinos WHERE data=? AND inicio=?", (data, inicio)).fetchone():
            continue
        if w["kind"] in STRENGTH:  # the same session already logged from the gym app: enrich it
            # the day's session with sets (most sets first): an app-created workout may hold only skips
            gym = conn.execute("SELECT t.id FROM treinos t WHERE t.data=? AND t.duracao_min IS NULL"
                               " AND t.fonte!='apple_health' ORDER BY (SELECT count(*) FROM series s"
                               " WHERE s.treino_id = t.id) DESC, t.id LIMIT 1", (data,)).fetchone()
            if gym:
                records.edit(conn, "treino", gym["id"], {k: v for k, v in vals.items() if v is not None})
                n += 1
                continue
        records.add(conn, "treino", {"data": data, "nome": WORKOUT_NAMES.get(w["kind"], w["kind"]),
                                     **{k: v for k, v in vals.items() if v is not None}, **SRC, "nota": NOTA})
        n += 1
    return n


def _import_activity(conn, activity) -> int:
    n = 0
    for a in activity:
        d = a.get("dateComponents")
        if not d or conn.execute("SELECT 1 FROM atividade WHERE data=?", (d,)).fetchone():
            continue
        records.add(conn, "atividade", {"data": d, "kcal_ativas": round(float(a.get("activeEnergyBurned") or 0)),
                                        "exercicio_min": a.get("appleExerciseTime"), "em_pe_h": a.get("appleStandHours"),
                                        **SRC, "nota": NOTA})
        n += 1
    return n


def importar(conn, path: str) -> dict:
    sleep, workouts, activity = _parse(path)
    return {"sono": _import_sleep(conn, sleep), "treinos": _import_workouts(conn, workouts),
            "atividade": _import_activity(conn, activity)}
