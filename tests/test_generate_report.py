"""Unit tests for Base64 multi-player report generation, demo homepage, privacy stripping, and template rebuild."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import generate_report as gr
import reveal_alias


def make_sample_history(player_id: int, player_name: str, match_id: int = 7210279100):
    return {
        "playerId": player_id,
        "hits": [
            {
                "matchId": match_id,
                "eventDate": "2026-10-25",
                "created": "2026-10-25T10:00:00Z",
                "eventName": "Shipai Round Robin",
                "clubName": "Taipei Club",
                "venue": "Court 1",
                "matchSource": "CLUB",
                "teams": [
                    {
                        "winner": True,
                        "game1": 11,
                        "preMatchRatingAndImpact": {
                            "preMatchDoubleRatingPlayer1": 3.25,
                            "matchDoubleRatingImpactPlayer1": 0.042,
                            "preMatchDoubleRatingPlayer2": None,
                            "matchDoubleRatingImpactPlayer2": 0.05,
                        },
                        "player1": {
                            "id": player_id,
                            "fullName": player_name,
                            "duprId": f"DUPR-{player_id}",
                            "postMatchRating": {"doubles": 3.292},
                        },
                        "player2": {
                            "id": 900001,
                            "fullName": "Secret Partner",
                            "duprId": "SECRET-P1",
                            "postMatchRating": {"doubles": 3.10},
                        },
                    },
                    {
                        "winner": False,
                        "game1": 7,
                        "preMatchRatingAndImpact": {
                            "preMatchDoubleRatingPlayer1": 3.30,
                            "matchDoubleRatingImpactPlayer1": -0.03,
                            "preMatchDoubleRatingPlayer2": 3.10,
                            "matchDoubleRatingImpactPlayer2": -0.02,
                        },
                        "player1": {
                            "id": 900002,
                            "fullName": "Secret Opp 1",
                            "duprId": "SECRET-O1",
                            "postMatchRating": {"doubles": 3.27},
                        },
                        "player2": {
                            "id": 900003,
                            "fullName": "Secret Opp 2",
                            "duprId": "SECRET-O2",
                            "postMatchRating": {"doubles": 3.08},
                        },
                    },
                ],
            }
        ],
    }


class Base64MultiPlayerTest(unittest.TestCase):
    def test_base64_slug_roundtrip(self):
        self.assertEqual(gr.encode_player_slug("Tony Tsai"), "VG9ueSBUc2Fp")
        self.assertEqual(gr.encode_player_slug("Chen Yugu"), "Q2hlbiBZdWd1")
        self.assertEqual(gr.encode_player_slug("George Lin"), "R2VvcmdlIExpbg")
        for name in ("Tony Tsai", "Chen Yugu", "George Lin", "Alex O'Connor"):
            slug = gr.encode_player_slug(name)
            self.assertNotIn("/", slug)
            self.assertNotIn("+", slug)
            self.assertNotIn("=", slug)
            self.assertEqual(gr.decode_player_slug(slug), name)

    def test_privacy_stripping_and_event_override(self):
        raw = make_sample_history(111111, "Alice Lin", match_id=7210279100)
        report = gr.build(raw, b"unit-test-alias-key")

        self.assertEqual(set(report.keys()), {"name", "matches"})
        self.assertNotIn("playerId", report)
        self.assertNotIn("duprId", report)
        m = report["matches"][0]
        self.assertEqual(m["event"], "Taipei Pickleball Association TPEPA 台北市匹克球協會")
        self.assertEqual(m["me"]["id"], "ME")
        self.assertNotIn("duprId", m["me"])
        self.assertTrue(m["partner"]["name"].startswith("P-"))
        serialized = json.dumps(report)
        self.assertNotIn("Secret Partner", serialized)
        self.assertNotIn("DUPR-111111", serialized)
        self.assertNotIn("111111", serialized)

    def test_demo_page_has_no_real_data_and_valid_js(self):
        demo = gr.build_demo_data()
        self.assertTrue(demo["demo"])
        self.assertEqual(demo["name"], "Demo Player")
        self.assertGreaterEqual(len(demo["matches"]), 20)
        html = gr.render_html(demo)
        for forbidden in ("Tony Tsai", "Chen Yugu", "George Lin", "西松", "TPEPA", "7285964393", "5483727290"):
            self.assertNotIn(forbidden, html)
        self.assertIn('id="tab-partner"', html)
        self.assertIn('data-tab="partner"', html)
        self.assertIn("PARTNER_LEVELS", html)
        if shutil.which("node"):
            res = subprocess.run(
                ["node", "-e", "const s=require('fs').readFileSync(0,'utf8');new Function(s.split('<script>')[1].split('</script>')[0]);"],
                input=html,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_build_site_clean_and_rebuild_templates(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src_dir = tmp_path / "history"
            site_dir = tmp_path / "site"
            src_dir.mkdir()

            (src_dir / "a.json").write_text(json.dumps(make_sample_history(1001, "Tony Tsai")), encoding="utf-8")
            (src_dir / "b.json").write_text(json.dumps(make_sample_history(1002, "Chen Yugu")), encoding="utf-8")
            (src_dir / "c.json").write_text(json.dumps(make_sample_history(1003, "George Lin")), encoding="utf-8")

            built = gr.build_site(src=src_dir, site_dir=site_dir, alias_key=b"test-key")
            self.assertEqual(len(built), 3)
            self.assertTrue((site_dir / "index.html").exists())
            self.assertTrue((site_dir / "VG9ueSBUc2Fp" / "index.html").exists())
            self.assertTrue((site_dir / "Q2hlbiBZdWd1" / "index.html").exists())
            self.assertTrue((site_dir / "R2VvcmdlIExpbg" / "index.html").exists())

            # Root demo page must NOT link to any real player slug
            root_html = (site_dir / "index.html").read_text(encoding="utf-8")
            for slug in ("VG9ueSBUc2Fp", "Q2hlbiBZdWd1", "R2VvcmdlIExpbg"):
                self.assertNotIn(slug, root_html)

            # Real player pages must NOT have demo=true
            p_data = gr.extract_data_from_html((site_dir / "Q2hlbiBZdWd1" / "index.html").read_text(encoding="utf-8"))
            self.assertFalse(p_data.get("demo"))
            self.assertEqual(p_data["name"], "Chen Yugu")

            # --rebuild-templates preserves embedded player data without needing raw JSON
            updated = gr.rebuild_templates(site_dir=site_dir)
            self.assertEqual(len(updated), 3)
            p_data_after = gr.extract_data_from_html((site_dir / "Q2hlbiBZdWd1" / "index.html").read_text(encoding="utf-8"))
            self.assertEqual(p_data_after, p_data)

            # --clean prunes removed player folders
            (src_dir / "c.json").unlink()
            gr.build_site(src=src_dir, site_dir=site_dir, alias_key=b"test-key", clean=True)
            self.assertFalse((site_dir / "R2VvcmdlIExpbg").exists())
            self.assertTrue((site_dir / "VG9ueSBUc2Fp" / "index.html").exists())

    def test_reveal_alias_compatibility(self):
        with tempfile.TemporaryDirectory() as tmp:
            src_dir = Path(tmp)
            (src_dir / "a.json").write_text(json.dumps(make_sample_history(1001, "Alice")), encoding="utf-8")
            info, count = reveal_alias.collect(src_dir)
            self.assertIn(1001, info)
            self.assertEqual(count[900001], 1)

    def test_build_requires_alias_key(self):
        raw = make_sample_history(1001, "Alice")
        with self.assertRaises(ValueError):
            gr.build(raw, None)

    def test_duplicate_name_slug_collision_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src_dir = tmp_path / "history"
            site_dir = tmp_path / "site"
            src_dir.mkdir()
            (src_dir / "p1.json").write_text(json.dumps(make_sample_history(1001, "Same Name")), encoding="utf-8")
            (src_dir / "p2.json").write_text(json.dumps(make_sample_history(1002, "Same Name")), encoding="utf-8")
            with self.assertRaises(SystemExit):
                gr.build_site(src=src_dir, site_dir=site_dir, alias_key=b"test-key")

    def test_load_player_inputs_dedup_and_malformed_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            src_dir = Path(tmp)
            small = make_sample_history(1001, "Tony Tsai")
            bigger = make_sample_history(1001, "Tony Tsai")
            bigger["hits"].append(bigger["hits"][0])
            (src_dir / "a_old.json").write_text(json.dumps(small), encoding="utf-8")
            (src_dir / "b_new.json").write_text(json.dumps(bigger), encoding="utf-8")
            (src_dir / "c_bad.json").write_text("{not valid json", encoding="utf-8")
            (src_dir / "d_other.json").write_text(json.dumps({"hello": "world"}), encoding="utf-8")

            entries = gr.load_player_inputs(src_dir)
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["path"].name, "b_new.json")
            self.assertEqual(entries[0]["hits_len"], 2)

    def test_rebuild_templates_skips_corrupt_html_and_updates_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src_dir = tmp_path / "history"
            site_dir = tmp_path / "site"
            src_dir.mkdir()
            (src_dir / "a.json").write_text(json.dumps(make_sample_history(1001, "Tony Tsai")), encoding="utf-8")
            gr.build_site(src=src_dir, site_dir=site_dir, alias_key=b"test-key")

            # Place a corrupted player page alongside valid one
            bad_dir = site_dir / "broken_dir"
            bad_dir.mkdir()
            (bad_dir / "index.html").write_text("<html><body>not a report</body></html>", encoding="utf-8")

            updated = gr.rebuild_templates(site_dir=site_dir)
            self.assertEqual(len(updated), 1)
            self.assertEqual(updated[0][0], "Tony Tsai")

    def test_decode_player_slug_invalid_input(self):
        with self.assertRaises(Exception):
            gr.decode_player_slug("!!!invalid@@@")
        with self.assertRaises(UnicodeDecodeError):
            gr.decode_player_slug("__8")


if __name__ == "__main__":
    unittest.main()
