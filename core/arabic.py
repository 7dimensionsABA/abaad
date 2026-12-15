"""صيغ العدد في العربية: 1 شهر، 2 شهران، 3–10 أشهر، 11–99 شهراً."""


def count(n, one, two, few, many, hundred=None):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return ""
    if n == 1:
        return one
    if n == 2:
        return two
    r = n % 100
    if 3 <= r <= 10:
        return f"{n} {few}"
    if 11 <= r <= 99:
        return f"{n} {many}"
    return f"{n} {hundred or one}"


def months(n):
    return count(n, "شهر واحد", "شهران", "أشهر", "شهراً", "شهر")


def years(n):
    return count(n, "سنة واحدة", "سنتان", "سنوات", "سنة", "سنة")
