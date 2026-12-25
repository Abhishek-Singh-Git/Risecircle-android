"""One atomic decision across all buckets on the same Redis primary."""

import asyncio
import os
import re
import ssl

from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff

from app.core.config import ConfigurationError, Environment

# Windows start at first admission. Never extend TTL on subsequent hits or denials.
_SCRIPT = """
local wait = 0
for i,key in ipairs(KEYS) do
    local value = redis.call('GET',key)
    if value then
        local ttl = redis.call('PTTL',key)
        if ttl < 0 or not tonumber(value) or tonumber(value) < 1 then
            return redis.error_reply('invalid admission bucket')
        end
        if tonumber(value) >= tonumber(ARGV[2*i-1]) then
            wait = math.max(wait,ttl,1)
        end
    end
end
if wait > 0 then return math.ceil(wait/1000) end
for i,key in ipairs(KEYS) do
    if redis.call('INCR',key) == 1 then
        redis.call('PEXPIRE',key,ARGV[2*i])
    end
end
return 0
"""


_UPSTASH_HOST_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,62}\.upstash\.io")
_CUSTOM_FQDN_RE = re.compile(
    r"(?!\d+(?:\.\d+){3}$)"
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+"
)


def connect(mode: Environment) -> Redis:
    local = mode in (Environment.LOCAL, Environment.TEST)
    host = os.environ.get("REDIS_HOST", "127.0.0.1")
    port = os.environ.get("REDIS_PORT", "56379" if local else "6379")
    password = os.environ.get("REDIS_PASSWORD")
    username = (os.environ.get("REDIS_USERNAME") or "").strip() or None
    allow_custom = os.environ.get("REDIS_ALLOW_CUSTOM_HOST", "").strip().lower() == "true"
    if local:
        valid = host == "127.0.0.1"
    elif _UPSTASH_HOST_RE.fullmatch(host):
        valid = True
    elif allow_custom and _CUSTOM_FQDN_RE.fullmatch(host):
        valid = host != "localhost" and not host.endswith((".localhost", ".local"))
    else:
        valid = False
    if (
        not password
        or not valid
        or not re.fullmatch("[0-9]{1,5}", port)
        or not 1 <= int(port) <= 65535
    ):
        raise ConfigurationError("invalid Redis settings")
    return Redis(
        host=host,
        port=int(port),
        username=username,
        password=password,
        ssl=not local,
        ssl_cert_reqs="required",
        ssl_check_hostname=True,
        ssl_min_version=ssl.TLSVersion.TLSv1_2,
        max_connections=16,
        socket_connect_timeout=0.4,
        socket_timeout=0.5,
        protocol=2,
        retry=Retry(NoBackoff(), 0),
    )


async def consume(client: Redis, buckets: dict[str, tuple[int, int]]) -> int:
    args = [n for count, seconds in buckets.values() for n in (count, seconds * 1000)]
    async with asyncio.timeout(1):
        delay = await client.eval(_SCRIPT, len(buckets), *buckets, *args)
    if type(delay) is not int or not 0 <= delay <= max(s for _, s in buckets.values()):
        raise ValueError("invalid admission response")
    return delay
