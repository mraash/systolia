from __future__ import annotations

import random
import re


_SPINTAX_PATTERN = re.compile(r"\{([^{}]+)\}")


def render_spintax(template: str) -> str:
    """
    Expand simple spintax expressions like "Hello{ team| folks}".

    Supports nested expansion to a limited depth to avoid infinite loops.
    """
    result = template
    for _ in range(20):
        match = _SPINTAX_PATTERN.search(result)
        if not match:
            break

        def replace(match: re.Match[str]) -> str:
            options = [option.strip() for option in match.group(1).split("|")]
            choices = [option for option in options if option]
            return random.choice(choices) if choices else ""

        result = _SPINTAX_PATTERN.sub(replace, result)
    return result
