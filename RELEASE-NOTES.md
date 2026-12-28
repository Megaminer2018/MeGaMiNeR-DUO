# Mega-Duo v1.0.17

This HiveOS Custom release runs PearlHash and Z0 QPoW on supported SM86 NVIDIA GPUs. The miner manifest, console, startup splash and browser dashboard identify v1.0.17. The flight sheet can select specific GPUs or use all visible supported GPUs. Both coins can inherit the HiveOS worker name.

## Z0 fee-clock correction

In a two-GPU Beta17 run, the Z0 process panicked on an unsigned subtraction after active time crossed the end of a developer interval. GPU 0 had completed its preceding Z0 handoff and received another grant. Its Z0 socket then closed before the scheduler received a completion. The supervisor stopped the pair. The stored wrapper uptime was 3 h 50 min 40 s.

The Z0 clock now returns a zero delay as soon as a session change is due. A regression test starts one millisecond before the boundary, advances two milliseconds, checks that the expired deadline is immediate, and verifies the next user interval. The 2% active-time schedule and fence watchdog retain their prior settings.

## Qualification

The Beta17 run ended before its planned 12 hours. The clock failure was reproduced and the correction tested offline. A live endurance run of this release and eight-GPU production qualification remain outstanding. Package verification covers the HiveOS x86-64 Custom archive. Native HiveOS catalog registration and standalone Windows qualification are separate.
