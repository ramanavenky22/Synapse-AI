from __future__ import annotations

import json
from pathlib import Path
from typing import Any


_JS_EXTENSIONS = (".js", ".jsx", ".ts", ".tsx")
_PYTHON_EXTENSIONS = (".py",)


def _module_key_from_path(path_str: str) -> str:
    p = Path(path_str)
    no_suffix = p.with_suffix("")
    parts = list(no_suffix.parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def build_module_index(manifest: dict) -> dict[str, str]:
    """
    Build module-name -> repository file path index from Layer 1 source files.
    """
    source_files = manifest.get("source_files", [])
    if not isinstance(source_files, list):
        return {}

    index: dict[str, str] = {}
    for file_info in source_files:
        if not isinstance(file_info, dict):
            continue
        original_path = file_info.get("original_path")
        if not isinstance(original_path, str) or not original_path:
            continue

        key = _module_key_from_path(original_path)
        if key:
            index[key] = original_path
    return index


def build_path_index(manifest: dict) -> dict[str, str]:
    """Build a normalized repository-relative path -> file path index."""
    source_files = manifest.get("source_files", [])
    if not isinstance(source_files, list):
        return {}

    index: dict[str, str] = {}
    for file_info in source_files:
        if not isinstance(file_info, dict):
            continue
        original_path = file_info.get("original_path")
        if isinstance(original_path, str) and original_path:
            index[Path(original_path).as_posix()] = original_path
    return index


def _path_candidates(path: Path, extensions: tuple[str, ...]) -> list[str]:
    """Return common module-file candidates in deterministic order."""
    normalized = path.as_posix().lstrip("./")
    candidates = [normalized]
    if not path.suffix:
        candidates.extend(f"{normalized}{ext}" for ext in extensions)
        candidates.extend(f"{normalized}/index{ext}" for ext in extensions)
    return candidates


def _resolve_path_import(
    source_file: str,
    module: str,
    path_index: dict[str, str],
) -> str | None:
    """Resolve a JavaScript/TypeScript relative path import."""
    module_path = module.split("?", 1)[0].split("#", 1)[0]
    candidate_path = Path(source_file).parent / module_path
    for candidate in _path_candidates(candidate_path, _JS_EXTENSIONS):
        if candidate in path_index:
            return path_index[candidate]
    return None


def _resolve_python_import(
    source_file: str,
    module: str,
    name: str | None,
    module_index: dict[str, str],
) -> str | None:
    """Resolve absolute and package-relative Python imports."""
    module_str = module.strip()
    leading_dots = len(module_str) - len(module_str.lstrip("."))
    module_name = module_str[leading_dots:].replace("/", ".")

    if leading_dots:
        source_path = Path(source_file)
        package_parts = source_path.parent.parts
        if leading_dots - 1 > len(package_parts):
            return None
        base_parts = package_parts[: len(package_parts) - (leading_dots - 1)]
        relative_parts = tuple(part for part in module_name.split(".") if part)
        lookup_parts = (*base_parts, *relative_parts)
        lookup_key = ".".join(lookup_parts)
    else:
        lookup_key = module_name

    if lookup_key and lookup_key in module_index:
        return module_index[lookup_key]

    # ``from package import module`` can refer to package/module.py rather
    # than only package/__init__.py.
    if name and lookup_key:
        child_key = f"{lookup_key}.{name}"
        if child_key in module_index:
            return module_index[child_key]
    return None


def resolve_import(
    source_file: str,
    import_record: dict,
    module_index: dict[str, str],
    path_index: dict[str, str] | None = None,
    language: str | None = None,
) -> dict[str, Any]:
    """
    Resolve one parsed import record to an internal target file when possible.
    """
    module = import_record.get("module")
    name = import_record.get("name")
    import_type = import_record.get("import_type")
    line_no = import_record.get("line_no")

    module_str = str(module) if module is not None else ""
    path_index = path_index or {}
    language_key = (language or "").strip().lower()

    target_file: str | None = None
    if language_key in {"javascript", "typescript"} and module_str.startswith("."):
        target_file = _resolve_path_import(source_file, module_str, path_index)
    elif language_key == "python":
        target_file = _resolve_python_import(
            source_file=source_file,
            module=module_str,
            name=name if isinstance(name, str) else None,
            module_index=module_index,
        )
    else:
        lookup_key = module_str.strip().lstrip(".")
        target_file = module_index.get(lookup_key)

    if target_file is not None:
        return {
            "source_file": source_file,
            "target_file": target_file,
            "import_module": module_str,
            "import_name": name,
            "import_type": import_type,
            "line_no": line_no,
            "is_external": False,
            "resolution_status": "resolved",
        }

    return {
        "source_file": source_file,
        "target_file": None,
        "import_module": module_str,
        "import_name": name,
        "import_type": import_type,
        "line_no": line_no,
        "is_external": True,
        "resolution_status": "external_or_unresolved",
    }


def resolve_all_imports(manifest: dict, parsed_files: list[dict]) -> list[dict]:
    """
    Resolve imports for all parsed files to internal targets where possible.
    """
    module_index = build_module_index(manifest)
    path_index = build_path_index(manifest)
    dependencies: list[dict] = []

    for parsed in parsed_files:
        if not isinstance(parsed, dict):
            continue
        source_file = parsed.get("file_path")
        if not isinstance(source_file, str) or not source_file:
            continue

        imports = parsed.get("imports", [])
        if not isinstance(imports, list):
            continue

        for import_record in imports:
            if not isinstance(import_record, dict):
                continue
            dependencies.append(
                resolve_import(
                    source_file,
                    import_record,
                    module_index,
                    path_index=path_index,
                    language=parsed.get("language"),
                )
            )

    return dependencies


def save_resolved_dependencies(dependencies: list[dict], output_path: Path) -> Path:
    """
    Persist resolved dependency records as pretty JSON.
    """
    out = Path(output_path).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dependencies, indent=2), encoding="utf-8")
    return out
