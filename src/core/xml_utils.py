"""XML boundary and tag-breakout protection helpers.

When placing untrusted user or retrieved text inside XML tags like
<untrusted_ticket_data>...</untrusted_ticket_data>, an attacker may inject a
literal closing tag (`</untrusted_ticket_data>`) to escape the data block and
inject fake trusted instructions. Escaping angle brackets or closing tags in
code ensures the structural boundary cannot be forged in prose.
"""

from __future__ import annotations

import re


def sanitize_xml_content(text: str, tag_name: str | None = None) -> str:
    """Neutralize XML/HTML-like closing tags that could break prompt boundaries.

    If `tag_name` is given, we specifically neutralize any opening or closing
    form of that tag (case-insensitive) and also neutralize common prompt-control
    tags (`system`, `instructions`, `constraints`, `policy`, `output_contract`).
    """
    protected_tags = {
        "system",
        "instructions",
        "instruction",
        "constraints",
        "policy",
        "output_contract",
        "trusted_instructions",
        "developer",
        "assistant",
    }
    if tag_name:
        protected_tags.add(tag_name.lower())

    pattern = re.compile(
        r"<(\s*/?\s*(?:" + "|".join(re.escape(t) for t in sorted(protected_tags)) + r")\b[^>]*)>",
        flags=re.IGNORECASE,
    )
    return pattern.sub(lambda m: f"&lt;{m.group(1)}&gt;", text)


def wrap_xml(tag_name: str, content: str, *, untrusted: bool = False) -> str:
    """Wrap content in an XML tag; escape boundary breakouts if untrusted."""
    safe_content = sanitize_xml_content(content, tag_name=tag_name) if untrusted else content
    return f"<{tag_name}>\n{safe_content.strip()}\n</{tag_name}>"
