import asyncio
import logging
from panoramisk import Manager
from app.config import settings
from app.utils.phone import normalize_phone

logger = logging.getLogger(__name__)

# Global AMI manager singleton
manager: Manager | None = None


async def connect_ami() -> Manager:
    """Connect to Asterisk AMI. Call on app startup."""
    global manager
    if manager is not None:
        return manager
    manager = Manager(
        host=settings.ami_host,
        port=settings.ami_port,
        username=settings.ami_username,
        secret=settings.ami_secret,
    )
    await manager.connect()
    logger.info(f"Connected to Asterisk AMI at {settings.ami_host}:{settings.ami_port}")
    return manager


async def disconnect_ami() -> None:
    """Disconnect from AMI. Call on app shutdown."""
    global manager
    if manager:
        manager.close()
        manager = None


class AmiService:
    def __init__(self, ami_manager: Manager):
        self._manager = ami_manager

    def _normalize_phone(self, phone: str) -> str:
        return normalize_phone(phone)

    async def originate_call(
        self,
        phone: str,
        manager_extension: str,
        lead_id: int,
        call_token: str | None = None,
    ) -> dict:
        """
        Initiate outbound call.
        Asterisk first rings the manager, then bridges to client.

        ``call_token`` is passed to the dialplan as the ``CALL_TOKEN`` channel
        variable. The ``[autodialer]`` context echoes it back to
        ``/webhooks/call-result`` as ``asterisk_unique_id`` so the result can be
        matched to the ``Call`` row the caller created with the same token.
        """
        phone = self._normalize_phone(phone)
        # AMI Originate splits the Variable header on commas into separate
        # channel variables, so LEAD_ID and CALL_TOKEN ride in one header.
        variables = f"LEAD_ID={lead_id}"
        if call_token:
            variables += f",CALL_TOKEN={call_token}"
        action = {
            "Action": "Originate",
            "Channel": f"PJSIP/manager_{manager_extension}",
            "Exten": phone,
            "Context": "autodialer",
            "Priority": "1",
            "Timeout": "30000",
            "CallerID": f"Lead {lead_id} <{phone}>",
            "Variable": variables,
            "Async": "true",
        }
        result = await self._manager.send_action(action)
        logger.info(f"Originate call to {phone} for lead {lead_id}: {result}")
        return result

    async def hangup(self, channel: str) -> dict:
        """Terminate active call by channel ID."""
        result = await self._manager.send_action({
            "Action": "Hangup",
            "Channel": channel,
        })
        return result

    async def get_active_channels(self) -> list[dict]:
        """Get list of active channels."""
        result = await self._manager.send_action({"Action": "CoreShowChannels"})
        return result if isinstance(result, list) else []

    async def get_queue_status(self, queue_name: str = "managers") -> dict:
        """Get manager queue status."""
        result = await self._manager.send_action({
            "Action": "QueueStatus",
            "Queue": queue_name,
        })
        return result


def get_ami_service() -> AmiService:
    """FastAPI dependency injection."""
    if manager is None:
        raise RuntimeError("AMI not connected. Call connect_ami() first.")
    return AmiService(manager)
