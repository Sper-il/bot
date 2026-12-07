"""Kiem tra docker-compose.yml + cac file deploy co dung cu chua."""
import os
import sys

try:
    import yaml
except ImportError:
    print("PyYAML khong co - bo qua kiem tra YAML")
    yaml = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def check_compose():
    path = os.path.join(ROOT, "docker-compose.yml")
    if not yaml:
        return 0
    with open(path, encoding="utf-8") as f:
        d = yaml.safe_load(f)
    print("services:", list(d.get("services", {}).keys()))
    print("volumes :", list(d.get("volumes", {}).keys()))
    print("networks:", list(d.get("networks", {}).keys()))
    print()
    for name, svc in d["services"].items():
        hc = svc.get("healthcheck")
        dep = svc.get("depends_on")
        deps = list(dep.keys()) if isinstance(dep, dict) else (dep or [])
        cmd = svc.get("command")
        if isinstance(cmd, list):
            cmd = " ".join(cmd)
        print("  %-9s restart=%-16s hc=%-3s deps=%s"
              % (name, svc.get("restart"), "yes" if hc else "no", deps))
        print("            cmd: %s" % (cmd or "(default image)"))
    print()
    # Kiem tra service bat buoc
    required = {"db", "redis", "app", "bot", "notify", "nginx", "certbot"}
    missing = required - set(d.get("services", {}).keys())
    if missing:
        print("THIEU service:", missing)
        return 1
    print("Tat ca service bat buoc co mat.")
    return 0


def check_files():
    need = [
        "Dockerfile",
        ".dockerignore",
        ".env.example",
        "docker-compose.yml",
        "deploy/Dockerfile",
        "deploy/entrypoint.sh",
        "deploy/install.sh",
        "deploy/nginx/default.conf.template",
        "deploy/certbot/renew-hook.sh",
        "migrations/001_init.sql",
        "src/bot_worker.py",
        "src/setup_telegram.py",
        "src/notifiers/base.py",
        "src/notifiers/telegram.py",
        "src/notifiers/email.py",
        "src/notifiers/worker.py",
        "src/auth.py",
        "src/webapi.py",
        "src/db.py",
        "web/index.html",
        "web/login.html",
        "web/settings.html",
        "web/history.html",
        "web/landing.html",
        "docs/ARCHITECTURE.md",
        "docs/OPERATIONS.md",
        "docs/ROADMAP.md",
        "docs/UI_IMPROVEMENTS.md",
        "README.md",
    ]
    missing = [p for p in need if not os.path.exists(os.path.join(ROOT, p))]
    if missing:
        print("THIEU file:")
        for m in missing:
            print("  -", m)
        return 1
    print("Tat ca %d file can co mat." % len(need))
    return 0


def check_env_example():
    path = os.path.join(ROOT, ".env.example")
    with open(path, encoding="utf-8") as f:
        content = f.read()
    required = [
        "DOMAIN", "BASE_URL", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET",
        "GOOGLE_REDIRECT_URI", "TELEGRAM_BOT_TOKEN", "TELEGRAM_BOT_USERNAME",
        "SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASS",
        "POSTGRES_PASSWORD", "REDIS_URL", "SECRET_KEY",
    ]
    missing = [k for k in required if (k + "=") not in content]
    if missing:
        print("Thieu bien trong .env.example:", missing)
        return 1
    print(".env.example du %d bien can thiet." % len(required))
    return 0


if __name__ == "__main__":
    rc = 0
    rc |= check_files()
    print()
    rc |= check_env_example()
    print()
    rc |= check_compose()
    print()
    print("KET QUA:", "OK" if rc == 0 else "CO LOI")
    sys.exit(rc)
