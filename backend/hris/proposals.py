"""Previewed edits waiting for confirmation, kept in process memory."""

import secrets
import threading
import time

from .sql_guard import apply_edit

LIFETIME_SECONDS = 600
MAX_PENDING = 100


class UnknownProposal(Exception):
    pass


class StaleProposal(Exception):
    pass


class ProposalStore:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._pending = {}

    def add(self, statements, changes):
        proposal_id = secrets.token_urlsafe(16)
        with self._lock:
            while len(self._pending) >= MAX_PENDING:
                self._pending.pop(next(iter(self._pending)))
            self._pending[proposal_id] = (self._clock(), statements, changes)
        return proposal_id

    def apply(self, db_path, proposal_id):
        with self._lock:
            entry = (
                self._pending.pop(proposal_id, None) if isinstance(proposal_id, str) else None
            )
        if entry is None or self._clock() - entry[0] > LIFETIME_SECONDS:
            raise UnknownProposal("This preview has expired or was already applied.")
        _, statements, changes = entry
        if not apply_edit(db_path, statements, changes):
            raise StaleProposal("The data changed after the preview. Preview the request again.")
        return changes
