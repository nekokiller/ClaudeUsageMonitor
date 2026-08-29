# -*- coding: utf-8 -*-
"""
Claude Usage Widget
====================
一個常駐在螢幕角落的小工具，同時顯示多個 Claude Pro/Max 帳號的
5 小時 / 7 天用量百分比。帳號數量不限，由 config.json 的 accounts
陣列決定，面板會依數量自動增減列數。

做法跟 OpenUsage (https://github.com/robinebers/openusage) 一樣：
讀取 Claude Code CLI 登入後留在本機的 OAuth 憑證檔
(<config_dir>/.credentials.json)，直接呼叫 Anthropic 內部的
用量查詢端點 (未公開文件化，社群多個開源工具皆使用此法，例如
ccusage、claude-usage 等)。

因為是未公開文件化的端點，如果 Anthropic 之後調整格式，這支程式
可能會失效 —— 到時候把視窗顯示的錯誤訊息回報，就可以再調整。

使用前置需求：
  1. 已安裝 Claude Code CLI，並且用「各自不同的 CLAUDE_CONFIG_DIR」
     分別登入你要監看的每個帳號（詳見 README.md）。
  2. Python 3.9+，並執行過 `pip install requests`。
"""

import json
import os
import sys
import time
import threading
import traceback
from datetime import datetime, timezone

import requests

try:
    import tkinter as tk
    from tkinter import font as tkfont
except ImportError:
    print("找不到 tkinter，請確認你安裝的是官方 Windows 版 Python（內建 tkinter）。")
    sys.exit(1)

# ---------------------------------------------------------------------------
# 常數（這些值是從公開的社群逆向工程資料整理來的，理論上不含任何個資）
# ---------------------------------------------------------------------------
USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
REFRESH_URL = "https://platform.claude.com/v1/oauth/token"
OAUTH_BETA_HEADER = "oauth-2025-04-20"
# Claude Code CLI 對所有使用者共用的公開 client_id（不是機密資訊）
CLIENT_ID = "9d1c250a-e61b-44d9-88ed-5944d1962f5e"

MIN_REFRESH_SECONDS = 60          # 最短允許的更新頻率，避免被限流
DEFAULT_REFRESH_SECONDS = 180     # 預設每 3 分鐘更新一次
MAX_BACKOFF_SECONDS = 1800        # 被限流時最長退避到 30 分鐘
COUNTDOWN_TICK_SECONDS = 60       # 本機重算倒數的頻率（不發任何請求）
MAX_LABEL_CHARS = 34              # 顯示名稱過長時截斷，避免面板被撐寬

# ---------------------------------------------------------------------------
# 路徑處理：支援直接跑 .py，也支援 PyInstaller 打包後的 .exe
# ---------------------------------------------------------------------------
if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(sys.executable)
else:
    # Source lives under src/, while mutable runtime files stay at repo root.
    APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CONFIG_PATH = os.path.join(APP_DIR, "config.json")
LOG_PATH = os.path.join(APP_DIR, "widget_debug.log")


def log(msg):
    """把除錯訊息寫進檔案，方便回報問題時貼給我看。"""
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now().isoformat()}] {msg}\n")
    except Exception:
        pass


DEFAULT_CONFIG = {
    "accounts": [
        # 每個帳號都用專屬資料夾，不要指向 Claude Code 的預設 .claude ——
        # 那個資料夾會隨著你切換帳號而變動，而且本工具會把換發後的 token 寫回去。
        # label 留空表示自動用該帳號的 email 與方案別當顯示名稱。
        # 帳號數量不限，這裡列幾筆面板就顯示幾列；用不到的直接刪掉。
        {"label": "", "config_dir": "%USERPROFILE%\\.claude-account1"},
        {"label": "", "config_dir": "%USERPROFILE%\\.claude-account2"},
        {"label": "", "config_dir": "%USERPROFILE%\\.claude-account3"},
    ],
    # 「目前使用中」是指 `claude` 這個指令現在會用到的設定資料夾。留 None
    # 表示自動判斷（環境變數 CLAUDE_CONFIG_DIR，沒設就是預設的 ~/.claude）。
    "active_config_dir": None,
    "refresh_interval_seconds": DEFAULT_REFRESH_SECONDS,
    "window": {"x": None, "y": None},
    # 面板是否收合成只剩標題列；點一下標題就切換，關掉再開會維持上次的狀態。
    "collapsed": False,
}


def load_config():
    if not os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_CONFIG, f, ensure_ascii=False, indent=2)
        return json.loads(json.dumps(DEFAULT_CONFIG))
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    cfg.setdefault("active_config_dir", None)
    cfg.setdefault("refresh_interval_seconds", DEFAULT_REFRESH_SECONDS)
    cfg.setdefault("window", {"x": None, "y": None})
    cfg.setdefault("collapsed", False)
    return cfg


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception as e:
        log(f"寫入 config.json 失敗: {e}")


def credentials_path_for(config_dir):
    expanded = os.path.expandvars(os.path.expanduser(config_dir))
    return os.path.join(expanded, ".credentials.json")


def read_account_profile(config_dir):
    """讀出帳號的 email 與訂閱方案，用來當作面板上的顯示名稱。

    email 來自 <config_dir>/.claude.json 的 oauthAccount.emailAddress，
    方案別來自 .credentials.json 的 claudeAiOauth.subscriptionType。
    兩者都是 Claude Code 登入後留在本機的資料，不需要額外呼叫 API。
    任何一步讀不到就回 None，不讓顯示名稱把整個 UI 拖垮。
    """
    base = os.path.expandvars(os.path.expanduser(config_dir))
    email = None
    subscription = None
    try:
        with open(os.path.join(base, ".claude.json"), "r", encoding="utf-8") as f:
            account = json.load(f).get("oauthAccount") or {}
        email = account.get("emailAddress") or account.get("displayName")
    except Exception:
        pass
    try:
        with open(os.path.join(base, ".credentials.json"), "r", encoding="utf-8") as f:
            oauth = json.load(f).get("claudeAiOauth") or {}
        subscription = oauth.get("subscriptionType")
    except Exception:
        pass
    return email, subscription


def account_label(config_dir, override=None):
    """決定面板上顯示的帳號名稱。

    優先序：config.json 的 label -> 帳號 email -> 設定資料夾名稱。
    讀得到訂閱方案的話會接在後面，例如 "someone@example.com · pro"。
    """
    if override:
        return override
    email, subscription = read_account_profile(config_dir)
    name = email
    if not name:
        expanded = os.path.expandvars(os.path.expanduser(config_dir))
        name = os.path.basename(os.path.normpath(expanded)) or "帳號"
    if len(name) > MAX_LABEL_CHARS:
        name = name[: MAX_LABEL_CHARS - 1] + "…"
    if subscription:
        name = f"{name} · {subscription}"
    return name


def default_config_dir():
    """沒有設 CLAUDE_CONFIG_DIR 時，Claude Code 用的設定資料夾。"""
    return os.path.expanduser(os.path.join("~", ".claude"))


def read_profile_account(profile_path):
    """從 Claude Code 的 .claude.json 讀出 (accountUuid, emailAddress)。

    讀不到或格式不符就回 (None, None) —— 這只是拿來標示「使用中」，
    不值得為它讓整個面板掛掉。
    """
    try:
        with open(profile_path, "r", encoding="utf-8") as f:
            account = json.load(f).get("oauthAccount") or {}
    except Exception:
        return None, None
    if not isinstance(account, dict):
        return None, None
    return account.get("accountUuid"), account.get("emailAddress")


def read_account_identity(config_dir):
    """某個設定資料夾裡登入的是誰，回傳 (accountUuid, email)。"""
    base = os.path.expandvars(os.path.expanduser(config_dir))
    return read_profile_account(os.path.join(base, ".claude.json"))


def resolve_active_config_dir(override=None):
    """`claude` 指令現在實際會用到的設定資料夾。

    優先序：config.json 的 active_config_dir -> 環境變數 CLAUDE_CONFIG_DIR
    -> 預設的 ~/.claude。
    """
    raw = override or os.environ.get("CLAUDE_CONFIG_DIR")
    if not raw:
        return default_config_dir()
    return os.path.expandvars(os.path.expanduser(raw))


def same_path(a, b):
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def active_account_identity(override=None):
    """目前切換到的是哪個帳號，回傳 (accountUuid, email)。

    有設 CLAUDE_CONFIG_DIR 時，設定檔就在該資料夾底下；沒設的話 Claude Code
    是把它放在家目錄的 ~/.claude.json，而不是 ~/.claude/.claude.json，所以
    只有在指向預設資料夾時才多找一次家目錄，避免誤把預設帳號的身分套到
    其他資料夾上。
    """
    base = resolve_active_config_dir(override)
    identity = read_profile_account(os.path.join(base, ".claude.json"))
    if identity == (None, None) and same_path(base, default_config_dir()):
        identity = read_profile_account(
            os.path.join(os.path.expanduser("~"), ".claude.json")
        )
    return identity


def identities_match(a, b):
    """兩組 (accountUuid, email) 是不是同一個帳號。

    uuid 比 email 可靠（改顯示名稱、大小寫都不影響），兩邊都有 uuid 就只看
    uuid；缺了才退回比 email。兩者都判斷不出來時回 False，寧可不標也不要標錯。
    """
    uuid_a, email_a = a
    uuid_b, email_b = b
    if uuid_a and uuid_b:
        return uuid_a == uuid_b
    if email_a and email_b:
        return email_a.strip().lower() == email_b.strip().lower()
    return False


def parse_iso(ts):
    if not ts:
        return None
    try:
        ts = ts.replace("Z", "+00:00")
        return datetime.fromisoformat(ts)
    except Exception:
        return None


def format_countdown(reset_dt):
    if reset_dt is None:
        return "—"
    now = datetime.now(timezone.utc)
    delta = reset_dt - now
    total_seconds = int(delta.total_seconds())
    if total_seconds <= 0:
        return "即將重置"
    hours, rem = divmod(total_seconds, 3600)
    minutes = rem // 60
    if hours >= 24:
        days, hours = divmod(hours, 24)
        return f"{days}天{hours}小時後重置"
    if hours > 0:
        return f"{hours}小時{minutes}分後重置"
    return f"{minutes}分後重置"


class AccountState:
    """記錄單一帳號目前的狀態，讓 UI 有東西可以畫。"""

    def __init__(self, label, config_dir):
        self.label = label
        self.config_dir = config_dir
        self.cred_path = credentials_path_for(config_dir)
        # 面板上顯示帳號 email；log 只用資料夾名稱，這樣 widget_debug.log
        # 仍然可以直接貼給別人看而不會洩漏 email。
        self.display_name = account_label(config_dir, label)
        self.log_name = label or os.path.basename(
            os.path.normpath(os.path.expandvars(os.path.expanduser(config_dir)))
        ) or "帳號"
        # 用來跟「目前使用中」的帳號比對；每輪更新會重讀，因為使用者隨時
        # 可能在別的視窗 /login 換帳號。
        self.identity = read_account_identity(config_dir)
        self.is_active = False
        self.status = "loading"  # loading / ok / relogin / error / rate_limited
        self.five_hour = None    # 0~100
        self.seven_day = None    # 0~100
        self.five_hour_reset = None
        self.seven_day_reset = None
        self.message = ""
        self.backoff_seconds = 0
        self.retry_after_ts = 0.0  # 被限流後，早於這個時間點不重送請求


def load_credentials(cred_path):
    if not os.path.exists(cred_path):
        return None
    with open(cred_path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_credentials(cred_path, creds):
    with open(cred_path, "w", encoding="utf-8") as f:
        json.dump(creds, f, indent=2)


def refresh_access_token(cred_path, creds):
    """用 refreshToken 換一組新的 accessToken，並寫回檔案。失敗回傳 None。"""
    oauth = creds.get("claudeAiOauth", creds)
    refresh_token = oauth.get("refreshToken") or oauth.get("refresh_token")
    if not refresh_token:
        return None
    try:
        resp = requests.post(
            REFRESH_URL,
            json={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": CLIENT_ID,
            },
            timeout=15,
        )
        # 回應本文含新的 access/refresh token，只記狀態碼
        log(f"refresh status={resp.status_code}")
        if resp.status_code != 200:
            return None
        data = resp.json()
        # Anthropic 內部端點的欄位命名沒有公開文件，這裡兩種常見命名都嘗試
        new_access = data.get("access_token") or data.get("accessToken")
        new_refresh = data.get("refresh_token") or data.get("refreshToken")
        expires_in = data.get("expires_in") or data.get("expiresIn")
        expires_at = data.get("expires_at") or data.get("expiresAt")
        if not new_access:
            log("refresh 回應中找不到新的 access token")
            return None
        oauth["accessToken"] = new_access
        if new_refresh:
            oauth["refreshToken"] = new_refresh
        if expires_at:
            oauth["expiresAt"] = expires_at
        elif expires_in:
            oauth["expiresAt"] = int((time.time() + float(expires_in)) * 1000)
        creds["claudeAiOauth"] = oauth
        write_credentials(cred_path, creds)
        return new_access
    except Exception as e:
        log(f"refresh_access_token 例外: {e}\n{traceback.format_exc()}")
        return None


def fetch_usage(access_token):
    resp = requests.get(
        USAGE_URL,
        headers={
            "Authorization": f"Bearer {access_token}",
            "anthropic-beta": OAUTH_BETA_HEADER,
            "Content-Type": "application/json",
        },
        timeout=15,
    )
    return resp


def update_account(state: AccountState):
    """實際去抓一個帳號的用量，更新 state 內容（在背景執行緒呼叫）。"""
    try:
        creds = load_credentials(state.cred_path)
        if creds is None:
            state.status = "error"
            state.message = "找不到憑證檔，請先用這個帳號登入 Claude Code"
            return

        oauth = creds.get("claudeAiOauth", creds)
        access_token = oauth.get("accessToken") or oauth.get("access_token")
        expires_at = oauth.get("expiresAt") or oauth.get("expires_at")

        # 提早 5 分鐘視為快過期，主動換新
        needs_refresh = False
        if expires_at:
            try:
                if float(expires_at) < (time.time() * 1000) + 5 * 60 * 1000:
                    needs_refresh = True
            except Exception:
                pass

        if needs_refresh:
            new_token = refresh_access_token(state.cred_path, creds)
            if new_token:
                access_token = new_token

        if not access_token:
            state.status = "relogin"
            state.message = "沒有可用的登入權杖，請重新登入這個帳號"
            return

        resp = fetch_usage(access_token)

        if resp.status_code == 401 or resp.status_code == 403:
            # token 可能過期或權限不足，嘗試 refresh 一次再重試
            new_token = refresh_access_token(state.cred_path, creds)
            if new_token:
                resp = fetch_usage(new_token)
            if resp.status_code in (401, 403):
                state.status = "relogin"
                state.message = "登入權杖已失效，請重新登入這個帳號"
                return

        if resp.status_code == 429:
            state.status = "rate_limited"
            state.message = "被限流，稍後自動重試"
            state.backoff_seconds = min(
                MAX_BACKOFF_SECONDS, max(MIN_REFRESH_SECONDS * 2, state.backoff_seconds * 2 or 300)
            )
            state.retry_after_ts = time.time() + state.backoff_seconds
            return

        if resp.status_code != 200:
            state.status = "error"
            state.message = f"查詢失敗 (HTTP {resp.status_code})"
            log(f"[{state.log_name}] usage 查詢失敗: {resp.status_code} {resp.text[:300]}")
            return

        data = resp.json()
        state.backoff_seconds = 0
        state.retry_after_ts = 0.0

        five_hour = data.get("five_hour") or {}
        seven_day = data.get("seven_day") or {}

        state.five_hour = five_hour.get("utilization")
        state.five_hour_reset = parse_iso(five_hour.get("resets_at"))
        state.seven_day = seven_day.get("utilization")
        state.seven_day_reset = parse_iso(seven_day.get("resets_at"))
        state.status = "ok"
        state.message = ""

    except requests.exceptions.RequestException as e:
        state.status = "error"
        state.message = "網路連線失敗"
        log(f"[{state.log_name}] 網路錯誤: {e}")
    except Exception as e:
        state.status = "error"
        state.message = "發生未預期的錯誤"
        log(f"[{state.log_name}] 未預期錯誤: {e}\n{traceback.format_exc()}")


def should_skip_fetch(state: AccountState, now=None):
    """限流中的帳號在退避時間到期前先跳過，到期後一定要重送。

    早期版本只看 status == "rate_limited" 就永遠跳過，導致一旦被限流就
    再也不會重試（狀態沒有人清）。改成用 retry_after_ts 判斷。
    """
    if state.status != "rate_limited":
        return False
    if now is None:
        now = time.time()
    return now < state.retry_after_ts


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------
BG_COLOR = "#1e1f26"
FG_COLOR = "#e8e8ec"
DIM_COLOR = "#8a8b96"
BAR_BG = "#33343d"
BAR_WIDTH = 80          # 長條圖寬度（px），調小可以讓整個面板變窄
ACTIVE_COLOR = "#7aa2f7"     # 使用中帳號的名稱顏色
ACTIVE_BADGE_BG = "#2b3654"  # 「使用中」小標籤的底色
ACTIVE_BADGE_TEXT = "● 使用中"
HEADER_TEXT = "Claude 額度"
DRAG_THRESHOLD_PX = 4        # 位移小於這個距離就當成「點一下」而不是拖曳
COLLAPSE_MENU_INDEX = 0      # 右鍵選單裡「收起面板 / 展開面板」那一項的位置


def bar_color(pct):
    if pct is None:
        return DIM_COLOR
    if pct < 60:
        return "#4caf50"
    if pct < 85:
        return "#f0ad4e"
    return "#e05656"


def collapsed_summary(states):
    """收合時標題要顯示的文字與顏色：目前使用中那個帳號的 5 小時用量。

    使用中的帳號不在監看清單裡、或還沒查到資料時顯示 --%，不拿其他帳號的
    數字頂替 —— 否則看到的百分比其實不是自己正在用的那一個。
    """
    for state in states:
        if state.is_active and state.status == "ok" and state.five_hour is not None:
            return f"{HEADER_TEXT} {state.five_hour:.0f}%", bar_color(state.five_hour)
    return f"{HEADER_TEXT} --%", DIM_COLOR


def clamp_to_screen(x, y, win_w, win_h, screen_w, screen_h):
    """把視窗左上角座標夾在螢幕範圍內，回傳 (x, y)。

    面板的寬度會在首次查詢完成、倒數文字填進去之後變寬，如果原本就貼在
    螢幕右緣，變寬後右半邊會被推到畫面外，所以每次更新完都要重夾一次。
    """
    x = max(0, min(int(x), max(0, screen_w - win_w)))
    y = max(0, min(int(y), max(0, screen_h - win_h)))
    return x, y


class UsageWidget:
    def __init__(self):
        self.cfg = load_config()
        self.states = [
            AccountState(acc.get("label", ""), acc.get("config_dir", ""))
            for acc in self.cfg.get("accounts", [])
        ]

        # 面板一畫出來就要能標示使用中的帳號，不用等第一次查詢回來
        self.active_identity = (None, None)
        self._refresh_active_flags()

        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        try:
            self.root.attributes("-alpha", 0.94)
        except Exception:
            pass
        self.root.configure(bg=BG_COLOR)

        self.title_font = tkfont.Font(family="Segoe UI", size=9, weight="bold")
        self.label_font = tkfont.Font(family="Segoe UI", size=9)
        self.small_font = tkfont.Font(family="Segoe UI", size=8)

        # 一列一個 dict，順序跟 self.states 對齊。早期版本用 label 當 key，
        # 多個帳號取同名時會互相覆蓋。
        self.row_widgets = []
        # 面板是否只剩標題列。_build_ui 先照展開的樣子建好，最後才套用狀態。
        self.collapsed = bool(self.cfg.get("collapsed", False))
        self._build_ui()
        self._render_active_markers()
        self._place_window()

        # moved 用來分辨「點一下標題」跟「拖著標題移動視窗」
        self._drag_data = {"x": 0, "y": 0, "moved": False}
        self.root.bind("<ButtonPress-1>", self._start_drag)
        self.root.bind("<B1-Motion>", self._do_drag)
        self.root.bind("<ButtonRelease-1>", self._end_drag)

        self.menu = tk.Menu(self.root, tearoff=0)
        # 收合/展開固定放在第 COLLAPSE_MENU_INDEX 項，_apply_collapse 會改它的文字
        self.menu.add_command(label="收起面板", command=self._toggle_collapse)
        self.menu.add_command(label="立即重新整理", command=self.refresh_now)
        self.menu.add_command(label="結束程式", command=self.on_close)
        self.root.bind("<Button-3>", self._show_menu)

        # 選單建好之後才能套用，_apply_collapse 會去改上面那一項的文字
        self._apply_collapse()

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.refresh_now()
        # 倒數只依賴上次查到的 resets_at，可以在本機重算，不需要再打 API
        self.root.after(COUNTDOWN_TICK_SECONDS * 1000, self._tick_countdown)

    # -- 版面 --------------------------------------------------------------
    def _build_ui(self):
        outer = tk.Frame(self.root, bg=BG_COLOR, padx=10, pady=8)
        outer.pack()
        self.outer = outer

        # 標題列永遠留著：收合時整個面板就只剩這一行，點它可以再展開。
        self.header = tk.Label(
            outer, text=HEADER_TEXT, font=self.title_font, fg=FG_COLOR, bg=BG_COLOR
        )
        self.header.pack(anchor="w")
        self.header.bind("<ButtonRelease-1>", self._header_click)

        # 收合時把這一整塊 pack_forget 掉，視窗會自己縮成只剩標題列的大小。
        # pady 掛在 body 上而不是標題上，收合後才不會多出一截空白。
        body = tk.Frame(outer, bg=BG_COLOR)
        body.pack(anchor="w", pady=(6, 0))
        self.body = body

        # 只有在「目前使用中的帳號不在監看清單裡」時才顯示，平常收起來
        self.active_note = tk.Label(
            body, text="", font=self.small_font, fg=DIM_COLOR, bg=BG_COLOR
        )
        self.active_note.grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 4))
        self.active_note.grid_remove()

        row = 1
        for state in self.states:
            # 名稱跟「使用中」標籤放在同一個 Frame 裡，這樣標籤不會佔到長條圖
            # 那一欄的格線寬度。
            name_row = tk.Frame(body, bg=BG_COLOR)
            # columnspan 要涵蓋整列，否則較長的帳號名稱會把長條圖那一欄撐寬
            name_row.grid(row=row, column=0, columnspan=4, sticky="w", pady=(4, 0))
            name_label = tk.Label(
                name_row, text=state.display_name, font=self.label_font, fg=FG_COLOR, bg=BG_COLOR
            )
            name_label.pack(side="left")
            active_badge = tk.Label(
                name_row, text=ACTIVE_BADGE_TEXT, font=self.small_font,
                fg=ACTIVE_COLOR, bg=ACTIVE_BADGE_BG, padx=4,
            )
            # 先不 pack，等 _render_active_markers 決定要不要放上去
            row += 1

            five_bar, five_pct_label, five_reset_label = self._make_bar_row(body, row, "5hr")
            row += 1
            seven_bar, seven_pct_label, seven_reset_label = self._make_bar_row(body, row, "7天")
            row += 1

            status_label = tk.Label(
                body, text="", font=self.small_font, fg="#e05656", bg=BG_COLOR, wraplength=180,
                justify="left",
            )
            status_label.grid(row=row, column=0, columnspan=4, sticky="w")
            row += 1

            self.row_widgets.append({
                "name": name_label,
                "badge": active_badge,
                "five_bar": five_bar,
                "five_pct": five_pct_label,
                "five_reset": five_reset_label,
                "seven_bar": seven_bar,
                "seven_pct": seven_pct_label,
                "seven_reset": seven_reset_label,
                "status": status_label,
            })

        footer = tk.Label(
            body, text="拖曳移動・點標題收合・右鍵選單", font=self.small_font,
            fg=DIM_COLOR, bg=BG_COLOR,
        )
        footer.grid(row=row, column=0, columnspan=4, sticky="w", pady=(6, 0))

    def _make_bar_row(self, parent, row, tag):
        tag_label = tk.Label(
            parent, text=tag, font=self.small_font, fg=DIM_COLOR, bg=BG_COLOR, width=4, anchor="w"
        )
        tag_label.grid(row=row, column=0, sticky="w")

        bar_canvas = tk.Canvas(
            parent, width=BAR_WIDTH, height=10, bg=BAR_BG, highlightthickness=0
        )
        bar_canvas.grid(row=row, column=1, sticky="w", padx=(4, 4))

        pct_label = tk.Label(
            parent, text="--%", font=self.small_font, fg=FG_COLOR, bg=BG_COLOR, width=5
        )
        pct_label.grid(row=row, column=2, sticky="w")

        reset_label = tk.Label(
            parent, text="", font=self.small_font, fg=DIM_COLOR, bg=BG_COLOR
        )
        reset_label.grid(row=row, column=3, sticky="w", padx=(4, 0))

        return bar_canvas, pct_label, reset_label

    def _draw_bar(self, canvas, pct):
        canvas.delete("all")
        w = int(canvas["width"])
        h = int(canvas["height"])
        canvas.create_rectangle(0, 0, w, h, fill=BAR_BG, outline="")
        if pct is not None:
            fill_w = max(0, min(w, int(w * pct / 100)))
            canvas.create_rectangle(0, 0, fill_w, h, fill=bar_color(pct), outline="")

    # -- 視窗位置 / 拖曳 -----------------------------------------------------
    def _place_window(self):
        self.root.update_idletasks()
        pos = self.cfg.get("window", {})
        x, y = pos.get("x"), pos.get("y")
        if x is None or y is None:
            x = self.root.winfo_screenwidth() - self.root.winfo_reqwidth() - 20
            y = 20
        # 只指定位置、不指定尺寸，視窗才會跟著內容自動變寬。重置倒數的文字
        # 是首次查詢完成後才填進去的，一開始就把寬度鎖死會讓它被切掉。
        self.root.geometry(f"+{int(x)}+{int(y)}")

    def _fit_on_screen(self):
        """內容變寬之後，確認視窗沒有被推出螢幕邊界。"""
        self.root.update_idletasks()
        cur_x, cur_y = self.root.winfo_x(), self.root.winfo_y()
        x, y = clamp_to_screen(
            cur_x,
            cur_y,
            self.root.winfo_reqwidth(),
            self.root.winfo_reqheight(),
            self.root.winfo_screenwidth(),
            self.root.winfo_screenheight(),
        )
        if (x, y) != (cur_x, cur_y):
            self.root.geometry(f"+{x}+{y}")

    def _start_drag(self, event):
        self._drag_data["x"] = event.x
        self._drag_data["y"] = event.y
        self._drag_data["moved"] = False

    def _do_drag(self, event):
        dx = event.x - self._drag_data["x"]
        dy = event.y - self._drag_data["y"]
        # 按下去手會微微晃到，超過門檻才算真的在拖曳，否則點標題會變成移動視窗
        if abs(dx) >= DRAG_THRESHOLD_PX or abs(dy) >= DRAG_THRESHOLD_PX:
            self._drag_data["moved"] = True
        if not self._drag_data["moved"]:
            return
        self.root.geometry(f"+{self.root.winfo_x() + dx}+{self.root.winfo_y() + dy}")

    def _end_drag(self, event):
        if not self._drag_data["moved"]:
            # 收合之後整個面板就只剩標題列那一小塊（含四周留白），點哪裡都
            # 當成要展開；標題本身的點擊在 _header_click 就處理掉了，不會重複。
            if self.collapsed:
                self._toggle_collapse()
            return
        self.cfg["window"] = {"x": self.root.winfo_x(), "y": self.root.winfo_y()}
        save_config(self.cfg)

    # -- 收合 / 展開 ---------------------------------------------------------
    def _header_click(self, event=None):
        """放開滑鼠時才判斷：沒有拖動過，就把它當成點一下標題。"""
        if self._drag_data["moved"]:
            return None
        self._toggle_collapse()
        return "break"

    def _toggle_collapse(self):
        self.collapsed = not self.collapsed
        self._apply_collapse()
        self.cfg["collapsed"] = self.collapsed
        save_config(self.cfg)

    def _apply_collapse(self):
        """依 self.collapsed 決定顯示整個面板，還是只留標題列。"""
        if self.collapsed:
            self.body.pack_forget()
        else:
            self.body.pack(anchor="w", pady=(6, 0))
        self.menu.entryconfigure(
            COLLAPSE_MENU_INDEX, label="展開面板" if self.collapsed else "收起面板"
        )
        self._render_header()
        self._fit_on_screen()

    def _render_header(self):
        """收合時標題改成「Claude 額度 22%」，展開時就是原本的標題。"""
        if self.collapsed:
            text, color = collapsed_summary(self.states)
        else:
            text, color = HEADER_TEXT, FG_COLOR
        self.header.config(text=text, fg=color)

    def _show_menu(self, event):
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    # -- 更新資料 ------------------------------------------------------------
    def refresh_now(self):
        threading.Thread(target=self._fetch_all, daemon=True).start()

    def _fetch_all(self):
        now = time.time()
        for state in self.states:
            if should_skip_fetch(state, now):
                continue
            update_account(state)
        # 使用者可能在別的視窗 /login 換帳號，所以每輪都重讀一次；純讀本機
        # 檔案，不會多發任何請求。
        self._refresh_active_flags()
        self.root.after(0, self._update_ui)

    def _update_ui(self):
        for state, widgets in zip(self.states, self.row_widgets):
            if state.status == "ok":
                self._draw_bar(widgets["five_bar"], state.five_hour)
                widgets["five_pct"].config(
                    text=f"{state.five_hour:.0f}%" if state.five_hour is not None else "--%"
                )
                self._draw_bar(widgets["seven_bar"], state.seven_day)
                widgets["seven_pct"].config(
                    text=f"{state.seven_day:.0f}%" if state.seven_day is not None else "--%"
                )
                widgets["status"].config(text="")
            else:
                widgets["status"].config(text=state.message or "尚無資料")

        self._render_active_markers()
        self._render_countdowns()
        self._render_header()
        self._fit_on_screen()

        interval = self._next_interval()
        self.root.after(interval * 1000, self.refresh_now)

    def _refresh_active_flags(self):
        """重新判斷哪一個監看中的帳號，是現在 `claude` 指令會用到的那一個。"""
        self.active_identity = active_account_identity(self.cfg.get("active_config_dir"))
        for state in self.states:
            state.identity = read_account_identity(state.config_dir)
            state.is_active = identities_match(state.identity, self.active_identity)

    def _render_active_markers(self):
        """把「使用中」標籤畫到對應的那一列上。"""
        matched = False
        for state, widgets in zip(self.states, self.row_widgets):
            if state.is_active:
                widgets["name"].config(fg=ACTIVE_COLOR)
                widgets["badge"].pack(side="left", padx=(6, 0))
                matched = True
            else:
                widgets["name"].config(fg=FG_COLOR)
                widgets["badge"].pack_forget()
        self._render_active_note(matched)

    def _render_active_note(self, matched):
        """切換到的帳號不在監看清單裡時，在標題底下補一行說明。

        沒有這一行的話，畫面上不會有任何標籤，分不出是偵測失敗還是那個
        帳號根本沒被監看。
        """
        email = self.active_identity[1]
        if matched or not email:
            self.active_note.grid_remove()
            return
        if len(email) > MAX_LABEL_CHARS:
            email = email[: MAX_LABEL_CHARS - 1] + "…"
        self.active_note.config(text=f"目前使用中：{email}（未在監看清單）")
        self.active_note.grid()

    def _render_countdowns(self):
        """只重畫倒數文字。純本機計算，不會發出任何網路請求。"""
        for state, widgets in zip(self.states, self.row_widgets):
            if state.status != "ok":
                continue
            widgets["five_reset"].config(text=format_countdown(state.five_hour_reset))
            widgets["seven_reset"].config(text=format_countdown(state.seven_day_reset))

    def _tick_countdown(self):
        """每分鐘重算一次倒數，跟網路輪詢的週期各自獨立。"""
        self._render_countdowns()
        self._fit_on_screen()
        self.root.after(COUNTDOWN_TICK_SECONDS * 1000, self._tick_countdown)

    def _next_interval(self):
        # 固定用設定的間隔喚醒；被限流的帳號會在 _fetch_all 裡自己跳過，
        # 退避時間一到就跟著下一次 tick 重試，不會拖慢其他正常帳號。
        return max(MIN_REFRESH_SECONDS, int(self.cfg.get("refresh_interval_seconds", DEFAULT_REFRESH_SECONDS)))

    def on_close(self):
        self.cfg["window"] = {"x": self.root.winfo_x(), "y": self.root.winfo_y()}
        save_config(self.cfg)
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    log("=== widget 啟動 ===")
    app = UsageWidget()
    app.run()


if __name__ == "__main__":
    main()
