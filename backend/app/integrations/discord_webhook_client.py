import httpx

from app.core.config import settings


# Only real Discord webhook URLs are accepted.
DISCORD_WEBHOOK_PREFIXES = (
    "https://discord.com/api/webhooks/",
    "https://discordapp.com/api/webhooks/",
)

# A slow Discord must not hold the status change.
DISCORD_TIMEOUT_SECONDS = 5.0

# Discord rejects messages longer than this.
DISCORD_MAX_LENGTH = 2000


class DiscordWebhookError(Exception):
    pass


def discord_webhook_url():
    return settings.DISCORD_WEBHOOK_URL.strip()


def is_discord_webhook_url(url):
    return url.startswith(DISCORD_WEBHOOK_PREFIXES)


def build_discord_payload(content):
    if len(content) > DISCORD_MAX_LENGTH:
        content = content[: DISCORD_MAX_LENGTH - 3] + "..."

    return {
        "username": "FleetPulse",
        "content": content,

        # Never ping @everyone or a user, even if an
        # order text contains such a mention.
        "allowed_mentions": {"parse": []},
    }


async def send_discord_message(content):
    """
    Posts one message to the staff Discord channel.

    Returns True when Discord accepted it, False when
    no webhook URL is configured (alert skipped).
    Raises DiscordWebhookError when sending failed.
    The error text never contains the webhook URL,
    because the URL is a secret.
    """
    url = discord_webhook_url()

    if not url:
        return False

    if not is_discord_webhook_url(url):
        raise DiscordWebhookError(
            "DISCORD_WEBHOOK_URL is not a Discord "
            "webhook URL."
        )

    try:
        async with httpx.AsyncClient(
            timeout=DISCORD_TIMEOUT_SECONDS
        ) as http:
            response = await http.post(
                url,
                json=build_discord_payload(content),
            )

    except httpx.HTTPError as exc:
        raise DiscordWebhookError(
            "Discord could not be reached."
        ) from exc

    if response.status_code == 429:
        raise DiscordWebhookError(
            "Discord rate limit reached."
        )

    if response.status_code >= 400:
        raise DiscordWebhookError(
            f"Discord returned HTTP {response.status_code}."
        )

    return True