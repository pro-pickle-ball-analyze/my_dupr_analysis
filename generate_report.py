"""將 DUPR 雙打對戰紀錄 JSON 整理成單一 HTML 報表。

用法:
    python generate_report.py [輸入JSON] [輸出HTML]
預設:
    my_match_history/doubles_history_7285964393.json -> doubles_history_report.html

去識別化:
    搭檔與對手的姓名在讀取階段即以 HMAC-SHA256 短代號（例如 P-3F9A1C）取代，
    HTML 中不會出現真實姓名、duprId 或 DUPR 內部 id。
    密鑰來源（依序）：環境變數 DUPR_ALIAS_KEY → 檔案 .alias_key（不存在時自動產生）。
    同一把密鑰每次產生的代號都相同；要查回真名請用 reveal_alias.py。
"""
import hashlib
import hmac
import json
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).parent
DEFAULT_IN = ROOT / "my_match_history" / "doubles_history_7285964393.json"
DEFAULT_OUT = ROOT / "doubles_history_report.html"
TEMPLATE = ROOT / "template" / "report_template.html"
KEY_FILE = ROOT / ".alias_key"
ALIAS_PREFIX = "P-"
ALIAS_LEN = 6  # 十六進位字元數；6 碼 = 1600 萬種組合，數百人內碰撞機率極低

# 手動更正賽事名稱（matchId -> 正確名稱）；DUPR 原始資料缺少名稱或需合併時使用
EVENT_OVERRIDES = {
    4536810993: "西松DUPR",  # 2026-05-09 Taipei Wolf，原為 (未命名)
    6464234287: "西松DUPR",  # 2026-05-09 Taipei Wolf，原為 (未命名)
    7210279100: "Taipei Pickleball Association TPEPA 台北市匹克球協會",  # 2026-10-25，原為 Shipai Round Robin
    8142248986: "Taipei Pickleball Association TPEPA 台北市匹克球協會",  # 2026-10-25，原為 Shipai Round Robin
    5193648945: "Taipei Pickleball Association TPEPA 台北市匹克球協會",  # 2026-10-25，原為 Shipai Round Robin
    5590321766: "Taipei Pickleball Association TPEPA 台北市匹克球協會",  # 2026-10-25，原為 Taipei Traveling Picklers
    5568144888: "Taipei Pickleball Association TPEPA 台北市匹克球協會",  # 2026-10-25，原為 Taipei Traveling Picklers
    5138421504: "Taipei Pickleball Association TPEPA 台北市匹克球協會",  # 2026-10-25，原為 Taipei Traveling Picklers
    6258263529: "Taipei Pickleball Association TPEPA 台北市匹克球協會",  # 2026-10-25，原為 Taipei Traveling Picklers
}


def load_key():
    """讀取 HMAC 密鑰；都沒有時產生新的並寫入 .alias_key。"""
    env = os.environ.get("DUPR_ALIAS_KEY")
    if env:
        return env.strip().encode()
    if KEY_FILE.exists():
        return KEY_FILE.read_text(encoding="utf-8").strip().encode()
    key = secrets.token_hex(32)
    KEY_FILE.write_text(key + "\n", encoding="utf-8")
    print(f"已產生新的密鑰 {KEY_FILE}，請自行備份（遺失後代號會全部改變，也無法再查回真名）")
    return key.encode()


def alias_for(player_id, key):
    """以 DUPR 內部 player id 計算穩定的短代號。"""
    digest = hmac.new(key, str(player_id).encode(), hashlib.sha256).hexdigest()
    return ALIAS_PREFIX + digest[:ALIAS_LEN].upper()


def fix_text(s):
    """修正被 Latin-1 誤解碼的 UTF-8 字串 (mojibake)。"""
    if not isinstance(s, str):
        return s
    try:
        return s.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


def player_info(p, impact_src, idx, me_id=None, key=None, seen=None):
    """整理單一球員資料；非本人（me_id）且有 key 時，以 HMAC 代號取代身分欄位。"""
    if not p:
        return None
    pre = impact_src.get(f"preMatchDoubleRatingPlayer{idx}")
    imp = impact_src.get(f"matchDoubleRatingImpactPlayer{idx}")
    post = (p.get("postMatchRating") or {}).get("doubles")
    pid, name, dupr = p.get("id"), fix_text(p.get("fullName") or "?").strip(), p.get("duprId")
    if key is not None and pid != me_id:
        alias = alias_for(pid, key)
        if seen is not None:
            other = seen.setdefault(alias, pid)
            if other != pid:
                raise SystemExit(f"代號碰撞：{alias} 同時對應 {other} 與 {pid}，請調大 ALIAS_LEN")
        pid, name, dupr = alias, alias, None
    return {
        "id": pid,
        "name": name,
        "duprId": dupr,
        "pre": round(pre, 3) if pre is not None else None,
        "impact": round(imp, 4) if imp is not None else None,
        "post": post,
    }


def build(data, key=None):
    """key 為 None 時保留真名（僅供本機除錯）；正常流程會傳入 load_key()。"""
    me_id = int(data["playerId"])
    seen = {}
    matches = []
    me_name = me_dupr = None
    for m in data["hits"]:
        teams = m["teams"]
        my_idx = None
        for i, t in enumerate(teams):
            for slot in ("player1", "player2"):
                if t.get(slot) and t[slot]["id"] == me_id:
                    my_idx, my_slot = i, slot
        if my_idx is None:
            continue
        mine, opp = teams[my_idx], teams[1 - my_idx]

        def team_players(t):
            imp = t.get("preMatchRatingAndImpact") or {}
            return [player_info(t.get(s), imp, n, me_id, key, seen)
                    for n, s in ((1, "player1"), (2, "player2"))]

        my_players = team_players(mine)
        me = my_players[0] if my_slot == "player1" else my_players[1]
        partner = my_players[1] if my_slot == "player1" else my_players[0]
        me_name, me_dupr = me["name"], me["duprId"]

        games = []
        for g in range(1, 6):
            a, b = mine.get(f"game{g}", -1), opp.get(f"game{g}", -1)
            if a is not None and b is not None and a >= 0 and b >= 0:
                games.append([a, b])

        matches.append({
            "id": m["matchId"],
            "date": m.get("eventDate"),
            "created": m.get("created"),
            "event": EVENT_OVERRIDES.get(m["matchId"])
                     or fix_text(m.get("eventName") or m.get("league") or "").strip() or "(未命名)",
            "club": fix_text(m.get("clubName") or ""),
            "venue": fix_text(m.get("venue") or m.get("location") or ""),
            "source": m.get("matchSource"),
            "win": bool(mine.get("winner")),
            "games": games,
            "me": me,
            "partner": partner,
            "opps": [p for p in team_players(opp) if p],
        })

    # 由舊到新排序：先依日期，同一天內依評分銜接（上一場賽後評分 ≈ 下一場賽前評分）
    matches.sort(key=lambda x: (x["date"] or "", x["created"] or ""))
    ordered, cur = [], None
    for date in sorted({m["date"] for m in matches}):
        pool = [m for m in matches if m["date"] == date]
        while pool:
            def gap(m):
                pre = m["me"]["pre"]
                if cur is None or pre is None:
                    return 0 if pre is None else 1
                return abs(pre - cur)
            nxt = min(pool, key=gap)  # min 遇到同分時保留原本 created 順序
            pool.remove(nxt)
            ordered.append(nxt)
            if nxt["me"]["post"] is not None:
                cur = nxt["me"]["post"]
    matches = ordered
    return {"playerId": me_id, "name": me_name, "duprId": me_dupr, "matches": matches}


def main():
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_IN
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_OUT
    data = json.loads(src.read_text(encoding="utf-8-sig"))
    report = build(data, load_key())
    template = TEMPLATE.read_text(encoding="utf-8")
    payload = json.dumps(report, ensure_ascii=False).replace("</", "<\\/")
    out.write_text(template.replace("/*__DATA__*/null", payload), encoding="utf-8")
    print(f"已輸出 {out} ({len(report['matches'])} 場)")


if __name__ == "__main__":
    main()
