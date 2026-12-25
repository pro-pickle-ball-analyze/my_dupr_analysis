"""將多位球員的 DUPR 雙打對戰紀錄 JSON 整理成單一 GitHub Pages 靜態網站（site/）。

架構:
    site/index.html                  根目錄介紹與展示頁（純虛構示範資料，不含任何真實球員數據）
    site/<Base64(英文姓名)>/index.html  每位球員的獨立報表頁（網址為 .../<Base64>/#level 或 #partner）

用法:
    python generate_report.py                      # 掃描 my_match_history/*.json，產出展示頁與所有球員頁
    python generate_report.py <單一JSON>            # 只更新指定球員的報表頁（並同步根目錄展示頁）
    python generate_report.py --demo-only          # 僅重新產出根目錄展示頁 site/index.html（不需原始 JSON）
    python generate_report.py --rebuild-templates  # 套用最新 template/report_template.html 到展示頁與所有現有球員頁
    python generate_report.py --links              # 列出目前 site/ 底下所有已產出網頁的連結
    python generate_report.py --clean              # 搭配完整建置，移除已不在 my_match_history/ 中的舊球員目錄

去識別化與隱私保護:
    - 搭檔與對手姓名以 HMAC-SHA256 短代號（例如 P-3F9A1C）取代。
    - 本人 id 改為 "ME"，且輸出 HTML 中一律不含任何人的 playerId 或 duprId。
    - 密鑰來源（依序）：環境變數 DUPR_ALIAS_KEY → 檔案 .alias_key（不存在時自動產生）。
"""
import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).parent
DEFAULT_SRC_DIR = ROOT / "my_match_history"
DEFAULT_SITE_DIR = ROOT / "site"
TEMPLATE = ROOT / "template" / "report_template.html"
KEY_FILE = ROOT / ".alias_key"
DEFAULT_BASE_URL = "https://pro-pickle-ball-analyze.github.io/my_dupr_analysis/"

ALIAS_PREFIX = "P-"
ALIAS_LEN = 6  # 十六進位字元數；6 碼 = 1600 萬種組合，數百人內碰撞機率極低
DATA_MARKER = "/*__DATA__*/null"
DATA_EXTRACT_RE = re.compile(r"const DATA = (\{.*?\});\s*\n", re.DOTALL)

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


def encode_player_slug(name: str) -> str:
    """將球員英文姓名轉為 URL-safe Base64（去除 '=' 填充）作為子目錄名稱。"""
    cleaned = (name or "").strip()
    if not cleaned:
        raise ValueError("球員姓名不可為空，無法產生 Base64 子目錄名稱")
    return base64.urlsafe_b64encode(cleaned.encode("utf-8")).rstrip(b"=").decode("ascii")


def decode_player_slug(slug: str) -> str:
    """將 URL-safe Base64 子目錄名稱還原為球員英文姓名。"""
    if not slug or not re.fullmatch(r"[A-Za-z0-9_-]+", slug):
        raise ValueError(f"無效的 Base64 子目錄名稱：{slug!r}")
    pad = "=" * (-len(slug) % 4)
    return base64.urlsafe_b64decode(slug + pad).decode("utf-8")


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
    """整理單一球員資料；非本人以 HMAC 代號取代，本人改為 'ME'，一律不輸出 duprId。"""
    if not p:
        return None
    pre = impact_src.get(f"preMatchDoubleRatingPlayer{idx}")
    imp = impact_src.get(f"matchDoubleRatingImpactPlayer{idx}")
    post = (p.get("postMatchRating") or {}).get("doubles")
    pid, name = p.get("id"), fix_text(p.get("fullName") or "?").strip()
    if key is not None and pid != me_id:
        alias = alias_for(pid, key)
        if seen is not None:
            other = seen.setdefault(alias, pid)
            if other != pid:
                raise SystemExit(f"代號碰撞：{alias} 同時對應 {other} 與 {pid}，請調大 ALIAS_LEN")
        pid, name = alias, alias
    elif key is not None:
        pid = "ME"  # 本人的 DUPR 內部 id 也屬個人隱私，以固定代號取代
    # duprId 屬個人隱私，一律不輸出（含本人）
    return {
        "id": pid,
        "name": name,
        "pre": round(pre, 3) if pre is not None else None,
        "impact": round(imp, 4) if imp is not None else None,
        "post": post,
    }


def build(data, key):
    """將單一球員原始 DUPR JSON 轉為去識別化報表物件（必須提供 HMAC 密鑰 key）。"""
    if key is None:
        raise ValueError("必須提供 HMAC 密鑰 key 以進行去識別化")
    me_id = int(data["playerId"])
    seen = {}
    matches = []
    me_name = None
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
        me_name = me["name"]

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
    return {"name": me_name, "matches": matches}


def build_demo_data() -> dict:
    """建立 100% 虛構示範資料（供根目錄介紹頁展示版型與互動功能，不含任何真實球員數據）。"""
    # (date, event, venue, win, score, partner_alias, partner_pre, opp1, opp1_pre, opp1_post, opp2, opp2_pre, opp2_post, delta)
    raw_rows = [
        ("2026-07-04", "Riverside Open Play", "Riverside Courts", True, [11, 5], "P-A1B2C3", 2.72, "P-D4E5F6", 2.35, 2.31, "P-112233", 2.42, 2.38, 0.041),
        ("2026-07-04", "Riverside Open Play", "Riverside Courts", True, [11, 7], "P-A1B2C3", 2.76, "P-445566", 2.48, 2.44, "P-778899", 2.52, 2.49, 0.036),
        ("2026-07-04", "Riverside Open Play", "Riverside Courts", False, [8, 11], "P-9A8B7C", 2.81, "P-C1D2E3", 2.86, 2.90, "P-F4A5B6", 2.78, 2.83, -0.029),
        ("2026-07-12", "Riverside Open Play", "Riverside Courts", True, [11, 6], "P-A1B2C3", 2.80, "P-112233", 2.39, 2.36, "P-6B7C8D", 2.45, 2.41, 0.032),
        ("2026-07-12", "Riverside Open Play", "Riverside Courts", True, [11, 9], "P-A1B2C3", 2.83, "P-C1D2E3", 2.90, 2.86, "P-2E3F4A", 2.74, 2.71, 0.045),
        ("2026-07-19", "Metro Pickleball Mixer", "Metro Indoor Arena", False, [9, 11], "P-5C6D7E", 2.92, "P-8F9A0B", 3.12, 3.15, "P-3A4B5C", 3.04, 3.08, -0.022),
        ("2026-07-19", "Metro Pickleball Mixer", "Metro Indoor Arena", True, [11, 4], "P-5C6D7E", 2.90, "P-D4E5F6", 2.32, 2.29, "P-6B7C8D", 2.41, 2.38, 0.027),
        ("2026-07-19", "Metro Pickleball Mixer", "Metro Indoor Arena", True, [11, 8], "P-9A8B7C", 2.85, "P-445566", 2.79, 2.75, "P-778899", 2.84, 2.80, 0.039),
        ("2026-08-02", "Metro Pickleball Mixer", "Metro Indoor Arena", True, [11, 7], "P-5C6D7E", 2.95, "P-2E3F4A", 2.91, 2.87, "P-F4A5B6", 2.88, 2.85, 0.042),
        ("2026-08-02", "Metro Pickleball Mixer", "Metro Indoor Arena", False, [6, 11], "P-5C6D7E", 2.99, "P-8F9A0B", 3.24, 3.28, "P-9E8D7C", 3.18, 3.22, -0.026),
        ("2026-08-09", "Harbor Weekend Ladder", "Harbor Recreation Park", True, [11, 8], "P-A1B2C3", 2.96, "P-3A4B5C", 3.08, 3.04, "P-C1D2E3", 2.96, 2.93, 0.048),
        ("2026-08-09", "Harbor Weekend Ladder", "Harbor Recreation Park", True, [11, 6], "P-A1B2C3", None, "P-445566", 2.76, 2.73, "P-2E3F4A", None, 2.89, 0.033),
        ("2026-08-09", "Harbor Weekend Ladder", "Harbor Recreation Park", True, [11, 9], "P-1B2C3D", 3.12, "P-8F9A0B", 3.26, 3.21, "P-3A4B5C", 3.14, 3.10, 0.054),
        ("2026-08-16", "Harbor Weekend Ladder", "Harbor Recreation Park", False, [7, 11], "P-1B2C3D", 3.17, "P-E7F8A9", 3.62, 3.65, "P-B1C2D3", 3.55, 3.59, -0.019),
        ("2026-08-16", "Harbor Weekend Ladder", "Harbor Recreation Park", True, [11, 5], "P-9A8B7C", 2.94, "P-778899", 2.81, 2.78, "P-F4A5B6", 2.85, 2.81, 0.031),
        ("2026-08-23", "Harbor Weekend Ladder", "Harbor Recreation Park", False, [10, 12], "P-1B2C3D", 3.19, "P-9E8D7C", 3.31, 3.35, "P-8F9A0B", 3.22, 3.26, -0.024),
        ("2026-09-06", "Parkside Doubles Classic", "Parkside Athletic Center", True, [11, 7], "P-5C6D7E", 3.06, "P-C1D2E3", 2.98, 2.94, "P-2E3F4A", 2.92, 2.89, 0.035),
        ("2026-09-06", "Parkside Doubles Classic", "Parkside Athletic Center", True, [11, 8], "P-5C6D7E", 3.10, "P-3A4B5C", 3.16, 3.12, "P-9E8D7C", 3.28, 3.24, 0.049),
        ("2026-09-06", "Parkside Doubles Classic", "Parkside Athletic Center", False, [5, 11], "P-5C6D7E", 3.15, "P-E7F8A9", 3.68, 3.71, "P-B1C2D3", 3.58, 3.61, -0.017),
        ("2026-09-13", "Parkside Doubles Classic", "Parkside Athletic Center", True, [11, 4], "P-A1B2C3", 3.01, "P-D4E5F6", 2.38, 2.35, "P-112233", 2.44, 2.41, 0.021),
        ("2026-09-13", "Parkside Doubles Classic", "Parkside Athletic Center", True, [11, 9], "P-1B2C3D", 3.24, "P-8F9A0B", 3.30, 3.26, "P-3A4B5C", 3.15, 3.12, 0.044),
        ("2026-09-20", "Metro Pickleball Mixer", "Metro Indoor Arena", False, [8, 11], "P-9A8B7C", 2.98, "P-9E8D7C", 3.36, 3.40, "P-B1C2D3", 3.54, 3.57, -0.021),
        ("2026-10-04", "Autumn DUPR Session", "Civic Sports Hall", True, [11, 6], "P-1B2C3D", 3.28, "P-C1D2E3", 2.99, 2.96, "P-778899", 2.86, 2.83, 0.028),
        ("2026-10-04", "Autumn DUPR Session", "Civic Sports Hall", True, [11, 9], "P-1B2C3D", 3.31, "P-E7F8A9", 3.64, 3.59, "P-B1C2D3", 3.52, 3.48, 0.068),
        ("2026-10-11", "Autumn DUPR Session", "Civic Sports Hall", True, [11, 7], "P-5C6D7E", 3.18, "P-8F9A0B", 3.28, 3.24, "P-3A4B5C", 3.19, 3.16, 0.038),
        ("2026-10-11", "Autumn DUPR Session", "Civic Sports Hall", False, [9, 11], "P-5C6D7E", 3.22, "P-E7F8A9", 3.61, 3.64, "P-9E8D7C", 3.45, 3.49, -0.018),
        ("2026-10-18", "Autumn DUPR Session", "Civic Sports Hall", True, [11, 8], "P-1B2C3D", 3.36, "P-9E8D7C", 3.44, 3.40, "P-8F9A0B", 3.26, 3.23, 0.041),
        ("2026-10-18", "Autumn DUPR Session", "Civic Sports Hall", True, [11, 6], "P-1B2C3D", 3.40, "P-3A4B5C", 3.17, 3.14, "P-2E3F4A", 2.95, 2.92, 0.029),
    ]

    matches = []
    cur = 2.820
    for idx, row in enumerate(raw_rows, start=1):
        (date, event, venue, win, score, p_alias, p_pre,
         o1, o1_pre, o1_post, o2, o2_pre, o2_post, delta) = row
        pre = round(cur, 3)
        post = round(cur + delta, 3)
        cur = post
        matches.append({
            "id": 9000000 + idx,
            "date": date,
            "created": f"{date}T{9 + (idx % 6):02d}:00:00Z",
            "event": event,
            "club": "Sample Pickleball Club",
            "venue": venue,
            "source": "CLUB",
            "win": win,
            "games": [score],
            "me": {"id": "ME", "name": "Demo Player", "pre": pre, "impact": round(delta, 4), "post": post},
            "partner": {"id": p_alias, "name": p_alias, "pre": p_pre, "impact": round(delta, 4), "post": round(p_pre + delta, 3) if p_pre is not None else 2.98},
            "opps": [
                {"id": o1, "name": o1, "pre": o1_pre, "impact": round(-delta, 4), "post": o1_post},
                {"id": o2, "name": o2, "pre": o2_pre, "impact": round(-delta, 4), "post": o2_post},
            ],
        })
    return {"name": "Demo Player", "demo": True, "matches": matches}


def render_html(report: dict, template_text: str | None = None) -> str:
    """將報表資料注入 template/report_template.html 產出單一靜態 HTML。"""
    tmpl = template_text if template_text is not None else TEMPLATE.read_text(encoding="utf-8")
    if DATA_MARKER not in tmpl:
        raise ValueError(f"模板缺少資料注入標記：{DATA_MARKER}")
    payload = json.dumps(report, ensure_ascii=False).replace("</", "<\\/")
    return tmpl.replace(DATA_MARKER, payload, 1)


def extract_data_from_html(html_text: str) -> dict:
    """從既有的單檔報表 HTML 抽回內嵌的 DATA JSON（供 --rebuild-templates 使用）。"""
    m = DATA_EXTRACT_RE.search(html_text)
    if not m:
        raise ValueError("無法在 HTML 中找到內嵌的 const DATA = {...};")
    return json.loads(m.group(1).replace("<\\/", "</"))


def write_demo_page(site_dir: Path = DEFAULT_SITE_DIR, template_text: str | None = None) -> Path:
    """產出根目錄介紹與示範頁面 site/index.html（純虛構資料）。"""
    site_dir.mkdir(parents=True, exist_ok=True)
    out = site_dir / "index.html"
    demo = build_demo_data()
    out.write_text(render_html(demo, template_text), encoding="utf-8")
    disp = out.relative_to(ROOT) if out.is_relative_to(ROOT) else out
    print(f"已輸出展示首頁 {disp} ({len(demo['matches'])} 場虛構示範資料)")
    return out


def load_player_inputs(src: Path) -> list[dict]:
    """掃描來源檔案或資料夾，依 playerId 去重（同一 playerId 取場次較多／較新的檔案）。"""
    if not src.exists():
        return []
    paths = sorted(src.glob("*.json")) if src.is_dir() else [src]
    by_pid: dict[str, dict] = {}
    order: list[str] = []
    for path in paths:
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception as e:
            print(f"⚠️ 略過無法解析的 JSON：{path.name} ({e})")
            continue
        if not isinstance(data, dict) or "playerId" not in data or not isinstance(data.get("hits"), list):
            print(f"⚠️ 略過非 DUPR 對戰紀錄格式：{path.name}")
            continue
        pid = str(int(data["playerId"]))
        hits_len = len(data["hits"])
        mtime = path.stat().st_mtime
        cand = {"pid": pid, "path": path, "data": data, "hits_len": hits_len, "mtime": mtime}
        if pid in by_pid:
            prev = by_pid[pid]
            if (hits_len, mtime) >= (prev["hits_len"], prev["mtime"]):
                print(f"ℹ️ playerId={pid} 有多份檔案，採用 {path.name}（{hits_len} 筆），略過 {prev['path'].name}")
                by_pid[pid] = cand
            else:
                print(f"ℹ️ playerId={pid} 有多份檔案，保留 {prev['path'].name}（{prev['hits_len']} 筆），略過 {path.name}")
        else:
            by_pid[pid] = cand
            order.append(pid)
    return [by_pid[pid] for pid in order]


def build_site(
    src: Path = DEFAULT_SRC_DIR,
    site_dir: Path = DEFAULT_SITE_DIR,
    alias_key: bytes | None = None,
    clean: bool = False,
) -> list[tuple[str, str, Path]]:
    """建置根目錄展示頁與所有球員的 Base64 子目錄網頁。"""
    entries = load_player_inputs(src)
    if not entries:
        sys.exit(
            f"在 {src} 找不到任何有效的 DUPR 對戰紀錄 JSON 檔。\n"
            "請將原始 DUPR *.json 放進 my_match_history/ 後再執行，或使用 --demo-only 僅更新首頁展示。"
        )
    if alias_key is None:
        alias_key = load_key()

    tmpl = TEMPLATE.read_text(encoding="utf-8")
    write_demo_page(site_dir, tmpl)

    built: list[tuple[str, str, Path]] = []
    active_slugs: set[str] = set()
    for entry in entries:
        report = build(entry["data"], alias_key)
        name = report.get("name")
        if not name:
            sys.exit(f"{entry['path'].name} 缺少球員姓名，無法計算 Base64 路徑")
        slug = encode_player_slug(name)
        if slug in active_slugs:
            raise SystemExit(f"重複的球員姓名/路徑：{name} ({slug})")
        active_slugs.add(slug)

        out_dir = site_dir / slug
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "index.html"
        out_file.write_text(render_html(report, tmpl), encoding="utf-8")
        disp = out_file.relative_to(ROOT) if out_file.is_relative_to(ROOT) else out_file
        print(f"已輸出 {name} -> {disp} ({len(report['matches'])} 場)")
        built.append((name, slug, out_file))

    if clean:
        if not src.is_dir():
            print("⚠️ --clean 僅適用於資料夾來源（如 my_match_history/），單檔模式已略過清理。")
        else:
            for child in sorted(site_dir.iterdir()):
                if child.is_dir() and child.name not in active_slugs and (child / "index.html").exists():
                    shutil.rmtree(child)
                    print(f"🧹 已移除過期目錄：{child.name}")

    return built


def rebuild_templates(site_dir: Path = DEFAULT_SITE_DIR) -> list[tuple[str, str, Path]]:
    """不需原始 JSON：重新套用 template/report_template.html 到首頁展示與所有現有 site/*/index.html。"""
    tmpl = TEMPLATE.read_text(encoding="utf-8")
    write_demo_page(site_dir, tmpl)
    updated: list[tuple[str, str, Path]] = []
    if not site_dir.exists():
        return updated
    for child in sorted(site_dir.iterdir()):
        html_path = child / "index.html"
        if not child.is_dir() or not html_path.exists():
            continue
        disp = html_path.relative_to(ROOT) if html_path.is_relative_to(ROOT) else html_path
        try:
            data = extract_data_from_html(html_path.read_text(encoding="utf-8"))
        except (ValueError, json.JSONDecodeError) as e:
            print(f"⚠️ 略過無法解析的報表 {disp}：{e}")
            continue
        html_path.write_text(render_html(data, tmpl), encoding="utf-8")
        name = data.get("name") or child.name
        print(f"已套用最新模板 {name} -> {disp} ({len(data.get('matches') or [])} 場)")
        updated.append((name, child.name, html_path))
    return updated


def print_links(site_dir: Path = DEFAULT_SITE_DIR, base_url: str = DEFAULT_BASE_URL):
    """印出展示首頁與目前 site/ 底下所有球員網頁的完整網址。"""
    base = base_url.strip()
    if not base.endswith("/"):
        base += "/"
    print("\n================ 網頁網址清單 ================")
    print(f"[介紹與展示首頁（示範資料）]\n  {base}")
    if site_dir.exists():
        dirs = [c for c in sorted(site_dir.iterdir()) if c.is_dir() and (c / "index.html").exists()]
        for child in dirs:
            slug = child.name
            try:
                label = decode_player_slug(slug)
            except Exception:
                label = slug
            print(f"[{label}]\n  {base}{slug}/")
    print("==============================================\n")


def main():
    ap = argparse.ArgumentParser(description="產出介紹展示首頁與多位球員的 Base64 子目錄 DUPR 報表（site/）")
    ap.add_argument("src", nargs="?", type=Path, default=DEFAULT_SRC_DIR,
                    help="原始 DUPR JSON 資料夾或單一檔案（預設：my_match_history/）")
    ap.add_argument("--out", type=Path, default=DEFAULT_SITE_DIR, help="輸出網站資料夾（預設：site/）")
    ap.add_argument("--base-url", default=DEFAULT_BASE_URL, help="GitHub Pages 根網址（用於印出連結）")
    ap.add_argument("--demo-only", action="store_true", help="僅重新產出根目錄展示頁 site/index.html")
    ap.add_argument("--rebuild-templates", action="store_true",
                    help="不需原始 JSON，直接將最新模板套用到展示頁與所有既有球員頁")
    ap.add_argument("--links", action="store_true", help="僅列出目前 site/ 底下所有已產出的網頁網址")
    ap.add_argument("--clean", action="store_true", help="移除已不在來源資料夾中的舊球員子目錄")
    args = ap.parse_args()

    if args.links:
        print_links(args.out, args.base_url)
        return
    if args.demo_only:
        write_demo_page(args.out)
        print_links(args.out, args.base_url)
        return
    if args.rebuild_templates:
        rebuild_templates(args.out)
        print_links(args.out, args.base_url)
        return

    build_site(src=args.src, site_dir=args.out, clean=args.clean)
    print_links(args.out, args.base_url)


if __name__ == "__main__":
    main()
