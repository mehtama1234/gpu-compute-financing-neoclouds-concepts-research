import os
from pathlib import Path
import secrets
import tempfile

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient as FastAPITestClient
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

tmp = tempfile.TemporaryDirectory()
os.environ["COMPUTECREDIT_TESTING"] = "1"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or (
    "sqlite+aiosqlite:///" + (Path(tmp.name) / "test.db").as_posix()
)
from apps.api.main import app
from apps.api.seed import seed


class TestClient(FastAPITestClient):
    def request(self, method, url, *args, **kwargs):
        if method.upper() == "POST" and os.getenv("COMPUTECREDIT_MODE") == "production":
            headers = dict(kwargs.get("headers") or {})
            if not any(key.lower() == "idempotency-key" for key in headers):
                headers["Idempotency-Key"] = "pytest-" + secrets.token_urlsafe(18)
            kwargs["headers"] = headers
        return super().request(method, url, *args, **kwargs)


@pytest.fixture(autouse=True)
def test_kms_signing_provider(monkeypatch):
    """Use a deterministic in-process KMS double for production-mode tests."""
    from apps.api.security import attestation

    role_keys = {
        role: Ed25519PrivateKey.from_private_bytes(bytes([index]) * 32)
        for index, role in enumerate(attestation.ROLES, start=1)
    }
    key_ids = {
        role: (
            f"arn:aws:kms:us-east-1:123456789012:key/"
            f"00000000-0000-4000-8000-{index:012d}"
        )
        for index, role in enumerate(attestation.ROLES, start=1)
    }
    by_id = {key_ids[role]: key for role, key in role_keys.items()}

    class KmsDouble:
        def get_public_key(self, *, KeyId):
            public_key = by_id[KeyId].public_key()
            return {
                "KeyId": KeyId,
                "KeySpec": attestation.KMS_KEY_SPEC,
                "KeyUsage": "SIGN_VERIFY",
                "SigningAlgorithms": [attestation.KMS_SIGNING_ALGORITHM],
                "PublicKey": public_key.public_bytes(
                    Encoding.DER, PublicFormat.SubjectPublicKeyInfo
                ),
            }

        def sign(self, *, KeyId, Message, MessageType, SigningAlgorithm):
            assert MessageType == "RAW"
            assert SigningAlgorithm == attestation.KMS_SIGNING_ALGORITHM
            return {"Signature": by_id[KeyId].sign(Message)}

    for role, key_id in key_ids.items():
        monkeypatch.setenv(f"ATTESTATION_KMS_KEY_ID_{role.upper()}", key_id)
    monkeypatch.setattr(attestation, "_kms_client", lambda _region: KmsDouble())
    attestation._kms_public_key_info.cache_clear()
    yield
    attestation._kms_public_key_info.cache_clear()


@pytest.fixture(scope="session")
def client():
    import asyncio

    root = Path(__file__).resolve().parents[1]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    command.upgrade(cfg, "head")

    async def seed_and_disconnect():
        from apps.api.db import engine

        await seed()
        await engine.dispose()

    asyncio.run(seed_and_disconnect())
    with TestClient(app) as c:
        yield c
        from apps.api.db import engine

        c.portal.call(engine.dispose)
    tmp.cleanup()
