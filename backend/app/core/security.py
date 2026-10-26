def validate_password_strength(password: str) -> str | None:
    """返回 None 表示通过；否则返回给用户看的原因（路由层负责转 422）。"""

    count = []
    if len(password) < 8:
        return "密码长度大于等于8"
    else:
        for char in password:
            if char.isupper() and "isupper" not in count:
                count.append("isupper")
            elif char.islower() and "islower" not in count:
                count.append("islower")
            elif char.isdigit() and "isdigit" not in count:
                count.append("isdigit")
            elif not char.isalnum() and "other" not in count:
                count.append("isother")
        if len(count) < 2:
            return "密码至少两类字符（小写/大写/数字/其它）"
        else:
            return
