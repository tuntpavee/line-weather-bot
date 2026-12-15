"""One-time helper: find your LINE family group's ID.

1. python get_group_id.py                       (listens on http://localhost:8000)
2. In another terminal:  cloudflared tunnel --url http://localhost:8000
   (or: ngrok http 8000) and copy the https://... address it prints
3. LINE Developers console > your channel > Messaging API > Webhook URL:
   paste that address, click Update, Verify, and turn "Use webhook" on
4. Add the bot to the family group (or type anything in the group)
5. The group ID (starts with "C") is printed here. Put it in .env / GitHub secret
   LINE_GROUP_ID, then stop this script with Ctrl+C. You can turn the webhook off again.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

import requests

from bot import load_dotenv

load_dotenv()
SECRET = os.environ.get("LINE_CHANNEL_SECRET", "")
TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "")
WELCOME = "สวัสดีทุกคน 👋 จะส่งรายงานสภาพอากาศให้ทุกเช้า 6 โมงนะ ☀️🌧️"


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if SECRET:
            sig = base64.b64encode(hmac.new(SECRET.encode(), body, hashlib.sha256).digest()).decode()
            if not hmac.compare_digest(sig, self.headers.get("X-Line-Signature", "")):
                self.send_response(403)
                self.end_headers()
                return
        self.send_response(200)
        self.end_headers()

        for ev in json.loads(body or b"{}").get("events", []):
            src = ev.get("source", {})
            if src.get("type") == "group":
                print(f"\n✅ GROUP ID: {src['groupId']}   (event: {ev['type']})\n", flush=True)
            elif src.get("type") == "user":
                print(f"user ID (for testing to yourself): {src['userId']}", flush=True)
            # Say hi when the bot joins (reply messages are free).
            if ev["type"] == "join" and TOKEN and ev.get("replyToken"):
                requests.post("https://api.line.me/v2/bot/message/reply", timeout=15,
                              headers={"Authorization": f"Bearer {TOKEN}"},
                              json={"replyToken": ev["replyToken"],
                                    "messages": [{"type": "text", "text": WELCOME}]})

    def log_message(self, *args):  # keep the console quiet
        pass


if __name__ == "__main__":
    print("Listening on http://localhost:8000 … waiting for LINE events (Ctrl+C to stop)")
    HTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
