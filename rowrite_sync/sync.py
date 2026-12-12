"""Retrieve pages without changing the notebook's contents."""

import logging
from .protocol import Query, ProtocolError, parse_page, parse_storage, successful

log = logging.getLogger(__name__)


async def synchronize(transport, store, device: str, *, maximum_pages: int = 10000,
                      password: str | None = None):
    """Require file mode and public/legacy access or explicit local verification.

    On failure leave already committed pages intact. Reconnect and rerun to
    resume safely: fetching again deduplicates content. Never retry a timed-out
    command on the same connection because there are no transaction IDs.
    """
    version = successful(await transport.query(Query.VERSION), Query.VERSION, 4)
    if any(v < 48 or v > 57 for v in version[1:4]):
        raise ProtocolError("Unrecognized firmware version encoding")
    firmware = int(version[1:4].decode("ascii"))
    if firmware >= 109:
        security = successful(await transport.query(Query.SECURITY_STATE), Query.SECURITY_STATE, 2)
        if security[1] != 255:
            if security[1] != 0 or password is None:
                raise ProtocolError("Device is bound or security state unknown; supply an explicit device password")
            await transport.verify_password(password)
    if firmware > 110:
        successful(await transport.query(Query.TRANSFER_PROTOCOL), Query.TRANSFER_PROTOCOL, 5)
    mode = successful(await transport.query(Query.WORK_MODE), Query.WORK_MODE, 2)
    if mode[1] != 1:
        raise ProtocolError("Device is not already in file mode; automatic mode changes are disabled")
    initial = parse_storage(await transport.query(Query.STORAGE))
    if initial.page_count > maximum_pages:
        raise ProtocolError("Page count exceeds local safety limit")
    saved = []
    for index in range(initial.page_count):
        frame = await transport.query(Query.PAGE, index)
        raw = parse_page(frame, index)
        page_type = initial.page_types[index] if initial.page_types else None
        digest = store.save(device, index, raw, page_type)
        saved.append(digest)
        log.info("Archived page %d/%d (%d bytes)", index + 1, initial.page_count, len(raw))
    final = parse_storage(await transport.query(Query.STORAGE))
    if final != initial:
        raise ProtocolError("Storage changed during retrieval; archived pages retained, rerun when idle")
    return saved
