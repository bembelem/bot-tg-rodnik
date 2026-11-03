from rodnik.config import Settings

LOGIN = {"username": "admin", "password": "secret-password"}


def make_settings(**overrides) -> Settings:
    values = {
        "ADMIN_PANEL_USER": LOGIN["username"],
        "ADMIN_PANEL_PASSWORD": LOGIN["password"],
        "ADMIN_PANEL_SECRET": "session-secret",
        "ADMIN_IDS": [1],
    }
    return Settings(_env_file=None, **(values | overrides))
