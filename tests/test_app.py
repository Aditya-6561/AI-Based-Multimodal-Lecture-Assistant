"""Run without a Google key. The language model is stubbed, retrieval is real."""

import os
import unittest
import base64
from unittest.mock import patch
from types import SimpleNamespace

for name in ["GOOGLE_API_KEY", "GEMINI_API_KEY"]:
    os.environ.pop(name, None)
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["EMBEDDING_MODEL"] = "local"

from fastapi.testclient import TestClient
import app
import lecture_chain as chain
import ingestion

client = TestClient(app.app)
vid = "XB4MIexjvY0"
normal = {"question": "What is relaxation?", "youtube_url": vid}


class TestService(unittest.TestCase):
    def setUp(self):
        app.calls.clear()

    def test_bad_requests(self):
        for invalid in [
            {"youtube_url": "https://example.com/watch?v=" + vid},
            {"question": " "},
            {"timestamp": -5},
            {"image_path": "/server/path"},
            {"history": [{}]},
        ]:
            self.assertEqual(
                client.post("/api/ask", json={**normal, **invalid}).status_code, 400
            )
        with patch.object(app, "HAS_GEMINI", True):
            self.assertEqual(
                client.post(
                    "/api/ask", json={**normal, "image": "data:image/png;base64,AAAA"}
                ).status_code,
                400,
            )
        self.assertEqual(client.post("/api/ask", content="plain").status_code, 415)

    def test_text(self):
        self.assertEqual(client.get("/").status_code, 200)
        self.assertEqual(client.get("/config.py").status_code, 404)
        self.assertEqual(client.get("/.env").status_code, 404)
        self.assertEqual(client.get("/api/status").json()["mode"], "extractive")
        response = client.post("/api/ask", json=normal)
        self.assertEqual(response.status_code, 200, response.text)
        doc = response.json()
        self.assertTrue(doc["sources"])
        self.assertIn("relax", doc["answer"].lower())
        self.assertIn(vid, doc["sources"][0]["url"])
        self.assertEqual(chain.sessions, {})

    def test_actual_upload_and_citation(self):
        model_inputs = []

        class Model:
            def invoke(self, messages):
                model_inputs.append(messages[0].content)
                text = (
                    "How does Dijkstra relax the edge from 2 to 3?"
                    if len(model_inputs) == 1
                    else "It costs 3. [Screenshot, Source 1] [Source 98]"
                )
                return SimpleNamespace(content=[{"type": "text", "text": text}])

        encoded = base64.b64encode((app.WEB_DIR / "graph.png").read_bytes()).decode()
        with patch.object(app, "HAS_GEMINI", True), patch.object(
            chain, "HAS_GEMINI", True
        ), patch.object(chain, "get_llm", return_value=Model()):
            resp = client.post(
                "/api/ask",
                json={
                    **normal,
                    "question": "Why this update?",
                    "timestamp": 340,
                    "history": [{"question": "previous", "answer": "Earlier turn"}],
                    "image": "data:image/png;base64," + encoded,
                },
            )
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(len(model_inputs), 2)
        for content in model_inputs:
            self.assertTrue(
                content[1]["image_url"].startswith("data:image/png;base64,")
            )
            self.assertIn("Earlier turn", content[0]["text"])
        r = resp.json()
        self.assertIn("[Screenshot]", r["answer"])
        self.assertIn("[Invalid source]", r["answer"])
        self.assertEqual(
            r["sources"][0]["url"], "https://www.youtube.com/watch?v=XB4MIexjvY0&t=305s"
        )
        self.assertEqual(r["evidence"][0]["type"], "temporal")
        self.assertEqual(chain.sessions, {})

    def test_new_video(self):
        video = "Aa00bbCCd12"
        with patch(
            "ingestion.fetch_transcript",
            return_value=[
                dict(
                    start_time=7,
                    end_time=12,
                    text="Binomial coefficients and combinations",
                )
            ],
        ) as fetch, patch("ingestion._save"):
            response = client.post(
                "/api/lecture",
                json={"youtube_url": "https://youtu.be/" + video + "?t=7"},
            )
            self.assertEqual(response.status_code, 200, response.text)
            result = client.post(
                "/api/ask",
                json=dict(question="What is a combination?", youtube_url=video),
            )
            self.assertEqual(result.status_code, 200, result.text)
            self.assertIn(video + "&t=7s", result.json()["sources"][0]["url"])
            fetch.assert_called_once()

    def test_upload_captions(self):
        with patch("ingestion.fetch_transcript", side_effect=AssertionError), patch(
            "ingestion._save", side_effect=AssertionError
        ):
            for text in ["Photosynthesis in plants", "Polynomial regression"]:
                r = client.post(
                    "/api/ask",
                    json={**normal, "timestamp": 34, "captions": [[31, 37, text]]},
                )
                self.assertEqual(r.status_code, 200, r.text)
                self.assertIn(text, r.json()["answer"])
                self.assertIn("&t=31s", r.json()["sources"][0]["url"])

    def test_limit(self):
        with patch.dict(os.environ, {"REQUESTS_PER_DAY": "1"}):
            app.enforce_limit("A")
            with self.assertRaises(app.HTTPException):
                app.enforce_limit("B")

    def test_bellman(self):
        r = client.post(
            "/api/ask",
            json=dict(
                question="Why V-1 iterations?", youtube_url="FtN3BYH2Zes", timestamp=606
            ),
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(all("FtN3BYH2Zes" in s["url"] for s in r.json()["sources"]))
