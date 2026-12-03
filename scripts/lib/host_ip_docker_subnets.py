#!/usr/bin/env python3
"""Refuse a host IP that sits inside a Docker network's subnet (RealityEngine_CI#974).

Containers reach the native engines at HOST_IP. Docker Desktop's VM routes
every Docker network's subnet to that network's bridge, so when HOST_IP falls
inside one (a phone hotspot's 172.20.10.0/28 inside the reality-engine
network's 172.20.0.0/16), a container's call to the host goes into the bridge
and times out. localAI then comes up unhealthy minutes into the start, with
nothing saying why.

  host_ip_docker_subnets.py HOST_IP [--networks-json FILE]

Reads the subnets from `docker network inspect` of every network, or from FILE
(the same JSON, for tests). Exit 0: no collision. Exit 3: a collision; each
network and subnet is printed. Exit 2: the networks could not be read (the
caller decides whether that blocks).
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import subprocess
import sys


def collisions(host_ip: str, networks: list[dict]) -> list[tuple[str, str]]:
    ip = ipaddress.ip_address(host_ip)
    hits = []
    for net in networks:
        for cfg in (net.get("IPAM") or {}).get("Config") or []:
            subnet = cfg.get("Subnet")
            if not subnet:
                continue
            try:
                block = ipaddress.ip_network(subnet, strict=False)
            except ValueError:
                continue
            if block.version == ip.version and ip in block:
                hits.append((net.get("Name", "?"), str(block)))
    return hits


def docker_networks() -> list[dict]:
    ids = subprocess.run(["docker", "network", "ls", "-q"], capture_output=True, text=True, check=True, timeout=30).stdout.split()
    if not ids:
        return []
    out = subprocess.run(["docker", "network", "inspect", *ids], capture_output=True, text=True, check=True, timeout=30).stdout
    return json.loads(out)


def main() -> int:
    ap = argparse.ArgumentParser(description="Refuse a host IP inside a Docker network's subnet (#974).")
    ap.add_argument("host_ip")
    ap.add_argument("--networks-json", help="docker network inspect output to read instead of asking Docker")
    args = ap.parse_args()
    try:
        ipaddress.ip_address(args.host_ip)
    except ValueError:
        print(f"not an IP address: {args.host_ip!r}", file=sys.stderr)
        return 2
    try:
        if args.networks_json:
            with open(args.networks_json, encoding="utf-8") as fh:
                networks = json.load(fh)
        else:
            networks = docker_networks()
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"could not read the Docker networks: {exc}", file=sys.stderr)
        return 2
    hits = collisions(args.host_ip, networks)
    for name, subnet in hits:
        print(f"{name} {subnet}")
    return 3 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
