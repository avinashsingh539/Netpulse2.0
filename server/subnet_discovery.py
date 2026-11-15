"""Pure helpers for deriving subnet associations from agent-reported interfaces."""

import ipaddress
from collections.abc import Sequence
from typing import Any


def ipv4_associations(
    ip_addresses: Sequence[str],
    prefix_lengths: Sequence[int | None],
    netmasks: Sequence[str | None],
) -> list[dict[str, Any]]:
    """Return one evidence-backed association per reported IPv4 address.

    Addresses without a usable prefix remain visible with a null CIDR. No
    default prefix is inferred.
    """
    associations: list[dict[str, Any]] = []
    for index, value in enumerate(ip_addresses):
        try:
            address = ipaddress.ip_address(value)
        except ValueError:
            continue
        if not isinstance(address, ipaddress.IPv4Address):
            continue

        association: dict[str, Any] = {
            "ip_address": str(address),
            "prefix_length": None,
            "cidr": None,
            "status": "unknown",
        }
        prefix = prefix_lengths[index] if index < len(prefix_lengths) else None
        if prefix is not None and (
            isinstance(prefix, bool) or not isinstance(prefix, int) or not 0 <= prefix <= 32
        ):
            prefix = None
        if prefix is None and index < len(netmasks):
            netmask = netmasks[index]
            if netmask:
                try:
                    prefix = ipaddress.IPv4Network(f"0.0.0.0/{netmask}").prefixlen
                except (ipaddress.AddressValueError, ipaddress.NetmaskValueError):
                    prefix = None
        association["prefix_length"] = prefix
        if address.is_loopback:
            association["status"] = "loopback"
        elif address.is_link_local:
            association["status"] = "link_local"
        elif address.is_multicast:
            association["status"] = "multicast"
        elif address.is_unspecified:
            association["status"] = "unspecified"
        elif prefix is not None:
            network = ipaddress.IPv4Network((address, prefix), strict=False)
            association.update(cidr=str(network), status="eligible")
        associations.append(association)
    return associations
