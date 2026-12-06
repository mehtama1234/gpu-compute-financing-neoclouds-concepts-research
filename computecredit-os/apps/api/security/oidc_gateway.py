"""Configured OIDC-to-workspace assertion adapter.

This joins token verification, explicit institution-owned group mappings, and
the KMS-backed workspace assertion issuer. JWKS acquisition, nonce creation,
session handling, and the mapping configuration remain deployment-owned.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType

from .identity_gateway import (
    KmsEd25519JwtSigner,
    VerifiedPrincipal,
    issue_workspace_assertion,
)
from .kms_escrow import WORKSPACE_ROLES, _workspace_resource_grants
from .oidc_identity import OidcIdentity, verify_oidc_id_token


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

    def __post_init__(self):
        if (
            not isinstance(self.workspace_id, str)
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
            MappingProxyType({
                "keys": tuple(MappingProxyType(dict(key)) for key in self.jwks["keys"])
            }),
        )
        object.__setattr__(self, "group_role_map", MappingProxyType(dict(self.group_role_map)))
        object.__setattr__(
            self,
            "group_resource_grants",
            MappingProxyType(normalized_grants),
        )

    def map_identity(self, identity: OidcIdentity) -> VerifiedPrincipal:
        if (
            not isinstance(identity, OidcIdentity)
            or identity.issuer != self.issuer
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
        grants = [
            {
                "resource_type": resource_type,
                "resource_id": resource_id,
                "actions": list(actions),
            }
            for group in identity.groups
            for resource_type, resource_id, actions
            in self.group_resource_grants.get(group, ())
        ]
        _workspace_resource_grants(grants)
        authentication_methods = set(identity.authentication_methods)
        authentication_methods.add("mfa")
        return VerifiedPrincipal(
            subject=identity.subject,
            workspace_id=self.workspace_id,
            role=next(iter(matched_roles)),
            amr=tuple(sorted(authentication_methods)),
            resource_grants=tuple(grants),
        )

    async def issue(self, id_token: str, *, nonce: str, now: int | None = None) -> str:
        """Verify a login response, map signed groups, then mint its assertion."""
        identity = verify_oidc_id_token(
            id_token,
            jwks={"keys": [dict(key) for key in self.jwks["keys"]]},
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
