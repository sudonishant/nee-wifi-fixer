#!/usr/bin/env python3
import sys
import os
import shutil
import subprocess
import time
import re
from typing import Sequence
import urllib.request
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn

console = Console()

BANNER = """
[bold purple]
███╗   ██╗███████╗███████╗██╗    ██╗██╗███████╗██╗
████╗  ██║██╔════╝██╔════╝██║    ██║██║██╔════╝██║
██╔██╗ ██║█████╗  █████╗  ██║ █╗ ██║██║█████╗  ██║
██║╚██╗██║██╔══╝  ██╔══╝  ██║███╗██║██║██╔══╝  ██║
██║ ╚████║███████╗███████╗╚███╔███╔╝██║██║     ██║
╚═╝  ╚═══╝╚══════╝╚══════╝ ╚══╝╚══╝ ╚═╝╚═╝     ╚═╝
[/bold purple]
          [bold cyan]NeeWiFi - Advanced Auto-Diagnostic & Repair v3.0[/bold cyan]
            [dim]A smart interactive troubleshooter for Linux WiFi[/dim]
"""

def is_root():
    """Check if the script is run with sudo/root privileges."""
    return os.geteuid() == 0

def run_cmd(args: Sequence[str]):
    """Run a command without a shell and return its output, code, and error."""
    try:
        res = subprocess.run(args, shell=False, capture_output=True, text=True, timeout=8)
        return res.returncode, res.stdout.strip(), res.stderr.strip()
    except subprocess.TimeoutExpired:
        return -1, "", "Command timed out"
    except Exception as e:
        return -1, "", str(e)

def get_wifi_details():
    """Identify wireless interfaces, their MAC addresses, and active drivers."""
    adapters = []
    if os.path.exists("/sys/class/net"):
        for name in os.listdir("/sys/class/net"):
            is_wireless = os.path.exists(f"/sys/class/net/{name}/wireless") or name.startswith("wlan") or name.startswith("wlp")
            if is_wireless and name != "lo":
                mac = "Unknown"
                driver = "Unknown"
                state = "DOWN"
                
                try:
                    with open(f"/sys/class/net/{name}/address", "r") as f:
                        mac = f.read().strip()
                except Exception:
                    pass
                
                try:
                    with open(f"/sys/class/net/{name}/operstate", "r") as f:
                        state = f.read().strip().upper()
                except Exception:
                    pass

                driver_path = f"/sys/class/net/{name}/device/driver"
                if os.path.islink(driver_path):
                    driver = os.path.basename(os.readlink(driver_path))
                
                adapters.append({
                    "interface": name,
                    "mac": mac,
                    "driver": driver,
                    "state": state
                })
    return adapters

def check_internet():
    """Test ping to a public DNS IP (8.8.8.8)."""
    code, _, _ = run_cmd(["ping", "-c", "1", "-W", "2", "8.8.8.8"])
    return code == 0

def check_dns():
    """Test DNS resolution (pinging google.com)."""
    code, _, _ = run_cmd(["ping", "-c", "1", "-W", "2", "google.com"])
    return code == 0

def check_network_manager():
    """Check NetworkManager service status."""
    code, out, _ = run_cmd(["systemctl", "is-active", "NetworkManager"])
    return out == "active"

def check_rfkill():
    """Check if WiFi is soft or hard blocked by rfkill."""
    code, out, _ = run_cmd(["rfkill", "list", "wifi"])
    soft_blocked = "soft: yes" in out.lower()
    hard_blocked = "hard: yes" in out.lower()
    return soft_blocked, hard_blocked

def get_gateway_ip():
    """Find default router gateway IP using ip route command."""
    _, out, _ = run_cmd(["ip", "route", "show"])
    if out:
        # Match "default via 192.168.1.1"
        match = re.search(r"default via ([\d\.]+)", out)
        if match:
            return match.group(1)
    return None

def check_gateway_ping(gateway_ip):
    """Ping default gateway to verify local connectivity."""
    if not gateway_ip:
        return False
    code, _, _ = run_cmd(["ping", "-c", "1", "-W", "2", gateway_ip])
    return code == 0

def run_diagnostics():
    """Perform a deep scan and return status reports."""
    adapters = get_wifi_details()
    internet = check_internet()
    dns = check_dns()
    nm_active = check_network_manager()
    soft_block, hard_block = check_rfkill()
    gateway_ip = get_gateway_ip()
    gateway_ping = check_gateway_ping(gateway_ip)
    
    return {
        "adapters": adapters,
        "internet": internet,
        "dns": dns,
        "nm_active": nm_active,
        "soft_blocked": soft_block,
        "hard_blocked": hard_block,
        "gateway_ip": gateway_ip,
        "gateway_ping": gateway_ping
    }

def print_diagnostics_report(status):
    """Print the detailed diagnostic table."""
    table = Table(title="🔍 System Diagnostic Results", border_style="purple")
    table.add_column("System Check", style="bold cyan")
    table.add_column("Status", justify="center")
    table.add_column("Identified Issue / Status Details")
    
    # Privileges
    root_status = "[green]✔ Root[/green]" if is_root() else "[yellow]⚠ User[/yellow]"
    root_desc = "Root permissions verified" if is_root() else "Running without sudo. Repairs will be blocked."
    table.add_row("Execution Privilege", root_status, root_desc)
    
    # Adapters
    if status["adapters"]:
        adapt_status = "[green]✔ Detected[/green]"
        details = ", ".join([f"{a['interface']} ({a['state']})" for a in status["adapters"]])
        adapt_desc = f"Active interfaces: {details}"
    else:
        adapt_status = "[red]✘ Not Found[/red]"
        adapt_desc = "No physical wireless adapters detected on the system."
    table.add_row("Wireless Hardware", adapt_status, adapt_desc)
    
    # Service
    nm_status = "[green]✔ Running[/green]" if status["nm_active"] else "[red]✘ Stopped[/red]"
    nm_desc = "NetworkManager service is active" if status["nm_active"] else "NetworkManager service is stopped/disabled"
    table.add_row("Network Service", nm_status, nm_desc)
    
    # RF Block
    if status["soft_blocked"]:
        rf_status = "[yellow]⚠ Soft Blocked[/yellow]"
        rf_desc = "WiFi is disabled by software. Needs rfkill unblock."
    elif status["hard_blocked"]:
        rf_status = "[red]✘ Hard Blocked[/red]"
        rf_desc = "WiFi is disabled via hardware switch/button. Toggle switch on laptop."
    else:
        rf_status = "[green]✔ Unblocked[/green]"
        rf_desc = "No software/hardware locks detected."
    table.add_row("RF Block Status", rf_status, rf_desc)
    
    # Router Gateway
    if status["gateway_ip"]:
        gw_status = "[green]✔ Ping OK[/green]" if status["gateway_ping"] else "[red]✘ Ping Fail[/red]"
        gw_desc = f"Router gateway: {status['gateway_ip']} (Ping: {'Success' if status['gateway_ping'] else 'Failed'})"
    else:
        gw_status = "[red]✘ Missing[/red]"
        gw_desc = "Could not find default gateway. DHCP address may be unassigned."
    table.add_row("Local Router Connection", gw_status, gw_desc)

    # Internet
    if status["internet"]:
        net_status = "[green]✔ Online[/green]"
        net_desc = "Connection to 8.8.8.8 successful."
    else:
        net_status = "[red]✘ Offline[/red]"
        net_desc = "Cannot ping public IPs. Connection down."
    table.add_row("Internet Link", net_status, net_desc)
    
    # DNS
    if status["dns"]:
        dns_status = "[green]✔ OK[/green]"
        dns_desc = "Nameserver resolution is functional."
    else:
        dns_status = "[red]✘ Failed[/red]"
        dns_desc = "Cannot resolve domain names (Connected but no internet)."
    table.add_row("DNS Resolution", dns_status, dns_desc)
    
    console.print(table)

def parse_iw_dev_interfaces(output: str):
    """Parse `iw dev` output into a list of {'interface', 'type'} dicts."""
    interfaces = []
    current = None
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if line.startswith("Interface "):
            if current:
                interfaces.append(current)
            parts = line.split()
            if len(parts) >= 2:
                current = {"interface": parts[1], "type": "unknown"}
            else:
                current = None
        elif current and line.startswith("type "):
            parts = line.split()
            if len(parts) >= 2:
                current["type"] = parts[1].lower()
    if current:
        interfaces.append(current)
    return interfaces


def get_wireless_modes():
    """Return a mapping of interface name -> wireless mode using `iw dev`."""
    code, out, _ = run_cmd(["iw", "dev"])
    if code != 0 or not out:
        return {}
    return {item["interface"]: item["type"] for item in parse_iw_dev_interfaces(out)}


def detect_driver_module():
    """Detect the first active wireless kernel driver module from sysfs."""
    base = "/sys/class/ieee80211"
    if not os.path.isdir(base):
        return None
    for phy in sorted(os.listdir(base)):
        driver_link = os.path.join(base, phy, "device", "driver")
        if os.path.islink(driver_link) or os.path.exists(driver_link):
            return os.path.basename(os.path.realpath(driver_link))
    return None


def parse_nmcli_line(line: str):
    """Parse one `nmcli -t -f SSID,BSSID,SIGNAL,CHAN,SECURITY` line handling `\\:` escapes."""
    fields = re.split(r"(?<!\\):", line)
    if len(fields) < 5:
        return None
    ssid = ":".join(fields[:-4]).replace("\\:", ":").replace("\\\\", "\\")
    bssid = fields[-4].replace("\\:", ":").replace("\\\\", "\\")
    signal_raw = fields[-3].strip()
    channel = fields[-2].strip()
    security = fields[-1].strip()
    return {
        "ssid": ssid if ssid else "[Hidden Network]",
        "bssid": bssid,
        "signal": signal_raw,
        "channel": channel,
        "security": security,
    }


def safe_parse_signal(signal_raw) -> int:
    """Parse numeric signal percentage safely, returning 0 on missing/invalid values."""
    try:
        val = int(str(signal_raw).strip())
    except (TypeError, ValueError):
        return 0
    return max(0, min(100, val))


def update_dns_safely(resolv_path: str = "/etc/resolv.conf"):
    """Update DNS nameservers safely after backing up non-symlink resolv.conf."""
    if os.path.islink(resolv_path):
        target = os.path.realpath(resolv_path)
        return False, (
            f"{resolv_path} is a symlink to {target} (likely managed by systemd-resolved or NetworkManager). "
            "Configure DNS via nmcli or resolvectl instead of overwriting it directly."
        )
    backup_path = f"{resolv_path}.neewifi.bak"
    if os.path.exists(resolv_path) and not os.path.exists(backup_path):
        shutil.copy2(resolv_path, backup_path)
    with open(resolv_path, "w", encoding="utf-8") as f:
        f.write("nameserver 8.8.8.8\nnameserver 1.1.1.1\n")
    return True, f"DNS updated (backup saved to {backup_path})."


def restore_wifi_and_driver(reload_driver: bool = False):
    """Defensive recovery: unblock rfkill, restore monitor interfaces to managed, restart NetworkManager."""
    if not is_root():
        console.print("[bold red]Error:[/bold red] Sudo/Root permissions required for recovery actions.")
        return False

    run_cmd(["rfkill", "unblock", "all"])
    modes = get_wireless_modes()
    for iface, mode in modes.items():
        if mode == "monitor" or iface.endswith("mon"):
            console.print(f"[yellow][*] Restoring '{iface}' from {mode} to managed mode...[/yellow]")
            if shutil.which("airmon-ng"):
                run_cmd(["airmon-ng", "stop", iface])
            else:
                run_cmd(["ip", "link", "set", iface, "down"])
                run_cmd(["iw", "dev", iface, "set", "type", "managed"])
                run_cmd(["ip", "link", "set", iface, "up"])

    if reload_driver:
        mod = detect_driver_module()
        if mod and re.fullmatch(r"[A-Za-z0-9_-]+", mod):
            console.print(f"[yellow][*] Reloading wireless kernel module '{mod}'...[/yellow]")
            run_cmd(["modprobe", "-r", mod])
            time.sleep(2)
            run_cmd(["modprobe", mod])
            time.sleep(2)

    run_cmd(["systemctl", "restart", "NetworkManager"])
    time.sleep(2)
    console.print("[green]✔ WiFi recovery sequence completed.[/green]")
    return True


def show_hardware_details(adapters):
    """Print details about physical wireless adapters."""
    if not adapters:
        console.print("[bold red]No wireless adapters found to display details.[/bold red]")
        return

    modes = get_wireless_modes()
    for index, a in enumerate(adapters):
        table = Table(title=f"📡 Wireless Adapter Metadata [#{index+1}]", border_style="cyan")
        table.add_column("Property", style="bold yellow")
        table.add_column("Value Details")

        table.add_row("Interface Name", a["interface"])
        table.add_row("MAC Address (Physical)", a["mac"])
        table.add_row("Kernel Driver In Use", a["driver"])
        table.add_row("Wireless Mode", modes.get(a["interface"], "unknown"))
        table.add_row("Operational State", a["state"])
        table.add_row("Device File Path", f"/sys/class/net/{a['interface']}")

        console.print(table)

def scan_wifi_networks():
    """Scan and list nearby WiFi networks using nmcli (standard on Kali)."""
    with console.status("[bold cyan]Scanning for nearby WiFi networks...", spinner="dots"):
        # Format: SSID,BSSID,SIGNAL,CHAN,SECURITY
        # Using a custom delimiter to handle spaces in SSIDs safely
        code, out, err = run_cmd([
            "nmcli", "-t", "-f", "SSID,BSSID,SIGNAL,CHAN,SECURITY", "device", "wifi", "list"
        ])
    
    if code != 0 or not out:
        console.print("[bold red]Scan failed:[/bold red] Make sure NetworkManager is running and WiFi is unblocked.")
        return []

    networks = []
    # Parse lines
    for line in out.splitlines():
        parsed = parse_nmcli_line(line)
        if parsed:
            networks.append(parsed)

    # Display networks
    table = Table(title="📶 Nearby WiFi Networks", border_style="cyan")
    table.add_column("SSID (Network Name)", style="bold white")
    table.add_column("Signal Strength", justify="center")
    table.add_column("Channel", justify="center")
    table.add_column("Security", justify="left")
    table.add_column("BSSID (Router MAC)", style="dim")

    channels_count = {}
    for n in networks[:15]:  # Limit to top 15
        # Draw signal bar
        sig = safe_parse_signal(n["signal"])
        if sig >= 80:
            sig_str = f"[green]{sig}% █▄▄■[/green]"
        elif sig >= 50:
            sig_str = f"[yellow]{sig}% █▄■ [/yellow]"
        else:
            sig_str = f"[red]{sig}% █■  [/red]"
            
        table.add_row(n["ssid"], sig_str, n["channel"], n["security"], n["bssid"])
        
        # Track channel congestion
        chan = n["channel"]
        channels_count[chan] = channels_count.get(chan, 0) + 1

    console.print(table)

    # Recommending Best Channel (1, 6, or 11 for 2.4GHz)
    console.print("\n[bold purple]📊 WiFi Channel Congestion Analysis:[/bold purple]")
    non_overlapping = ["1", "6", "11"]
    min_count = 999
    best_channel = "1"
    
    for c in non_overlapping:
        count = channels_count.get(c, 0)
        console.print(f" * Channel [bold]{c}[/bold]: Used by [bold]{count}[/bold] nearby networks.")
        if count < min_count:
            min_count = count
            best_channel = c
            
    console.print(f"\n💡 [bold green]RECOMMENDATION:[/bold green] Set your router to [bold green]Channel {best_channel}[/bold green] for least congestion and maximum speed.")
    return networks

def view_system_logs():
    """Scan kernel logs (dmesg) for wifi/firmware errors."""
    console.print("\n[bold purple]📋 Scanning Kernel Logs (dmesg) for WiFi Errors...[/bold purple]")
    _, out, _ = run_cmd(["dmesg"])
    matching_lines = [
        line for line in out.splitlines()
        if re.search(r"wlan|wifi|iwl|firmware", line, re.IGNORECASE)
    ]
    if matching_lines:
        console.print(Panel("\n".join(matching_lines[-12:]), title="dmesg WiFi Log Entries", border_style="yellow"))
    else:
        console.print("[green]✔ No specific wireless firmware error logs found.[/green]")

def run_speedtest():
    """Run a clean, built-in download speed test (No dependency needed)."""
    # Using Cloudflare CDN 1MB download test
    url = "https://speed.cloudflare.com/__down?bytes=1000000"
    console.print("\n[bold purple]⚡ Running Built-in Internet Speed Test (1MB Download)...[/bold purple]")
    
    try:
        start_time = time.time()
        with urllib.request.urlopen(url, timeout=10) as response:
            data = response.read()
        end_time = time.time()
        
        elapsed = max(end_time - start_time, 1e-6)
        size_bits = len(data) * 8
        # Speed in Megabits per second
        mbps = (size_bits / 1000000) / elapsed

        console.print(Panel(f"[bold green]✔ Speed Test Completed![/bold green]\n\n[bold]Download Speed:[/bold] [underline cyan]{round(mbps, 2)} Mbps[/underline cyan]\n[bold]Transfer time:[/bold] {round(elapsed, 2)} seconds", border_style="green"))
    except Exception as e:
        console.print(f"[bold red]Speed test failed:[/bold red] Check internet connection: {str(e)}")

def apply_auto_repair(status):
    """Analyze diagnostics and automatically apply fixes in sequence."""
    if not is_root():
        console.print("[bold red]Error:[/bold red] Sudo/Root permissions required to run repair actions.")
        return
        
    console.print(Panel("[bold yellow]🔧 Initiating Auto-Repair Sequence[/bold yellow]", border_style="yellow"))
    repaired = False
    
    if status["soft_blocked"]:
        console.print("[yellow][*] Soft block detected. Running 'rfkill unblock all'...[/yellow]")
        run_cmd(["rfkill", "unblock", "all"])
        time.sleep(1)
        repaired = True
        
    if not status["nm_active"]:
        console.print("[yellow][*] NetworkManager is inactive. Running 'systemctl restart NetworkManager'...[/yellow]")
        run_cmd(["systemctl", "restart", "NetworkManager"])
        time.sleep(2)
        repaired = True

    for a in status["adapters"]:
        if a["state"] != "UP":
            console.print(f"[yellow][*] Interface '{a['interface']}' is down. Bringing it UP...[/yellow]")
            run_cmd(["ip", "link", "set", a["interface"], "up"])
            time.sleep(1)
            repaired = True

    if status["internet"] and not status["dns"]:
        console.print("[yellow][*] DNS failure detected. Checking /etc/resolv.conf...[/yellow]")
        try:
            ok, msg = update_dns_safely()
            color = "green" if ok else "yellow"
            console.print(f"[{color}]{'✔' if ok else '⚠'} {msg}[/{color}]")
            if ok:
                repaired = True
        except Exception as e:
            console.print(f"[red]Failed to fix DNS: {str(e)}[/red]")

    if not status["internet"] and not repaired:
        console.print("[yellow][*] System is offline. Restarting whole network stack...[/yellow]")
        run_cmd(["systemctl", "restart", "NetworkManager"])
        time.sleep(2)
        repaired = True

    if repaired:
        console.print("[bold green]✔ Auto-repair completed. Verifying connection status...[/bold green]")
        time.sleep(1)
    else:
        console.print("[green]✔ No auto-repair needed. No software blocks or connection issues found.[/green]")

def main():
    if not is_root():
        console.print(BANNER)
        console.print("[bold red]⚠ Access Denied:[/bold red] You must run NeeWiFi with sudo (e.g. [bold]sudo python3 neewifi.py[/bold]) to audit and fix WiFi interfaces.")
        sys.exit(1)

    while True:
        console.clear()
        console.print(BANNER)
        
        # 1. Deep Scan Diagnostics
        status = run_diagnostics()
        print_diagnostics_report(status)
        
        # 2. Interactive TUI Menu
        menu = Table(title="⚡ NeeWiFi Control Panel ⚡", border_style="purple", box=None)
        menu.add_column("Option", style="bold magenta", justify="center")
        menu.add_column("Action description", style="bold white")
        
        menu.add_row("1", "🔧 Deep Scan & Auto-Repair (स्कैन करके अपने आप ठीक करें)")
        menu.add_row("2", "📶 Scan Nearby WiFi Networks (आसपास के वाईफाई सिग्नल्स खोजें)")
        menu.add_row("3", "⚡ Run Internet Download Speed Test (स्पीड जाँचे)")
        menu.add_row("4", "📋 Scan Kernel Driver logs (फर्मवेयर/लॉग्स त्रुटि खोजें)")
        menu.add_row("5", "📡 View Wireless Card metadata details (अडेप्टर विवरण)")
        menu.add_row("6", "🔄 Restart NetworkManager Service (नेटवर्क रिस्टार्ट)")
        menu.add_row("7", "🔓 Unblock all wireless adapters (rfkill unblock)")
        menu.add_row("8", "🌐 Reset DNS configurations (safe backup / symlink check)")
        menu.add_row("9", "🛡️ Restore WiFi / Exit Monitor Mode & optional Driver Reload")
        menu.add_row("0", "❌ Exit Troubleshooter")
        
        console.print(Panel(menu, border_style="purple"))
        
        choice = console.input("[bold yellow]Enter your choice (0-9): [/bold yellow]").strip()
        
        if choice == "1":
            apply_auto_repair(status)
        elif choice == "2":
            scan_wifi_networks()
        elif choice == "3":
            run_speedtest()
        elif choice == "4":
            view_system_logs()
        elif choice == "5":
            show_hardware_details(status["adapters"])
        elif choice == "6":
            console.print("[yellow]Restarting NetworkManager service...[/yellow]")
            run_cmd(["systemctl", "restart", "NetworkManager"])
            time.sleep(2)
        elif choice == "7":
            console.print("[yellow]Unblocking all wireless interfaces...[/yellow]")
            run_cmd(["rfkill", "unblock", "all"])
            time.sleep(1)
        elif choice == "8":
            console.print("[yellow]Checking /etc/resolv.conf safely...[/yellow]")
            try:
                ok, msg = update_dns_safely()
                color = "green" if ok else "yellow"
                console.print(f"[{color}]{'✔' if ok else '⚠'} {msg}[/{color}]")
            except Exception as e:
                console.print(f"[red]Error: {str(e)}[/red]")
        elif choice == "9":
            reload_ans = console.input("[yellow]Reload wireless driver module if needed? (y/N): [/yellow]").strip().lower()
            restore_wifi_and_driver(reload_driver=reload_ans in ("y", "yes"))
        elif choice == "0":
            console.print("[green]Exiting NeeWiFi. Stay connected![/green]")
            sys.exit(0)
        else:
            console.print("[bold red]Invalid choice. Choose between 0 and 9.[/bold red]")
            time.sleep(1.5)
            
        console.input("\n[dim]Press Enter to continue...[/dim]")

if __name__ == "__main__":
    main()
