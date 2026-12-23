"""Automated tests for multi-player report generation, privacy stripping, and Python->JS AES-GCM decryption."""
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


class GenerateReportTest(unittest.TestCase):
    def test_privacy_stripping_and_event_override(self):
        raw = make_sample_history(111111, "Alice Lin", match_id=7210279100)
        report = gr.build(raw, b"unit-test-alias-key")

        self.assertEqual(set(report.keys()), {"name", "matches"})
        self.assertNotIn("playerId", report)
        self.assertNotIn("duprId", report)
        self.assertEqual(report["name"], "Alice Lin")
        self.assertEqual(len(report["matches"]), 1)

        m = report["matches"][0]
        self.assertEqual(m["event"], "Taipei Pickleball Association TPEPA 台北市匹克球協會")
        self.assertEqual(m["me"]["id"], "ME")
        self.assertEqual(m["me"]["name"], "Alice Lin")
        self.assertNotIn("duprId", m["me"])
        self.assertTrue(m["partner"]["name"].startswith("P-"))
        self.assertNotIn("Secret Partner", json.dumps(report))
        self.assertNotIn("DUPR-111111", json.dumps(report))
        self.assertNotIn("111111", json.dumps(report))
        for opp in m["opps"]:
            self.assertTrue(opp["name"].startswith("P-"))
            self.assertNotIn("duprId", opp)

    def test_multi_player_build_stability_and_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src_dir = tmp_path / "history"
            site_dir = tmp_path / "site"
            keys_file = tmp_path / ".access_keys.json"
            src_dir.mkdir()

            (src_dir / "a.json").write_text(json.dumps(make_sample_history(1001, "Player A")), encoding="utf-8")
            (src_dir / "b.json").write_text(json.dumps(make_sample_history(1002, "Player B")), encoding="utf-8")
            (src_dir / "c.json").write_text(json.dumps(make_sample_history(1003, "Player C")), encoding="utf-8")

            cfg1 = gr.build_site(
                src_dir=src_dir,
                site_dir=site_dir,
                players_cfg_path=None,
                access_keys_path=keys_file,
                alias_key=b"test-alias-key",
            )
            self.assertEqual(len(cfg1["players"]), 3)
            self.assertTrue((site_dir / "index.html").exists())
            self.assertTrue((site_dir / "data" / "hub.enc").exists())

            # Ensure no plaintext names leak into encrypted files
            for enc_file in (site_dir / "data").glob("*.enc"):
                txt = enc_file.read_text(encoding="utf-8")
                for secret in ("Player A", "Player B", "Player C", "Secret Partner", "Taipei Club"):
                    self.assertNotIn(secret, txt)

            # Adding Player D keeps A/B/C slugs & keys unchanged
            (src_dir / "d.json").write_text(json.dumps(make_sample_history(1004, "Player D")), encoding="utf-8")
            cfg2 = gr.build_site(
                src_dir=src_dir,
                site_dir=site_dir,
                players_cfg_path=None,
                access_keys_path=keys_file,
                alias_key=b"test-alias-key",
            )
            self.assertEqual(len(cfg2["players"]), 4)
            for pid in ("1001", "1002", "1003"):
                self.assertEqual(cfg1["players"][pid]["slug"], cfg2["players"][pid]["slug"])
                self.assertEqual(cfg1["players"][pid]["key"], cfg2["players"][pid]["key"])

            # Removing Player C cleans up C's stale .enc file
            slug_c = cfg2["players"]["1003"]["slug"]
            (src_dir / "c.json").unlink()
            gr.build_site(
                src_dir=src_dir,
                site_dir=site_dir,
                players_cfg_path=None,
                access_keys_path=keys_file,
                alias_key=b"test-alias-key",
            )
            self.assertFalse((site_dir / "data" / f"{slug_c}.enc").exists())

            # Rotating Player B changes only B's key
            old_b_key = cfg2["players"]["1002"]["key"]
            cfg3 = gr.rotate_key("Player B", access_keys_path=keys_file)
            self.assertNotEqual(cfg3["players"]["1002"]["key"], old_b_key)
            self.assertEqual(cfg3["players"]["1001"]["key"], cfg2["players"]["1001"]["key"])
            self.assertEqual(cfg3["master_key"], cfg2["master_key"])

    def test_reveal_alias_compatibility(self):
        with tempfile.TemporaryDirectory() as tmp:
            src_dir = Path(tmp)
            (src_dir / "a.json").write_text(json.dumps(make_sample_history(1001, "Alice")), encoding="utf-8")
            info, count = reveal_alias.collect(src_dir)
            self.assertIn(1001, info)
            self.assertEqual(info[1001][0], "Alice")
            self.assertEqual(count[900001], 1)

    @unittest.skipUnless(shutil.which("node"), "Node.js not installed")
    def test_python_to_webcrypto_js_roundtrip_and_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src_dir = tmp_path / "history"
            site_dir = tmp_path / "site"
            keys_file = tmp_path / ".access_keys.json"
            src_dir.mkdir()

            (src_dir / "a.json").write_text(json.dumps(make_sample_history(1001, "Tony Tsai")), encoding="utf-8")
            (src_dir / "b.json").write_text(json.dumps(make_sample_history(1002, "Chen Yugu")), encoding="utf-8")
            (src_dir / "c.json").write_text(json.dumps(make_sample_history(1003, "George Lin")), encoding="utf-8")

            cfg = gr.build_site(
                src_dir=src_dir,
                site_dir=site_dir,
                players_cfg_path=None,
                access_keys_path=keys_file,
                alias_key=b"test-alias-key",
            )

            js_verify = r"""
const fs = require("fs");
const assert = require("assert");
const path = require("path");

const htmlPath = process.argv[1];
const siteDir = process.argv[2];
const cfg = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));

const html = fs.readFileSync(htmlPath, "utf8");
const script = html.split("<script>")[1].split("</script>")[0];

// 1. Validate complete inline script parses cleanly
new Function(script);

// 2. Extract crypto + hash helpers verbatim from report_template.html
const fnStart = script.indexOf("function parseHash()");
const fnEnd = script.indexOf("function showGate(");
assert(fnStart !== -1 && fnEnd !== -1, "Crypto helper markers not found");
const helperSrc = script.slice(fnStart, fnEnd);

// Provide minimal location stub for parseHash/buildHash
const helpers = new Function(
  "crypto", "location",
  helperSrc + "\nreturn { parseHash, buildHash, b64uToBytes, aesGcmDecrypt, decryptReportEnvelope, decryptHubEnvelope };"
)(globalThis.crypto, { hash: "#key=abc123&tab=level" });

(async () => {
  // Hash preservation check
  assert.deepStrictEqual(helpers.parseHash(), { key: "abc123", tab: "level" });
  assert.strictEqual(helpers.buildHash("abc123", "overview"), "#key=abc123");
  assert.strictEqual(helpers.buildHash("abc123", "level"), "#key=abc123&tab=level");

  const masterKey = cfg.master_key;
  const pA = cfg.players["1001"];
  const pB = cfg.players["1002"];
  const pC = cfg.players["1003"];

  const readEnv = name => JSON.parse(fs.readFileSync(path.join(siteDir, "data", name), "utf8"));
  const envA = readEnv(`${pA.slug}.enc`);
  const envB = readEnv(`${pB.slug}.enc`);
  const envC = readEnv(`${pC.slug}.enc`);
  const envHub = readEnv("hub.enc");

  // Master decrypts hub + all 3 reports as role === "master"
  const hub = await helpers.decryptHubEnvelope(envHub, masterKey);
  assert.strictEqual(hub.players.length, 3);
  for (const [p, env, expectedName] of [[pA, envA, "Tony Tsai"], [pB, envB, "Chen Yugu"], [pC, envC, "George Lin"]]) {
    const res = await helpers.decryptReportEnvelope(env, p.slug, masterKey);
    assert.strictEqual(res.role, "master");
    assert.strictEqual(res.data.name, expectedName);
    assert.strictEqual(res.data.matches.length, 1);
  }

  // Player B decrypts B as role === "player"
  const resB = await helpers.decryptReportEnvelope(envB, pB.slug, pB.key);
  assert.strictEqual(resB.role, "player");
  assert.strictEqual(resB.data.name, "Chen Yugu");

  // Player B CANNOT decrypt A, C, or Hub
  await assert.rejects(() => helpers.decryptReportEnvelope(envA, pA.slug, pB.key));
  await assert.rejects(() => helpers.decryptReportEnvelope(envC, pC.slug, pB.key));
  await assert.rejects(() => helpers.decryptHubEnvelope(envHub, pB.key));

  // Swapping slug AAD fails even with valid key
  await assert.rejects(() => helpers.decryptReportEnvelope(envB, pC.slug, pB.key));

  console.log("WEBCRYPTO_OK");
})().catch(err => {
  console.error(err);
  process.exit(1);
});
"""
            res = subprocess.run(
                ["node", "-e", js_verify, str(gr.TEMPLATE), str(site_dir), str(keys_file)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, f"Node verification failed:\n{res.stdout}\n{res.stderr}")
            self.assertIn("WEBCRYPTO_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
