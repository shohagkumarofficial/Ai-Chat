"""API Key এনক্রিপশন এবং SSRF সুরক্ষা।"""
import asyncio
import ipaddress
import os
import socket
from pathlib import Path
from urllib.parse import urlparse

from cryptography.fernet import Fernet

from . import config


class UnsafeURL(ValueError):
    pass


_fernet: Fernet | None = None


def _get_fernet() -> Fernet:
    global _fernet
    if _fernet is None:
        key = os.getenv("ENCRYPTION_KEY", "").strip()
        if not key:
            path = Path(config.DATA_DIR) / ".secret.key"
            if path.exists():
                key = path.read_text().strip()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                key = Fernet.generate_key().decode()
                path.write_text(key)
                try:
                    os.chmod(path, 0o600)
                except OSError:
                    pass
        _fernet = Fernet(key.encode())
    return _fernet


def encrypt(text: str) -> str:
    return _get_fernet().encrypt(text.encode()).decode()


def decrypt(token: str) -> str:
    return _get_fernet().decrypt(token.encode()).decode()


def _is_public(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


async def validate_base_url(raw: str) -> str:
    """URL যাচাই করে পরিষ্কার করা URL ফেরত দেয়। প্রাইভেট/লোকাল ঠিকানা ব্লক করে।"""
    url = (raw or "").strip()
    if not url:
        raise UnsafeURL("লিংক খালি।")
    if "://" not in url:
        url = "https://" + url
    p = urlparse(url)
    allowed = ("https", "http") if config.ALLOW_HTTP else ("https",)
    if p.scheme not in allowed:
        raise UnsafeURL("শুধু https:// লিংক চলবে।")
    host = p.hostname
    if not host:
        raise UnsafeURL("লিংকটি সঠিক নয়।")
    if p.username or p.password:
        raise UnsafeURL("লিংকে ইউজারনেম/পাসওয়ার্ড থাকা যাবে না।")
    low = host.lower()
    if low == "localhost" or low.endswith((".local", ".internal", ".localhost")):
        raise UnsafeURL("লোকাল ঠিকানা অনুমোদিত নয়।")
    try:
        port = p.port or (443 if p.scheme == "https" else 80)
    except ValueError:
        raise UnsafeURL("পোর্ট নম্বর সঠিক নয়।")
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            host, port, type=socket.SOCK_STREAM
        )
    except socket.gaierror:
        raise UnsafeURL("ডোমেইনটি খুঁজে পাওয়া যায়নি।")
    for info in infos:
        if not _is_public(info[4][0]):
            raise UnsafeURL("এই ঠিকানা অনুমোদিত নয় (প্রাইভেট/লোকাল নেটওয়ার্ক)।")
    return f"{p.scheme}://{p.netloc}{p.path}".rstrip("/")
