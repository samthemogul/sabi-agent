"""Load profile for Sabi's backend.

Simulates the two kinds of traffic the backend sees:
  * agent tool calls (ElevenLabs webhooks): writes + reads, bursty
  * app reads (dashboard / chat history)

Run headless, e.g.:
  locust -f loadtest/locustfile.py --headless -u 300 -r 30 -t 60s --host http://localhost:8000 --csv out/run

Auth: set SABI_TOOL_SECRET to send X-Sabi-Secret; set SABI_BEARER to send a Firebase ID token / session token.
"""

import os
import random

from locust import HttpUser, between, task

SECRET = os.getenv("SABI_TOOL_SECRET", "")
BEARER = os.getenv("SABI_BEARER", "")
FOODS = ["jollof rice", "fried rice", "chicken", "suya", "puff puff", "zobo", "amala", "pounded yam", "egusi soup"]
PLACES = ["Bariga", "Yaba", "Akoka", "Surulere", "Ikeja", "Lekki", "Ajah", "Ikorodu"]


class AgentToolCalls(HttpUser):
    """One simulated conversation issuing tool calls (think time = user speaking + LLM + TTS)."""

    weight = 3
    wait_time = between(1, 3)

    def on_start(self):
        self.headers = {"content-type": "application/json"}
        if SECRET:
            self.headers["x-sabi-secret"] = SECRET
        if BEARER:
            self.headers["authorization"] = f"Bearer {BEARER}"

    def tool(self, name, body):
        with self.client.post(f"/tools/{name}", json=body, headers=self.headers, name=f"/tools/{name}", catch_response=True) as r:
            if r.status_code != 200 or not r.json().get("ok"):
                r.failure(f"{r.status_code} {r.text[:120]}")

    @task(4)
    def create_order(self):
        items = [{"name": random.choice(FOODS), "quantity": random.randint(1, 4)} for _ in range(random.randint(1, 3))]
        self.tool("create_order", {"items": items, "delivery_address": random.choice(PLACES), "delivery_time": "7pm"})

    @task(3)
    def save_note(self):
        self.tool("save_note", {"text": "Restock pepper from Mile 12", "remind_at": "2026-12-18T09:00:00+01:00"})

    @task(2)
    def list_orders(self):
        self.tool("list_orders", {})

    @task(1)
    def track_application(self):
        self.tool("track_application", {"company": random.choice(["Paystack", "Flutterwave", "Moniepoint"]), "role": "Engineer"})


class AppReads(HttpUser):
    """An open app window refreshing state."""

    weight = 1
    wait_time = between(2, 2)

    def on_start(self):
        self.headers = {"authorization": f"Bearer {BEARER}"} if BEARER else {}

    @task
    def state(self):
        self.client.get("/api/state", headers=self.headers, name="/api/state")
