from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

RESULT_MARKER = "__FAAS_RESULT__:"
TEMPLATES_DIR = Path(__file__).parent / "templates"


class RuntimeUnavailableError(RuntimeError):
    """Raised when a requested virtualization runtime is not available on the host."""


class FunctionTimeoutError(TimeoutError):
    """Raised when a function exceeds its configured execution timeout."""


@dataclass
class ExecutionResult:
    output: Any
    stdout: str = ""
    stderr: str = ""
    init_time_ms: float = 0.0
    exec_duration_ms: float = 0.0
    total_time_ms: float = 0.0
    is_cold_start: bool = False
    memory_peak_mb: Optional[float] = None
    runtime: str = "process"
    extra: Dict[str, Any] = field(default_factory=dict)


def get_template_path(language: str, template_type: str) -> Path:
    template_map = {
        "python": {
            "function": "python_function.py.template",
            "dockerfile": "Dockerfile.python.template",
        },
        "javascript": {
            "function": "javascript_function.js.template",
            "dockerfile": "Dockerfile.javascript.template",
        },
    }
    lang = (language or "").lower()
    if lang not in template_map:
        raise ValueError(f"Unsupported language: {language}")
    if template_type not in template_map[lang]:
        raise ValueError(f"Unsupported template type: {template_type}")
    return TEMPLATES_DIR / template_map[lang][template_type]


def render_function_source(language: str, code: str) -> Tuple[str, str]:
    """Render function wrapper source and return (filename, content)."""
    template_path = get_template_path(language, "function")
    template_content = template_path.read_text(encoding="utf-8")
    rendered = template_content.replace("{{FUNCTION_CODE}}", code)
    filename = "function.py" if language.lower() == "python" else "function.js"
    return filename, rendered


def render_dockerfile(language: str) -> str:
    template_path = get_template_path(language, "dockerfile")
    return template_path.read_text(encoding="utf-8")


def write_build_context(language: str, code: str, target_dir: str) -> str:
    """Write function source and Dockerfile into target_dir and return source path."""
    filename, source = render_function_source(language, code)
    src_path = os.path.join(target_dir, filename)
    with open(src_path, "w", encoding="utf-8") as f:
        f.write(source)

    dockerfile_content = render_dockerfile(language)
    dockerfile_path = os.path.join(target_dir, "Dockerfile")
    with open(dockerfile_path, "w", encoding="utf-8") as f:
        f.write(dockerfile_content)
    return src_path


def encode_event_b64(event_data: Any) -> str:
    payload = json.dumps(event_data if event_data is not None else {})
    return base64.b64encode(payload.encode("utf-8")).decode("ascii")


def parse_runner_output(raw_stdout: str) -> Tuple[Any, str]:
    """
    Separate user stdout from the structured __FAAS_RESULT__: JSON line.
    Returns (parsed_output, clean_user_stdout).
    """
    if not raw_stdout:
        return None, ""

    idx = raw_stdout.rfind(RESULT_MARKER)
    if idx == -1:
        cleaned = raw_stdout.strip()
        try:
            return json.loads(cleaned), ""
        except json.JSONDecodeError:
            return {"output": cleaned}, cleaned

    user_stdout = raw_stdout[:idx].strip()
    result_raw = raw_stdout[idx + len(RESULT_MARKER):].strip().splitlines()[0].strip()
    try:
        parsed = json.loads(result_raw)
    except json.JSONDecodeError:
        parsed = {"output": result_raw}
    return parsed, user_stdout


def parse_env_vars(env_vars_raw: Optional[str | Dict[str, Any]]) -> Dict[str, str]:
    if not env_vars_raw:
        return {}
    if isinstance(env_vars_raw, dict):
        return {str(k): str(v) for k, v in env_vars_raw.items() if k}
    try:
        parsed = json.loads(env_vars_raw)
        if isinstance(parsed, dict):
            return {str(k): str(v) for k, v in parsed.items() if k}
    except Exception:
        pass
    return {}
