"""Local-only CONVOMITRA dashboard for linked-device history and profile review."""
from __future__ import annotations

import json
import os
import threading
import traceback
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote
from urllib.request import Request, urlopen

from convomitra.config import load_project_environment
from convomitra.core.communication import (
    CommunicationTone,
    ContactCommunicationProfile,
    ConversationMessage,
    LanguagePreference,
    Relationship,
)
from convomitra.core.contact_policy import SenderKind
from convomitra.core.contact_profiles import ContactProfileStore
from convomitra.core.contacts import ApprovedContactStore
from convomitra.core.conversation_engine import ConversationEngine
from convomitra.core.conversation_history import ConversationHistoryStore
from convomitra.core.history_learning import StyleProfileReviewStore, sync_selected_history
from convomitra.llm.nvidia import DEFAULT_NVIDIA_MODEL, NvidiaNemotronTextGenerator
from convomitra.llm.ollama import OllamaTextGenerator

load_project_environment()

ROOT = Path(__file__).resolve().parents[2]
CONNECTOR_DB = Path(os.environ.get("CONVOMITRA_CONNECTOR_DB", ROOT / "whatsapp-connector/.data/whatsapp.sqlite3"))
CONNECTOR_TOKEN = Path(os.environ.get("CONVOMITRA_CONNECTOR_TOKEN", ROOT / "whatsapp-connector/.data/api-token"))
APP_DB = Path(os.environ.get("CONVOMITRA_APP_DB", Path.home() / ".local/share/convomitra/convomitra.sqlite3"))
CONNECTOR_URL = os.environ.get("CONVOMITRA_CONNECTOR_URL", "http://127.0.0.1:8765")
HOST = "127.0.0.1"
PORT = int(os.environ.get("CONVOMITRA_DASHBOARD_PORT", "8780"))
HTML_PATH = Path(__file__).with_name("dashboard.html")
FAVICON_PATH = Path(__file__).with_name("favicon.svg")
_LIVE_DRAFT_LOCK = threading.Lock()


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


def sync_reviewed_contact_profiles() -> None:
    """Mirror owner-approved review settings into the engine's profile store."""
    reviews = StyleProfileReviewStore(APP_DB).list_reviews()
    profiles = ContactProfileStore(APP_DB)
    approved = ApprovedContactStore(APP_DB)
    for review in reviews:
        contact_id = str(review["contact_id"])
        if review["review_status"] != "approved":
            approved.revoke(contact_id)
            profiles.delete(contact_id)
            continue
        overrides = review["overrides"]
        try:
            relationship = Relationship(overrides.get("relationship", "other"))
            base = ContactCommunicationProfile.for_relationship(contact_id, relationship)
            tone = CommunicationTone(overrides.get("tone", base.tone.value))
            language = LanguagePreference(overrides.get("language", "auto"))
            profiles.save(ContactCommunicationProfile(
                contact_id=contact_id,
                relationship=relationship,
                tone=tone,
                language=language,
                allow_humour=base.allow_humour,
                allow_teasing=base.allow_teasing,
                allow_reactions=base.allow_reactions,
                autonomy=base.autonomy,
                special_instructions=base.special_instructions,
            ))
            approved.approve(contact_id)
        except (TypeError, ValueError) as exc:
            approved.revoke(contact_id)
            profiles.delete(contact_id)
            raise RuntimeError(
                "Approved profile contains invalid settings; contact was disabled."
            ) from exc


def build_live_text_generator():
    """Select the live model provider from environment configuration."""
    provider = os.environ.get("CONVOMITRA_LLM_PROVIDER", "nvidia").strip().lower()
    if provider == "ollama":
        return OllamaTextGenerator(
            model=os.environ.get("CONVOMITRA_OLLAMA_MODEL", "phi3:mini"),
            base_url=os.environ.get("CONVOMITRA_OLLAMA_URL", "http://127.0.0.1:11434"),
            timeout_seconds=float(os.environ.get("CONVOMITRA_OLLAMA_TIMEOUT", "90")),
        )
    if provider == "nvidia":
        return NvidiaNemotronTextGenerator(
            model=os.environ.get("CONVOMITRA_NVIDIA_MODEL", DEFAULT_NVIDIA_MODEL),
            base_url=os.environ.get(
                "CONVOMITRA_NVIDIA_URL", "https://integrate.api.nvidia.com/v1"
            ),
            timeout_seconds=float(os.environ.get("CONVOMITRA_NVIDIA_TIMEOUT", "180")),
            max_tokens=int(os.environ.get("CONVOMITRA_NVIDIA_MAX_TOKENS", "512")),
            temperature=float(os.environ.get("CONVOMITRA_NVIDIA_TEMPERATURE", "0.2")),
            enable_thinking=(
                os.environ.get("CONVOMITRA_NVIDIA_REASONING", "none").strip().lower()
                in {"high", "true", "1", "yes"}
            ),
        )
    raise ValueError("CONVOMITRA_LLM_PROVIDER must be either 'ollama' or 'nvidia'.")


def draft_live_inbound(data: dict) -> dict:
    """Generate a guarded draft for one explicitly approved private contact."""
    contact_id = str(data.get("contactId", "")).strip()
    message_id = str(data.get("messageId", "")).strip()
    text = str(data.get("text", "")).strip()
    timestamp = data.get("timestamp")
    raw_reply_to = data.get("replyTo")
    reply_reference = None
    if isinstance(raw_reply_to, dict):
        quoted_text = str(raw_reply_to.get("text", "")).strip()
        if quoted_text:
            reply_reference = {
                "message_id": str(raw_reply_to.get("messageId", ""))[:200],
                "sender": str(raw_reply_to.get("sender", "unknown"))[:32] or "unknown",
                "text": quoted_text[:4000],
            }
    if not contact_id or not message_id or not text:
        raise ValueError("contactId, messageId and non-empty text are required.")
    if contact_id.endswith(("@g.us", "@broadcast")):
        raise ValueError("Group and broadcast messages are never drafted.")
    if not isinstance(timestamp, int) or timestamp <= 0:
        raise ValueError("A valid WhatsApp message timestamp is required.")

    contacts = connector_request("/contacts")
    candidate = next(
        (item for item in contacts if item.get("jid") == contact_id), None
    )
    if candidate is None or not candidate.get("auto_reply_candidate"):
        return {"status": "skipped", "reason": "contact_not_selected"}
    if not ApprovedContactStore(APP_DB).is_approved(contact_id):
        return {"status": "skipped", "reason": "contact_not_approved"}

    sync_selected_history(
        connector_database=CONNECTOR_DB,
        application_database=APP_DB,
        exclude_message_key=message_id,
        before_timestamp=timestamp,
    )
    sync_reviewed_contact_profiles()
    review = next(
        (
            item for item in StyleProfileReviewStore(APP_DB).list_reviews()
            if item["contact_id"] == contact_id
        ),
        None,
    )
    learned_style_profile = review["inferred"] if review else None
    engine = ConversationEngine(
        provider="whatsapp-linked-device",
        approved_contacts=ApprovedContactStore(APP_DB),
        profiles=ContactProfileStore(APP_DB),
        history=ConversationHistoryStore(APP_DB),
        generator=build_live_text_generator(),
        learned_style_profile=learned_style_profile,
    )
    message = ConversationMessage(
        message_id=message_id,
        sender_id=contact_id,
        text=text,
        sent_at=datetime.fromtimestamp(timestamp, tz=UTC),
        is_from_owner=False,
    )
    draft = engine.draft_for_inbound(
        message, sender_kind=SenderKind.PERSONAL,
        reply_reference=reply_reference,
    )
    return {
        "status": draft.status.value,
        "action": draft.action.value,
        "contactId": contact_id,
        "messageId": message_id,
        "text": draft.text,
        "reaction": draft.reaction,
        "reason": draft.reason,
        "sent": False,
        "autoReplyEnabled": bool(candidate.get("auto_reply_enabled")),
    }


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
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            print("dashboard: client disconnected before response completed.", flush=True)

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
        if self.path == "/favicon.svg":
            try:
                body = FAVICON_PATH.read_bytes()
            except OSError:
                return self._json(404, {"error": "Favicon not found."})
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(body)
            return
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
                candidate_map = {str(contact["jid"]): contact for contact in contacts}
                for profile in profiles:
                    profile["contact_name"] = labels.get(
                        profile["contact_id"], profile["contact_id"]
                    )
                    contact = candidate_map.get(profile["contact_id"], {})
                    profile["auto_reply_candidate"] = bool(contact.get("auto_reply_candidate"))
                    profile["auto_reply_enabled"] = bool(contact.get("auto_reply_enabled"))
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
            if self.path == "/api/inbound":
                token = CONNECTOR_TOKEN.read_text(encoding="utf-8").strip()
                if self.headers.get("Authorization") != "Bearer " + token:
                    return self._json(401, {"error": "Unauthorized."})
                data = self._body()
                # Serialize live drafting without dropping messages that arrive while
                # another model request is running. The connector waits for this response.
                try:
                    with _LIVE_DRAFT_LOCK:
                        result = draft_live_inbound(data)
                except Exception:
                    print("dashboard: live inbound draft failed; traceback follows:", flush=True)
                    traceback.print_exc()
                    raise
                return self._json(200, result)
            if self.path == "/api/sync-history":
                result = sync_selected_history(
                    connector_database=CONNECTOR_DB,
                    application_database=APP_DB,
                )
                sync_reviewed_contact_profiles()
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
            if self.path.startswith("/api/profiles/") and self.path.endswith("/auto-reply"):
                contact_id = unquote(self.path[len("/api/profiles/"):-len("/auto-reply")].strip("/"))
                if not StyleProfileReviewStore(APP_DB).is_reviewed(contact_id):
                    return self._json(403, {"error": "Review and approve this contact profile before enabling automatic replies."})
                result = connector_request("/contacts/" + contact_id + "/auto-reply", method="POST")
                return self._json(200, result)
            if self.path.startswith("/api/profiles/") and self.path.endswith("/review"):
                contact_id = unquote(self.path[len("/api/profiles/"):-len("/review")].strip("/"))
                data = self._body()
                status = str(data.get("status", "approved"))
                StyleProfileReviewStore(APP_DB).review(
                    contact_id,
                    status=status,
                    overrides=data.get("overrides") if isinstance(data.get("overrides"), dict) else {},
                )
                sync_reviewed_contact_profiles()
                if status != "approved":
                    connector_request("/contacts/" + contact_id + "/auto-reply", method="DELETE")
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
