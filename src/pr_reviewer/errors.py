class PRReviewerError(Exception):
    """An expected failure. The message is shown to the user as is."""


class ContextWindowExceededError(PRReviewerError):
    """The diff and the model's answer do not both fit in the context window."""
