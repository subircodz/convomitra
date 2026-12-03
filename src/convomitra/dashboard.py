"""Local-only CONVOMITRA dashboard for linked-device history and profile review."""
from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote
from urllib.request import Request, urlopen

from convomitra.core.contacts import ApprovedContactStore
from convomitra.core.history_learning import StyleProfileReviewStore, sync_selected_history

ROOT = Path(__file__).resolve().parents[2]
CONNECTOR_DB = Path(os.environ.get("CONVOMITRA_CONNECTOR_DB", ROOT / "whatsapp-connector/.data/whatsapp.sqlite3"))
CONNECTOR_TOKEN = Path(os.environ.get("CONVOMITRA_CONNECTOR_TOKEN", ROOT / "whatsapp-connector/.data/api-token"))
APP_DB = Path(os.environ.get("CONVOMITRA_APP_DB", Path.home() / ".local/share/convomitra/convomitra.sqlite3"))
CONNECTOR_URL = os.environ.get("CONVOMITRA_CONNECTOR_URL", "http://127.0.0.1:8765")
HOST = "127.0.0.1"
PORT = int(os.environ.get("CONVOMITRA_DASHBOARD_PORT", "8780"))
HTML_PATH = Path(__file__).with_name("dashboard.html")


def connector_request(path: str, *, method: str = "GET", payload: dict | None = None):
    if not CONNECTOR_TOKEN.is_file():
        raise RuntimeError("Connector API token not found. Start the WhatsApp connector first.")
    token = CONNECTOR_TOKEN.read_text(encoding="utf-8").strip()
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        CONNECTOR_URL + path,
        data=data,
        method=method,
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=3) as response:
            return json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError) as exc:
        raise RuntimeError(f"Connector API unavailable: {exc}") from exc


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "CONVOMITRA-Dashboard/0.1"

    def log_message(self, format: str, *args) -> None:
        print("dashboard:", format % args)

    def _json(self, status: int, payload: dict | list) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length > 16_384:
            raise ValueError("Request body too large.")
        if not length:
            return {}
        value = json.loads(self.rfile.read(length))
        if not isinstance(value, dict):
            raise ValueError("Expected a JSON object.")
        return value

    def do_GET(self) -> None:
        if self.path == "/" or self.path == "/index.html":
            try:
                body = HTML_PATH.read_bytes()
            except OSError:
                return self._json(500, {"error": "Dashboard HTML file is missing."})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        try:
            if self.path == "/api/overview":
                health = connector_request("/health")
                contacts = connector_request("/contacts")
                profiles = StyleProfileReviewStore(APP_DB).list_reviews()
                self._json(200, {
                    "connector": health,
                    "synced_contacts": len(contacts),
                    "candidate_contacts": sum(bool(c["auto_reply_candidate"]) for c in contacts),
                    "profiles_ready": len(profiles),
                    "profiles_pending": sum(p["review_status"] != "approved" for p in profiles),
                })
                return
            if self.path == "/api/contacts":
                return self._json(200, connector_request("/contacts"))
            if self.path == "/api/groups":
                return self._json(200, connector_request("/groups"))
            if self.path == "/api/groups/matches":
                return self._json(200, connector_request("/groups/matches"))
            if self.path == "/api/profiles":
                profiles = StyleProfileReviewStore(APP_DB).list_reviews()
                contacts = connector_request("/contacts")
                labels = {
                    str(contact["jid"]): (
                        contact.get("name") or contact.get("notify")
                        or contact.get("verified_name") or contact["jid"]
                    )
                    for contact in contacts
                }
                for profile in profiles:
                    profile["contact_name"] = labels.get(
                        profile["contact_id"], profile["contact_id"]
                    )
                return self._json(200, profiles)
            if self.path == "/api/settings":
                return self._json(200, connector_request("/settings"))
            if self.path == "/api/automation":
                return self._json(200, connector_request("/automation"))
            if self.path == "/api/health":
                return self._json(200, connector_request("/health"))
            if self.path == "/api/pairing":
                return self._json(200, connector_request("/pairing"))
            self._json(404, {"error": "Not found."})
        except Exception as exc:
            self._json(503, {"error": str(exc)})

    def do_POST(self) -> None:
        try:
            if self.path == "/api/settings":
                data = self._body()
                settings = connector_request("/settings", method="POST", payload=data)
                return self._json(200, settings)
            if self.path == "/api/automation/mode":
                data = self._body()
                result = connector_request("/automation/mode", method="POST", payload=data)
                return self._json(200, result)
            if self.path.startswith("/api/groups/") and self.path.endswith("/rule"):
                group_jid = unquote(self.path[len("/api/groups/"):-len("/rule")].strip("/"))
                data = self._body()
                result = connector_request("/groups/" + group_jid + "/rule", method="POST", payload=data)
                return self._json(200, result)
            if self.path == "/api/sync-history":
                result = sync_selected_history(
                    connector_database=CONNECTOR_DB,
                    application_database=APP_DB,
                )
                return self._json(200, {
                    "selected_contacts": result.selected_contacts,
                    "imported_messages": result.imported_messages,
                    "duplicate_messages": result.duplicate_messages,
                    "skipped_messages": result.skipped_messages,
                    "owner_messages": result.owner_messages,
                    "inbound_messages": result.inbound_messages,
                })
            if self.path.startswith("/api/contacts/") and self.path.endswith("/candidate"):
                jid = self.path[len("/api/contacts/"):-len("/candidate")].strip("/")
                if not jid:
                    raise ValueError("Contact ID is required.")
                connector_request("/contacts/" + jid + "/candidate", method="POST", payload={})
                return self._json(200, {"candidate": True, "jid": jid})
            if self.path.startswith("/api/profiles/") and self.path.endswith("/review"):
                contact_id = unquote(self.path[len("/api/profiles/"):-len("/review")].strip("/"))
                data = self._body()
                status = str(data.get("status", "approved"))
                StyleProfileReviewStore(APP_DB).review(
                    contact_id,
                    status=status,
                    overrides=data.get("overrides") if isinstance(data.get("overrides"), dict) else {},
                )
                approved = ApprovedContactStore(APP_DB)
                if status == "approved":
                    approved.approve(contact_id)
                else:
                    approved.revoke(contact_id)
                return self._json(200, {
                    "reviewed": True,
                    "contact_id": contact_id,
                    "auto_reply_eligible": status == "approved",
                })
            self._json(404, {"error": "Not found."})
        except KeyError as exc:
            self._json(404, {"error": str(exc)})
        except Exception as exc:
            self._json(400, {"error": str(exc)})

    def do_DELETE(self) -> None:
        try:
            prefix = "/api/contacts/"
            suffix = "/candidate"
            if self.path.startswith(prefix) and self.path.endswith(suffix):
                jid = unquote(self.path[len(prefix):-len(suffix)].strip("/"))
                connector_request("/contacts/" + jid + "/candidate", method="DELETE")
                ApprovedContactStore(APP_DB).revoke(jid)
                return self._json(200, {"candidate": False, "jid": jid})
            self._json(404, {"error": "Not found."})
        except Exception as exc:
            self._json(400, {"error": str(exc)})


def main() -> None:
    if not CONNECTOR_DB.exists():
        print(f"Connector database not found yet: {CONNECTOR_DB}")
        print("Start the WhatsApp connector once to create its local database.")
    print(f"CONVOMITRA dashboard: http://{HOST}:{PORT}")
    print("Local-only server. It is not exposed to your network.")
    ThreadingHTTPServer((HOST, PORT), DashboardHandler).serve_forever()


if __name__ == "__main__":
    main()
