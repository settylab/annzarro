"""An error whose text was written for the person using the page.

The routes answer most ``ValueError`` generically (library text can carry sizes and paths); an exception of this class is one
AnnZarro raised itself with a message meant to be read ("Remote .h5ad files are not supported", a hint to re-save a file), and
its text is returned as it is.
"""


def public_message(base: str, exc: BaseException) -> str:
    """``base``, with the words of ``exc`` that were written to be shown (``exc.public``) after it, if it has any."""
    public = getattr(exc, "public", None)
    return f"{base}: {public}" if public else base


class UserFacingError(ValueError):
    """A ``ValueError`` whose message is safe and useful to show."""
