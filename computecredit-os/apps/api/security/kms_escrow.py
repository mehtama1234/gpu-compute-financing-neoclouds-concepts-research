import json
import os
import secrets
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import Header, HTTPException


def custodian(authorization: str = Header(default="")):
    prefix, _, token = authorization.partition(" ")
    if prefix == "Bearer" and token:
        for actor, secret in json.loads(os.environ.get("CUSTODIANS") or "{}").items():
            if secrets.compare_digest(token, secret):
                return actor
    raise HTTPException(401, "A custodian credential is required")


def seal(plaintext: bytes, deal_id: str, kms, key_id):
    aad = deal_id.encode()
    key = kms.generate_data_key(
        KeyId=key_id, KeySpec="AES_256", EncryptionContext={"deal": deal_id}
    )
    nonce = os.urandom(12)
    return nonce + AESGCM(key["Plaintext"]).encrypt(nonce, plaintext, aad), key[
        "CiphertextBlob"
    ]


def unseal(ciphertext, wrapped, deal_id, kms):
    key = kms.decrypt(CiphertextBlob=wrapped, EncryptionContext={"deal": deal_id})[
        "Plaintext"
    ]
    return AESGCM(key).decrypt(ciphertext[:12], ciphertext[12:], deal_id.encode())
