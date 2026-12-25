"""End-to-end tests on the synthetic documents in samples/."""
from pathlib import Path

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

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
        for c in ("passthrough", "pooling", "smurfing", "strawman", "strawman_candidate", "circular", "layering", "cashout", "self",
                  "multi_report", "corroborated", "repeat_suspect", "related_party", "suspect_link"):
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

    def test_fuzzy_betweenness(self):
        """Exact against path enumeration, and independent of the order in which records were entered."""
        import random

        import networkx as nx
        G = A.simple_graph(A.build_edges(self.case))
        n, exact = G.number_of_nodes(), dict.fromkeys(G, 0.0)
        for s in G:
            for t in G:
                if s == t:
                    continue
                paths = [(sum(G[a][b]["cost"] for a, b in zip(p, p[1:])), p) for p in nx.all_simple_paths(G, s, t)]
                best = [p for c, p in paths if c == min(paths)[0]]
                for p in best:
                    for v in p[1:-1]:
                        exact[v] += 1 / len(best) / ((n - 1) * (n - 2))
        nodes = list(G)
        for seed in range(5):
            random.Random(seed).shuffle(nodes)
            H = nx.DiGraph()
            H.add_nodes_from(nodes)
            H.add_edges_from(G.edges(data=True))
            for v, b in nx.betweenness_centrality(H, weight="cost").items():
                self.assertAlmostEqual(b, exact[v], places=9)

    def test_structuring_and_shared_identifier(self):
        """The two typologies that do not occur in the demo case; with these, all sixteen are covered."""
        from datetime import date

        from investigations.models import Document, Entity, Transaction
        case = Case.objects.create(name="Structuring", owner=self.u)
        ent = lambda n, kind, **k: Entity.objects.create(case=case, name=n, norm_name=n, kind=kind, **k)
        a = ent("PERSON A", "person", has_statement=True, identifiers={"phone": ["0123456789"]})
        ent("PERSON B", "person", identifiers={"phone": ["0123456789"]})
        cash = ent("CASH", "cash")
        doc = Document.objects.create(case=case, kind="statement", filename="a.pdf", sha256="0" * 64, holder=a, uploaded_by=self.u)
        for k, amount in enumerate((24000, 23500)):
            Transaction.objects.create(document=doc, seq=k, date=date(2025, 1, 2 + k), description="cash deposit",
                                       credit=amount, counterparty=cash)
        codes = lambda: {f["code"] for f in A._full_analysis(case)["findings"]}
        self.assertEqual(codes(), {"structuring", "shared_id"})
        Transaction.objects.filter(document=doc).update(credit=15000)  # well below the threshold band
        self.assertEqual(codes(), {"shared_id"})

    def _two_statements(self, dates_a, dates_b, amount=9000):
        """A pays B `amount` on dates_a according to A's statement and on dates_b according to B's; row mu = 0.8."""
        from investigations.models import Document, Entity, Transaction
        case = Case.objects.create(name="Merge", owner=self.u)
        a, b = (Entity.objects.create(case=case, name=n, norm_name=n, kind="person", has_statement=True) for n in ("PERSON A", "PERSON B"))
        for holder, other, side, dates in ((a, b, "debit", dates_a), (b, a, "credit", dates_b)):
            doc = Document.objects.create(case=case, kind="statement", filename=f"{holder.name}.pdf", sha256="0" * 64, holder=holder, uploaded_by=self.u)
            for k, d in enumerate(dates):
                Transaction.objects.create(document=doc, seq=k, date=d, description="transfer", counterparty=other,
                                           data_score=0.8, identity_score=1.0, **{side: amount})
        return A.build_edges(case)

    def test_repeated_equal_transfers_are_not_over_corroborated(self):
        """A document supports a merged transfer only once, whatever the number of equal transfers."""
        from datetime import date
        d = lambda *days: [date(2025, 1, x) for x in days]
        self.assertEqual([(e["support"], e["mu"]) for e in self._two_statements(d(2, 2, 2), d(2, 2, 2))], [(2, 0.96)] * 3)
        self.assertEqual([(e["date"].day, e["support"]) for e in self._two_statements(d(2, 3, 4), d(4, 3, 2))], [(2, 2), (3, 2), (4, 2)])
        self.assertEqual([e["support"] for e in self._two_statements(d(2, 2, 2), d(2))], [2, 1, 1])

    def test_transfer_pattern_confidence_is_the_weakest_transfer(self):
        r = A.full_analysis(self.case)
        mu = {e["id"]: e["mu"] for e in r["edges"]}
        for f in r["findings"]:
            if f["edges"] and f["code"] != "related_party":  # that rule also uses the credibility of the links
                self.assertAlmostEqual(f["mu"], min(mu[i] for i in f["edges"]), places=2, msg=f["pattern"])

    def test_layering_not_crowded_out_by_hub(self):
        """A hub with many chains must not hide the chain of another originator."""
        rows = ["Source_Label,Target_Label,Amount,Transaction_Date,Narrative"]
        chain = lambda nodes, amt: rows.extend(f"{x},{y},{amt},2025-01-{d:02d},t" for d, (x, y) in enumerate(zip(nodes, nodes[1:]), 1))
        for k in range(60):
            chain(["HUB SDN BHD", f"MID {k:03d} SDN BHD", f"LOW {k:03d} SDN BHD", f"PERSON {k:03d}"], 9000)
        chain(["OTHER ORIGIN SDN BHD", "STEP ONE SDN BHD", "STEP TWO SDN BHD", "PERSON 999"], 400000)
        case = Case.objects.create(name="Hub", owner=self.u)
        ingest(case, SimpleUploadedFile("t.csv", "\n".join(rows).encode()), self.u)
        found = [f["entity_names"] for f in A.full_analysis(case)["findings"] if f["code"] == "layering"]
        self.assertTrue(any("OTHER ORIGIN" in n for n in found))


@override_settings(DEMO_READONLY=True)
class ReadOnlyDemo(TestCase):
    """The public demonstration: open without signing in, and no request can change the database."""
    @classmethod
    def setUpTestData(cls):
        cls.u = User.objects.create_user("demo", password="x" * 12)
        cls.case = Case.objects.create(name="Demo", owner=cls.u)
        cls.other = Case.objects.create(name="Private", owner=User.objects.create_user("someone", password="y" * 12))
        for f in sorted(SAMPLES.glob("*.pdf")) + sorted(SAMPLES.glob("*.docx")) + sorted(SAMPLES.glob("*.csv")):
            ingest(cls.case, SimpleUploadedFile(f.name, f.read_bytes()), cls.u)

    def snapshot(self):
        from django.apps import apps
        models = list(apps.get_app_config("investigations").get_models()) + [User]
        return {m.__name__: list(m.objects.order_by("pk").values()) for m in models}

    def test_pages_open_without_sign_in(self):
        before, base = self.snapshot(), f"/case/{self.case.pk}/"
        self.assertContains(self.client.get("/"), "Read-only demonstration")
        for p in ("", "graph/", "findings/", "entities/", "audit/", "risk/", "risk/?patterns=L", "evidence/", "legal/?j=ID",
                  "graph.json", "export/xlsx/", "export/edges/", "export/docx/", "export/pdf/", "export/pdf/"):
            self.assertEqual(self.client.get(base + p).status_code, 200, p)
        self.assertEqual(self.client.get(base + "export/other/").status_code, 404)
        self.assertNotContains(self.client.get(base), 'type="file"')
        self.assertContains(self.client.post(base + "evidence/", {"verify": "1"}), "intact")
        self.assertEqual(self.client.get(f"/case/{self.other.pk}/").status_code, 403)
        self.assertEqual(self.client.get(f"/case/{self.other.pk}/export/pdf/").status_code, 403)
        self.assertNotIn("sessionid", self.client.cookies)
        self.assertEqual(self.snapshot(), before)

    def test_every_write_is_refused(self):
        before = self.snapshot()
        doc, ent, link = self.case.documents.first(), self.case.entities.first(), self.case.links.first()
        base = f"/case/{self.case.pk}/"
        for p in ("/", base, f"{base}document/{doc.pk}/", base + "entities/", base + "graph/layout/", base + "graph/entity/",
                  f"{base}graph/entity/{ent.pk}/", base + "graph/link/", f"{base}graph/link/{link.pk}/", base + "risk/",
                  base + "export/pdf/"):
            for method in ("post", "put", "patch", "delete"):
                self.assertEqual(getattr(self.client, method)(p, {"delete": "1"}, content_type="application/json").status_code, 403, p)
        f = SimpleUploadedFile("a.csv", b"x")
        self.assertEqual(self.client.post(base, {"file": f}).status_code, 403)
        for p in ("/admin/", "/admin/login/", "/evaluation/feedback/", "/evaluation/export.csv"):
            self.assertEqual(self.client.get(p).status_code, 404, p)
            self.assertEqual(self.client.post(p, {"username": "demo", "password": "x" * 12}).status_code, 404, p)
        self.assertEqual(self.client.post("/login/", {"username": "demo", "password": "x" * 12}).status_code, 302)
        self.assertNotIn("sessionid", self.client.cookies)
        self.assertEqual(self.snapshot(), before)
