# ABOUTME: Counts the bytes that the services of the devices send and receive, to show the speed of running work.
# ABOUTME: It counts at each connection of a service, so it needs no change in the code that uses the service.
from pymobiledevice3.lockdown import LockdownClient
from pymobiledevice3.service_connection import ServiceConnection


class Traffic:
    """Only the thread of the device work changes the number. Other threads can read it."""

    def __init__(self) -> None:
        self.bytes = 0

    def count(self, lockdown: LockdownClient) -> None:
        """Count what the services of this connection move from now on. Its own small questions do not count."""
        connect = lockdown.create_service_connection

        async def create(*arguments: object, **options: object) -> ServiceConnection:
            service = await connect(*arguments, **options)  # pyright: ignore[reportArgumentType]
            self._watch(service)
            return service

        lockdown.create_service_connection = create

    def _watch(self, service: ServiceConnection) -> None:
        receive, send = service.recvall, service.sendall

        async def recvall(size: int) -> bytes:
            data = await receive(size)
            self.bytes += len(data)
            return data

        async def sendall(payload: bytes) -> None:
            await send(payload)
            self.bytes += len(payload)

        service.recvall, service.sendall = recvall, sendall


total = Traffic()


def duration(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{rest:02}" if hours else f"{minutes}:{rest:02}"


def amount(size: int) -> str:
    return f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{size / 1e6:.1f} MB"
