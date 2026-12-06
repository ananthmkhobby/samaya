"""Connectivity check for the configured Ask Samaya provider. Sends ONE synthetic message (no employee data)."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.assistant.providers import ProviderError, get_provider


class Command(BaseCommand):
    help = "Send one synthetic message to the configured AI provider and report the result."

    def handle(self, *a, **kw):
        if settings.AI_PROVIDER != "anthropic":
            self.stdout.write(f"AI_PROVIDER={settings.AI_PROVIDER!r}: using the built-in mock; nothing to check. Set AI_PROVIDER=anthropic and AI_API_KEY to enable the hosted model.")
            return
        try:
            r = get_provider().complete("Reply with the single word: ok", [{"role": "user", "content": "ping"}], [])
        except ProviderError as e:
            raise CommandError(f"hosted provider check FAILED: {type(e).__name__}: {e}") from e
        self.stdout.write(f"hosted provider OK: model={settings.AI_MODEL} reply={r.text.strip()[:40]!r} tokens in/out={r.input_tokens}/{r.output_tokens}")
