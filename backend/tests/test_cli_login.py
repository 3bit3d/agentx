"""Signing in to the subscription CLIs from the Models page, with a fake CLI instead of claude/codex."""
import sys
import time

from agentx.engines import cli_login, providers

FAKE = (
    "import sys\n"
    "print('Opening browser to sign in', flush=True)\n"
    "print('https://claude.ai/oauth/authorize?x=1', flush=True)\n"
    "code = sys.stdin.readline().strip()\n"
    "print('Login successful.' if code == 'good' else 'Error: invalid code', flush=True)\n"
    "sys.exit(0 if code == 'good' else 1)\n"
)


def fake(monkeypatch, logged_in):
    monkeypatch.setattr(cli_login, "command", lambda name: [sys.executable])
    monkeypatch.setitem(cli_login.LOGIN_ARGS, "claude", ["-c", FAKE])
    monkeypatch.setattr(cli_login, "_check", lambda cli: {"installed": True, "logged_in": logged_in()})
    cli_login.forget("claude")


def test_login_reads_link_takes_code_and_checks_status(monkeypatch):
    state = {"in": False}
    fake(monkeypatch, lambda: state["in"])
    login = cli_login.Login("claude")
    first = login.start()
    assert first["state"] == "waiting" and first["url"].startswith("https://claude.ai/") and first["accepts_code"]
    state["in"] = True
    assert login.code("good") == {"state": "ok"}
    assert cli_login.status("claude")["logged_in"] is True


def test_wrong_code_and_a_login_that_did_not_save(monkeypatch):
    fake(monkeypatch, lambda: False)
    login = cli_login.Login("claude")
    login.start()
    bad = login.code("nope")
    assert bad["state"] == "error" and "invalid code" in bad["error"]
    login.start()
    # the CLI says yes but the status check still says signed out: say so instead of a false success
    assert login.code("good")["state"] == "error"
    login.stop()


def test_provider_card_reports_sign_in(monkeypatch):
    monkeypatch.setattr(cli_login, "status", lambda cli, fresh=False: {"installed": True, "logged_in": False})
    card = providers.provider_status(providers.BY_ID["claude-cli"], {})
    assert card["status"] == "chưa đăng nhập" and card["ready"] is False and card["installed"]
    monkeypatch.setattr(cli_login, "status", lambda cli, fresh=False: {"installed": True, "logged_in": True, "detail": "max"})
    card = providers.provider_status(providers.BY_ID["claude-cli"], {})
    assert card["status"] == "đã đăng nhập" and card["ready"] and card["login_detail"] == "max"
    monkeypatch.setattr(cli_login, "status", lambda cli, fresh=False: {"installed": False, "logged_in": False})
    assert providers.provider_status(providers.BY_ID["codex-cli"], {})["status"] == "chưa cài"


def test_npm_shim_is_bypassed(tmp_path, monkeypatch):
    """cmd.exe would cut a multi-line system prompt short and drop the flags after it: start the real program."""
    from agentx.engines import cli
    monkeypatch.setattr(cli.os, "name", "nt")
    (tmp_path / "node_modules" / "pkg" / "bin").mkdir(parents=True)
    exe = tmp_path / "node_modules" / "pkg" / "bin" / "claude.exe"
    exe.write_text("")
    shim = tmp_path / "claude.CMD"
    shim.write_text('@ECHO off\r\n' + r'"%dp0%\node_modules\pkg\bin\claude.exe"   %*')
    monkeypatch.setattr(cli, "find_binary", lambda n: str(shim))
    assert cli.command("claude") == [str(exe)]
    js = tmp_path / "node_modules" / "pkg" / "bin" / "codex.js"
    js.write_text("")
    (tmp_path / "node.exe").write_text("")
    shim.write_text(r'"%_prog%"  "%dp0%\node_modules\pkg\bin\codex.js" %*')
    assert cli.command("codex") == [str(tmp_path / "node.exe"), str(js)]
