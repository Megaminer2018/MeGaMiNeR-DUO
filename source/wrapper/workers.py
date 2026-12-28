import asyncio
import contextlib
import os
from pathlib import Path
import secrets
import subprocess
import signal
import socket
import tempfile

from boundary_schedule import serve_boundaries


async def run_workers(directory, commands, until, on_fence, *, z0_password=None, device_count=1, on_device_fence=None, on_start=None, trace=None, z0_percent=None):
    loop = asyncio.get_running_loop()
    children = []
    tasks = []
    with contextlib.ExitStack() as resources:
        socket_dir = Path(resources.enter_context(tempfile.TemporaryDirectory(prefix='v5-turns-')))
        listeners = {}
        windows = os.name == "nt"
        tokens = {}
        async def accept_peer(coin, slot, listener):
            while True:
                peer, _ = await loop.sock_accept(listener)
                if not windows:
                    return resources.enter_context(peer)
                try:
                    peer.setblocking(False)
                    peer.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    ticket = bytearray()
                    while len(ticket) < 64:
                        chunk = await asyncio.wait_for(loop.sock_recv(peer, 64-len(ticket)), 3)
                        if not chunk: break
                        ticket.extend(chunk)
                    if secrets.compare_digest(ticket, tokens[coin,slot].encode("ascii")):
                        return resources.enter_context(peer)
                except (ConnectionError, asyncio.TimeoutError):
                    pass
                except BaseException:
                    peer.close()
                    raise
                peer.close()
        async def schedule(slot):
            peers = []
            for coin in ('pearl', 'z0'):
                listener = listeners[coin, slot]
                peer = await asyncio.wait_for(accept_peer(coin, slot, listener), 60)
                if trace:
                    trace.record(slot, coin, "connected")
                peers.append(peer)
                listener.close()
            def fence(coin):
                on_fence(coin)
                if on_device_fence:
                    on_device_fence(slot, coin)
            observe = (lambda coin, event: trace.record(slot, coin, event)) if trace else None
            try:
                await serve_boundaries(*peers, on_fence=fence, on_socket=observe, z0_percent=z0_percent)
            except (RuntimeError, ConnectionError) as exc:
                raise RuntimeError(f'GPU slot {slot}: {exc}') from exc
            raise RuntimeError(f'GPU slot {slot} retired early')
        try:
            for coin in ('pearl', 'z0'):
                path = socket_dir / coin
                for slot in range(device_count):
                    if windows:
                        listener = resources.enter_context(socket.socket(socket.AF_INET))
                        listener.bind(("127.0.0.1", 0))
                        tokens[coin,slot] = secrets.token_hex(32)
                    else:
                        listener = resources.enter_context(socket.socket(socket.AF_UNIX))
                        listener.bind(str(path) if device_count == 1 else f'{path}.{slot}')
                    listener.listen(1)
                    listener.setblocking(False)
                    listeners[coin, slot] = listener
                log = resources.enter_context((directory / (coin + '.log')).open('xb'))
                env = {k: v for k, v in os.environ.items()
                       if not k.startswith(('TOMINER_', 'Z0_')) and k != 'MEGA_DUAL_GPU_COUNT'}
                env.update(MEGA_DUAL_SOCKET=str(path), Z0_LOG_FILE=str(directory/'z0-engine.log'),
                           Z0_STATS_FILE=str(directory/'z0-stats.json'))
                if windows:
                    env['MEGA_DUAL_CHANNELS'] = ','.join(
                        f'{listeners[coin,i].getsockname()[1]}:{tokens[coin,i]}' for i in range(device_count))
                if device_count > 1:
                    env['MEGA_DUAL_GPU_COUNT'] = str(device_count)
                if trace and not windows:
                    lib = Path(__file__).with_name("duo-cuda-trace.so").resolve(strict=True)
                    env.update(CUDA_INJECTION64_PATH=str(lib), DUO_TRACE_DIR=str(trace.run_dir),
                               DUO_TRACE_ENGINE=coin)
                if coin == 'z0' and z0_password is not None:
                    env['Z0_STRATUM_PASSWORD'] = z0_password
                group = (dict(creationflags=subprocess.CREATE_NEW_PROCESS_GROUP) if windows
                         else dict(start_new_session=True))
                child = await asyncio.create_subprocess_exec(
                    *commands[coin], cwd=directory, env=env, stdin=asyncio.subprocess.DEVNULL,
                    stdout=log, stderr=asyncio.subprocess.STDOUT, **group)
                children.append(child)
                if on_start is not None:
                    on_start(coin)
            if trace and not windows and os.getenv("DUO_TRACE_STACKS") == "1":
                tasks.append(asyncio.create_task(trace.watch_grants(dict(zip(("pearl","z0"), children)))))
            tasks.extend(asyncio.create_task(schedule(slot)) for slot in range(device_count))
            exits = {asyncio.create_task(child.wait()):coin
                     for coin, child in zip(("pearl","z0"), children)}
            tasks.extend(exits)
            stop = asyncio.create_task(until())
            tasks.append(stop)
            finished, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task, coin in exits.items():
                if task in finished:
                    code = task.result()
                    description = f"exit code {code}" if code >= 0 else f"signal {-code}"
                    raise ChildProcessError(f"{coin.upper()} miner stopped unexpectedly ({description})")
            for task in finished:
                await task
        except Exception as exc:
            if trace:
                trace.dump(exc)
            raise
        finally:
            for child in children:
                if child.returncode is None:
                    with contextlib.suppress(ProcessLookupError):
                        if windows:
                            try:
                                child.send_signal(signal.CTRL_BREAK_EVENT)
                            except OSError:
                                # Service sessions can run without a Windows console.
                                child.terminate()
                        else:
                            os.killpg(child.pid, signal.SIGINT)
                try:
                    await asyncio.wait_for(child.wait(), 10)
                except asyncio.TimeoutError:
                    with contextlib.suppress(ProcessLookupError):
                        if windows: child.kill()
                        else: os.killpg(child.pid, signal.SIGKILL)
                    await child.wait()
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
