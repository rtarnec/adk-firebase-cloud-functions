"""
main.py — Firebase Cloud Functions entry point for the ADK Fog Pipeline.

Functions:
  - run_agent      : invoke the fog_loop_pipeline agent (synchronous)
  - create_session : explicitly create a session
"""

import asyncio
import json
import logging
import os
import uuid

from firebase_functions import https_fn, options
from firebase_admin import initialize_app
from google.cloud import firestore as async_firestore

from google.adk.runners import Runner
from google.genai import types as genai_types

from agents.catalogue import get_agent_with_prompt, list_available_agents
from services.firestore_session_service import FirestoreSessionService
from services.prompt_service import PromptService, PromptNotFoundError

# ------------------------------------------------------------------
# Initialization
# ------------------------------------------------------------------

initialize_app()
logger = logging.getLogger(__name__)

_session_service: FirestoreSessionService | None = None
_prompt_service: PromptService | None = None
_async_db: async_firestore.AsyncClient | None = None
_event_loop: asyncio.AbstractEventLoop | None = None


def _get_or_create_loop() -> asyncio.AbstractEventLoop:
    """
    Return the persistent event loop, or create a new one if it is closed.
    Reset async singletons so they are recreated on the new loop.
    """
    global _event_loop, _async_db, _session_service, _prompt_service
    if _event_loop is None or _event_loop.is_closed():
        _event_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_event_loop)
        # Async clients (gRPC) are bound to the loop — invalidate them
        _async_db = None
        _session_service = None
        _prompt_service = None
    return _event_loop


def get_async_db() -> async_firestore.AsyncClient:
    global _async_db
    if _async_db is None:
        import firebase_admin
        project_id = firebase_admin.get_app().project_id
        _async_db = async_firestore.AsyncClient(project=project_id)
    return _async_db


def get_session_service() -> FirestoreSessionService:
    global _session_service
    if _session_service is None:
        _session_service = FirestoreSessionService(db=get_async_db())
    return _session_service


def get_prompt_service() -> PromptService:
    global _prompt_service
    if _prompt_service is None:
        _prompt_service = PromptService(db=get_async_db())
    return _prompt_service


APP_NAME = os.environ.get("ADK_APP_NAME", "adk-firebase-cloud-functions")

options.set_global_options(
    region="europe-west1",
    memory=options.MemoryOption.GB_1,
    cpu=1,
    timeout_sec=300,
    secrets=["GOOGLE_API_KEY"],
)


def run_async(coro):
    """
    Execute a coroutine from a synchronous context.
    Reuses a persistent loop so async gRPC/Firestore clients
    remain valid across invocations — avoids "Event loop is closed".
    If a loop is already running (e.g. tests), delegates to a thread.
    """
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None

    if running and running.is_running():
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor() as pool:
            return pool.submit(asyncio.run, coro).result()

    loop = _get_or_create_loop()
    return loop.run_until_complete(coro)


# ------------------------------------------------------------------
# Helpers auth
# ------------------------------------------------------------------

def _require_auth(req: https_fn.CallableRequest) -> None:
    if not req.auth:
        raise https_fn.HttpsError(
            code=https_fn.FunctionsErrorCode.UNAUTHENTICATED,
            message="Authentication required.",
        )


# ==================================================================
# AGENT FUNCTIONS
# ==================================================================

@https_fn.on_call(timeout_sec=30, memory=options.MemoryOption.MB_256)
def create_session(req: https_fn.CallableRequest) -> dict:
    _require_auth(req)
    user_id = req.auth.uid
    agent_name = req.data.get("agentName", "general_assistant")
    session_id = req.data.get("sessionId") or str(uuid.uuid4())
    initial_state = req.data.get("initialState", {})

    if agent_name not in list_available_agents():
        raise https_fn.HttpsError(
            code=https_fn.FunctionsErrorCode.NOT_FOUND,
            message=f"Agent '{agent_name}' inconnu.",
        )

    session = run_async(
        get_session_service().create_session(
            app_name=APP_NAME,
            user_id=user_id,
            session_id=session_id,
            state={**initial_state, "agent_name": agent_name},
        )
    )
    return {"sessionId": session.id, "agentName": agent_name}


@https_fn.on_call(timeout_sec=300, memory=options.MemoryOption.MB_512)
def run_agent(req: https_fn.CallableRequest) -> dict:
    _require_auth(req)
    user_id = req.auth.uid
    agent_name = req.data.get("agentName", "general_assistant")
    message = req.data.get("message", "")
    session_id = req.data.get("sessionId")

    if not message:
        raise https_fn.HttpsError(
            code=https_fn.FunctionsErrorCode.INVALID_ARGUMENT,
            message="The 'message' field is required.",
        )

    async def _run():
        nonlocal session_id
        prompt_service = get_prompt_service()
        session_service = get_session_service()

        # Load the agent with its Firestore prompt
        try:
            agent = await get_agent_with_prompt(agent_name, prompt_service)
        except ValueError as e:
            raise https_fn.HttpsError(
                code=https_fn.FunctionsErrorCode.NOT_FOUND, message=str(e)
            )
        except PromptNotFoundError as e:
            raise https_fn.HttpsError(
                code=https_fn.FunctionsErrorCode.FAILED_PRECONDITION,
                message=f"Missing prompt for agent '{agent_name}'. "
                        f"Call init_prompts() or publish_prompt() first. "
                        f"Detail: {str(e)}",
            )

        # Session management
        if session_id:
            session = await session_service.get_session(
                app_name=APP_NAME, user_id=user_id, session_id=session_id
            )
            if not session:
                raise https_fn.HttpsError(
                    code=https_fn.FunctionsErrorCode.NOT_FOUND,
                    message=f"Session '{session_id}' not found.",
                )
        else:
            session_id = str(uuid.uuid4())
            await session_service.create_session(
                app_name=APP_NAME,
                user_id=user_id,
                session_id=session_id,
                state={"agent_name": agent_name},
            )

        runner = Runner(
            agent=agent,
            app_name=APP_NAME,
            session_service=session_service,
        )

        user_message = genai_types.Content(
            role="user",
            parts=[genai_types.Part(text=message)],
        )

        final_response = ""
        fog_history = []
        async for event in runner.run_async(
            user_id=user_id,
            session_id=session_id,
            new_message=user_message,
        ):
            logger.info(
                f"[run_agent] event author={event.author}, "
                f"has_content={bool(event.content and event.content.parts)}, "
                f"is_final={event.is_final_response()}, "
                f"escalate={event.actions.escalate if event.actions else False}"
            )

            if event.content and event.content.parts:
                for part in event.content.parts:
                    if part.text:
                        final_response = part.text

            # Collect fog_checker results for the frontend
            if event.author == "fog_checker" and event.content and event.content.parts:
                try:
                    fog_data = json.loads(event.content.parts[0].text)
                    fog_history.append({
                        "iteration": len(fog_history) + 1,
                        "fog_index": fog_data["fog_index"],
                        "in_range": fog_data["in_range"],
                        "hint": fog_data.get("hint", ""),
                    })
                    logger.info(f"[run_agent] fog_history entry added: {fog_history[-1]}")
                except (json.JSONDecodeError, KeyError) as parse_err:
                    logger.warning(f"[run_agent] Failed to parse fog_checker event: {parse_err}")

        logger.info(f"[run_agent] Loop finished. fog_history length={len(fog_history)}")

        # For pipeline agents (fog_loop_pipeline), the validated text
        # is in state["draft_text"] — more reliable than the last event
        session = await session_service.get_session(
            app_name=APP_NAME, user_id=user_id, session_id=session_id
        )
        if session and session.state.get("draft_text"):
            final_response = session.state["draft_text"]

        return {"text": final_response, "fog_history": fog_history or None}

    try:
        response_text = run_async(_run())
    except https_fn.HttpsError:
        raise
    except Exception as e:
        logger.error(f"Error run_agent: {e}", exc_info=True)
        raise https_fn.HttpsError(
            code=https_fn.FunctionsErrorCode.INTERNAL,
            message=f"Internal error: {str(e)}",
        )

    if isinstance(response_text, dict):
        return {"response": response_text["text"], "fogHistory": response_text.get("fog_history"), "sessionId": session_id, "agentName": agent_name}
    return {"response": response_text, "sessionId": session_id, "agentName": agent_name}


@https_fn.on_call(timeout_sec=300, memory=options.MemoryOption.MB_512)
def run_agent_stream(req: https_fn.CallableRequest) -> dict:
    """
    Run an ADK agent with pseudo-streaming via Firestore.
    Creates a document 'agent_streams/{docId}' and writes chunks as events arrive.
    Returns { streamDocPath, sessionId } to the client listening via onSnapshot.
    """
    _require_auth(req)
    user_id = req.auth.uid
    agent_name = req.data.get("agentName", "general_assistant")
    message = req.data.get("message", "")
    session_id = req.data.get("sessionId")

    if not message:
        raise https_fn.HttpsError(
            code=https_fn.FunctionsErrorCode.INVALID_ARGUMENT,
            message="The 'message' field is required.",
        )

    db = admin_firestore.client()
    stream_ref = db.collection("agent_streams").document()

    # Initialize the document upfront (client can subscribe before completion)
    stream_ref.set({
        "status": "running",
        "chunks": [],
        "finalResponse": "",
        "error": None,
        "sessionId": session_id,
        "agentName": agent_name,
        "createdAt": admin_firestore.SERVER_TIMESTAMP,
    })

    async def _run():
        nonlocal session_id
        prompt_service = get_prompt_service()
        session_service = get_session_service()

        try:
            agent = await get_agent_with_prompt(agent_name, prompt_service)
        except ValueError as e:
            stream_ref.update({"status": "error", "error": str(e)})
            raise https_fn.HttpsError(
                code=https_fn.FunctionsErrorCode.NOT_FOUND, message=str(e)
            )
        except PromptNotFoundError as e:
            msg = (f"Missing prompt for '{agent_name}'. "
                   f"Call init_prompts() first. Detail: {e}")
            stream_ref.update({"status": "error", "error": msg})
            raise https_fn.HttpsError(
                code=https_fn.FunctionsErrorCode.FAILED_PRECONDITION, message=msg
            )

        if session_id:
            session = await session_service.get_session(
                app_name=APP_NAME, user_id=user_id, session_id=session_id
            )
            if not session:
                raise https_fn.HttpsError(
                    code=https_fn.FunctionsErrorCode.NOT_FOUND,
                    message=f"Session '{session_id}' not found.",
                )
        else:
            session_id = str(uuid.uuid4())
            await session_service.create_session(
                app_name=APP_NAME,
                user_id=user_id,
                session_id=session_id,
                state={"agent_name": agent_name},
            )
            stream_ref.update({"sessionId": session_id})

        runner = Runner(
            agent=agent,
            app_name=APP_NAME,
            session_service=session_service,
        )

        user_message = genai_types.Content(
            role="user",
            parts=[genai_types.Part(text=message)],
        )

        chunks = []
        final_response = ""

        async for event in runner.run_async(
            user_id=user_id,
            session_id=session_id,
            new_message=user_message,
        ):
            if not (event.content and event.content.parts):
                continue
            for part in event.content.parts:
                if not part.text:
                    continue
                if event.is_final_response():
                    final_response = part.text
                    chunks.append({"text": part.text})
                else:
                    # Intermediate chunk — incremental write to Firestore
                    chunks.append({"text": part.text})
                    stream_ref.update({"chunks": chunks.copy()})

        stream_ref.update({
            "status": "done",
            "chunks": chunks,
            "finalResponse": final_response,
            "sessionId": session_id,
        })

        return session_id

    try:
        final_session_id = run_async(_run())
    except https_fn.HttpsError:
        raise
    except Exception as e:
        logger.error(f"Error run_agent_stream: {e}", exc_info=True)
        stream_ref.update({"status": "error", "error": str(e)})
        raise https_fn.HttpsError(
            code=https_fn.FunctionsErrorCode.INTERNAL,
            message=f"Internal error: {str(e)}",
        )

    return {"streamDocPath": stream_ref.path, "sessionId": final_session_id}


@https_fn.on_call(timeout_sec=30)
def delete_session(req: https_fn.CallableRequest) -> dict:
    _require_auth(req)
    session_id = req.data.get("sessionId")
    if not session_id:
        raise https_fn.HttpsError(
            code=https_fn.FunctionsErrorCode.INVALID_ARGUMENT,
            message="'sessionId' is required.",
        )
    run_async(
        get_session_service().delete_session(
            app_name=APP_NAME,
            user_id=req.auth.uid,
            session_id=session_id,
        )
    )
    return {"deleted": True, "sessionId": session_id}


# ==================================================================
# PROMPT MANAGEMENT FUNCTIONS (admins only)
# ==================================================================

@https_fn.on_call(timeout_sec=30, memory=options.MemoryOption.MB_256)
def publish_prompt(req: https_fn.CallableRequest) -> dict:
    """
    Publish a new prompt version for an agent.

    Payload:
      {
        "agentName": "general_assistant",
        "instruction": "You are an assistant...",
        "comment": "Improved tone"   // optional
      }
    """
    _require_admin(req)

    agent_name = req.data.get("agentName")
    instruction = req.data.get("instruction")
    comment = req.data.get("comment", "")

    if not agent_name or not instruction:
        raise https_fn.HttpsError(
            code=https_fn.FunctionsErrorCode.INVALID_ARGUMENT,
            message="'agentName' and 'instruction' are required.",
        )
    if agent_name not in list_available_agents():
        raise https_fn.HttpsError(
            code=https_fn.FunctionsErrorCode.NOT_FOUND,
            message=f"Unknown agent '{agent_name}'.",
        )

    result = run_async(
        get_prompt_service().publish_version(
            agent_name=agent_name,
            instruction=instruction,
            created_by=req.auth.uid,
            comment=comment,
        )
    )
    return result


@https_fn.on_call(timeout_sec=30, memory=options.MemoryOption.MB_256)
def rollback_prompt(req: https_fn.CallableRequest) -> dict:
    """
    Rollback to a previous prompt version.

    Payload: { "agentName": "general_assistant", "targetVersion": 2 }
    """
    _require_admin(req)

    agent_name = req.data.get("agentName")
    target_version = req.data.get("targetVersion")

    if not agent_name or target_version is None:
        raise https_fn.HttpsError(
            code=https_fn.FunctionsErrorCode.INVALID_ARGUMENT,
            message="'agentName' and 'targetVersion' are required.",
        )

    try:
        result = run_async(
            get_prompt_service().rollback_to_version(
                agent_name=agent_name,
                target_version=int(target_version),
                rolled_back_by=req.auth.uid,
            )
        )
    except PromptNotFoundError as e:
        raise https_fn.HttpsError(
            code=https_fn.FunctionsErrorCode.NOT_FOUND, message=str(e)
        )
    return result


@https_fn.on_call(timeout_sec=30, memory=options.MemoryOption.MB_256)
def list_prompt_versions(req: https_fn.CallableRequest) -> dict:
    """
    List the version history for an agent.

    Payload: { "agentName": "general_assistant" }
    """
    _require_admin(req)

    agent_name = req.data.get("agentName")
    if not agent_name:
        raise https_fn.HttpsError(
            code=https_fn.FunctionsErrorCode.INVALID_ARGUMENT,
            message="'agentName' is required.",
        )

    versions = run_async(get_prompt_service().list_versions(agent_name))
    return {"agentName": agent_name, "versions": versions}


@https_fn.on_call(timeout_sec=30, memory=options.MemoryOption.MB_256)
def get_prompt_version(req: https_fn.CallableRequest) -> dict:
    """
    Retrieve the full detail of a version (instruction included).

    Payload: { "agentName": "general_assistant", "version": 3 }
    """
    _require_admin(req)

    agent_name = req.data.get("agentName")
    version = req.data.get("version")

    if not agent_name or version is None:
        raise https_fn.HttpsError(
            code=https_fn.FunctionsErrorCode.INVALID_ARGUMENT,
            message="'agentName' and 'version' are required.",
        )

    try:
        result = run_async(
            get_prompt_service().get_version(agent_name, int(version))
        )
    except PromptNotFoundError as e:
        raise https_fn.HttpsError(
            code=https_fn.FunctionsErrorCode.NOT_FOUND, message=str(e)
        )
    return result


@https_fn.on_call(timeout_sec=60, memory=options.MemoryOption.MB_256)
def init_prompts(req: https_fn.CallableRequest) -> dict:
    """
    Initialize all prompts from hardcoded DEFAULT_INSTRUCTIONS.
    Idempotent: does not overwrite existing prompts.
    Useful for first deployment.

    Payload: {} (no parameters required)
    """
    _require_admin(req)

    async def _init_all():
        prompt_service = get_prompt_service()
        results = []
        for agent_name, instruction in DEFAULT_INSTRUCTIONS.items():
            result = await prompt_service.init_from_hardcoded(
                agent_name=agent_name,
                instruction=instruction,
                created_by=req.auth.uid,
            )
            results.append(result)
        return results

    results = run_async(_init_all())
    return {"initialized": results}


# ==================================================================
# STRUCTURED EXTRACTION — direct LLM call without ADK Runner
# ==================================================================

# ------------------------------------------------------------------
# Pydantic schemas — define your extraction schemas here.
# Equivalent of z.object() in Genkit/Zod.
# Add as many schemas as you have extraction use cases.
# ------------------------------------------------------------------

class DirectorInfo(BaseModel):
    name: str = Field(description="Full name of the director")
    role: Optional[str] = Field(None, description="Role (manager, director...)")

class CompanyInfo(BaseModel):
    company_name: str = Field(description="Company name")
    legal_form: str = Field(description="Legal form (SA, SRL, ASBL...)")
    registration_number: Optional[str] = Field(None, description="Registration/VAT number")
    registered_address: str = Field(description="Full registered address")
    share_capital: Optional[float] = Field(None, description="Share capital in euros")
    founding_date: Optional[str] = Field(None, description="Founding date (ISO 8601)")
    directors: list[DirectorInfo] = Field(default_factory=list, description="Directors")
    corporate_purpose: str = Field(description="Corporate purpose summarized in 2-3 sentences")


# Registry of available schemas — add yours here
EXTRACTION_SCHEMAS = {
    "company_info": CompanyInfo,
    # "invoice":    InvoiceInfo,  # example for later
}

EXTRACTION_PROMPTS = {
    "company_info": (
        "Analyze this document and extract the company incorporation "
        "information. Be precise and complete."
    ),
}


# ------------------------------------------------------------------
# Callable : extract_from_pdf
# ------------------------------------------------------------------

@https_fn.on_call(
    timeout_sec=300,
    memory=options.MemoryOption.GB_1,  # More memory for PDFs
)
def extract_from_pdf(req: https_fn.CallableRequest) -> dict:
    """
    Extract structured information from a PDF stored in Firebase Storage.
    Direct LLM call — no ADK Runner, no session.

    Payload:
      {
        "storagePath": "uploads/uid/articles.pdf",  // path in Firebase Storage
        "schemaName":  "company_info"               // extraction schema to use
      }

    Returns: JSON object conforming to the corresponding Pydantic schema.

    Example return for "company_info":
      {
        "company_name": "Acme SRL",
        "legal_form": "SRL",
        "registration_number": "BE 0123.456.789",
        "registered_address": "Rue de la Loi 1, 1000 Bruxelles",
        "share_capital": 18550.0,
        "founding_date": "2023-03-15",
        "directors": [{"name": "Jean Dupont", "role": "Manager"}],
        "corporate_purpose": "..."
      }
    """
    _require_auth(req)

    storage_path = req.data.get("storagePath")
    schema_name = req.data.get("schemaName", "company_info")

    if not storage_path:
        raise https_fn.HttpsError(
            code=https_fn.FunctionsErrorCode.INVALID_ARGUMENT,
            message="'storagePath' is required.",
        )

    schema = EXTRACTION_SCHEMAS.get(schema_name)
    if not schema:
        raise https_fn.HttpsError(
            code=https_fn.FunctionsErrorCode.INVALID_ARGUMENT,
            message=f"Unknown schema '{schema_name}'. "
                    f"Available: {list(EXTRACTION_SCHEMAS.keys())}",
        )

    try:
        # 1. Download the PDF from Firebase Storage
        bucket = admin_storage.bucket()
        blob = bucket.blob(storage_path)

        if not blob.exists():
            raise https_fn.HttpsError(
                code=https_fn.FunctionsErrorCode.NOT_FOUND,
                message=f"File not found: {storage_path}",
            )

        pdf_bytes = blob.download_as_bytes()
        pdf_b64 = base64.b64encode(pdf_bytes).decode("utf-8")

        logger.info(
            f"Extraction '{schema_name}' sur {storage_path} "
            f"({len(pdf_bytes) // 1024} KB) pour user {req.auth.uid}"
        )

        # 2. Direct LLM call with Pydantic response_schema
        client = genai.Client()
        prompt = EXTRACTION_PROMPTS.get(schema_name, "Extract the information from this document.")

        response = client.models.generate_content(
            model="gemini-2.5-flash",  # Recommended for PDF extraction
            contents=[
                genai_types.Part(
                    inline_data=genai_types.Blob(
                        mime_type="application/pdf",
                        data=pdf_b64,
                    )
                ),
                genai_types.Part(text=prompt),
            ],
            config=genai_types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=schema,  # Pydantic → JSON Schema automatically
                temperature=0.1,         # Low temperature for factual extraction
            ),
        )

        # 3. Return the parsed Pydantic object as dict
        return response.parsed.model_dump()

    except https_fn.HttpsError:
        raise
    except Exception as e:
        logger.error(f"Error extract_from_pdf: {e}", exc_info=True)
        raise https_fn.HttpsError(
            code=https_fn.FunctionsErrorCode.INTERNAL,
            message=f"Extraction error: {str(e)}",
        )
