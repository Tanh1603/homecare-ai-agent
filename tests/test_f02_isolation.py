from scripts.verify_f02_isolation import isolation_errors


def test_rejects_shared_compose_names_and_published_infrastructure() -> None:
    config = {
        "name": "homecare-infra",
        "networks": {"shared": {"name": "homecare-shared", "external": True}},
        "volumes": {"data": {"name": "homecare-infra_data"}},
        "services": {
            "postgres": {
                "container_name": "postgres",
                "ports": [{"target": 5432, "published": "5432"}],
            }
        },
    }

    errors = isolation_errors(config)
    assert any("project" in error for error in errors)
    assert any("network" in error for error in errors)
    assert any("volume" in error for error in errors)
    assert any("container_name" in error for error in errors)
    assert any("published" in error for error in errors)


def test_accepts_namespaced_private_infrastructure() -> None:
    config = {
        "name": "homecare-f02",
        "networks": {"private": {"name": "homecare-f02_private"}},
        "volumes": {"data": {"name": "homecare-f02_data"}},
        "services": {
            name: {"networks": {"private": None}, "volumes": []}
            for name in ("postgres", "rabbitmq", "redis")
        },
    }

    assert isolation_errors(config) == []


def test_rejects_incomplete_infrastructure() -> None:
    config = {"name": "homecare-f02", "networks": {}, "volumes": {}, "services": {}}

    errors = isolation_errors(config)
    assert any("missing service" in error for error in errors)
