"""Type your LINE keys into .env without them showing on screen.  Usage: python set_keys.py"""
from getpass import getpass
from pathlib import Path

env = Path(__file__).parent / ".env"
if not env.exists():
    env.write_text((Path(__file__).parent / ".env.example").read_text(encoding="utf-8"), encoding="utf-8")

values = {}
for key, label in [("LINE_CHANNEL_ACCESS_TOKEN", "Channel access token (long-lived)"),
                   ("LINE_CHANNEL_SECRET", "Channel secret")]:
    v = getpass(f"Paste {label} then press Enter (hidden, Enter alone = keep current): ").strip()
    if v:
        values[key] = v

lines = env.read_text(encoding="utf-8").splitlines()
for i, line in enumerate(lines):
    k = line.split("=", 1)[0].strip()
    if k in values:
        lines[i] = f"{k}={values.pop(k)}"
lines += [f"{k}={v}" for k, v in values.items()]
env.write_text("\n".join(lines) + "\n", encoding="utf-8")
env.chmod(0o600)
print("Saved to .env ✔")
