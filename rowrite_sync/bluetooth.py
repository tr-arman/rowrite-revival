"""BLE queries with one outstanding command and independent receive buffers."""

import asyncio
from .protocol import (
    SERVICE, WRITE, SMALL, BIG, FrameAssembler, ProtocolError, Verification,
    encode_query, encode_verification, successful,
)


class QueryTransport:
    def __init__(self, device, *, timeout: float = 30):
        from bleak import BleakClient
        self.client = BleakClient(device, disconnected_callback=self._disconnected)
        self.timeout = timeout
        self.lock = asyncio.Lock()
        self.pending = None
        self.command = None
        self.broken = False
        self.assemblers = {SMALL: FrameAssembler(), BIG: FrameAssembler()}

    def _fail(self, error):
        self.broken = True
        if self.pending is not None and not self.pending.done():
            self.pending.set_exception(error)

    def _disconnected(self, _client):
        self._fail(ConnectionError("Bluetooth disconnected; reconnect before retrying"))

    def _notification(self, uuid, data):
        try:
            frame = self.assemblers[uuid].feed(bytes(data))
            if frame is None:
                return
            if self.pending is None or self.pending.done() or frame.command != self.command:
                raise ProtocolError("Unsolicited or out-of-order response; reconnect")
            self.pending.set_result(frame)
        except Exception as error:
            self._fail(error)

    async def __aenter__(self):
        await self.client.connect()
        try:
            if self.client.services.get_service(SERVICE) is None:
                raise ProtocolError("RoWrite transfer service absent")
            characteristic = self.client.services.get_characteristic(WRITE)
            if characteristic is None or "write" not in characteristic.properties:
                raise ProtocolError("Confirmed write-with-response characteristic unavailable")
            for uuid in (SMALL, BIG):
                await self.client.start_notify(uuid, lambda _sender, data, uuid=uuid: self._notification(uuid, data))
            return self
        except BaseException:
            await self.client.disconnect()
            raise

    async def query(self, command, page_index=None):
        packet = encode_query(command, page_index)
        async with self.lock:
            return await self._request(command, packet)

    async def verify_password(self, password: str):
        """One local attempt; never bind, change credentials, or retry."""
        packet = encode_verification(Verification.PASSWORD, password)
        async with self.lock:
            for command, data in (
                (Verification.OWNER, encode_verification(Verification.OWNER)),
                (Verification.PASSWORD, packet),
            ):
                frame = await self._request(command, data)
                result = successful(frame, command, 2)
                if result[1] != 0:
                    raise ProtocolError(f"Device rejected {command.name} verification (result {result[1]}); no retry")

    async def _request(self, command, packet):
        if self.broken or not self.client.is_connected:
            raise ConnectionError("Transport unavailable; open a new connection")
        self.command = command
        self.pending = asyncio.get_running_loop().create_future()
        try:
            async with asyncio.timeout(self.timeout):
                await self.client.write_gatt_char(WRITE, packet, response=True)
                return await self.pending
        except BaseException:
            self.broken = True
            if self.pending.done() and not self.pending.cancelled():
                self.pending.exception()  # Consume any simultaneous disconnect error.
            raise
        finally:
            if not self.pending.done():
                self.pending.cancel()
            self.pending = None
            self.command = None

    async def __aexit__(self, *_):
        await self.client.disconnect()
