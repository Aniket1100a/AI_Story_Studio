from ui.common import coming_soon


def render_manager() -> None:
    coming_soon("Publishing Manager", 4, [
        "YouTube Data API v3 upload with OAuth",
        "Facebook Page videos/Reels via Meta Graph API",
        "Instagram Reels for professional accounts",
        "Publishing is only reported successful after the platform confirms it",
    ])


def render_scheduled() -> None:
    coming_soon("Scheduled Posts", 5, [
        "Date/time scheduling in Asia/Kolkata, queue management, retries",
        "Manual or automatic approval before anything is published",
    ])
