"""Resolve a single canonical client address from a raw ASGI peer."""

from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_address, ip_network

from fastapi import HTTPException, Request

from app.core.config import ConfigurationError

type Address = IPv4Address | IPv6Address
type Proxies = tuple[IPv4Network | IPv6Network, ...]


def proxies(value: str) -> Proxies:
    if not value:
        return ()
    try:
        networks = tuple(ip_network(item.strip()) for item in value.split(","))
        if any(net.prefixlen == 0 for net in networks):
            raise ValueError
        return networks
    except ValueError:
        raise ConfigurationError("invalid trusted proxy networks") from None


def _address(host: str) -> Address:
    if "%" in host:
        raise ValueError
    ip = ip_address(host)
    return ip.ipv4_mapped or ip if isinstance(ip, IPv6Address) else ip


def ingress(request: Request, trusted: Proxies) -> Address:
    if not request.client:
        raise HTTPException(400)
    try:
        current = _address(request.client.host)
        if any(current in net for net in trusted):
            values = request.headers.getlist("x-forwarded-for")
            if len(values) != 1 or len(values[0]) > 512:
                raise ValueError
            chain = values[0].split(",")
            if len(chain) > 10:
                raise ValueError
            for hop in reversed(chain):
                current = _address(hop.strip())
                if not any(current in net for net in trusted):
                    break
            else:
                raise ValueError
        return current
    except ValueError:
        raise HTTPException(400) from None
