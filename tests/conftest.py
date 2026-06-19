import structlog


def pytest_runtest_teardown(item, nextitem):
    # Keep contextvars from leaking between tests that bind them.
    structlog.contextvars.clear_contextvars()
