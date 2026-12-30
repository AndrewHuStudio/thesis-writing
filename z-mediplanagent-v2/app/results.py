"""Local readback only. No provider, authorization, admission or external geometry."""
from app.launch import version
from core.data import require
from core.host import journal_path, trusted_host
from core.receipts import ReadOnlyJournal


def read_terminal(job_id: str) -> dict:
    host = trusted_host()
    record = ReadOnlyJournal(journal_path(host, "receipt")).read_terminal(job_id)
    require(host == trusted_host(), "host_changed")
    return record


def usage(job_id: str) -> dict:
    host = trusted_host()
    result = ReadOnlyJournal(journal_path(host, "receipt")).usage(job_id)
    require(host == trusted_host(), "host_changed")
    return result


def read_brief(receipt_id: str) -> dict:
    host = trusted_host()
    build = version()
    result = ReadOnlyJournal(journal_path(host, "receipt")).read_brief(receipt_id, build)
    require(host == trusted_host() and build == version(), "source_changed")
    return result


def read_selection(receipt_id: str) -> dict:
    host = trusted_host()
    build = version()
    journal = ReadOnlyJournal(journal_path(host, "receipt"))
    result = journal.read_selection(receipt_id, build)
    require(host == trusted_host() and build == version(), "source_changed")
    return result
