"""
services/prompt_service.py — Agent prompt management with Firestore versioning.

Firestore structure:
  agent_prompts/{agentName}
    ├── current_version: int
    ├── updated_at: timestamp
    ├── updated_by: userId
    └── versions/ (subcollection)
          └── {versionNumber}/
                ├── instruction: str
                ├── version: int
                ├── created_at: timestamp
                ├── created_by: userId
                ├── comment: str
                └── is_active: bool

Behavior when prompt is missing:
  - Fallback to hardcoded prompt in catalogue.py (DEFAULT_INSTRUCTIONS)
  - Option: automatically create a v1 from the hardcoded value (see get_instruction)
"""

import logging
from typing import Optional
from google.cloud import firestore

logger = logging.getLogger(__name__)

PROMPTS_COLLECTION = "agent_prompts"
VERSIONS_SUBCOLLECTION = "versions"


class PromptNotFoundError(Exception):
    pass


class PromptService:
    def __init__(self, db: firestore.AsyncClient):
        self._db = db

    def _agent_ref(self, agent_name: str):
        return self._db.collection(PROMPTS_COLLECTION).document(agent_name)

    def _version_ref(self, agent_name: str, version: int):
        return (
            self._agent_ref(agent_name)
            .collection(VERSIONS_SUBCOLLECTION)
            .document(str(version))
        )

    # ------------------------------------------------------------------
    # Read: retrieve the active instruction for an agent
    # ------------------------------------------------------------------

    async def get_active_instruction(
        self,
        agent_name: str,
        fallback_instruction: Optional[str] = None,
    ) -> str:
        """
        Returns the active instruction for an agent.

        If no prompt exists in Firestore:
          - Returns fallback_instruction if provided (hardcoded prompt)
          - Raises PromptNotFoundError otherwise
        """
        agent_doc = await self._agent_ref(agent_name).get()

        if not agent_doc.exists:
            if fallback_instruction is not None:
                logger.info(
                    f"No Firestore prompt for '{agent_name}', "
                    f"using hardcoded fallback."
                )
                return fallback_instruction
            raise PromptNotFoundError(
                f"No prompt found for agent '{agent_name}'."
            )

        data = agent_doc.to_dict()
        current_version = data.get("current_version")

        if current_version is None:
            if fallback_instruction is not None:
                return fallback_instruction
            raise PromptNotFoundError(
                f"Agent '{agent_name}' found but current_version is missing."
            )

        version_doc = await self._version_ref(agent_name, current_version).get()

        if not version_doc.exists:
            raise PromptNotFoundError(
                f"Version {current_version} not found for '{agent_name}'."
            )

        return version_doc.to_dict().get("instruction", "")

    # ------------------------------------------------------------------
    # Write: publish a new prompt version
    # ------------------------------------------------------------------

    async def publish_version(
        self,
        agent_name: str,
        instruction: str,
        created_by: str,
        comment: str = "",
    ) -> dict:
        """
        Publishes a new prompt version and activates it immediately.

        Returns the new version metadata.
        """
        agent_ref = self._agent_ref(agent_name)
        agent_doc = await agent_ref.get()

        # Determine the next version number
        if agent_doc.exists:
            current_version = agent_doc.to_dict().get("current_version", 0)
            # Deactivate the previous version
            if current_version > 0:
                await self._version_ref(agent_name, current_version).update(
                    {"is_active": False}
                )
        else:
            current_version = 0

        new_version = current_version + 1

        # Write the new version in the subcollection
        version_data = {
            "instruction": instruction,
            "version": new_version,
            "created_at": firestore.SERVER_TIMESTAMP,
            "created_by": created_by,
            "comment": comment or f"Version {new_version}",
            "is_active": True,
        }
        await self._version_ref(agent_name, new_version).set(version_data)

        # Update the parent document
        await agent_ref.set(
            {
                "current_version": new_version,
                "updated_at": firestore.SERVER_TIMESTAMP,
                "updated_by": created_by,
                "agent_name": agent_name,
            },
            merge=True,
        )

        logger.info(
            f"Prompt v{new_version} published for '{agent_name}' by {created_by}."
        )

        return {
            "agentName": agent_name,
            "version": new_version,
            "comment": comment,
            "createdBy": created_by,
        }

    # ------------------------------------------------------------------
    # Rollback: reactivate a previous version
    # ------------------------------------------------------------------

    async def rollback_to_version(
        self,
        agent_name: str,
        target_version: int,
        rolled_back_by: str,
    ) -> dict:
        """
        Reactivates a previous version as the current version.
        Does not delete intermediate versions — they remain in the history.
        """
        agent_ref = self._agent_ref(agent_name)
        agent_doc = await agent_ref.get()

        if not agent_doc.exists:
            raise PromptNotFoundError(f"Agent '{agent_name}' not found.")

        # Check that the target version exists
        target_doc = await self._version_ref(agent_name, target_version).get()
        if not target_doc.exists:
            raise PromptNotFoundError(
                f"Version {target_version} not found for '{agent_name}'."
            )

        current_version = agent_doc.to_dict().get("current_version", 0)

        # Deactivate the current version
        if current_version > 0:
            await self._version_ref(agent_name, current_version).update(
                {"is_active": False}
            )

        # Reactivate the target version
        await self._version_ref(agent_name, target_version).update(
            {"is_active": True}
        )

        # Update the parent document
        await agent_ref.update(
            {
                "current_version": target_version,
                "updated_at": firestore.SERVER_TIMESTAMP,
                "updated_by": rolled_back_by,
            }
        )

        logger.info(
            f"Rollback of '{agent_name}' to v{target_version} "
            f"by {rolled_back_by} (from v{current_version})."
        )

        return {
            "agentName": agent_name,
            "rolledBackTo": target_version,
            "previousVersion": current_version,
            "rolledBackBy": rolled_back_by,
        }

    # ------------------------------------------------------------------
    # Read: list version history
    # ------------------------------------------------------------------

    async def list_versions(self, agent_name: str) -> list[dict]:
        """
        Returns all versions for an agent, sorted from newest to oldest.
        """
        agent_doc = await self._agent_ref(agent_name).get()
        if not agent_doc.exists:
            return []

        current_version = agent_doc.to_dict().get("current_version", 0)

        versions_ref = (
            self._agent_ref(agent_name)
            .collection(VERSIONS_SUBCOLLECTION)
            .order_by("version", direction=firestore.Query.DESCENDING)
        )
        docs = await versions_ref.get()

        result = []
        for doc in docs:
            data = doc.to_dict()
            # created_at may be a Firestore Timestamp — convert it
            created_at = data.get("created_at")
            if hasattr(created_at, "isoformat"):
                created_at = created_at.isoformat()

            result.append(
                {
                    "version": data.get("version"),
                    "comment": data.get("comment", ""),
                    "createdBy": data.get("created_by", ""),
                    "createdAt": str(created_at) if created_at else None,
                    "isActive": data.get("version") == current_version,
                    # Don't expose the full instruction in the list
                    # to avoid heavy payloads
                    "instructionPreview": (
                        data.get("instruction", "")[:100] + "..."
                        if len(data.get("instruction", "")) > 100
                        else data.get("instruction", "")
                    ),
                }
            )

        return result

    async def get_version(self, agent_name: str, version: int) -> dict:
        """Returns the full details of a specific version."""
        doc = await self._version_ref(agent_name, version).get()
        if not doc.exists:
            raise PromptNotFoundError(
                f"Version {version} not found for '{agent_name}'."
            )
        data = doc.to_dict()
        created_at = data.get("created_at")
        return {
            "version": data.get("version"),
            "instruction": data.get("instruction", ""),
            "comment": data.get("comment", ""),
            "createdBy": data.get("created_by", ""),
            "createdAt": str(created_at) if created_at else None,
            "isActive": data.get("is_active", False),
        }

    # ------------------------------------------------------------------
    # Init: create v1 from hardcoded prompt if absent
    # ------------------------------------------------------------------

    async def init_from_hardcoded(
        self,
        agent_name: str,
        instruction: str,
        created_by: str = "system",
    ) -> dict:
        """
        Creates v1 of an agent in Firestore from the hardcoded prompt,
        only if no version exists yet.
        Idempotent: does nothing if already initialized.
        """
        agent_doc = await self._agent_ref(agent_name).get()
        if agent_doc.exists:
            logger.info(
                f"Agent '{agent_name}' already initialized in Firestore, skipping."
            )
            return {"skipped": True, "agentName": agent_name}

        return await self.publish_version(
            agent_name=agent_name,
            instruction=instruction,
            created_by=created_by,
            comment="Initial version (from hardcoded)",
        )
