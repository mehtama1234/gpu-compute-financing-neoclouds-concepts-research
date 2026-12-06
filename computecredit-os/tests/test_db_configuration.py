from sqlalchemy.pool import NullPool


def test_test_harness_disables_async_connection_pooling_across_event_loops():
    from apps.api.db import engine

    assert isinstance(engine.pool, NullPool)
