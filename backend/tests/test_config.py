from app.core.config import Environment, Settings


def test_cors_origins_accept_comma_separated_string() -> None:
    settings = Settings(_env_file=None, cors_origins="http://localhost:3000, http://127.0.0.1:3000")
    assert settings.cors_origins == ["http://localhost:3000", "http://127.0.0.1:3000"]


def test_database_url_escapes_special_characters() -> None:
    settings = Settings(_env_file=None, postgres_password="p@ss:w/rd", postgres_port=15432)
    url = settings.database_url()
    assert url.password == "p@ss:w/rd"
    assert url.port == 15432
    assert "p@ss:w/rd" not in url.render_as_string(hide_password=True)


def test_test_environment_uses_separate_database() -> None:
    local = Settings(_env_file=None, app_env=Environment.LOCAL, postgres_db="crumbie")
    test = Settings(_env_file=None, app_env=Environment.TEST, postgres_db="crumbie")
    assert local.database_name == "crumbie"
    assert test.database_name == "crumbie_test"


def test_prod_hides_docs() -> None:
    from app.main import create_app

    app = create_app(Settings(_env_file=None, app_env=Environment.PROD, jwt_secret="x" * 40))
    assert app.docs_url is None


def test_prod_requires_real_jwt_secret() -> None:
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(_env_file=None, app_env=Environment.PROD)
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(_env_file=None, app_env=Environment.PROD, jwt_secret="short")
