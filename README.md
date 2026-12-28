# Mega-Duo v1.1.0

This package runs one Pearl client and one Z0 client on NVIDIA GeForce RTX 30, 40, and 50 series GPUs. Both clients remain connected while they alternate work. The rig view combines the activity timeline and keeps two independent hashrates, job counts, and user/developer accepted and rejected counts. A share enters those counts on a reply from the pool. They are session counters, separate from payout and operator dashboard totals.

See `RELEASE-NOTES.md` for changes in v1.1.0.

## Download

| Platform | Package |
| --- | --- |
| HiveOS Custom | [megaminer-dual-1.1.0.tar.gz](https://github.com/Megaminer2018/MeGaMiNeR-DUO/releases/download/v1.1.0/megaminer-dual-1.1.0.tar.gz) |
| Linux x86-64 | [Mega-Duo-v1.1.0-linux-x86_64.tar.gz](https://github.com/Megaminer2018/MeGaMiNeR-DUO/releases/download/v1.1.0/Mega-Duo-v1.1.0-linux-x86_64.tar.gz) |
| Windows x64 | [Mega-Duo-v1.1.0-windows-x64.zip](https://github.com/Megaminer2018/MeGaMiNeR-DUO/releases/download/v1.1.0/Mega-Duo-v1.1.0-windows-x64.zip) |

## Standalone setup

The package includes its own Python runtime. Install the NVIDIA driver for your operating system with `nvidia-smi` available. The reference driver is NVIDIA driver 620.73.04. On Linux use glibc 2.35 or newer. Extract the entire archive. Copy `miner.example.json` to `miner.json` and enter your Pearl wallet, Z0 login, pools and worker names. Omit `gpu` to select all visible supported cards, or specify a list such as `[0, 1]`.

On Linux:

```sh
chmod 600 miner.json
./megaminer-duo --config miner.json --check
./megaminer-duo --config miner.json
```

On Windows, from PowerShell:

```powershell
.\megaminer-duo.cmd --config miner.json --check
.\megaminer-duo.cmd --config miner.json
```

The interactive startup splash stays on screen for 60 seconds. Press a key to open the dashboard sooner. Mining starts while the splash is visible.

## GPU scheduling

DUO targets 7% of completed GPU grant time for Z0 on each selected card. Set `"z0_percent": 10` in Extra config to use 10%, or choose another whole percentage from 1 through 25. Pearl releases its card after its CUDA fence. The scheduler then allows Z0 to complete enough short, fenced batches to approach its share. Timing is tracked separately on each card. Grant time includes host-side work inside each turn, so achieved kernel utilization and pool hashrate can differ from the configured percentage.

## HiveOS Custom flight sheet

Select coin PRL, choose your Pearl wallet, set Pool to **Configure in miner**, and choose **Custom**. Set miner name to `megaminer-dual`, leave the algorithm unset, and use this installation URL:

```text
https://github.com/Megaminer2018/MeGaMiNeR-DUO/releases/download/v1.1.0/megaminer-dual-1.1.0.tar.gz
```

For JetSki, use `stratum+tcp://ca.pearlski.jetskipool.ai:6970` and leave Pass blank. Set the Pearl **wallet and worker template** to `%WAL%.%WORKER_NAME%`, **pool URL** to the Pearl Stratum endpoint and **password** to the operator's value. The extra config is one JSON object. Example using GPUs 0 and 1 with a 5% Z0 allocation on RabidMining:

```json
{"gpu":[0,1],"z0_pool":"stratum+tcp://z0.rabidmining.com:23335","z0_login":"YOUR_Z0_LOGIN","z0_password":"x","z0_percent":5}
```

Replace the example account and password privately. Omit `gpu` to select every visible supported NVIDIA GPU at launch. Use `"gpu":[0,2]` to select only GPU 0 and GPU 2 by their NVIDIA indices. The miner checks all selected GPUs for existing reservations and compute processes before starting. Omit `z0_worker` to use the HiveOS worker name automatically. To override it, set `"z0_worker":"my-worker"`. An explicit `"z0_worker":"%worker_name%"` also works. Token matching is case-insensitive and the rig name keeps its original case. A single GPU index or UUID still selects one card. The console lists each selected GPU once, with separate Z0 MH/s and Pearl TH/s columns. For a login that already contains a period or a slash, supply the entire Pearl operator login as the template and set `pearl_worker` separately in the JSON. The wrapper accepts one endpoint per coin, TCP or verified TLS. Z0 also accepts HTTPS discovery and a native Z0 address or an operator-issued account as required by the selected pool. Pearl and Z0 wallet formats are independent. See [Pearl pool requirements](PEARL-POOLS.md).

For the official Z0 pool, keep the Pearl template and endpoint in the main Custom miner fields. Use the following extra config with the existing Z0 registered worker ID. The Z0 engine discovers the official QPoW endpoint and its QUIC credentials from the HTTPS site.

```json
{"z0_pool":"https://pool.z0.network","z0_login":"YOUR_REGISTERED_Z0_WORKER_ID","z0_password":""}
```

The DUO header shows each configured payout address. When Z0 has no display wallet, its slot shows `Z0 ID` followed by the flight sheet’s `z0_login` (pool account or registered worker ID). When the pool uses a registered account, add `z0_wallet` or `pearl_wallet` to the extra config to display its payout address. These fields affect the display only.

## View and stop

The Hive miner console shows DUO using the Z0 dashboard. Press the displayed shortcut key, or click the labeled controls in a terminal that forwards mouse events. R and Q ask for confirmation. When a miner process exits unexpectedly, the supervisor logs its exit status and the time since each GPU last completed a handoff in `megaminer-dual.log`. Neon is theme 1 and the default on a fresh install. The eight header rows show both wallets, rates, shares, averages, connections, job timing and fee clocks. Each lane’s efficiency uses the shared GPU wattage. A tilde marks a local hashrate average, an asterisk marks partial coverage and a dash marks unavailable data. The activity log identifies each Pearl pool receipt by its submitted job number and physical GPU index, including replies that arrive after a job change. Redirected output uses plain text. The browser view listens on rig loopback port 4077. To view it from a workstation, forward that port using your usual HiveOS SSH login, then open `http://127.0.0.1:4077/`. The included `preview.html` opens directly and contains labeled sample data. The live status JSON and HTML are written under `/var/log/miner/megaminer-dual`. Normal Hive miner stop sends the supervisor a shutdown signal and drains both processes.

This build targets x86-64 HiveOS with glibc 2.35 or newer, the HiveOS system utilities jq and util-linux and NVIDIA driver 620.73.04. It includes the NVRTC runtime and the multi-generation Pearl CUDA kernels. The supervisor acquires the GPU lock, checks for an existing compute process, and monitors temperature and completed GPU handoffs. An 80 °C cutoff applies. Set HiveOS's ordinary rig controls for your hardware.

## Developer sessions

Pearl spends a target of 36 seconds per 30 minutes of active work on a separately named fee worker using the owner's compile-time Pearl receiver. It reauthorizes on the exact selected endpoint, drains on a change and persists the work clock outside the installation directory. Native PRL wallet mode on documented wallet routes supports the fee switch with an empty password or x. Unsupported routes, account logins and alternate payout modes retain user mining. Login failure restores the user. Z0 keeps the active-work schedule and operator-specific payout registration. A fee is an allocation of mining time. Actual share counts depend on pool difficulty and share timing.

## Native HiveOS worker header

Set PRL as the primary coin. The miner reports PearlHash first and QPoW second, each with its own total in kH/s, per-GPU rate and user shares. Both rates identify the selected card by PCI bus. Hive collects rig power once. A lane with no fresh rate reports zero after 20 seconds. The browser and miner console also show the separate developer counters.

Coin symbols come from the flight sheet. In a dual-enabled miner entry, select **Second coin → Z0** alongside primary PRL. The saved flight-sheet item identifies its secondary coin with `dcoin`. The generic Custom miner's published template declares `dual: false` and has no secondary algorithm list. If its editor has no Second coin control, it cannot bind the Z0 symbol through that form. The supported route to expose that control is a Hive dual-enabled integration for megaminer-dual listing PearlHash and QPoW. Typing Z0 into the wrapper's extra config supplies engine settings only.

[Hive miner reporting format](https://github.com/minershive/hiveos-linux/blob/master/hive/miners/MINERS.md) · [Custom miner template](https://github.com/minershive/hive-pooltemplates/blob/master/miners/custom.json) · [Exported dual flight-sheet example](https://hiveon.com/forum/t/gminer-3-09-etc-zil-kaspa-dualmining-not-working/79454)

## Share response times and logs

The Activity MS column shows how long the Pearl pool took to acknowledge a submitted share. If mining stops unexpectedly, the miner writes a scheduler log under `/var/log/miner/megaminer-dual`.

## Source and verification

Build instructions and the repeatable GitHub release procedure are in [BUILD.md](BUILD.md). The [component manifest](source/components.json) identifies both upstream revisions and the shipped native engine hashes. Compare the package against the companion SHA-256 file before installing.
