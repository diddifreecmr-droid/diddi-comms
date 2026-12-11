from app_base.core.settings import Settings
from app_base.modules.context.infra.factory import resolver_for_owner


def test_resolver_factory_uses_configured_owner_registry() -> None:
    settings = Settings(
        owner_service_resolvers_json='{"custom-owner":{"base_url":"https://owner.test","client_id":"diddicomms-local-owner","client_secret":"secret","audience":"custom-owner","scope":"custom-owner:comms-task:read"}}',
        identity_service_token_url="https://identity.test/identity/v1/auth/service/token",
    )

    resolver = resolver_for_owner("custom-owner", settings)

    assert resolver.config.name == "custom-owner"
    assert resolver.config.base_url == "https://owner.test"
    assert resolver.config.context_scope == "custom-owner:comms-task:read"


def test_unconfigured_owner_is_a_clean_503_not_a_crash_or_a_validation_error() -> None:
    import pytest

    from app_base.core.errors import ApiError

    settings = Settings(owner_service_resolvers_json="{}")

    with pytest.raises(ApiError) as caught:
        resolver_for_owner("diddisend", settings)

    assert caught.value.status_code == 503
    assert caught.value.code == "CONTEXT_RESOLVER_NOT_CONFIGURED"
    assert "diddisend" not in caught.value.message  # the owner name stays in the log


def test_resolver_entry_without_a_secret_is_the_same_clean_503() -> None:
    import pytest

    from app_base.core.errors import ApiError

    settings = Settings(
        owner_service_resolvers_json='{"diddisend":{"base_url":"https://send.test","client_id":"c","client_secret":"","audience":"diddisend","scope":"s"}}',
        identity_service_token_url="https://identity.test/token",
    )

    with pytest.raises(ApiError) as caught:
        resolver_for_owner("diddisend", settings)

    assert (caught.value.status_code, caught.value.code) == (503, "CONTEXT_RESOLVER_NOT_CONFIGURED")
