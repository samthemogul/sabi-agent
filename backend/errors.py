"""Shared error type for tools (kept separate so tool modules can import it without cycles)."""


class ToolError(Exception):
    """A failure reported back to the agent verbatim.

    `needs` (optional) names an action the app can offer to fix it, e.g. "google" → show a
    "Connect Google" button on the tool card.
    """

    def __init__(self, message: str, needs: str | None = None):
        super().__init__(message)
        self.needs = needs
