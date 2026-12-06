import pytest

from apps.api.security.oidc_gateway import OidcWorkspaceGateway
from apps.api.security.oidc_identity import OidcIdentity


def _gateway(**overrides):
    values = {
        "issuer": "https://id.example.test",
        "client_id": "computecredit-client",
        "workspace_id": "institution-001",
        "jwks": {"keys": [{"kid": "idp-key", "kty": "OKP"}]},
        "group_role_map": {
            "computecredit-analyst": "analyst",
            "computecredit-officer": "credit_officer",
        },
        "group_resource_grants": {
            "computecredit-analyst": (
                {
                    "resource_type": "deal",
                    "resource_id": "facility-1",
                    "actions": ["read_deal"],
                },
            ),
        },
        "signer": object(),
    }
    values.update(overrides)
    return OidcWorkspaceGateway(**values)


def test_verified_groups_map_to_one_role_and_exact_resource_grants():
    gateway = _gateway()
    principal = gateway.map_identity(
        OidcIdentity(
            issuer="https://id.example.test",
            subject="stable-subject",
            authentication_methods=("mfa", "pwd"),
            authentication_context=None,
            groups=("computecredit-analyst", "unmapped-group"),
            signing_key_id="test-key",
            id_token_sha256="e" * 64,
        )
    )
    assert principal.subject == "stable-subject"
    assert principal.workspace_id == "institution-001"
    assert principal.role == "analyst"
    assert principal.amr == ("mfa", "pwd")
    assert principal.resource_grants == (
        {
            "resource_type": "deal",
            "resource_id": "facility-1",
            "actions": ["read_deal"],
        },
    )


@pytest.mark.parametrize(
    "groups",
    [
        ("unmapped-group",),
        ("computecredit-analyst", "computecredit-officer"),
    ],
)
def test_mapping_rejects_missing_or_ambiguous_role(groups):
    with pytest.raises(ValueError, match="exactly one workspace role"):
        _gateway().map_identity(
            OidcIdentity(
                issuer="https://id.example.test",
                subject="stable-subject",
                authentication_methods=("mfa",),
                authentication_context=None,
                groups=groups,
                signing_key_id="test-key",
                id_token_sha256="e" * 64,
            )
        )


def test_gateway_rejects_overbroad_grants_and_snapshots_mapping_configuration():
    wildcard = {
        "resource_type": "deal",
        "resource_id": "*",
        "actions": ["read_deal"],
    }
    with pytest.raises(ValueError, match="Invalid workspace resource grant"):
        _gateway(group_resource_grants={"computecredit-analyst": (wildcard,)})

    role_map = {"computecredit-analyst": "analyst"}
    grant = {
        "resource_type": "deal",
        "resource_id": "facility-1",
        "actions": ["read_deal"],
    }
    grant_map = {"computecredit-analyst": [grant]}
    gateway = _gateway(group_role_map=role_map, group_resource_grants=grant_map)
    role_map["computecredit-analyst"] = "admin"
    grant["resource_id"] = "*"
    assert gateway.map_identity(
        OidcIdentity(
            issuer="https://id.example.test",
            subject="stable-subject",
            authentication_methods=("mfa",),
            authentication_context=None,
            groups=("computecredit-analyst",),
            signing_key_id="test-key",
            id_token_sha256="e" * 64,
        )
    ).role == "analyst"
    with pytest.raises(TypeError):
        gateway.group_role_map["computecredit-analyst"] = "admin"

    jwks = {"keys": [{"kid": "original-key", "key_ops": ["verify"]}]}
    snapshotted = _gateway(jwks=jwks)
    jwks["keys"][0]["kid"] = "changed-key"
    assert snapshotted.jwks["keys"][0]["kid"] == "original-key"
    with pytest.raises(TypeError):
        snapshotted.jwks["keys"][0]["kid"] = "changed-key"


def test_mapping_policy_digest_is_stable_and_changes_with_authorization_policy():
    first = _gateway()
    reordered = _gateway(
        group_role_map={
            "computecredit-officer": "credit_officer",
            "computecredit-analyst": "analyst",
        },
        group_resource_grants={
            "computecredit-analyst": (
                {
                    "resource_type": "deal",
                    "resource_id": "facility-1",
                    "actions": ["read_deal"],
                },
            ),
        },
    )
    changed = _gateway(
        group_role_map={
            "computecredit-analyst": "reader",
            "computecredit-officer": "credit_officer",
        },
    )
    assert first.identity_policy_sha256 == reordered.identity_policy_sha256
    assert first.identity_policy_sha256 != changed.identity_policy_sha256


def test_gateway_merges_exact_grants_from_groups_with_the_same_role():
    gateway = _gateway(
        group_role_map={"group-a": "analyst", "group-b": "analyst"},
        group_resource_grants={
            "group-a": ({
                "resource_type": "deal",
                "resource_id": "facility-1",
                "actions": ["read_deal"],
            },),
            "group-b": ({
                "resource_type": "deal",
                "resource_id": "facility-1",
                "actions": ["read_draws"],
            },),
        },
    )
    principal = gateway.map_identity(
        OidcIdentity(
            issuer="https://id.example.test",
            subject="stable-subject",
            authentication_methods=("mfa",),
            authentication_context=None,
            groups=("group-a", "group-b"),
            signing_key_id="test-key",
            id_token_sha256="e" * 64,
        )
    )
    assert principal.role == "analyst"
    assert principal.resource_grants == (
        {
            "resource_type": "deal",
            "resource_id": "facility-1",
            "actions": ["read_deal", "read_draws"],
        },
    )
