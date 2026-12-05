"""Fail closed on obvious shared-resource use in rendered F02 Compose JSON.

Usage: docker compose ... config --format json | python scripts/verify_f02_isolation.py -
Rendered configuration may contain credentials; do not print or commit it.
"""

import json
import sys
from pathlib import Path
from typing import Any


def isolation_errors(config: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    prefix = "homecare-f02"
    if not str(config.get("name", "")).startswith(prefix):
        errors.append("project name must start with homecare-f02")

    services = config.get("services", {})
    for required in ("postgres", "rabbitmq", "redis"):
        if required not in services:
            errors.append(f"missing service {required}")

    for kind in ("networks", "volumes"):
        for key, item in config.get(kind, {}).items():
            if not isinstance(item, dict) or not str(item.get("name", "")).startswith(
                prefix
            ):
                errors.append(f"{kind[:-1]} {key} must have a namespaced name")
            if isinstance(item, dict) and item.get("external"):
                errors.append(f"{kind[:-1]} {key} must not be external")

    for service_name, service in services.items():
        if not isinstance(service, dict):
            errors.append(f"service {service_name} has invalid configuration")
            continue
        container_name = service.get("container_name")
        if container_name and not str(container_name).startswith(prefix):
            errors.append(f"service {service_name} container_name is not namespaced")
        ports = service.get("ports", [])
        if service_name in {"postgres", "rabbitmq", "redis"} and ports:
            errors.append(f"service {service_name} has published infrastructure ports")
        if service_name in {"api-gateway", "gateway"}:
            for port in ports:
                if not isinstance(port, dict) or port.get("host_ip") not in {
                    "127.0.0.1",
                    "::1",
                }:
                    errors.append("gateway published port must bind to loopback")
    return errors


def main() -> int:
    if len(sys.argv) != 2:
        print(
            "usage: verify_f02_isolation.py <rendered-compose-json|->", file=sys.stderr
        )
        return 2
    try:
        source = (
            sys.stdin.read()
            if sys.argv[1] == "-"
            else Path(sys.argv[1]).read_text(encoding="utf-8")
        )
        config = json.loads(source)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"cannot read rendered Compose JSON: {exc}", file=sys.stderr)
        return 2
    if not isinstance(config, dict):
        print("rendered Compose configuration must be an object", file=sys.stderr)
        return 2
    errors = isolation_errors(config)
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        return 1
    print("F02 Compose resource isolation preflight passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
