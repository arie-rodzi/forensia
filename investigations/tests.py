"""End-to-end tests on the synthetic documents in samples/."""
from pathlib import Path

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from investigations import analysis as A
from investigations.ingest import ingest
from investigations.models import Case
from investigations.parsers.entities import normalise, similarity

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


class EndToEnd(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("tester", password="x" * 12)
        self.case = Case.objects.create(name="Test", owner=self.u)
        for f in sorted(SAMPLES.glob("*.pdf")) + sorted(SAMPLES.glob("*.docx")) + sorted(SAMPLES.glob("*.csv")):
            ingest(self.case, SimpleUploadedFile(f.name, f.read_bytes()), self.u)

    def test_document_types(self):
        kinds = sorted(self.case.documents.values_list("kind", flat=True))
        self.assertEqual(kinds.count("statement"), 8)
        self.assertEqual(kinds.count("report"), 2)
        self.assertEqual(kinds.count("edgelist"), 1)
        self.assertEqual(kinds.count("relations"), 1)
        self.assertEqual(kinds.count("cdr"), 1)

    def test_patterns(self):
        r = A.full_analysis(self.case)
        codes = {f["code"] for f in r["findings"]}
        for c in ("passthrough", "smurfing", "circular", "layering", "cashout", "self", "multi_report", "corroborated", "repeat_suspect", "related_party", "suspect_link"):
            self.assertIn(c, codes)
        self.assertGreater(sum(e["support"] >= 2 for e in r["edges"]), 10)
        names = [e.name for e in r["entities"]]
        self.assertEqual(len([n for n in names if n.startswith("BETA KONSULTAN")]), 1)
        self.assertEqual(len([n for n in names if n.startswith("CITRA LESTARI")]), 1)
        self.assertEqual(len([n for n in names if "DATO AZMAN" in n]), 1)  # same suspect phone across two reports

    def test_report_corroboration_raises_mu(self):
        r = A.full_analysis(self.case)
        e = next(e for e in r["edges"] if e["amount"] == 15000 and "report" in e["kinds"])
        self.assertEqual(e["support"], 2)
        self.assertGreater(e["mu"], 0.9)

    def test_balance_check(self):
        d = self.case.documents.get(filename__startswith="BA-004")
        self.assertEqual(d.transactions.filter(data_score=0.7).count(), 1)
        self.assertEqual(d.transactions.filter(data_score__lt=0.5).count(), 0)

    def test_matching(self):
        self.assertGreaterEqual(similarity(normalise("BETA KONSULTAN UTAMA"), normalise("Beta Konsultan Utama Sdn. Bhd.")), 0.9)
        self.assertLess(similarity(normalise("ALPHA NUSANTARA SDN BHD"), normalise("DELTA RESOURCES SDN BHD")), 0.85)
        self.assertLess(similarity(normalise("AHMAD BIN ALI"), normalise("AHMAD BIN ABU")), 0.85)
        self.assertLess(similarity(normalise("LIM 00012"), normalise("LIM 00013")), 0.85)
        self.assertGreaterEqual(similarity(normalise("ORION HOLDING SDN BH"), normalise("ORION HOLDING SDN BHD")), 0.9)
        self.assertGreaterEqual(similarity(normalise("MUHAMMAD AMIRUL"), normalise("MOHAMMAD AMIRUL")), 0.85)

    def test_pages_and_access(self):
        self.client.force_login(self.u)
        base = f"/case/{self.case.pk}/"
        for p in ("", "graph/", "findings/", "entities/", "audit/", "risk/", "risk/?patterns=L", "evidence/", "evidence/?format=csv", "legal/", "legal/?j=ID", "graph.json", "export/xlsx/", "export/edges/", "export/docx/", "export/pdf/"):
            self.assertEqual(self.client.get(base + p).status_code, 200, p)
        for d in self.case.documents.all():
            self.assertEqual(self.client.get(f"{base}document/{d.pk}/").status_code, 200)
        self.client.force_login(User.objects.create_user("other", password="y" * 12))
        self.assertEqual(self.client.get(base).status_code, 403)

    def test_chart_editing(self):
        import json
        self.client.force_login(self.u)
        base = f"/case/{self.case.pk}/graph/"
        r = self.client.post(base + "entity/", json.dumps({"name": "Ahmad bin Ali", "kind": "person", "note": "informant"}),
                             content_type="application/json")
        eid = r.json()["id"]
        other = self.case.entities.exclude(id=eid).first()
        r = self.client.post(base + "link/", json.dumps({"source": eid, "target": other.id, "kind": "associate",
                                                         "confidence": "unverified"}), content_type="application/json")
        self.assertTrue(r.json()["ok"])
        self.assertEqual(self.client.post(base + "layout/", json.dumps({"positions": {str(eid): {"x": 1, "y": 2}}}),
                                          content_type="application/json").json()["saved"], 1)
        data = self.client.get(f"/case/{self.case.pk}/graph.json").json()
        self.assertTrue(any(n["id"] == eid and n["x"] == 1 for n in data["nodes"]))
        self.assertTrue(any(l["manual"] for l in data["rels"]))
        self.client.post(base + f"entity/{eid}/", json.dumps({"delete": True}), content_type="application/json")
        self.assertFalse(self.case.entities.filter(id=eid).exists())

    def test_evaluation(self):
        self.client.force_login(self.u)
        self.assertEqual(self.client.get("/evaluation/tasks/").status_code, 200)
        self.assertEqual(self.client.get("/evaluation/feedback/").status_code, 200)
        data = {"consent": "1", "role": "forensic accountant", "years": "8", "tasks": ["upload", "mule"], "usefulness": "5"}
        data.update({f"sus{i}": "4" if i % 2 == 0 else "2" for i in range(10)})
        self.client.post("/evaluation/feedback/", data)
        from investigations.models import Feedback
        self.assertEqual(Feedback.objects.get().sus_score, 75.0)

    def test_modules(self):
        self.client.force_login(self.u)
        r = self.client.post(f"/case/{self.case.pk}/evidence/", {"verify": "1"})
        self.assertContains(r, "intact")
        r = self.client.get(f"/case/{self.case.pk}/legal/")
        self.assertContains(r, "Money laundering offence")
        r = self.client.get(f"/case/{self.case.pk}/risk/")
        self.assertContains(r, "Priority 1")
