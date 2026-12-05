import hashlib

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tools.production_signing_key_probe import ROLES, probe


def _env():
    return {
        f"ATTESTATION_KMS_KEY_ID_{role}": (
            f"arn:aws:kms:us-east-1:123456789012:key/00000000-0000-4000-8000-{index:012d}"
        )
        for index, role in enumerate(ROLES, start=1)
    }


class _Kms:
    def __init__(self, keys, deny=None):
        self.keys = keys
        self.deny = deny

    def get_public_key(self, *, KeyId):
        key = self.keys[KeyId]
        return {
            "KeyId": KeyId,
            "KeySpec": "ECC_NIST_EDWARDS25519",
            "KeyUsage": "SIGN_VERIFY",
            "SigningAlgorithms": ["ED25519_SHA_512"],
            "PublicKey": key.public_key().public_bytes(
                serialization.Encoding.DER,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            ),
        }

    def sign(self, *, KeyId, Message, MessageType, SigningAlgorithm):
        if KeyId == self.deny:
            raise RuntimeError("request includes private deployment context")
        assert MessageType == "RAW"
        assert SigningAlgorithm == "ED25519_SHA_512"
        return {"KeyId": KeyId, "Signature": self.keys[KeyId].sign(Message)}


def test_probe_signs_and_verifies_all_role_challenges_without_exporting_arns():
    env = _env()
    keys = {value: Ed25519PrivateKey.generate() for value in env.values()}
    report = probe(env, client_factory=lambda _region: _Kms(keys))

    assert report["status"] == "PASS"
    assert report["institutional_acceptance"] is False
    assert set(report["checks"]) == {role.lower() for role in ROLES}
    assert all(item["status"] == "PASS" for item in report["checks"].values())
    assert all(len(item["key_reference_sha256"]) == 64 for item in report["checks"].values())
    assert all(value not in str(report) for value in env.values())


def test_probe_fails_a_key_that_cannot_sign_and_sanitizes_sdk_error():
    env = _env()
    failed_arn = env["ATTESTATION_KMS_KEY_ID_TRUSTEE"]
    keys = {value: Ed25519PrivateKey.generate() for value in env.values()}
    report = probe(env, client_factory=lambda _region: _Kms(keys, deny=failed_arn))

    assert report["status"] == "FAIL"
    assert report["checks"]["trustee"]["status"] == "FAIL"
    assert "private deployment context" not in str(report)
    assert hashlib.sha256(failed_arn.encode()).hexdigest() == report["checks"]["trustee"]["key_reference_sha256"]


def test_probe_rejects_distinct_arns_that_return_the_same_public_key():
    env = _env()
    shared_key = Ed25519PrivateKey.generate()
    keys = {value: Ed25519PrivateKey.generate() for value in env.values()}
    keys[env["ATTESTATION_KMS_KEY_ID_COLLATERAL_AGENT"]] = shared_key
    keys[env["ATTESTATION_KMS_KEY_ID_TRUSTEE"]] = shared_key
    report = probe(env, client_factory=lambda _region: _Kms(keys))

    assert report["status"] == "FAIL"
    assert report["checks"]["collateral_agent"]["status"] == "FAIL"
    assert report["checks"]["trustee"]["status"] == "FAIL"
    assert "public key" in report["checks"]["trustee"]["detail"]
    assert shared_key.public_key().public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw,
    ).hex() not in str(report)


def test_probe_blocks_duplicate_arns_and_application_private_keys():
    env = _env()
    env["ATTESTATION_KMS_KEY_ID_TRUSTEE"] = env["ATTESTATION_KMS_KEY_ID_CREDIT_OFFICER"]
    assert probe(env)["status"] == "BLOCKED"

    env = _env()
    env["ATTESTATION_PRIVATE_KEY_TRUSTEE_HEX"] = "private-material"
    report = probe(env)
    assert report["status"] == "BLOCKED"
    assert "private-material" not in str(report)
