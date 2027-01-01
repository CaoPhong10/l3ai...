"""Versioned prompt template loader, strict renderer, XML escaping, and calm-authoring linter.

Covers Rubric Items 5, 6, and 10:
- Loads `.prompt.md` templates with metadata frontmatter and computes SHA-256 hashes.
- Separates a cacheable stable prefix (`system_prompt`) from variable inputs (`user_prompt`).
- Enforces strict rendering: missing or unexpected variables raise explicit errors.
- Escapes all untrusted user variables against XML boundary breakouts.
- Lints prompt prose to reject shouted ALL CAPS directives (MUST, NEVER, ONLY, etc.).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.core.xml_utils import sanitize_xml_content

STABLE_MARKER = "<!-- STABLE_PREFIX -->"
VARIABLE_MARKER = "<!-- VARIABLE_INPUT -->"
VAR_PATTERN = re.compile(r"\{\{([a-zA-Z_][a-zA-Z0-9_]*)\}\}")
FRONTMATTER_PATTERN = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*\r?\n", flags=re.DOTALL)

ALLOWED_ACRONYMS = frozenset(
    {
        "JSON",
        "HTTP",
        "HTTPS",
        "HTML",
        "YAML",
        "SQL",
        "API",
        "SLA",
        "SLO",
        "CVE",
        "CVSS",
        "UTC",
        "UUID",
        "OAUTH",
        "JWT",
        "RBAC",
        "GDPR",
        "PCI",
        "DSS",
        "SOC",
        "SOC2",
        "NIST",
        "UTF",
        "SHA",
        "SHA256",
    }
)

SHOUTED_PHRASES = (
    re.compile(r"\bDO NOT\b"),
    re.compile(r"\bNO\s+[A-Z]{2,}\b"),
)
SHOUTED_SHORT_WORDS = frozenset({"NO", "NOT", "ALL"})
ALL_CAPS_WORD_PATTERN = re.compile(r"\b([A-Z]{2,}(?:[0-9]*)?)\b")

STABLE_SECTION_ORDER = ("role", "instructions", "context", "examples", "output_format")
VARIABLE_SECTION_ORDER = ("document", "question")


class MissingTemplateVariableError(ValueError):
    """Raised when one or more required template variables are absent or None."""


class UnexpectedTemplateVariableError(ValueError):
    """Raised when rendering receives variable names not declared in the template."""


class TemplateFormatError(ValueError):
    """Raised when a `.prompt.md` template file has invalid structure or metadata."""


@dataclass(frozen=True)
class PromptTemplate:
    template_id: str
    version: str
    path: Path
    template_hash: str
    metadata: dict[str, Any]
    stable_prefix_template: str
    variable_suffix_template: str
    required_variables: frozenset[str]
    user_variables: frozenset[str]


@dataclass(frozen=True)
class RenderedPrompt:
    template_id: str
    version: str
    template_hash: str
    stable_prefix_hash: str
    system_prompt: str
    user_prompt: str
    full_prompt_preview: str
    escaped_variables: list[str]


def _parse_scalar(raw_val: str) -> Any:
    val = raw_val.strip()
    if val.lower() == "true":
        return True
    if val.lower() == "false":
        return False
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [item.strip().strip('"').strip("'") for item in inner.split(",") if item.strip()]
    return val.strip('"').strip("'")


def _parse_frontmatter(raw_text: str, path: Path) -> tuple[dict[str, Any], str]:
    match = FRONTMATTER_PATTERN.match(raw_text)
    if not match:
        raise TemplateFormatError(f"Template '{path}' is missing YAML frontmatter (--- ... ---).")
    fm_block = match.group(1)
    body = raw_text[match.end() :]
    metadata: dict[str, Any] = {}
    for line in fm_block.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in stripped:
            raise TemplateFormatError(f"Invalid frontmatter line in '{path}': {line!r}")
        key, raw_val = stripped.split(":", 1)
        metadata[key.strip()] = _parse_scalar(raw_val)
    for required_key in ("template_id", "version", "reader", "purpose", "length_budget", "route"):
        if not metadata.get(required_key):
            raise TemplateFormatError(
                f"Template '{path}' frontmatter is missing required field '{required_key}'."
            )
    return metadata, body


def load_template(path: Path | str) -> PromptTemplate:
    """Load and validate a versioned `.prompt.md` template file."""
    tpl_path = Path(path)
    raw_bytes = tpl_path.read_bytes()
    template_hash = hashlib.sha256(raw_bytes).hexdigest()
    raw_text = raw_bytes.decode("utf-8")

    metadata, body = _parse_frontmatter(raw_text, tpl_path)
    if STABLE_MARKER not in body or VARIABLE_MARKER not in body:
        raise TemplateFormatError(
            f"Template '{tpl_path}' requires both '{STABLE_MARKER}' and '{VARIABLE_MARKER}' markers."
        )

    stable_idx = body.index(STABLE_MARKER)
    var_idx = body.index(VARIABLE_MARKER)
    if stable_idx >= var_idx:
        raise TemplateFormatError(
            f"Template '{tpl_path}' must place '{STABLE_MARKER}' before '{VARIABLE_MARKER}'."
        )

    stable_prefix = body[stable_idx + len(STABLE_MARKER) : var_idx].strip()
    variable_suffix = body[var_idx + len(VARIABLE_MARKER) :].strip()

    stable_vars = VAR_PATTERN.findall(stable_prefix)
    if stable_vars:
        raise TemplateFormatError(
            f"Stable prefix in '{tpl_path}' contains variable placeholders {stable_vars}; "
            "move all variables after <!-- VARIABLE_INPUT --> to preserve prefix cacheability."
        )

    required_vars = frozenset(VAR_PATTERN.findall(variable_suffix))
    declared_user_vars = metadata.get("user_variables")
    if isinstance(declared_user_vars, list):
        user_vars = frozenset(str(v) for v in declared_user_vars)
    else:
        user_vars = required_vars

    return PromptTemplate(
        template_id=str(metadata["template_id"]),
        version=str(metadata["version"]),
        path=tpl_path,
        template_hash=template_hash,
        metadata=metadata,
        stable_prefix_template=stable_prefix,
        variable_suffix_template=variable_suffix,
        required_variables=required_vars,
        user_variables=user_vars,
    )


def escape_user_variable(value: str) -> str:
    """Escape untrusted user input so it cannot forge XML tags or break prompt boundaries."""
    sanitized = sanitize_xml_content(value)
    # Also escape any remaining raw angle brackets so tags like </document> or <thinking> cannot close delimiters.
    return sanitized.replace("<", "&lt;").replace(">", "&gt;")


def render_template(template: PromptTemplate, variables: dict[str, Any]) -> RenderedPrompt:
    """Strictly render a prompt template with XML-escaped user variables."""
    provided_keys = frozenset(variables.keys())
    missing = sorted(
        k
        for k in template.required_variables
        if k not in variables or variables[k] is None
    )
    if missing:
        raise MissingTemplateVariableError(
            f"Template '{template.template_id}@{template.version}' missing required variables: {missing}"
        )

    unexpected = sorted(provided_keys - template.required_variables)
    if unexpected:
        raise UnexpectedTemplateVariableError(
            f"Template '{template.template_id}@{template.version}' received unexpected variables: {unexpected}"
        )

    escaped_names: list[str] = []

    def _substitute(match: re.Match[str]) -> str:
        name = match.group(1)
        raw_val = str(variables[name])
        if name in template.user_variables:
            escaped_names.append(name)
            return escape_user_variable(raw_val)
        return raw_val

    system_prompt = template.stable_prefix_template
    user_prompt = VAR_PATTERN.sub(_substitute, template.variable_suffix_template)
    stable_prefix_hash = hashlib.sha256(system_prompt.encode("utf-8")).hexdigest()
    full_preview = f"{system_prompt}\n\n{user_prompt}"

    return RenderedPrompt(
        template_id=template.template_id,
        version=template.version,
        template_hash=template.template_hash,
        stable_prefix_hash=stable_prefix_hash,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        full_prompt_preview=full_preview,
        escaped_variables=sorted(set(escaped_names)),
    )


def _strip_non_prose_for_lint(text: str) -> str:
    """Strip frontmatter, fenced code blocks, inline code, HTML comments, and XML tags."""
    cleaned = FRONTMATTER_PATTERN.sub("", text)
    cleaned = re.sub(r"<!--.*?-->", " ", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"```.*?```", " ", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"`[^`]*`", " ", cleaned)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = VAR_PATTERN.sub(" ", cleaned)
    return cleaned


def lint_prompt_no_shouted_rules(text: str) -> list[str]:
    """Return a list of shouted ALL CAPS directive violations found in prompt prose."""
    prose = _strip_non_prose_for_lint(text)
    violations: list[str] = []

    for phrase_re in SHOUTED_PHRASES:
        for match in phrase_re.finditer(prose):
            violations.append(f"Shouted phrase: {match.group(0)!r}")

    for match in ALL_CAPS_WORD_PATTERN.finditer(prose):
        token = match.group(1)
        if token in ALLOWED_ACRONYMS:
            continue
        if token in SHOUTED_SHORT_WORDS:
            violations.append(f"Shouted rule word: {token!r}")
        elif len(token) >= 4:
            violations.append(f"Shouted ALL CAPS word: {token!r}")

    # Deduplicate preserving order
    return list(dict.fromkeys(violations))


def verify_stable_to_variable_order(rendered: RenderedPrompt) -> tuple[bool, list[str]]:
    """Verify stable-to-variable section ordering inside system and user prompts."""
    issues: list[str] = []

    def _check_order(block: str, tags: tuple[str, ...], block_name: str) -> None:
        positions: list[tuple[str, int]] = []
        for tag in tags:
            marker = f"<{tag}>"
            pos = block.find(marker)
            if pos == -1:
                issues.append(f"Missing <{tag}> section in {block_name}.")
            else:
                positions.append((tag, pos))
        for idx in range(len(positions) - 1):
            curr_tag, curr_pos = positions[idx]
            next_tag, next_pos = positions[idx + 1]
            if curr_pos >= next_tag_pos(positions[idx + 1]):
                issues.append(
                    f"Out-of-order sections in {block_name}: <{curr_tag}> appears after <{next_tag}>."
                )

    def next_tag_pos(item: tuple[str, int]) -> int:
        return item[1]

    _check_order(rendered.system_prompt, STABLE_SECTION_ORDER, "system_prompt")
    _check_order(rendered.user_prompt, VARIABLE_SECTION_ORDER, "user_prompt")
    return len(issues) == 0, issues
