"""Serialize complete engine work units over two inherited worker sockets.

Each persistent worker requests a slot with R. After receiving G it may dispatch
device work. It sends D only after fencing all its streams, including any proof
work that still references the device. X retires an idle worker. A worker lost
while holding a grant invalidates the trial; its enclosing GPU guard owns cleanup.
"""
import asyncio


class GrantBudget:
    """Track Z0 time owed after fenced Pearl grants on one physical GPU."""
    MAX_CATCH_UP = 0.500  # seconds owed after a long Pearl job setup
    PEER_GRACE = 0.025  # seconds for a peer to request the next grant

    def __init__(self, z0_percent):
        if not 0 < z0_percent < 100:
            raise ValueError("Dual scheduling needs both engines")
        self.ratio = z0_percent / (100 - z0_percent)
        self.owed = 0.0
        self.paid = asyncio.Event()
        self.peer_active = False

    def complete(self, coin, seconds):
        if coin == "pearl":
            # A long setup operation must not turn into unlimited catch-up work.
            self.owed = min(self.MAX_CATCH_UP, self.owed + seconds * self.ratio)
        else:
            self.peer_active = True
            self.owed = max(-self.PEER_GRACE, self.owed - seconds)
            if self.owed <= 0:
                self.paid.set()

    async def before_pearl(self):
        # Allow one additional window for a progressing peer. Pearl must see a
        # grant even if Z0 only makes intermittent forward progress.
        for _ in range(2):
            if not self.peer_active or self.owed <= 0:
                return
            previous = self.owed
            self.paid.clear()
            try:
                await asyncio.wait_for(self.paid.wait(), self.owed + self.PEER_GRACE)
            except asyncio.TimeoutError:
                # Keep Pearl moving if Z0 has no job or its connection is quiet.
                if self.owed >= previous:
                    self.owed = 0.0
                    self.peer_active = False


async def serve_boundaries(pearl, z0, on_fence=None, on_socket=None, z0_percent=None):
    gate = asyncio.Lock()
    budget = GrantBudget(z0_percent) if z0_percent is not None else None

    def received(coin, data, expected):
        if on_socket:
            label = data.decode() if data in expected else data.hex() or "EOF"
            on_socket(coin, "rx:" + label)

    async def serve(coin, sock):
        sock.setblocking(False)
        loop = asyncio.get_running_loop()
        while True:
            request = await loop.sock_recv(sock, 1)
            received(coin, request, (b"R", b"X"))
            if request == b'X':
                if budget and coin == 'z0':
                    budget.peer_active = False
                    budget.paid.set()
                return
            if request != b'R':
                raise RuntimeError('Worker lost or invalid request before device grant')
            if coin == "pearl" and budget:
                await budget.before_pearl()
            async with gate:
                if failed.is_set():
                    return
                try:
                    started = loop.time() if budget else None
                    await loop.sock_sendall(sock, b'G')
                    if on_socket:
                        on_socket(coin, 'tx:G')
                    reply = await loop.sock_recv(sock, 1)
                    received(coin, reply, (b"D",))
                    if reply != b'D':
                        detail = 'socket closed' if not reply else f'unexpected byte {reply.hex()}'
                        raise RuntimeError(f'{coin.upper()} failed to confirm its device fence ({detail})')
                    if budget:
                        budget.complete(coin, loop.time() - started)
                    if on_fence is not None:
                        on_fence(coin)
                except BaseException:
                    failed.set()
                    raise

    # Arbitration and failure propagation run in one event loop. Check failure
    # inside acquisition so a waiter never inherits a possibly busy device.
    failed = asyncio.Event()
    tasks = [asyncio.create_task(serve('pearl', pearl)), asyncio.create_task(serve('z0', z0))]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
