"""Configured OIDC-to-workspace assertion adapter.

This joins token verification, explicit institution-owned group mappings, and
the KMS-backed workspace assertion issuer. JWKS acquisition, nonce creation,
session handling, and the mapping configuration remain deployment-owned.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from .identity_gateway import (
    KmsEd25519JwtSigner,
    VerifiedPrincipal,
    issue_workspace_assertion,
)
from .kms_escrow import WORKSPACE_ROLES, _workspace_resource_grants
from .oidc_identity import OidcIdentity, verify_oidc_id_token


def _freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    return value


def _thaw(value):
    if isinstance(value, Mapping):
        return {key: _thaw(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw(item) for item in value]
    return value


@dataclass(frozen=True)
class OidcWorkspaceGateway:
    """Issue assertions using operator-configured OIDC and group policy."""

    issuer: str
    client_id: str
    workspace_id: str
    jwks: dict
    group_role_map: dict[str, str]
    group_resource_grants: dict[str, tuple[dict, ...]]
    signer: KmsEd25519JwtSigner
    groups_claim: str = "groups"
    required_mfa_methods: frozenset[str] = frozenset({"mfa"})
    identity_policy_sha256: str = field(init=False)

    def __post_init__(self):
        if (
            not isinstance(self.issuer, str)
            or not self.issuer.startswith("https://")
            or self.issuer != self.issuer.strip()
            or len(self.issuer) > 2048
            or not isinstance(self.client_id, str)
            or not self.client_id
            or self.client_id != self.client_id.strip()
            or len(self.client_id) > 512
            or not isinstance(self.groups_claim, str)
            or not self.groups_claim
            or len(self.groups_claim) > 256
            or not isinstance(self.required_mfa_methods, frozenset)
            or not self.required_mfa_methods
            or any(
                not isinstance(method, str) or not method
                for method in self.required_mfa_methods
            )
            or not isinstance(self.workspace_id, str)
            or not self.workspace_id
            or self.workspace_id != self.workspace_id.strip()
            or len(self.workspace_id) > 128
            or not isinstance(self.jwks, dict)
            or not isinstance(self.jwks.get("keys"), list)
            or not self.jwks["keys"]
            or len(self.jwks["keys"]) > 100
            or any(not isinstance(key, dict) for key in self.jwks["keys"])
            or not isinstance(self.group_role_map, dict)
            or not self.group_role_map
            or any(
                not isinstance(group, str)
                or not group
                or group != group.strip()
                or len(group) > 256
                or not isinstance(role, str)
                or role not in WORKSPACE_ROLES
                for group, role in self.group_role_map.items()
            )
            or not isinstance(self.group_resource_grants, dict)
            or any(
                group not in self.group_role_map
                for group in self.group_resource_grants
            )
        ):
            raise ValueError("Invalid OIDC workspace mapping policy")
        normalized_grants = {}
        for group, declared_grants in self.group_resource_grants.items():
            if not isinstance(declared_grants, (list, tuple)):
                raise ValueError("Invalid OIDC workspace mapping policy")
            grants = list(declared_grants)
            parsed = _workspace_resource_grants(grants)
            normalized = {}
            for resource_type, resource_id, action in parsed:
                key = (resource_type, resource_id)
                normalized.setdefault(key, set()).add(action)
            normalized_grants[group] = tuple(
                (resource_type, resource_id, tuple(sorted(actions)))
                for (resource_type, resource_id), actions in sorted(normalized.items())
            )
        object.__setattr__(
            self,
            "jwks",
            _freeze(self.jwks),
        )
        object.__setattr__(self, "group_role_map", MappingProxyType(dict(self.group_role_map)))
        object.__setattr__(
            self,
            "group_resource_grants",
            MappingProxyType(normalized_grants),
        )
        policy = {
            "format": "computecredit-oidc-mapping-policy/1",
            "issuer": self.issuer,
            "client_id": self.client_id,
            "workspace_id": self.workspace_id,
            "groups_claim": self.groups_claim,
            "required_mfa_methods": sorted(self.required_mfa_methods),
            "group_role_map": sorted(self.group_role_map.items()),
            "group_resource_grants": {
                group: [
                    {
                        "resource_type": resource_type,
                        "resource_id": resource_id,
                        "actions": list(actions),
                    }
                    for resource_type, resource_id, actions in grants
                ]
                for group, grants in sorted(normalized_grants.items())
            },
        }
        policy_bytes = json.dumps(
            policy, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        object.__setattr__(
            self, "identity_policy_sha256", hashlib.sha256(policy_bytes).hexdigest()
        )

    def map_identity(self, identity: OidcIdentity) -> VerifiedPrincipal:
        if (
            not isinstance(identity, OidcIdentity)
            or identity.issuer != self.issuer
            or not isinstance(identity.signing_key_id, str)
            or not identity.signing_key_id
            or len(identity.signing_key_id) > 256
            or not isinstance(identity.id_token_sha256, str)
            or len(identity.id_token_sha256) != 64
            or any(
                character not in "0123456789abcdef"
                for character in identity.id_token_sha256
            )
            or not self.required_mfa_methods.intersection(
                identity.authentication_methods
            )
        ):
            raise ValueError("A verified OIDC identity is required")
        matched_roles = {
            role for group, role in self.group_role_map.items()
            if group in identity.groups
        }
        if len(matched_roles) != 1:
            raise ValueError("OIDC groups do not map to exactly one workspace role")
        declared_grants = [
            {
                "resource_type": resource_type,
                "resource_id": resource_id,
                "actions": list(actions),
            }
            for group in identity.groups
            for resource_type, resource_id, actions
            in self.group_resource_grants.get(group, ())
        ]
        parsed_grants = _workspace_resource_grants(declared_grants)
        merged_grants = {}
        for resource_type, resource_id, action in parsed_grants:
            merged_grants.setdefault((resource_type, resource_id), set()).add(action)
        grants = tuple(
            {
                "resource_type": resource_type,
                "resource_id": resource_id,
                "actions": sorted(actions),
            }
            for (resource_type, resource_id), actions in sorted(merged_grants.items())
        )
        authentication_methods = set(identity.authentication_methods)
        authentication_methods.add("mfa")
        groups_payload = json.dumps(
            sorted(identity.groups), ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        return VerifiedPrincipal(
            subject=identity.subject,
            workspace_id=self.workspace_id,
            role=next(iter(matched_roles)),
            amr=tuple(sorted(authentication_methods)),
            resource_grants=grants,
            identity_policy_sha256=self.identity_policy_sha256,
            identity_groups_sha256=hashlib.sha256(groups_payload).hexdigest(),
            oidc_signing_key_id=identity.signing_key_id,
            oidc_id_token_sha256=identity.id_token_sha256,
        )

    async def issue(self, id_token: str, *, nonce: str, now: int | None = None) -> str:
        """Verify a login response, map signed groups, then mint its assertion."""
        identity = verify_oidc_id_token(
            id_token,
            jwks=_thaw(self.jwks),
            issuer=self.issuer,
            client_id=self.client_id,
            nonce=nonce,
            groups_claim=self.groups_claim,
            required_mfa_methods=self.required_mfa_methods,
            now=now,
        )
        principal = self.map_identity(identity)
        return await issue_workspace_assertion(
            principal,
            issuer=self.issuer,
            expected_workspace_id=self.workspace_id,
            signer=self.signer,
        )
