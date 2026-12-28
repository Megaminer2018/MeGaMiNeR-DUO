# Mega-Duo v1.1.0

DUO mines Pearl and Z0 on NVIDIA GeForce RTX 30, 40, and 50 series GPUs. The package includes the native engines, NVRTC and its own Python runtime. The reference version is NVIDIA driver 620.73.04. Install the driver for your operating system with `nvidia-smi` on the command path. The Linux package targets x86-64 systems with glibc 2.35 or newer. The Windows package targets x64.

Extract the entire archive. Copy `miner.example.json` to a private location as `miner.json`. Enter your own Pearl wallet, Z0 pool login, worker names and pool passwords. Select the GPU indices on your machine. For one GPU use `"gpu": [0]`. The default Z0 grant is 7% per GPU. Valid settings are integers from 1 through 25. The developer fee is separate and targets 2% of active mining time on supported pool routes.

On Linux, restrict access to the configuration with `chmod 600 miner.json`. Check your configuration and start DUO with:

```sh
./megaminer-duo --config miner.json --check
./megaminer-duo --config miner.json
```

On Windows, keep the configuration under your user profile. From PowerShell:

```powershell
.\megaminer-duo.cmd --config miner.json --check
.\megaminer-duo.cmd --config miner.json
```

The interactive splash lasts 60 seconds. Press a key to open the dashboard sooner. The startup check verifies packaged file hashes. Pool acknowledgment confirms submitted work. The local status page is at `http://127.0.0.1:4077/`. Stop with Ctrl+C. Logs are under `$XDG_STATE_HOME/megaminer-duo` or `~/.local/state/megaminer-duo` on Linux, and `%LOCALAPPDATA%\megaminer-duo` on Windows.
