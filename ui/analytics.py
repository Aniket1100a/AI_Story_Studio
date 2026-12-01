from ui.common import coming_soon


def render() -> None:
    coming_soon("Analytics", 5, [
        "Views, likes, comments and watch time pulled from the official platform APIs",
        "Comparisons by platform, language, category, duration and posting time",
        "Metrics a platform does not provide will be shown as unavailable, never estimated",
    ])
