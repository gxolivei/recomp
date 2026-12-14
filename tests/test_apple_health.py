import tempfile
import unittest

from recomp import apple_health
from recomp.records import add, list_records
from tests.helpers import temp_conn

WATCH, ZEPP = "Apple Watch de Ana", "Zepp"


def sleep(src, ini, fim, stage="AsleepCore"):
    return (f'<Record type="HKCategoryTypeIdentifierSleepAnalysis" sourceName="{src}" startDate="{ini} -0300" '
            f'endDate="{fim} -0300" value="HKCategoryValueSleepAnalysis{stage}"/>')


XML = f"""<?xml version="1.0" encoding="UTF-8"?>
<HealthData locale="pt_BR">
 {sleep(WATCH, "2026-10-26 21:09:00", "2026-10-26 23:00:00")}
 {sleep(WATCH, "2026-10-26 23:00:00", "2026-10-26 23:20:00", "Awake")}
 {sleep(WATCH, "2026-10-26 23:20:00", "2026-10-27 04:00:00", "AsleepDeep")}
 {sleep(ZEPP, "2026-10-26 22:00:00", "2026-10-27 01:00:00")}
 {sleep(WATCH, "2026-10-25 22:00:00", "2026-10-26 05:00:00")}
 <Workout workoutActivityType="HKWorkoutActivityTypeFunctionalStrengthTraining" duration="46.85" durationUnit="min"
   sourceName="{WATCH}" startDate="2026-10-27 06:28:06 -0300" endDate="2026-10-27 07:14:57 -0300">
  <WorkoutStatistics type="HKQuantityTypeIdentifierActiveEnergyBurned" sum="178.875" unit="Cal"/>
  <WorkoutStatistics type="HKQuantityTypeIdentifierHeartRate" average="90.3647" minimum="72" maximum="114" unit="count/min"/>
 </Workout>
 <Workout workoutActivityType="HKWorkoutActivityTypeWalking" duration="55.5" durationUnit="min"
   sourceName="{WATCH}" startDate="2026-10-27 07:20:00 -0300" endDate="2026-10-27 08:15:30 -0300">
  <WorkoutStatistics type="HKQuantityTypeIdentifierActiveEnergyBurned" sum="300" unit="Cal"/>
 </Workout>
 <ActivitySummary dateComponents="2026-10-26" activeEnergyBurned="760.549" appleExerciseTime="61" appleStandHours="16"/>
 <ActivitySummary dateComponents="2026-10-27" activeEnergyBurned="724.846" appleExerciseTime="105" appleStandHours="8"/>
</HealthData>
"""


class AppleHealthTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()
        self.path = tempfile.mktemp(suffix=".xml")
        with open(self.path, "w") as f:
            f.write(XML)

    def test_sleep_union_across_sources_keyed_by_morning(self):
        apple_health.importar(self.conn, self.path)
        s = {r["data"]: r for r in list_records(self.conn, "sono")}
        # the Watch has data for this night, so the Zepp overlap is ignored: 111 + 280 min asleep
        self.assertEqual(s["2026-10-27"]["minutos"], 391)
        self.assertEqual(s["2026-10-27"]["deitou"], "21:09")
        self.assertEqual(s["2026-10-27"]["acordou"], "04:00")
        self.assertEqual(s["2026-10-26"]["minutos"], 420)

    def test_existing_sleep_row_is_kept(self):
        add(self.conn, "sono", {"data": "2026-10-27", "minutos": 399, "nota_qualidade": 92,
                                "fonte": "apple_health", "confianca": "alta"})
        apple_health.importar(self.conn, self.path)
        s = {r["data"]: r for r in list_records(self.conn, "sono")}
        self.assertEqual((s["2026-10-27"]["minutos"], s["2026-10-27"]["nota_qualidade"]), (399, 92))

    def test_workouts_with_heart_rate(self):
        apple_health.importar(self.conn, self.path)
        t = {r["nome"]: r for r in list_records(self.conn, "treino")}
        m = t["Musculação"]
        self.assertEqual((m["data"], m["inicio"], m["fc_media"], m["fc_max"], m["kcal_ativas"]),
                         ("2026-10-27", "06:28", 90, 114, 179))
        self.assertAlmostEqual(m["duracao_min"], 46.85, places=2)
        self.assertEqual(t["Caminhada"]["kcal_ativas"], 300)

    def test_strength_workout_merges_into_gym_log(self):
        add(self.conn, "treino", {"data": "2026-10-27", "nome": "Quadríceps", "fonte": "app_academia", "confianca": "alta",
                                  "series": [{"exercicio": "Leg press", "reps": 12, "carga_kg": 65}]})
        apple_health.importar(self.conn, self.path)
        rows = list_records(self.conn, "treino")
        q = next(r for r in rows if r["nome"] == "Quadríceps")
        self.assertEqual((q["fc_media"], q["inicio"], len(q["series"])), (90, "06:28", 1))
        self.assertNotIn("Musculação", [r["nome"] for r in rows])

    def test_strength_workout_merges_into_the_session_with_sets(self):
        # the app created a workout only to hold a skip, then the session was logged under another name
        add(self.conn, "treino", {"data": "2026-10-27", "nome": "Glúteo", "fonte": "informado", "confianca": "alta"})
        add(self.conn, "treino", {"data": "2026-10-27", "nome": "Quadríceps", "fonte": "app_academia", "confianca": "alta",
                                  "series": [{"exercicio": "Leg press", "reps": 12, "carga_kg": 65}]})
        apple_health.importar(self.conn, self.path)
        t = {r["nome"]: r for r in list_records(self.conn, "treino")}
        self.assertEqual((t["Quadríceps"]["fc_media"], t["Quadríceps"]["inicio"]), (90, "06:28"))
        self.assertIsNone(t["Glúteo"]["fc_media"])

    def test_reimport_is_idempotent(self):
        first = apple_health.importar(self.conn, self.path)
        second = apple_health.importar(self.conn, self.path)
        self.assertEqual(first, {"sono": 2, "treinos": 2, "atividade": 2})
        self.assertEqual(second, {"sono": 0, "treinos": 0, "atividade": 0})
        self.assertEqual(len(list_records(self.conn, "treino")), 2)

    def test_activity_existing_day_kept(self):
        add(self.conn, "atividade", {"data": "2026-10-27", "kcal_ativas": 712, "fonte": "apple_health", "confianca": "alta"})
        apple_health.importar(self.conn, self.path)
        a = {r["data"]: r for r in list_records(self.conn, "atividade")}
        self.assertEqual((a["2026-10-27"]["kcal_ativas"], a["2026-10-26"]["kcal_ativas"]), (712, 761))


if __name__ == "__main__":
    unittest.main()
