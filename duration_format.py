def format_duration(seconds):
    milliseconds = max(0, round(seconds * 1000))
    if milliseconds < 1000:
        return f"{milliseconds}ms"
    if milliseconds < 60000:
        return f"{milliseconds / 1000:.3f}s"
    minutes, remainder = divmod(milliseconds, 60000)
    hours, minutes = divmod(minutes, 60)
    secs = remainder / 1000
    return (f"{hours}h " if hours else "") + f"{minutes}m {secs:06.3f}s"
