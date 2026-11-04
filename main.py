"""Запуск на хостинге: python3 main.py."""

# до импорта приложения: видно, что Python вообще стартовал
print("BOOT: main.py started", flush=True)

from rodnik.main import run  # noqa: E402

if __name__ == "__main__":
    run()
