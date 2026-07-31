import hashlib
import hmac
import ipaddress


def normalize_ip(host: str) -> str:
    address = ipaddress.ip_address(host.strip())
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    return address.compressed


def participant_id_for_ip(host: str, secret: str) -> str:
    normalized = normalize_ip(host)
    digest = hmac.new(secret.encode("utf-8"), normalized.encode("ascii"), hashlib.sha256).hexdigest()
    return f"ip-{digest}"
