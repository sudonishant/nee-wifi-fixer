import subprocess
import unittest
from unittest.mock import patch

import neewifi


class RunCommandTests(unittest.TestCase):
    def test_run_cmd_disables_shell_and_preserves_metacharacters_as_one_argument(self):
        args = ["ip", "link", "set", "wlan0;id", "up"]
        completed = subprocess.CompletedProcess(args=args, returncode=0, stdout="ok\n", stderr="")

        with patch.object(neewifi.subprocess, "run", return_value=completed) as run:
            result = neewifi.run_cmd(args)

        self.assertEqual(result, (0, "ok", ""))
        run.assert_called_once_with(
            args,
            shell=False,
            capture_output=True,
            text=True,
            timeout=8,
        )

    def test_auto_repair_passes_interface_name_as_single_argv_element(self):
        status = {
            "soft_blocked": False,
            "nm_active": True,
            "adapters": [{"interface": "wlan0;id", "state": "DOWN"}],
            "internet": True,
            "dns": True,
        }

        with patch.object(neewifi, "is_root", return_value=True), \
                patch.object(neewifi, "run_cmd") as run, \
                patch.object(neewifi.time, "sleep"), \
                patch.object(neewifi.console, "print"):
            neewifi.apply_auto_repair(status)

        run.assert_called_once_with(["ip", "link", "set", "wlan0;id", "up"])


class PipelineReplacementTests(unittest.TestCase):
    def test_gateway_lookup_keeps_first_default_route_match(self):
        routes = (
            "default via 192.0.2.1 dev wlan0\n"
            "default via 192.0.2.2 dev wlan1\n"
            "192.0.2.0/24 dev wlan0 proto kernel\n"
        )

        with patch.object(neewifi, "run_cmd", return_value=(1, routes, "")) as run:
            gateway = neewifi.get_gateway_ip()

        self.assertEqual(gateway, "192.0.2.1")
        run.assert_called_once_with(["ip", "route", "show"])

    def test_log_lookup_filters_case_insensitively_and_keeps_last_twelve_matches(self):
        lines = [f"noise {index}" for index in range(4)]
        lines.extend(f"WiFi firmware event {index}" for index in range(13))
        output = "\n".join(lines)

        with patch.object(neewifi, "run_cmd", return_value=(0, output, "")) as run, \
                patch.object(neewifi, "Panel", side_effect=lambda body, **_: body), \
                patch.object(neewifi.console, "print") as print_console:
            neewifi.view_system_logs()

        run.assert_called_once_with(["dmesg"])
        shown_body = print_console.call_args_list[-1].args[0]
        self.assertEqual(
            shown_body.splitlines(),
            [f"WiFi firmware event {index}" for index in range(1, 13)],
        )


class ParsingAndSafetyTests(unittest.TestCase):
    def test_parse_nmcli_line_handles_escaped_bssid_and_ssid_colons(self):
        line = r"My\:Home\:WiFi:AA\:BB\:CC\:DD\:EE\:FF:78:6:WPA2"
        parsed = neewifi.parse_nmcli_line(line)
        self.assertEqual(parsed, {
            "ssid": "My:Home:WiFi",
            "bssid": "AA:BB:CC:DD:EE:FF",
            "signal": "78",
            "channel": "6",
            "security": "WPA2",
        })

    def test_safe_parse_signal_handles_invalid_and_bounds(self):
        self.assertEqual(neewifi.safe_parse_signal("--"), 0)
        self.assertEqual(neewifi.safe_parse_signal(""), 0)
        self.assertEqual(neewifi.safe_parse_signal("140"), 100)
        self.assertEqual(neewifi.safe_parse_signal("-5"), 0)
        self.assertEqual(neewifi.safe_parse_signal("63"), 63)

    def test_parse_iw_dev_interfaces_extracts_mode(self):
        sample = (
            "phy#0\n"
            "\tInterface wlan0\n"
            "\t\ttype managed\n"
            "\tInterface wlan0mon\n"
            "\t\ttype monitor\n"
        )
        self.assertEqual(neewifi.parse_iw_dev_interfaces(sample), [
            {"interface": "wlan0", "type": "managed"},
            {"interface": "wlan0mon", "type": "monitor"},
        ])

    def test_update_dns_safely_refuses_symlink_overwrite(self):
        import tempfile, os
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "systemd-resolv.conf")
            link = os.path.join(tmp, "resolv.conf")
            with open(target, "w", encoding="utf-8") as f:
                f.write("nameserver 127.0.0.53\n")
            os.symlink(target, link)
            ok, msg = neewifi.update_dns_safely(link)
            self.assertFalse(ok)
            self.assertIn("symlink", msg)


if __name__ == "__main__":
    unittest.main()
