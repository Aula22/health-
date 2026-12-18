"""The production configuration check: a live site must not start with an unsafe setup (manual Part XIII, deployment)."""
import pytest

from app import cli, deployment
from app.config import Settings

GOOD = dict(
    environment="production", database_url="mysql+pymysql://ga_app:a-long-random-password@db:3306/global_awareness?charset=utf8mb4",
    public_base_url="https://www.example.org", smtp_host="smtp.example.org", smtp_from="Global Awareness <noreply@example.org>",
    smtp_user="mailer", smtp_password="another-long-random-password", smtp_security="starttls",
)


def settings(**change):
    return Settings(_env_file=None, **{**GOOD, **change})


def problems(**change):
    return deployment.check(settings(**change))


def errors(**change):
    return {p.setting for p in problems(**change) if p.level == "error"}


def test_a_sound_production_setup_has_no_problems():
    assert problems() == []


@pytest.mark.parametrize("change,setting", [
    (dict(environment="development"), "GA_ENVIRONMENT"),
    (dict(insecure_fast_password_hash=True), "GA_INSECURE_FAST_PASSWORD_HASH"),
    (dict(cookie_secure=False), "GA_COOKIE_SECURE"),
    (dict(database_url="sqlite:///./global_awareness_dev.db"), "GA_DATABASE_URL"),
    (dict(database_url="mysql+pymysql://root:pw@db:3306/x?charset=utf8mb4"), "GA_DATABASE_URL"),
    (dict(database_url="mysql+pymysql://ga_app@db:3306/x?charset=utf8mb4"), "GA_DATABASE_URL"),
    (dict(database_url="not a url"), "GA_DATABASE_URL"),
    (dict(public_base_url=""), "GA_PUBLIC_BASE_URL"),
    (dict(public_base_url="http://www.example.org"), "GA_PUBLIC_BASE_URL"),
    (dict(public_base_url="https://localhost"), "GA_PUBLIC_BASE_URL"),
    (dict(cors_origins=["*"]), "GA_CORS_ORIGINS"),
    (dict(cors_origins=["http://other.example.org"]), "GA_CORS_ORIGINS"),
    (dict(smtp_security="none", smtp_user="mailer"), "GA_SMTP_SECURITY"),
    (dict(smtp_security="tls13"), "GA_SMTP_SECURITY"),
    (dict(max_failed_logins=0), "GA_MAX_FAILED_LOGINS / GA_LOCKOUT_MINUTES"),
])
def test_each_unsafe_setting_is_an_error_that_names_it(change, setting):
    assert setting in errors(**change)


def test_warnings_do_not_stop_the_start_but_are_said():
    found = problems(smtp_host="", smtp_from="", serve_frontend=False, database_url=GOOD["database_url"].replace("?charset=utf8mb4", ""))
    assert {p.level for p in found} == {"warning"}
    assert {p.setting for p in found} == {"GA_SMTP_HOST / GA_SMTP_FROM", "GA_SERVE_FRONTEND", "GA_DATABASE_URL"}


def test_a_local_test_mail_server_without_encryption_is_not_flagged():
    assert errors(smtp_host="127.0.0.1", smtp_security="none", smtp_user="", smtp_password="") == set()


def test_an_error_message_never_contains_a_password():
    text = " ".join(p.message for p in problems(database_url="mysql+pymysql://root:secret-pw-123@db:3306/x?charset=utf8mb4", smtp_security="none"))
    assert "secret-pw-123" not in text and "another-long-random-password" not in text


def test_the_command_stops_on_errors_and_says_how_many(monkeypatch, capsys):
    for name, value in {"GA_ENVIRONMENT": "development", "GA_DATABASE_URL": "sqlite:///./x.db"}.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(SystemExit) as stopped:
        cli.main(["check-config"])
    assert "Not safe to start" in str(stopped.value)
    out = capsys.readouterr().out
    assert "ERROR" in out and "GA_ENVIRONMENT" in out


def test_the_command_passes_a_sound_setup_and_prints_warnings(monkeypatch, capsys):
    values = {"GA_" + k.upper(): v for k, v in GOOD.items() if k not in ("smtp_host", "smtp_from", "smtp_user", "smtp_password")}
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    for name in ("GA_SMTP_HOST", "GA_SMTP_FROM", "GA_SMTP_USER", "GA_SMTP_PASSWORD", "GA_COOKIE_SECURE", "GA_CORS_ORIGINS", "GA_INSECURE_FAST_PASSWORD_HASH"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir("/")        # no .env file can add settings
    cli.main(["check-config"])
    out = capsys.readouterr().out
    assert "WARNING" in out and "sends no e-mail" in out and "Configuration checked." in out


def test_a_database_that_cannot_be_reached_is_reported_without_its_address_or_password(monkeypatch, capsys):
    values = {"GA_" + k.upper(): v for k, v in GOOD.items()}
    values["GA_DATABASE_URL"] = "mysql+pymysql://ga_app:secret-pw-123@127.0.0.1:1/global_awareness?charset=utf8mb4"
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir("/")
    with pytest.raises(SystemExit):
        cli.main(["check-config", "--connect"])
    out = capsys.readouterr().out
    assert "could not connect to the database" in out and "secret-pw-123" not in out


def test_each_database_mistake_is_explained_in_its_own_words():
    def said(url):
        return " ".join(p.message for p in problems(database_url=url) if p.level == "error")

    assert "SQLite" in said("sqlite:///./global_awareness_dev.db")
    assert "root account" in said("mysql+pymysql://root:pw@db:3306/x?charset=utf8mb4")
    assert "no password" in said("mysql+pymysql://ga_app@db:3306/x?charset=utf8mb4")
    assert "no database user" in said("mysql+pymysql://db:3306/x?charset=utf8mb4")
