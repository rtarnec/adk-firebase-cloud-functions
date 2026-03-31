"""
FirestoreSessionService — custom implementation of BaseSessionService for ADK Python.

Firestore structure:
  adk_sessions/{appName}_{userId}_{sessionId}/
      ├── (document metadata): app_name, user_id, session_id, state, last_update_time
      └── events/ (subcollection)
              └── {timestamp}_{index}/: serialized event

Why this structure?
- 1 Firestore document = max 1MB. Events in a subcollection = unlimited history.
- The state lives in the parent document = fast read without loading events.
"""

import json
import time
from typing import Optional

from google.adk.sessions import BaseSessionService, Session
from google.adk.events import Event
from google.cloud import firestore


SESSIONS_COLLECTION = "adk_sessions"
EVENTS_SUBCOLLECTION = "events"


def _session_doc_id(app_name: str, user_id: str, session_id: str) -> str:
    """Builds the Firestore document ID for a session."""
    return f"{app_name}__{user_id}__{session_id}"


def _serialize_event(event: Event) -> dict:
    """Serializes an ADK Event (Pydantic) to a Firestore-compatible dict."""
    return json.loads(event.model_dump_json(by_alias=True))


def _deserialize_event(data: dict) -> Event:
    """Deserializes a Firestore dict into an ADK Event (Pydantic)."""
    return Event.model_validate(data, by_alias=True)


class FirestoreSessionService(BaseSessionService):
    """
    Persistent SessionService backed by Firestore.
    Compatible with the ADK Runner and session lifecycle.
    """

    def __init__(self, db: firestore.AsyncClient = None):
        """
        Args:
            db: async Firestore client. If None, uses the default client
                (Application Default Credentials — works in Cloud Functions).
        """
        self._db = db or firestore.AsyncClient()

    def _session_ref(self, app_name: str, user_id: str, session_id: str):
        doc_id = _session_doc_id(app_name, user_id, session_id)
        return self._db.collection(SESSIONS_COLLECTION).document(doc_id)

    # ------------------------------------------------------------------
    # Required methods from BaseSessionService
    # ------------------------------------------------------------------

    async def create_session(
        self,
        *,
        app_name: str,
        user_id: str,
        state: Optional[dict] = None,
        session_id: Optional[str] = None,
    ) -> Session:
        """Creates a new session and persists it in Firestore."""
        import uuid
        session_id = session_id or str(uuid.uuid4())
        now = time.time()

        session_data = {
            "app_name": app_name,
            "user_id": user_id,
            "session_id": session_id,
            "state": state or {},
            "last_update_time": now,
        }

        await self._session_ref(app_name, user_id, session_id).set(session_data)

        return Session(
            app_name=app_name,
            user_id=user_id,
            id=session_id,
            state=state or {},
            last_update_time=now,
        )

    async def get_session(
        self,
        *,
        app_name: str,
        user_id: str,
        session_id: str,
        config=None,
    ) -> Optional[Session]:
        """Retrieves an existing session with its event history."""
        ref = self._session_ref(app_name, user_id, session_id)
        doc = await ref.get()

        if not doc.exists:
            return None

        data = doc.to_dict()

        # Load events from subcollection, sorted chronologically
        events_ref = ref.collection(EVENTS_SUBCOLLECTION).order_by("timestamp")
        events_docs = await events_ref.get()

        events = []
        for event_doc in events_docs:
            try:
                event = _deserialize_event(event_doc.to_dict()["event"])
                events.append(event)
            except Exception:
                # Corrupted event — skip silently
                pass

        return Session(
            app_name=data["app_name"],
            user_id=data["user_id"],
            id=data["session_id"],
            state=data.get("state", {}),
            events=events,
            last_update_time=data.get("last_update_time", 0.0),
        )

    async def list_sessions(
        self,
        *,
        app_name: str,
        user_id: str,
    ):
        """Lists all sessions for a user within an app."""
        from google.adk.sessions import ListSessionsResponse

        # Filter by app_name and user_id via an ID prefix
        prefix = f"{app_name}__{user_id}__"
        # Firestore does not support "startswith" queries on IDs,
        # so we use a range query on the ID.
        query = (
            self._db.collection(SESSIONS_COLLECTION)
            .where("app_name", "==", app_name)
            .where("user_id", "==", user_id)
            .order_by("last_update_time", direction=firestore.Query.DESCENDING)
        )
        docs = await query.get()

        sessions = []
        for doc in docs:
            data = doc.to_dict()
            sessions.append(
                Session(
                    app_name=data["app_name"],
                    user_id=data["user_id"],
                    id=data["session_id"],
                    state=data.get("state", {}),
                    last_update_time=data.get("last_update_time", 0.0),
                )
            )

        return ListSessionsResponse(sessions=sessions)

    async def delete_session(
        self,
        *,
        app_name: str,
        user_id: str,
        session_id: str,
    ) -> None:
        """Deletes a session and all its events."""
        ref = self._session_ref(app_name, user_id, session_id)

        # First delete the events subcollection (Firestore does not cascade)
        events_ref = ref.collection(EVENTS_SUBCOLLECTION)
        events_docs = await events_ref.get()
        batch = self._db.batch()
        for event_doc in events_docs:
            batch.delete(event_doc.reference)
        await batch.commit()

        # Delete the main document
        await ref.delete()

    async def append_event(self, session: Session, event: Event) -> Event:
        """
        Persists a new event and updates the session state.
        Called automatically by the ADK Runner after each turn.
        """
        ref = self._session_ref(session.app_name, session.user_id, session.id)
        now = time.time()

        # Serialize and store the event in the subcollection
        event_data = {
            "timestamp": now,
            "event": _serialize_event(event),
        }
        await ref.collection(EVENTS_SUBCOLLECTION).add(event_data)

        # Update the state and timestamp of the main document
        # The state is extracted from the event's actions if present
        state_delta = {}
        if event.actions and event.actions.state_delta:
            state_delta = dict(event.actions.state_delta)

        update_data = {"last_update_time": now}
        if state_delta:
            # Merge the state_delta into the existing state
            for key, value in state_delta.items():
                update_data[f"state.{key}"] = value

        await ref.update(update_data)

        # Update the in-memory Session object
        session.events.append(event)
        session.state.update(state_delta)
        session.last_update_time = now

        return event
