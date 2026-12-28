"""Settings: the environment, and on a server the secrets of systemd's credential over it."""

from followapp.server.config import SECRETS_CREDENTIAL, Settings


def test_the_credential_comes_over_the_environment(tmp_path):
    (tmp_path / SECRETS_CREDENTIAL).write_text(
        "# cloud.sh deploy\nFOLLOWAPP_SECRET=%s\n\nFOLLOWAPP_DATA_KEY=a2V5+/a2V5==\n" % ("s" * 32))
    settings = Settings.from_env({"CREDENTIALS_DIRECTORY": str(tmp_path), "FOLLOWAPP_SECRET": "old",
                                  "FOLLOWAPP_TRIAL_DAYS": "7"})
    assert settings.secret == "s" * 32
    assert settings.data_key == "a2V5+/a2V5=="
    assert settings.trial_days == 7
    # a local run, or a directory without the credential: the environment alone
    assert Settings.from_env({"FOLLOWAPP_SECRET": "old"}).secret == "old"
    assert Settings.from_env({"CREDENTIALS_DIRECTORY": str(tmp_path / "none"),
                              "FOLLOWAPP_SECRET": "old"}).secret == "old"


def test_the_members_address_names_the_resellers_guide(server, admin_headers):
    assert Settings.from_env({"FOLLOWAPP_APP_URL": "https://app.example.org/"}).app_url == "https://app.example.org"
    assert server.get("/admin/overview", headers=admin_headers).json()["app_url"] == ""
