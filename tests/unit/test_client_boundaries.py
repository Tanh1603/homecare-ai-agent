import ast
from pathlib import Path


def test_homecare_clients_do_not_depend_on_agent_conversation_or_tools() -> None:
    package = Path(__file__).parents[2] / "src" / "homecare_ai" / "clients" / "homecare"

    for source in package.glob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        imported_modules = [
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module
        ]
        imported_modules.extend(
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
        )
        assert not any(
            module.startswith(
                ("homecare_ai.agents", "homecare_ai.conversation", "homecare_ai.tools")
            )
            for module in imported_modules
        ), source
