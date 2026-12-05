import asyncio

import pytest

from apps.api.security.workspace import validate_production_database_role


class _Result:
    def __init__(self, privileges):
        self.privileges = privileges

    def mappings(self):
        return self

    def one(self):
        return self.privileges


class _Session:
    def __init__(self, privileges, dialect="postgresql"):
        self.privileges = privileges
        self.dialect = type("Dialect", (), {"name": dialect})()
        self.executed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    def get_bind(self):
        return type("Bind", (), {"dialect": self.dialect})()

    async def execute(self, _statement):
        self.executed = True
        return _Result(self.privileges)


def _session_factory(session):
    return lambda: session


def test_production_database_role_accepts_unprivileged_postgresql_role():
    session = _Session(
        {
            "is_superuser": False,
            "bypasses_row_security": False,
            "can_create_databases": False,
            "can_manage_roles": False,
            "can_replicate": False,
            "can_create_database_objects": False,
            "can_create_schema_objects": False,
            "owns_application_objects": False,
            "missing_required_table_dml": False,
            "has_unneeded_table_privileges": False,
            "missing_required_sequence_privileges": False,
        }
    )

    assert (
        asyncio.run(
            validate_production_database_role(session_factory=_session_factory(session))
        )
        is None
    )
    assert session.executed is True


@pytest.mark.parametrize(
    "privilege",
    [
        "is_superuser",
        "bypasses_row_security",
        "can_create_databases",
        "can_manage_roles",
        "can_replicate",
        "can_create_database_objects",
        "can_create_schema_objects",
        "owns_application_objects",
        "missing_required_table_dml",
        "has_unneeded_table_privileges",
        "missing_required_sequence_privileges",
    ],
)
def test_production_database_role_rejects_each_privileged_capability(privilege):
    privileges = {
        "is_superuser": False,
        "bypasses_row_security": False,
        "can_create_databases": False,
        "can_manage_roles": False,
        "can_replicate": False,
        "can_create_database_objects": False,
        "can_create_schema_objects": False,
        "owns_application_objects": False,
        "missing_required_table_dml": False,
        "has_unneeded_table_privileges": False,
        "missing_required_sequence_privileges": False,
    }
    privileges[privilege] = True

    with pytest.raises(RuntimeError, match="database role is privileged"):
        asyncio.run(
            validate_production_database_role(
                session_factory=_session_factory(_Session(privileges))
            )
        )


def test_production_database_role_rejects_non_postgresql_database():
    session = _Session({}, dialect="sqlite")

    with pytest.raises(RuntimeError, match="must use PostgreSQL"):
        asyncio.run(
            validate_production_database_role(session_factory=_session_factory(session))
        )

    assert session.executed is False
