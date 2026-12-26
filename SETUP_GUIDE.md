# NeeWiFi setup and troubleshooting guide

This guide covers installation, the commands NeeWiFi expects, and the host-level effects of its repair actions. NeeWiFi is an interactive Linux script, not a background service.

## 1. Before you run it

Use it only on a Linux machine you administer. The current entry point exits unless it is run as root, and repair options can restart NetworkManager, unblock all Wi-Fi radios, change interface state, and overwrite `/etc/resolv.conf`.

The script expects `python3`, `sudo`, `ping`, `systemctl`, `rfkill`, `ip`, `nmcli`, `iw`, and `dmesg` (`airmon-ng` and `modprobe` are optional for recovery). Install the single Python dependency (`rich>=13.0.0`) from `requirements.txt` in a virtual environment:

```bash
git clone https://github.com/sudonishant/nee-wifi-fixer.git
cd nee-wifi-fixer
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
sudo .venv/bin/python neewifi.py
```

If a distribution does not provide one of the system commands, install the corresponding package using that distribution's package manager. Do not run the tool against a remote or shared host unless you understand the consequences of each menu action.

## 2. Diagnostic flow

```mermaid
graph TD
    A[Launch neewifi.py as root] --> B[Read /sys/class/net]
    B --> C[Ping 8.8.8.8]
    B --> D[Resolve google.com via ping]
    B --> E[Check NetworkManager and rfkill]
    B --> F[Find and ping default gateway]
    C & D & E & F --> G[Display report and menu]
    G --> H[Optional repair or inspection action]
```

The diagnostic pass runs again when the menu loop starts. The script does not automatically verify repairs before returning to the menu.

## 3. Menu actions and side effects

- **1 — Deep Scan & Auto-Repair:** may run `rfkill unblock all`, restart NetworkManager, bring detected interfaces up with `ip link`, and write public DNS servers to `/etc/resolv.conf` when the corresponding checks indicate a problem.
- **2 — Scan Nearby Wi-Fi:** calls `nmcli device wifi list`, displays up to 15 networks, and shows SSIDs, BSSIDs, signal, channel, and security. It recommends among channels 1, 6, and 11 using only the observed count.
- **3 — Download speed test:** fetches 1 MB from `https://speed.cloudflare.com/__down?bytes=1000000`. This is an external request and a rough download estimate, not a full speed test.
- **4 — Kernel logs:** filters recent matching `dmesg` output for Wi-Fi and firmware terms. Kernel permission settings may prevent access.
- **5 — Adapter details:** displays interface name, MAC address, driver, state, and `/sys/class/net` path. Treat this output as identifying information.
- **6 — Restart NetworkManager:** restarts the service immediately.
- **7 — Unblock radios:** runs `rfkill unblock all`; it cannot override a physical hardware block.
- **8 — Reset DNS:** calls `update_dns_safely()`, which refuses to overwrite `/etc/resolv.conf` if it is a symlink; for a regular file, it creates a one-time backup at `/etc/resolv.conf.neewifi.bak` and writes `8.8.8.8` and `1.1.1.1`.
- **9 — Restore Wi-Fi / Exit Monitor Mode:** unblocks `rfkill`, restores monitor interfaces to managed mode (`airmon-ng stop` or `iw`), optionally reloads the detected wireless kernel module, and restarts NetworkManager.
- **0 — Exit.**

## 4. DNS warning

`/etc/resolv.conf` may be a symlink or managed by `systemd-resolved`, NetworkManager, or another local resolver. NeeWiFi now detects symlinks and refuses to overwrite them directly, instructing you to use `nmcli` or `resolvectl` instead. For regular files, NeeWiFi saves a one-time backup at `/etc/resolv.conf.neewifi.bak` before replacing the file with public DNS servers. Direct writes can still be regenerated or disrupt local DNS search settings. Do not follow advice to run `chattr +i /etc/resolv.conf`: making the file immutable can block normal resolver updates and complicate recovery.

## 5. Common problems

### `ModuleNotFoundError: No module named 'rich'`

Activate the virtual environment and install the dependency, then use that environment's interpreter with sudo:

```bash
. .venv/bin/activate
python -m pip install -r requirements.txt
sudo .venv/bin/python neewifi.py
```

### `PermissionError`, `Operation not permitted`, or a blocked repair

Confirm that the final launch command uses `sudo`. A hard RF block still requires the device's physical switch or function key. A restricted `dmesg` is a kernel policy issue, not necessarily a Wi-Fi failure.

### No adapter appears

The implementation detects wireless devices by `/sys/class/net/*/wireless` or names beginning with `wlan`/`wlp`. Check that the kernel driver and firmware are loaded and that the interface is visible to the operating system.

### DNS repair does not persist

This is expected when another service owns `/etc/resolv.conf`. Configure that service rather than locking the file or repeatedly overwriting it.

## 6. Safe scope

Unit tests (8 mocked tests covering argv execution, `nmcli`/`iw` parsing, log filtering, and DNS symlink protection) can be run offline with:

```bash
python3 -m unittest discover -s tests -v
```

There is no CI workflow configured yet. Before running on a real host, review the menu action descriptions above and start with read-only inspection where possible. The repository's Python entry point is `neewifi.py`; there are no environment variables or API keys required.
