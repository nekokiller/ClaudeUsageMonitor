# -*- coding: utf-8 -*-
"""
Claude Usage Widget 離線煙霧測試
================================
完全不碰網路、不碰真實的 .credentials.json、不開任何 Tk 視窗。
所有 HTTP 呼叫都被替身攔截，測試會在有真實請求送出時直接失敗。

執行方式（不需要安裝 requests 或 pytest）：

    python -m unittest discover -s tests -v

或用專案的虛擬環境：

    .\\.venv\\Scripts\\python.exe -m unittest discover -s tests -v
"""

import json
import os
import sys
import time
import types
import unittest
from datetime import datetime, timedelta, timezone
from tempfile import TemporaryDirectory

# --- 讓煙霧測試在沒安裝 requests 的環境也能跑：塞一個最小替身 -------------
try:  # pragma: no cover - 取決於執行環境
    import requests  # noqa: F401
except ImportError:  # pragma: no cover
    _stub = types.ModuleType("requests")
    _exc = types.ModuleType("requests.exceptions")

    class _RequestException(Exception):
        pass

    _exc.RequestException = _RequestException
    _stub.exceptions = _exc

    def _no_network(*args, **kwargs):
        raise AssertionError("離線測試不應該送出真實請求")

    _stub.get = _no_network
    _stub.post = _no_network
    sys.modules["requests"] = _stub
    sys.modules["requests.exceptions"] = _exc

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
)

import widget  # noqa: E402

REQUEST_EXCEPTIONS = widget.requests.exceptions


# ---------------------------------------------------------------------------
# 測試替身
# ---------------------------------------------------------------------------
class FakeResponse:
    def __init__(self, status_code, payload=None, text=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.text = text if text is not None else json.dumps(self._payload)

    def json(self):
        return self._payload


class FakeRequests:
    """依序回傳預先排好的回應；沒排到就讓測試失敗。"""

    exceptions = REQUEST_EXCEPTIONS

    def __init__(self, get_results=None, post_results=None):
        self.get_results = list(get_results or [])
        self.post_results = list(post_results or [])
        self.get_calls = []
        self.post_calls = []

    def _take(self, queue, kind, args, kwargs):
        if not queue:
            raise AssertionError(f"未預期的 {kind} 請求: args={args} kwargs={kwargs}")
        result = queue.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    def get(self, *args, **kwargs):
        self.get_calls.append((args, kwargs))
        return self._take(self.get_results, "GET", args, kwargs)

    def post(self, *args, **kwargs):
        self.post_calls.append((args, kwargs))
        return self._take(self.post_results, "POST", args, kwargs)


class WidgetTestCase(unittest.TestCase):
    """把 config / log / requests 全部導向暫存目錄與替身。"""

    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.tmpdir = self._tmp.name
        self.addCleanup(self._tmp.cleanup)

        self._orig = (widget.CONFIG_PATH, widget.LOG_PATH, widget.requests)
        widget.CONFIG_PATH = os.path.join(self.tmpdir, "config.json")
        widget.LOG_PATH = os.path.join(self.tmpdir, "widget_debug.log")
        # 預設不允許任何請求，個別測試再用 set_requests() 排隊
        widget.requests = FakeRequests()
        self.addCleanup(self._restore)

    def _restore(self):
        widget.CONFIG_PATH, widget.LOG_PATH, widget.requests = self._orig

    def set_requests(self, get_results=None, post_results=None):
        widget.requests = FakeRequests(get_results, post_results)
        return widget.requests

    def read_log(self):
        if not os.path.exists(widget.LOG_PATH):
            return ""
        with open(widget.LOG_PATH, encoding="utf-8") as f:
            return f.read()

    def write_creds(self, name="acct", access="tok-abc", refresh="ref-abc", expires_at=None,
                    subscription=None):
        """建立一個假的 <config_dir>/.credentials.json，回傳 config_dir。"""
        config_dir = os.path.join(self.tmpdir, name)
        os.makedirs(config_dir, exist_ok=True)
        oauth = {"accessToken": access, "refreshToken": refresh}
        if expires_at is not None:
            oauth["expiresAt"] = expires_at
        if subscription is not None:
            oauth["subscriptionType"] = subscription
        with open(os.path.join(config_dir, ".credentials.json"), "w", encoding="utf-8") as f:
            json.dump({"claudeAiOauth": oauth}, f)
        return config_dir

    def write_profile(self, config_dir, email=None, display_name=None, raw=None,
                      account_uuid=None):
        """建立一個假的 <config_dir>/.claude.json，回傳 config_dir。"""
        os.makedirs(config_dir, exist_ok=True)
        path = os.path.join(config_dir, ".claude.json")
        if raw is not None:
            with open(path, "w", encoding="utf-8") as f:
                f.write(raw)
            return config_dir
        account = {}
        if account_uuid is not None:
            account["accountUuid"] = account_uuid
        if email is not None:
            account["emailAddress"] = email
        if display_name is not None:
            account["displayName"] = display_name
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"oauthAccount": account, "userID": "x" * 8}, f)
        return config_dir

    def make_state(self, **kwargs):
        return widget.AccountState("測試帳號", self.write_creds(**kwargs))


USAGE_OK = {
    "five_hour": {"utilization": 42.5, "resets_at": "2026-08-29T12:00:00Z"},
    "seven_day": {"utilization": 88, "resets_at": "2026-09-02T00:00:00Z"},
}


# ---------------------------------------------------------------------------
# 純函式
# ---------------------------------------------------------------------------
class TestPureHelpers(unittest.TestCase):
    def test_parse_iso_handles_z_suffix(self):
        dt = widget.parse_iso("2026-08-29T12:00:00Z")
        self.assertEqual(dt, datetime(2026, 8, 29, 12, 0, tzinfo=timezone.utc))

    def test_parse_iso_handles_offset(self):
        dt = widget.parse_iso("2026-08-29T12:00:00+08:00")
        self.assertEqual(dt.utcoffset(), timedelta(hours=8))

    def test_parse_iso_returns_none_for_bad_input(self):
        for bad in (None, "", "not-a-date", 12345):
            self.assertIsNone(widget.parse_iso(bad), bad)

    def test_format_countdown_none(self):
        self.assertEqual(widget.format_countdown(None), "—")

    def test_format_countdown_past_is_imminent(self):
        past = datetime.now(timezone.utc) - timedelta(minutes=5)
        self.assertEqual(widget.format_countdown(past), "即將重置")

    def test_format_countdown_minutes(self):
        soon = datetime.now(timezone.utc) + timedelta(minutes=30, seconds=5)
        self.assertEqual(widget.format_countdown(soon), "30分後重置")

    def test_format_countdown_hours(self):
        later = datetime.now(timezone.utc) + timedelta(hours=3, minutes=15, seconds=5)
        self.assertEqual(widget.format_countdown(later), "3小時15分後重置")

    def test_format_countdown_days(self):
        later = datetime.now(timezone.utc) + timedelta(days=2, hours=4, seconds=5)
        self.assertEqual(widget.format_countdown(later), "2天4小時後重置")

    def test_bar_color_thresholds(self):
        self.assertEqual(widget.bar_color(None), widget.DIM_COLOR)
        self.assertEqual(widget.bar_color(0), "#4caf50")
        self.assertEqual(widget.bar_color(59.9), "#4caf50")
        self.assertEqual(widget.bar_color(60), "#f0ad4e")
        self.assertEqual(widget.bar_color(84.9), "#f0ad4e")
        self.assertEqual(widget.bar_color(85), "#e05656")
        self.assertEqual(widget.bar_color(100), "#e05656")

    def test_clamp_to_screen_leaves_fitting_window_alone(self):
        self.assertEqual(widget.clamp_to_screen(100, 50, 240, 180, 1920, 1080), (100, 50))

    def test_clamp_to_screen_pulls_back_overflowing_window(self):
        # 貼在右緣的面板變寬之後，右半邊會超出螢幕 -> 要往左拉回來
        self.assertEqual(widget.clamp_to_screen(1800, 20, 240, 180, 1920, 1080), (1680, 20))
        self.assertEqual(widget.clamp_to_screen(100, 1000, 240, 180, 1920, 1080), (100, 900))

    def test_clamp_to_screen_rejects_negative(self):
        self.assertEqual(widget.clamp_to_screen(-50, -10, 240, 180, 1920, 1080), (0, 0))

    def test_clamp_to_screen_handles_window_larger_than_screen(self):
        self.assertEqual(widget.clamp_to_screen(10, 10, 3000, 2000, 1920, 1080), (0, 0))

    def test_credentials_path_appends_filename(self):
        path = widget.credentials_path_for(os.path.join("C:", "somewhere"))
        self.assertTrue(path.endswith(".credentials.json"))

    def test_credentials_path_expands_env_var(self):
        os.environ["WIDGET_TEST_HOME"] = os.path.join("C:", "fake-home")
        self.addCleanup(os.environ.pop, "WIDGET_TEST_HOME", None)
        raw = "%WIDGET_TEST_HOME%" if sys.platform == "win32" else "$WIDGET_TEST_HOME"
        path = widget.credentials_path_for(raw)
        self.assertNotIn("WIDGET_TEST_HOME", path)
        self.assertIn("fake-home", path)


# ---------------------------------------------------------------------------
# 設定檔
# ---------------------------------------------------------------------------
class TestConfig(WidgetTestCase):
    def test_creates_default_config_when_missing(self):
        cfg = widget.load_config()
        self.assertTrue(os.path.exists(widget.CONFIG_PATH))
        self.assertEqual(len(cfg["accounts"]), 3)
        self.assertEqual(cfg["refresh_interval_seconds"], widget.DEFAULT_REFRESH_SECONDS)

    def test_default_config_is_not_shared_mutable_state(self):
        cfg = widget.load_config()
        cfg["accounts"][0]["config_dir"] = "被改掉了"
        self.assertEqual(
            widget.DEFAULT_CONFIG["accounts"][0]["config_dir"],
            "%USERPROFILE%\\.claude-account1",
        )

    def test_default_labels_are_blank_so_they_are_derived(self):
        # 空 label 代表「自動用帳號 email 當顯示名稱」
        self.assertEqual(
            [a["label"] for a in widget.load_config()["accounts"]], ["", "", ""]
        )

    def test_default_accounts_avoid_shared_claude_dir(self):
        # 預設資料夾必須都是專屬的 accountN。指向 Claude Code 共用的
        # .claude 會讀到隨時在切換的帳號，而且本工具會把新 token 寫回該檔案。
        dirs = [a["config_dir"] for a in widget.load_config()["accounts"]]
        self.assertNotIn("%USERPROFILE%\\.claude", dirs)
        self.assertEqual(
            dirs,
            [
                "%USERPROFILE%\\.claude-account1",
                "%USERPROFILE%\\.claude-account2",
                "%USERPROFILE%\\.claude-account3",
            ],
        )

    def test_fills_in_missing_keys(self):
        with open(widget.CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump({"accounts": [{"label": "只有帳號", "config_dir": "X"}]}, f)
        cfg = widget.load_config()
        self.assertEqual(cfg["refresh_interval_seconds"], widget.DEFAULT_REFRESH_SECONDS)
        self.assertEqual(cfg["window"], {"x": None, "y": None})
        # 舊的 config.json 沒有這個鍵，要補成「展開」而不是變成 None
        self.assertIs(cfg["collapsed"], False)

    def test_save_config_roundtrip(self):
        widget.save_config({"accounts": [], "window": {"x": 12, "y": 34}})
        cfg = widget.load_config()
        self.assertEqual(cfg["window"], {"x": 12, "y": 34})


# ---------------------------------------------------------------------------
# 面板上的帳號顯示名稱
# ---------------------------------------------------------------------------
class TestAccountLabel(WidgetTestCase):
    def test_reads_email_and_subscription(self):
        d = self.write_creds(name="a1", subscription="pro")
        self.write_profile(d, email="someone@example.com")
        self.assertEqual(
            widget.read_account_profile(d), ("someone@example.com", "pro")
        )

    def test_missing_files_return_nothing(self):
        self.assertEqual(
            widget.read_account_profile(os.path.join(self.tmpdir, "nope")), (None, None)
        )

    def test_malformed_json_is_tolerated(self):
        d = self.write_creds(name="broken")
        self.write_profile(d, raw="{ 這不是 JSON")
        self.assertEqual(widget.read_account_profile(d), (None, None))

    def test_label_combines_email_and_plan(self):
        d = self.write_creds(name="a2", subscription="max")
        self.write_profile(d, email="someone@example.com")
        self.assertEqual(widget.account_label(d), "someone@example.com · max")

    def test_label_without_subscription(self):
        d = self.write_creds(name="a3")
        self.write_profile(d, email="someone@example.com")
        self.assertEqual(widget.account_label(d), "someone@example.com")

    def test_label_falls_back_to_display_name(self):
        d = self.write_creds(name="a4")
        self.write_profile(d, display_name="Some One")
        self.assertEqual(widget.account_label(d), "Some One")

    def test_label_falls_back_to_folder_name(self):
        d = self.write_creds(name=".claude-account7")
        self.assertEqual(widget.account_label(d), ".claude-account7")

    def test_explicit_label_wins(self):
        d = self.write_creds(name="a5", subscription="pro")
        self.write_profile(d, email="someone@example.com")
        self.assertEqual(widget.account_label(d, "我的主帳號"), "我的主帳號")

    def test_long_email_is_truncated(self):
        d = self.write_creds(name="a6")
        self.write_profile(d, email="a" * 60 + "@example.com")
        label = widget.account_label(d)
        self.assertEqual(len(label), widget.MAX_LABEL_CHARS)
        self.assertTrue(label.endswith("…"))

    def test_state_shows_email_but_logs_folder_name(self):
        d = self.write_creds(name=".claude-account9", subscription="pro")
        self.write_profile(d, email="someone@example.com")
        state = widget.AccountState("", d)
        self.assertEqual(state.display_name, "someone@example.com · pro")
        # log 不該帶出 email，否則 widget_debug.log 就不能直接貼給別人看
        self.assertEqual(state.log_name, ".claude-account9")

    def test_state_log_name_uses_explicit_label(self):
        d = self.write_creds(name="a7")
        state = widget.AccountState("主帳號", d)
        self.assertEqual(state.display_name, "主帳號")
        self.assertEqual(state.log_name, "主帳號")


# ---------------------------------------------------------------------------
# 「目前使用中」的帳號判斷
# ---------------------------------------------------------------------------
class TestActiveAccount(WidgetTestCase):
    def setUp(self):
        super().setUp()
        # 測試不該讀到跑測試這台機器上真正的 ~/.claude
        for key in ("CLAUDE_CONFIG_DIR", "HOME", "USERPROFILE"):
            self._patch_env(key)
        fake_home = os.path.join(self.tmpdir, "home")
        os.makedirs(fake_home, exist_ok=True)
        os.environ["HOME"] = fake_home
        os.environ["USERPROFILE"] = fake_home
        self.home = fake_home

    def _patch_env(self, key):
        old = os.environ.get(key)
        self.addCleanup(
            lambda k=key, v=old: os.environ.__setitem__(k, v)
            if v is not None
            else os.environ.pop(k, None)
        )
        os.environ.pop(key, None)

    def write_home_profile(self, **kwargs):
        """模擬沒設 CLAUDE_CONFIG_DIR 時的 ~/.claude.json（在家目錄，不在 .claude 裡）。"""
        path = os.path.join(self.home, ".claude.json")
        account = {}
        if kwargs.get("account_uuid"):
            account["accountUuid"] = kwargs["account_uuid"]
        if kwargs.get("email"):
            account["emailAddress"] = kwargs["email"]
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"oauthAccount": account}, f)
        return path

    # -- 讀取身分 --------------------------------------------------------
    def test_read_identity_from_config_dir(self):
        d = self.write_creds(name="a1")
        self.write_profile(d, email="a@example.com", account_uuid="uuid-a")
        self.assertEqual(widget.read_account_identity(d), ("uuid-a", "a@example.com"))

    def test_read_identity_missing_file(self):
        self.assertEqual(
            widget.read_account_identity(os.path.join(self.tmpdir, "nope")), (None, None)
        )

    def test_read_identity_tolerates_malformed_json(self):
        d = self.write_creds(name="broken2")
        self.write_profile(d, raw="{ 壞掉的 JSON")
        self.assertEqual(widget.read_account_identity(d), (None, None))

    def test_read_identity_tolerates_wrong_shape(self):
        d = os.path.join(self.tmpdir, "weird")
        self.write_profile(d, raw='{"oauthAccount": "不是物件"}')
        self.assertEqual(widget.read_account_identity(d), (None, None))

    # -- 使用中的資料夾 ---------------------------------------------------
    def test_active_dir_defaults_to_home_claude(self):
        self.assertTrue(
            widget.same_path(
                widget.resolve_active_config_dir(), os.path.join(self.home, ".claude")
            )
        )

    def test_active_dir_follows_env_var(self):
        os.environ["CLAUDE_CONFIG_DIR"] = os.path.join(self.tmpdir, "envdir")
        self.assertTrue(
            widget.same_path(
                widget.resolve_active_config_dir(), os.path.join(self.tmpdir, "envdir")
            )
        )

    def test_config_override_beats_env_var(self):
        os.environ["CLAUDE_CONFIG_DIR"] = os.path.join(self.tmpdir, "envdir")
        override = os.path.join(self.tmpdir, "chosen")
        self.assertTrue(
            widget.same_path(widget.resolve_active_config_dir(override), override)
        )

    # -- 使用中的身分 -----------------------------------------------------
    def test_active_identity_falls_back_to_home_profile(self):
        # 預設資料夾底下只有憑證，帳號資訊在家目錄的 ~/.claude.json
        os.makedirs(os.path.join(self.home, ".claude"), exist_ok=True)
        self.write_home_profile(account_uuid="uuid-home", email="home@example.com")
        self.assertEqual(
            widget.active_account_identity(), ("uuid-home", "home@example.com")
        )

    def test_active_identity_prefers_config_dir_profile(self):
        d = os.path.join(self.home, ".claude")
        self.write_profile(d, email="inside@example.com", account_uuid="uuid-inside")
        self.write_home_profile(account_uuid="uuid-home", email="home@example.com")
        self.assertEqual(
            widget.active_account_identity(), ("uuid-inside", "inside@example.com")
        )

    def test_non_default_dir_does_not_borrow_home_profile(self):
        """指定了別的資料夾卻讀不到，就該回空的，不能拿預設帳號來頂。"""
        self.write_home_profile(account_uuid="uuid-home", email="home@example.com")
        override = os.path.join(self.tmpdir, "empty-dir")
        self.assertEqual(widget.active_account_identity(override), (None, None))

    def test_active_identity_unknown_when_nothing_logged_in(self):
        self.assertEqual(widget.active_account_identity(), (None, None))

    # -- 比對 -------------------------------------------------------------
    def test_match_by_uuid(self):
        self.assertTrue(
            widget.identities_match(("uuid-a", "a@example.com"), ("uuid-a", "b@example.com"))
        )

    def test_uuid_mismatch_wins_over_same_email(self):
        self.assertFalse(
            widget.identities_match(("uuid-a", "same@example.com"), ("uuid-b", "same@example.com"))
        )

    def test_match_by_email_when_uuid_missing(self):
        self.assertTrue(
            widget.identities_match((None, " Same@Example.com "), ("uuid-b", "same@example.com"))
        )

    def test_no_match_without_any_identity(self):
        self.assertFalse(widget.identities_match((None, None), ("uuid-b", "b@example.com")))
        self.assertFalse(widget.identities_match((None, None), (None, None)))

    def test_state_carries_identity_and_starts_inactive(self):
        d = self.write_creds(name="a2")
        self.write_profile(d, email="a@example.com", account_uuid="uuid-a")
        state = widget.AccountState("", d)
        self.assertEqual(state.identity, ("uuid-a", "a@example.com"))
        self.assertFalse(state.is_active)


# ---------------------------------------------------------------------------
# update_account 的各種分支
# ---------------------------------------------------------------------------
class TestUpdateAccount(WidgetTestCase):
    def test_missing_credentials_file(self):
        state = widget.AccountState("沒登入", os.path.join(self.tmpdir, "nonexistent"))
        widget.update_account(state)
        self.assertEqual(state.status, "error")
        self.assertIn("找不到憑證檔", state.message)

    def test_no_access_token_asks_for_relogin(self):
        state = self.make_state(access="", refresh="")
        widget.update_account(state)
        self.assertEqual(state.status, "relogin")
        self.assertIn("重新登入", state.message)

    def test_successful_fetch_parses_payload(self):
        state = self.make_state()
        fake = self.set_requests(get_results=[FakeResponse(200, USAGE_OK)])
        widget.update_account(state)

        self.assertEqual(state.status, "ok")
        self.assertEqual(state.message, "")
        self.assertEqual(state.five_hour, 42.5)
        self.assertEqual(state.seven_day, 88)
        self.assertEqual(state.five_hour_reset, datetime(2026, 8, 29, 12, tzinfo=timezone.utc))
        self.assertEqual(state.seven_day_reset, datetime(2026, 9, 2, 0, tzinfo=timezone.utc))
        # 有帶對授權標頭
        headers = fake.get_calls[0][1]["headers"]
        self.assertEqual(headers["Authorization"], "Bearer tok-abc")
        self.assertEqual(headers["anthropic-beta"], widget.OAUTH_BETA_HEADER)

    def test_missing_usage_fields_do_not_crash(self):
        state = self.make_state()
        self.set_requests(get_results=[FakeResponse(200, {})])
        widget.update_account(state)
        self.assertEqual(state.status, "ok")
        self.assertIsNone(state.five_hour)
        self.assertIsNone(state.seven_day)

    def test_expiring_token_is_refreshed_before_request(self):
        # 2 分鐘後過期 -> 落在「提早 5 分鐘換新」的範圍內
        soon_ms = int((time.time() + 120) * 1000)
        state = self.make_state(expires_at=soon_ms)
        fake = self.set_requests(
            get_results=[FakeResponse(200, USAGE_OK)],
            post_results=[FakeResponse(200, {"access_token": "tok-new", "expires_in": 3600})],
        )
        widget.update_account(state)

        self.assertEqual(state.status, "ok")
        self.assertEqual(len(fake.post_calls), 1)
        self.assertEqual(fake.get_calls[0][1]["headers"]["Authorization"], "Bearer tok-new")
        # 新 token 有寫回憑證檔
        with open(state.cred_path, encoding="utf-8") as f:
            saved = json.load(f)
        self.assertEqual(saved["claudeAiOauth"]["accessToken"], "tok-new")

    def test_401_refreshes_then_retries(self):
        state = self.make_state()
        fake = self.set_requests(
            get_results=[FakeResponse(401, text="unauthorized"), FakeResponse(200, USAGE_OK)],
            post_results=[FakeResponse(200, {"access_token": "tok-new"})],
        )
        widget.update_account(state)
        self.assertEqual(state.status, "ok")
        self.assertEqual(len(fake.get_calls), 2)
        self.assertEqual(fake.get_calls[1][1]["headers"]["Authorization"], "Bearer tok-new")

    def test_401_with_failed_refresh_asks_for_relogin(self):
        state = self.make_state()
        self.set_requests(
            get_results=[FakeResponse(401, text="unauthorized")],
            post_results=[FakeResponse(400, text="invalid_grant")],
        )
        widget.update_account(state)
        self.assertEqual(state.status, "relogin")
        self.assertIn("重新登入", state.message)

    def test_http_error_reports_status_code(self):
        state = self.make_state()
        self.set_requests(get_results=[FakeResponse(500, text="boom")])
        widget.update_account(state)
        self.assertEqual(state.status, "error")
        self.assertEqual(state.message, "查詢失敗 (HTTP 500)")
        self.assertIn("500", self.read_log())

    def test_network_error_is_friendly(self):
        state = self.make_state()
        self.set_requests(
            get_results=[REQUEST_EXCEPTIONS.RequestException("no route to host")]
        )
        widget.update_account(state)
        self.assertEqual(state.status, "error")
        self.assertEqual(state.message, "網路連線失敗")

    def test_unexpected_error_is_caught(self):
        state = self.make_state()
        broken = FakeResponse(200)
        broken.json = lambda: (_ for _ in ()).throw(ValueError("bad json"))
        self.set_requests(get_results=[broken])
        widget.update_account(state)
        self.assertEqual(state.status, "error")
        self.assertEqual(state.message, "發生未預期的錯誤")


# ---------------------------------------------------------------------------
# ② 限流之後必須要能自己恢復
# ---------------------------------------------------------------------------
class TestRateLimitRecovery(WidgetTestCase):
    def test_429_sets_backoff_and_retry_deadline(self):
        state = self.make_state()
        self.set_requests(get_results=[FakeResponse(429, text="rate limited")])
        before = time.time()
        widget.update_account(state)

        self.assertEqual(state.status, "rate_limited")
        self.assertIn("限流", state.message)
        self.assertGreaterEqual(state.backoff_seconds, widget.MIN_REFRESH_SECONDS * 2)
        self.assertGreaterEqual(state.retry_after_ts, before + state.backoff_seconds - 1)

    def test_backoff_grows_and_is_capped(self):
        state = self.make_state()
        seen = []
        for _ in range(8):
            self.set_requests(get_results=[FakeResponse(429)])
            widget.update_account(state)
            seen.append(state.backoff_seconds)
        self.assertEqual(seen[0], 300)
        self.assertEqual(seen[1], 600)
        self.assertTrue(all(b <= widget.MAX_BACKOFF_SECONDS for b in seen), seen)
        self.assertEqual(seen[-1], widget.MAX_BACKOFF_SECONDS)

    def test_skips_only_until_deadline(self):
        state = self.make_state()
        self.set_requests(get_results=[FakeResponse(429)])
        widget.update_account(state)

        now = time.time()
        self.assertTrue(widget.should_skip_fetch(state, now))
        self.assertTrue(widget.should_skip_fetch(state, state.retry_after_ts - 1))
        # 退避時間一到就必須重試 —— 這是舊版永遠卡在 rate_limited 的迴歸測試
        self.assertFalse(widget.should_skip_fetch(state, state.retry_after_ts + 1))

    def test_healthy_states_are_never_skipped(self):
        state = self.make_state()
        for status in ("loading", "ok", "error", "relogin"):
            state.status = status
            state.retry_after_ts = time.time() + 9999
            self.assertFalse(widget.should_skip_fetch(state), status)

    def test_recovers_to_ok_after_backoff_expires(self):
        state = self.make_state()
        self.set_requests(get_results=[FakeResponse(429)])
        widget.update_account(state)
        self.assertEqual(state.status, "rate_limited")

        # 模擬退避時間已經過去
        state.retry_after_ts = time.time() - 1
        self.assertFalse(widget.should_skip_fetch(state))

        self.set_requests(get_results=[FakeResponse(200, USAGE_OK)])
        widget.update_account(state)
        self.assertEqual(state.status, "ok")
        self.assertEqual(state.backoff_seconds, 0)
        self.assertEqual(state.retry_after_ts, 0.0)


# ---------------------------------------------------------------------------
# ③ 除錯記錄不可以寫入權杖
# ---------------------------------------------------------------------------
class TestRefreshLogging(WidgetTestCase):
    SECRET = "sk-ant-oat01-SUPER-SECRET-DO-NOT-LOG"

    def test_refresh_log_does_not_leak_tokens(self):
        cred_path = os.path.join(self.write_creds(), ".credentials.json")
        creds = {"claudeAiOauth": {"accessToken": "old", "refreshToken": "ref-abc"}}
        self.set_requests(
            post_results=[
                FakeResponse(
                    200,
                    {
                        "access_token": self.SECRET,
                        "refresh_token": "ref-new",
                        "expires_in": 3600,
                    },
                )
            ]
        )
        token = widget.refresh_access_token(cred_path, creds)

        self.assertEqual(token, self.SECRET)
        log_text = self.read_log()
        self.assertIn("refresh status=200", log_text)
        self.assertNotIn(self.SECRET, log_text)
        self.assertNotIn("ref-new", log_text)
        self.assertNotIn("ref-abc", log_text)

    def test_failed_refresh_logs_status_only(self):
        creds = {"claudeAiOauth": {"refreshToken": "ref-abc"}}
        self.set_requests(post_results=[FakeResponse(400, text=f"invalid_grant {self.SECRET}")])
        self.assertIsNone(widget.refresh_access_token("ignored", creds))
        log_text = self.read_log()
        self.assertIn("refresh status=400", log_text)
        self.assertNotIn(self.SECRET, log_text)

    def test_refresh_without_token_makes_no_request(self):
        self.set_requests()  # 任何請求都會讓測試失敗
        self.assertIsNone(widget.refresh_access_token("ignored", {"claudeAiOauth": {}}))

    def test_refresh_computes_expires_at_from_expires_in(self):
        cred_path = os.path.join(self.write_creds(), ".credentials.json")
        creds = {"claudeAiOauth": {"refreshToken": "ref-abc"}}
        self.set_requests(
            post_results=[FakeResponse(200, {"access_token": "tok", "expires_in": 3600})]
        )
        before_ms = time.time() * 1000
        widget.refresh_access_token(cred_path, creds)
        expires_at = creds["claudeAiOauth"]["expiresAt"]
        self.assertGreater(expires_at, before_ms + 3599 * 1000)


# ---------------------------------------------------------------------------
# 收合時的標題文字
# ---------------------------------------------------------------------------
class TestCollapsedSummary(WidgetTestCase):
    def make_state(self, is_active, status="ok", five_hour=None):
        state = widget.AccountState("帳號", os.path.join(self.tmpdir, "nonexistent"))
        state.is_active = is_active
        state.status = status
        state.five_hour = five_hour
        return state

    def test_shows_active_account_percentage(self):
        states = [
            self.make_state(False, five_hour=90),
            self.make_state(True, five_hour=22.4),
        ]
        text, color = widget.collapsed_summary(states)
        self.assertEqual(text, f"{widget.HEADER_TEXT} 22%")
        self.assertEqual(color, widget.bar_color(22.4))

    def test_falls_back_when_no_active_account(self):
        states = [self.make_state(False, five_hour=90)]
        self.assertEqual(
            widget.collapsed_summary(states), (f"{widget.HEADER_TEXT} --%", widget.DIM_COLOR)
        )

    def test_active_account_without_data_shows_placeholder(self):
        # 使用中的帳號查詢失敗時，不能拿別的帳號的數字頂替
        states = [
            self.make_state(False, five_hour=90),
            self.make_state(True, status="error", five_hour=None),
        ]
        self.assertEqual(
            widget.collapsed_summary(states), (f"{widget.HEADER_TEXT} --%", widget.DIM_COLOR)
        )

    def test_no_accounts_at_all(self):
        self.assertEqual(
            widget.collapsed_summary([]), (f"{widget.HEADER_TEXT} --%", widget.DIM_COLOR)
        )


if __name__ == "__main__":
    unittest.main()
