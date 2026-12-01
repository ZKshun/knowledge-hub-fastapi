# Portions adapted to Python on 2026-12-01 from:
# officeparser 7.3.0 (MIT)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

"""The original OfficeParser node fields reachable from default XLSX/PPTX parsing."""

from dataclasses import dataclass, field

type Formatting = dict[str, str | bool]
type Metadata = dict[str, str | int | bool]


class OfficeFallbackError(ValueError):
    """A controlled original parseOffice failure with its original message prefix."""

    def __init__(self, message: str, *, prefix: bool = True) -> None:
        super().__init__(
            message
            if not prefix or message.startswith("[OfficeParser]: ")
            else "[OfficeParser]: " + message
        )


@dataclass
class OfficeNode:
    kind: str
    text: str = ""
    children: list["OfficeNode"] = field(default_factory=list)
    formatting: Formatting | None = None
    metadata: Metadata = field(default_factory=dict)
    notes: list["OfficeNode"] = field(default_factory=list)


def node_text(node: OfficeNode) -> str:
    return node.text or "".join(node_text(child) for child in node.children)
