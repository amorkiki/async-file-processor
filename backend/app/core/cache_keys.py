def _me_key(sub: str) -> str:
    return f"me:{sub}"


def ratelimit_key(tenant_id: str) -> str:
    return f"rl:{tenant_id}"
