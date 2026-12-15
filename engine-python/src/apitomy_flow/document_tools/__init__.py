"""Optional workflow document tools (install the ``document-tools`` extra).

Content revisions use RFC 8785 canonical JSON through the ``rfc8785`` package; importing this package
without the extra raises :class:`ImportError`. The engine core never imports it.
"""

from .changesets import ChangeSetError, ChangeSetResult, apply_changeset, apply_changeset_checked
from .revision import content_revision, strip_layout

__all__ = [
    "ChangeSetError",
    "ChangeSetResult",
    "apply_changeset",
    "apply_changeset_checked",
    "content_revision",
    "strip_layout",
]
