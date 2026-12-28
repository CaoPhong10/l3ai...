"""Progressive-Disclosure Skill Registry & Anatomy/Lifecycle Validator.

Implements:
- Tier 1 (Discovery): Parse YAML frontmatter (`name`, `description`, plus S07
  governance fields `version`, `owner`, `lifecycle_status`, `next_review_date`,
  `sunset_date`, `replaced_by`) while honoring `.agents/skills.json` exclusions.
- Tier 2 (Activation): Load full `SKILL.md` instructions and referenced docs
  only after the router explicitly selects that skill.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*\r?\n(.*)\Z", flags=re.DOTALL)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
AGENTS_ROOT = PROJECT_ROOT / ".agents"
SKILLS_ROOT = AGENTS_ROOT / "skills"
SKILLS_JSON_PATH = AGENTS_ROOT / "skills.json"


@dataclass(frozen=True)
class SkillMetadata:
    name: str
    description: str
    folder_path: Path
    skill_md_path: Path
    has_scripts: bool
    has_references: bool
    has_examples: bool
    version: str | None = None
    owner: str | None = None
    lifecycle_status: str | None = None
    next_review_date: str | None = None
    sunset_date: str | None = None
    replaced_by: str | None = None
    validation_errors: list[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return len(self.validation_errors) == 0


def _parse_simple_yaml_frontmatter(yaml_block: str) -> dict[str, str]:
    """Parse flat YAML keys and multi-line folded (`>-` / `|`) strings without PyYAML."""
    result: dict[str, str] = {}
    lines = yaml_block.splitlines()
    current_key: str | None = None
    buffer: list[str] = []
    fold_newlines = True

    def flush() -> None:
        nonlocal current_key, buffer
        if current_key is not None:
            joiner = " " if fold_newlines else "\n"
            result[current_key] = joiner.join(s.strip() for s in buffer if s.strip()).strip()
        current_key = None
        buffer = []

    for raw in lines:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if not raw.startswith((" ", "\t")) and ":" in raw:
            flush()
            key, val = raw.split(":", 1)
            current_key = key.strip()
            val_stripped = val.strip()
            if val_stripped in (">-", ">", "|", "|-"):
                fold_newlines = val_stripped.startswith(">")
            elif val_stripped:
                result[current_key] = val_stripped.strip("\"'")
                current_key = None
        elif current_key is not None:
            buffer.append(raw)
    flush()
    return result


def parse_skill_dir(skill_dir: Path) -> tuple[SkillMetadata, str]:
    """Parse a single skill directory and validate S01 anatomy rules."""
    errors: list[str] = []
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return (
            SkillMetadata(
                name=skill_dir.name,
                description="",
                folder_path=skill_dir,
                skill_md_path=skill_md,
                has_scripts=False,
                has_references=False,
                has_examples=False,
                validation_errors=["Missing required SKILL.md"],
            ),
            "",
        )

    raw_text = skill_md.read_text(encoding="utf-8")
    match = FRONTMATTER_RE.match(raw_text)
    if not match:
        errors.append("SKILL.md must begin with YAML frontmatter delimited by `---`.")
        fm: dict[str, str] = {}
        body = raw_text
    else:
        fm = _parse_simple_yaml_frontmatter(match.group(1))
        body = match.group(2).strip()

    name = fm.get("name", "")
    desc = fm.get("description", "")

    if not name:
        errors.append("Frontmatter missing required `name` field.")
    else:
        if not SKILL_NAME_RE.match(name):
            errors.append(
                f"Skill name '{name}' violates lowercase hyphenated rule ^[a-z0-9]+(?:-[a-z0-9]+)*$."
            )
        if name != skill_dir.name:
            errors.append(
                f"Skill name '{name}' does not match directory name '{skill_dir.name}'."
            )

    if not desc or len(desc) < 30:
        errors.append("Frontmatter `description` must clearly state what the skill does and when to use it.")
    if not body:
        errors.append("SKILL.md body cannot be empty.")

    sunset_raw = fm.get("sunset_date")
    sunset_val = None if sunset_raw in (None, "", "none", "null") else sunset_raw

    meta = SkillMetadata(
        name=name or skill_dir.name,
        description=desc,
        folder_path=skill_dir,
        skill_md_path=skill_md,
        has_scripts=(skill_dir / "scripts").is_dir(),
        has_references=(skill_dir / "references").is_dir(),
        has_examples=(skill_dir / "examples").is_dir(),
        version=fm.get("version"),
        owner=fm.get("owner"),
        lifecycle_status=fm.get("lifecycle_status"),
        next_review_date=fm.get("next_review_date"),
        sunset_date=sunset_val,
        replaced_by=fm.get("replaced_by"),
        validation_errors=errors,
    )
    return meta, body


def load_excluded_skill_names(skills_json_path: Path = SKILLS_JSON_PATH) -> set[str]:
    """Read excluded skill directory names from `.agents/skills.json` if present."""
    if not skills_json_path.is_file():
        return set()
    data = json.loads(skills_json_path.read_text(encoding="utf-8"))
    excluded: set[str] = set()
    for entry in data.get("entries", []):
        for item in entry.get("exclude", []):
            excluded.add(str(item).strip("/"))
    return excluded


def discover_workspace_skills(
    skills_root: Path = SKILLS_ROOT,
    *,
    respect_skills_json: bool = True,
) -> dict[str, tuple[SkillMetadata, str]]:
    """Discover skills under `.agents/skills/` (filtering excluded/deprecated skills by default)."""
    catalog: dict[str, tuple[SkillMetadata, str]] = {}
    if not skills_root.is_dir():
        return catalog
    excluded = load_excluded_skill_names() if respect_skills_json else set()
    for entry in sorted(skills_root.iterdir()):
        if entry.is_dir():
            if entry.name in excluded:
                continue
            meta, body = parse_skill_dir(entry)
            catalog[meta.name] = (meta, body)
    return catalog


def format_tier1_catalog_xml(skills: list[SkillMetadata]) -> str:
    """Render ONLY skill names + descriptions (Progressive Disclosure Tier 1)."""
    blocks = [
        f"  <skill>\n    <name>{s.name}</name>\n    <description>{s.description}</description>\n  </skill>"
        for s in skills
    ]
    return "<available_skills>\n" + "\n".join(blocks) + "\n</available_skills>"
