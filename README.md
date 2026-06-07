# MikroTik VPN Control Panel

Self-hosted control panel for routing selected home-network devices and domains through a VPN gateway connected to a MikroTik router.

## What It Does

- Discovers devices from MikroTik DHCP leases
- Applies VPN routing to selected devices or the entire LAN
- Supports per-domain direct and block rules with dnsmasq and ipset
- Manages local iptables routing rules
- Switches VPN endpoints and records observed latency
- Shows VPN service state and recent device traffic
- Protects the panel with HTTP Basic authentication and a hashed password

## Stack

Python standard library, MikroTik RouterOS CLI, iptables, ipset, dnsmasq, systemd, SSH

## Configuration

Copy `config.example.json` to `/opt/vpn-panel/config.json`, restrict it to root, and replace every example credential.

Runtime paths and network defaults can be changed with:

- `VPN_PANEL_HOME`
- `MIHOMO_ENV`
- `VPN_LAN`
- `MIKROTIK_HOST`

## Security Notes

This project controls routing and executes privileged system commands. Run it only on a trusted host, restrict panel access to the local network, use a dedicated low-privilege RouterOS account, and never commit `config.json`.

The repository intentionally excludes production credentials, subscriptions, device lists, and server configuration.

## Status

Working infrastructure tool extracted from a private deployment. The next steps are splitting the application into modules, replacing password-based RouterOS SSH, and adding tests for generated firewall rules.
