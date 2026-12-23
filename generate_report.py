"""將多位球員的 DUPR 雙打對戰紀錄 JSON 整理並加密成單一共用網站（site/）。

用法:
    python generate_report.py                         # 掃描 my_match_history/*.json，產出加密 site/ 並印出專屬連結
    python generate_report.py --links                 # 只顯示已儲存的專屬免密碼連結（不重建）
    python generate_report.py --rotate <代號|姓名|master>  # 重設指定球員（或主管理員）金鑰使舊連結失效
    python generate_report.py --base-url <URL>        # 設定 GitHub Pages 網址
    python generate_report.py --serve                 # 啟動本機預覽伺服器（http://127.0.0.1:8000）並印出本機測試連結

隱私與安全設計:
    1. 搭檔與對手姓名以 HMAC-SHA256 短代號（例如 P-3F9A1C）取代；本人 id 改為 "ME"，
       輸出資料中一律不含真實姓名（搭檔／對手）、duprId 或 DUPR 內部 playerId。
    2. 每位球員的報表以 AES-256-GCM 雙鑰匙信封加密（site/data/<slug>.enc）：
       - 球員專屬金鑰只能解開自己的報表。
       - 你的主金鑰（master_key）可解開總覽清單（site/data/hub.enc）與全部球員報表。
    3. 金鑰存放於本機 .access_keys.json 與 .alias_key（皆已列入 .gitignore，絕不進 GitHub）。
       只要保留這兩個檔案，日後更新比賽紀錄或新增球員時，既有的專屬連結都不會改變。
"""
import argparse
import base64
import hashlib
import hmac
import http.server
import json
import os
import secrets
import shutil
import socketserver
import sys
from pathlib import Path

ROOT = Path(__file__).parent
DEFAULT_SRC_DIR = ROOT / "my_match_history"
DEFAULT_PLAYERS_CFG = ROOT / "players.json"
DEFAULT_SITE_DIR = ROOT / "site"
TEMPLATE = ROOT / "template" / "report_template.html"
KEY_FILE = ROOT / ".alias_key"
ACCESS_KEYS_FILE = ROOT / ".access_keys.json"
DEFAULT_BASE_URL = "https://pro-pickle-ball-analyze.github.io/my_dupr_analysis/"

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


def _require_aesgcm():
    """延遲載入 cryptography.hazmat.primitives.ciphers.aead.AESGCM，缺少時給出明確安裝提示。"""
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return AESGCM
    except ImportError:
        sys.exit(
            "找不到 Python 加密套件 cryptography。\n"
            "請先執行以下指令安裝後再重試：\n"
            "    pip install -r requirements.txt"
        )


def b64u_encode(raw: bytes) -> str:
    """URL-safe Base64 編碼（去除 '=' 填充）。"""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def b64u_decode(text: str) -> bytes:
    """URL-safe Base64 解碼（自動補回 '=' 填充）。"""
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def generate_secret_key() -> str:
    """產生 256-bit 隨機金鑰（URL-safe Base64 字串）。"""
    return b64u_encode(secrets.token_bytes(32))


def load_key():
    """讀取 HMAC 去識別化密鑰；都沒有時產生新的並寫入 .alias_key。"""
    env = os.environ.get("DUPR_ALIAS_KEY")
    if env:
        return env.strip().encode()
    if KEY_FILE.exists():
        return KEY_FILE.read_text(encoding="utf-8").strip().encode()
    key = secrets.token_hex(32)
    KEY_FILE.write_text(key + "\n", encoding="utf-8")
    print(f"已產生新的去識別化密鑰 {KEY_FILE}，請自行備份（遺失後代號會全部改變，也無法再查回真名）")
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


def build(data, key=None):
    """將單一球員原始 DUPR JSON 轉為去識別化報表物件（不含 playerId 與 duprId）。"""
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


def encrypt_report(report: dict, slug: str, player_key_b64: str, master_key_b64: str) -> dict:
    """以 AES-256-GCM 雙鑰匙信封加密單一球員報表。"""
    AESGCM = _require_aesgcm()
    dek = secrets.token_bytes(32)
    data_iv = secrets.token_bytes(12)
    plaintext = json.dumps(report, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ct = AESGCM(dek).encrypt(data_iv, plaintext, f"report:{slug}".encode("utf-8"))

    p_iv = secrets.token_bytes(12)
    p_ct = AESGCM(b64u_decode(player_key_b64)).encrypt(p_iv, dek, f"player:{slug}".encode("utf-8"))

    m_iv = secrets.token_bytes(12)
    m_ct = AESGCM(b64u_decode(master_key_b64)).encrypt(m_iv, dek, f"master:{slug}".encode("utf-8"))

    return {
        "v": 1,
        "kind": "report",
        "iv": b64u_encode(data_iv),
        "ct": b64u_encode(ct),
        "keys": {
            "player": {"iv": b64u_encode(p_iv), "ct": b64u_encode(p_ct)},
            "master": {"iv": b64u_encode(m_iv), "ct": b64u_encode(m_ct)},
        },
    }


def encrypt_hub(hub_payload: dict, master_key_b64: str) -> dict:
    """以主金鑰（AES-256-GCM）加密管理員總覽清單。"""
    AESGCM = _require_aesgcm()
    iv = secrets.token_bytes(12)
    plaintext = json.dumps(hub_payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ct = AESGCM(b64u_decode(master_key_b64)).encrypt(iv, plaintext, b"hub")
    return {
        "v": 1,
        "kind": "hub",
        "iv": b64u_encode(iv),
        "ct": b64u_encode(ct),
    }


def load_access_keys(path: Path = ACCESS_KEYS_FILE) -> tuple[dict, bool]:
    """讀取或初始化 .access_keys.json，回傳 (設定dict, 是否為新建或有變更)。"""
    if path.exists():
        cfg = json.loads(path.read_text(encoding="utf-8"))
        changed = False
        if not cfg.get("master_key"):
            cfg["master_key"] = generate_secret_key()
            changed = True
        if not cfg.get("base_url"):
            cfg["base_url"] = DEFAULT_BASE_URL
            changed = True
        if not isinstance(cfg.get("players"), dict):
            cfg["players"] = {}
            changed = True
        return cfg, changed

    cfg = {
        "base_url": DEFAULT_BASE_URL,
        "master_key": generate_secret_key(),
        "players": {},
    }
    return cfg, True


def save_access_keys(cfg: dict, path: Path = ACCESS_KEYS_FILE):
    """儲存 .access_keys.json（本機專用，已列入 .gitignore）。"""
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _new_unique_slug(existing_slugs: set[str]) -> str:
    """產生不重複且不含個資的隨機短代號（8 碼 hex，作為加密資料檔名與 ?p= 參數）。"""
    while True:
        slug = secrets.token_hex(4)
        if slug not in existing_slugs and slug != "hub":
            return slug


def discover_sources(src_dir: Path, players_cfg_path: Path | None = None) -> list[tuple[Path, str | None]]:
    """探索要產出報表的原始 DUPR JSON 檔案清單，回傳 [(path, custom_label), ...]。"""
    if players_cfg_path and players_cfg_path.exists():
        raw_cfg = json.loads(players_cfg_path.read_text(encoding="utf-8-sig"))
        entries = raw_cfg.get("players", raw_cfg) if isinstance(raw_cfg, dict) else raw_cfg
        out = []
        for item in entries:
            if isinstance(item, str):
                p = Path(item)
                label = None
            else:
                p = Path(item["file"])
                label = item.get("label")
            if not p.is_absolute():
                p = ROOT / p
            if not p.exists():
                sys.exit(f"players.json 中指定的檔案不存在：{p}")
            out.append((p, label))
        return out

    if not src_dir.exists():
        return []
    paths = sorted(src_dir.glob("*.json")) if src_dir.is_dir() else [src_dir]
    return [(p, None) for p in paths]


def load_player_inputs(sources: list[tuple[Path, str | None]]) -> list[dict]:
    """讀取並依 playerId 去重（同一 playerId 若有多份 JSON，取場次較多／較新的那份）。"""
    by_pid: dict[str, dict] = {}
    order: list[str] = []
    for path, custom_label in sources:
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
        candidate = {
            "pid": pid,
            "path": path,
            "label": custom_label,
            "data": data,
            "hits_len": hits_len,
            "mtime": mtime,
        }
        if pid in by_pid:
            prev = by_pid[pid]
            if (hits_len, mtime) >= (prev["hits_len"], prev["mtime"]):
                print(f"ℹ️ playerId={pid} 有多份檔案，採用 {path.name}（{hits_len} 筆），略過 {prev['path'].name}")
                by_pid[pid] = candidate
            else:
                print(f"ℹ️ playerId={pid} 有多份檔案，保留 {prev['path'].name}（{prev['hits_len']} 筆），略過 {path.name}")
        else:
            by_pid[pid] = candidate
            order.append(pid)
    return [by_pid[pid] for pid in order]


def _normalize_base_url(url: str) -> str:
    url = url.strip()
    return url if url.endswith("/") else url + "/"


def print_links(cfg: dict, base_url_override: str | None = None):
    """在終端機印出管理員總入口與每位球員的專屬免密碼連結。"""
    base = _normalize_base_url(base_url_override or cfg.get("base_url") or DEFAULT_BASE_URL)
    master = cfg["master_key"]
    print("\n================ 專屬免密碼連結 ================")
    print(f"[你的總覽入口（可切換看全部人）]\n  {base}#key={master}\n")
    players = cfg.get("players") or {}
    if not players:
        print("（目前尚無球員資料）")
    else:
        for pid, info in players.items():
            label = info.get("label") or pid
            slug = info["slug"]
            key = info["key"]
            print(f"[{label}] (slug: {slug})")
            print(f"  {base}?p={slug}#key={key}")
    print("================================================")
    print("提醒：請妥善備份本機 .access_keys.json 與 .alias_key（皆不會上傳至 GitHub）。\n")


def _summary_for_hub(report: dict, slug: str, label: str) -> dict:
    matches = report.get("matches") or []
    wins = sum(1 for m in matches if m.get("win"))
    losses = len(matches) - wins
    dates = [m["date"] for m in matches if m.get("date")]
    period = f"{dates[0]} – {dates[-1]}" if dates else "—"
    cur_rating = None
    if matches:
        last = matches[-1]["me"]
        cur_rating = last.get("post")
        if cur_rating is None and last.get("pre") is not None and last.get("impact") is not None:
            cur_rating = round(last["pre"] + last["impact"], 3)
    return {
        "slug": slug,
        "name": label,
        "matches": len(matches),
        "wins": wins,
        "losses": losses,
        "period": period,
        "currentRating": cur_rating,
    }


def build_site(
    src_dir: Path = DEFAULT_SRC_DIR,
    site_dir: Path = DEFAULT_SITE_DIR,
    players_cfg_path: Path | None = DEFAULT_PLAYERS_CFG,
    access_keys_path: Path = ACCESS_KEYS_FILE,
    alias_key: bytes | None = None,
    base_url: str | None = None,
) -> dict:
    """建置完整加密網站（site/index.html + site/data/*.enc + site/data/hub.enc）。"""
    _require_aesgcm()
    sources = discover_sources(src_dir, players_cfg_path)
    entries = load_player_inputs(sources)
    if not entries:
        sys.exit(
            f"在 {src_dir} 找不到任何有效的 DUPR 對戰紀錄 JSON 檔。\n"
            "請先將你與球友的原始 DUPR *.json 放進 my_match_history/ 資料夾後再執行。"
        )

    if alias_key is None:
        alias_key = load_key()

    cfg, cfg_changed = load_access_keys(access_keys_path)
    if base_url:
        cfg["base_url"] = _normalize_base_url(base_url)
        cfg_changed = True

    existing_slugs = {info["slug"] for info in cfg["players"].values() if info.get("slug")}
    data_dir = site_dir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    active_files = {"hub.enc"}
    hub_players = []

    for entry in entries:
        pid = entry["pid"]
        report = build(entry["data"], alias_key)
        default_name = report.get("name") or f"Player {pid}"
        label = entry["label"] or cfg["players"].get(pid, {}).get("label") or default_name

        if pid not in cfg["players"]:
            slug = _new_unique_slug(existing_slugs)
            existing_slugs.add(slug)
            cfg["players"][pid] = {
                "slug": slug,
                "key": generate_secret_key(),
                "label": label,
            }
            cfg_changed = True
            print(f"✨ 已為新球員「{label}」建立固定代號 {slug} 與專屬金鑰")
        else:
            pinfo = cfg["players"][pid]
            if entry["label"] and pinfo.get("label") != entry["label"]:
                pinfo["label"] = entry["label"]
                cfg_changed = True
            elif not pinfo.get("label"):
                pinfo["label"] = label
                cfg_changed = True
            slug = pinfo["slug"]
            label = pinfo["label"]

        p_key = cfg["players"][pid]["key"]
        envelope = encrypt_report(report, slug, p_key, cfg["master_key"])
        out_file = data_dir / f"{slug}.enc"
        out_file.write_text(json.dumps(envelope, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        active_files.add(out_file.name)

        hub_players.append(_summary_for_hub(report, slug, label))
        disp_out = out_file.relative_to(ROOT) if out_file.is_relative_to(ROOT) else out_file
        print(f"已加密 {label} -> {disp_out} ({len(report['matches'])} 場)")

    # 加密管理員總覽清單（僅 master_key 可解密）
    hub_envelope = encrypt_hub({"players": hub_players}, cfg["master_key"])
    hub_file = data_dir / "hub.enc"
    hub_file.write_text(json.dumps(hub_envelope, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # 清理已不在目前清單內的舊加密檔，避免殘留
    for old in data_dir.glob("*.enc"):
        if old.name not in active_files:
            old.unlink()
            disp_old = old.relative_to(ROOT) if old.is_relative_to(ROOT) else old
            print(f"🧹 已移除過期加密檔：{disp_old}")

    # 複製共用前端檢視器到 site/index.html
    site_index = site_dir / "index.html"
    shutil.copyfile(TEMPLATE, site_index)

    if cfg_changed or not access_keys_path.exists():
        save_access_keys(cfg, access_keys_path)
        print(f"已更新本機金鑰檔：{access_keys_path}")

    return cfg


def rotate_key(target: str, access_keys_path: Path = ACCESS_KEYS_FILE) -> dict:
    """重設 master 或指定球員（可用 slug / playerId / label 比對）的金鑰。"""
    if not access_keys_path.exists():
        sys.exit(f"找不到 {access_keys_path}，請先執行一次 python generate_report.py。")
    cfg, _ = load_access_keys(access_keys_path)
    t = target.strip()
    if t.lower() == "master":
        cfg["master_key"] = generate_secret_key()
        save_access_keys(cfg, access_keys_path)
        print("🔑 已重設主金鑰（master_key）。請重新建置並 push 以套用。")
        return cfg

    matches = [
        (pid, info)
        for pid, info in cfg["players"].items()
        if t in (pid, info.get("slug"), info.get("label"))
        or (info.get("label") and info["label"].lower() == t.lower())
    ]
    if not matches:
        sys.exit(f"找不到符合 '{target}' 的球員（可輸入 slug、playerId、姓名或 master）。")
    if len(matches) > 1:
        names = ", ".join(f"{i.get('label')}({i.get('slug')})" for _, i in matches)
        sys.exit(f"找到多位符合 '{target}' 的球員，請改用唯一 slug 指定：{names}")

    pid, info = matches[0]
    info["key"] = generate_secret_key()
    save_access_keys(cfg, access_keys_path)
    print(f"🔑 已重設「{info.get('label')}」(slug: {info['slug']}) 的專屬金鑰，舊連結將在重新部署後失效。")
    return cfg


def serve_local(site_dir: Path, cfg: dict, port: int = 8000):
    """啟動本機 HTTP 預覽伺服器（http://127.0.0.1:<port>/），方便在瀏覽器驗證 Web Crypto 解密。"""
    if not (site_dir / "index.html").exists():
        sys.exit(f"找不到 {site_dir / 'index.html'}，請先執行 python generate_report.py 產出網站。")

    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(site_dir), **kwargs)

    local_base = f"http://127.0.0.1:{port}/"
    print_links(cfg, base_url_override=local_base)
    print(f"本機預覽伺服器已啟動：{local_base}（按 Ctrl+C 結束）")
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", port), QuietHandler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n已停止本機預覽伺服器。")


def main():
    ap = argparse.ArgumentParser(description="產出多人加密 DUPR 雙打分析靜態網站（site/）")
    ap.add_argument("--src", type=Path, default=DEFAULT_SRC_DIR, help="原始 DUPR JSON 資料夾或單一檔案（預設：my_match_history/）")
    ap.add_argument("--out", type=Path, default=DEFAULT_SITE_DIR, help="輸出網站資料夾（預設：site/）")
    ap.add_argument("--players", type=Path, default=DEFAULT_PLAYERS_CFG, help="選用球員清單設定檔（預設：players.json）")
    ap.add_argument("--base-url", help="設定並儲存 GitHub Pages 網址")
    ap.add_argument("--links", action="store_true", help="僅顯示目前所有專屬免密碼連結（不重建檔案）")
    ap.add_argument("--rotate", metavar="TARGET", help="重設指定球員（slug / playerId / 姓名）或 master 的金鑰")
    ap.add_argument("--serve", action="store_true", help="啟動本機預覽伺服器測試解密畫面")
    ap.add_argument("--port", type=int, default=8000, help="搭配 --serve 使用的連接埠（預設：8000）")
    args = ap.parse_args()

    if args.rotate:
        cfg = rotate_key(args.rotate)
        if discover_sources(args.src, args.players):
            cfg = build_site(src_dir=args.src, site_dir=args.out, players_cfg_path=args.players, base_url=args.base_url)
        print_links(cfg)
        return

    if args.links:
        if not ACCESS_KEYS_FILE.exists():
            sys.exit(f"尚未建立 {ACCESS_KEYS_FILE}，請先執行 python generate_report.py。")
        cfg, changed = load_access_keys()
        if args.base_url:
            cfg["base_url"] = _normalize_base_url(args.base_url)
            changed = True
        if changed:
            save_access_keys(cfg)
        print_links(cfg)
        return

    if args.serve:
        if not ACCESS_KEYS_FILE.exists():
            sys.exit(f"尚未建立 {ACCESS_KEYS_FILE}，請先執行 python generate_report.py。")
        cfg, _ = load_access_keys()
        serve_local(args.out, cfg, port=args.port)
        return

    cfg = build_site(src_dir=args.src, site_dir=args.out, players_cfg_path=args.players, base_url=args.base_url)
    print_links(cfg)


if __name__ == "__main__":
    main()
