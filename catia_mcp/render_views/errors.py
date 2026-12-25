class CatiaError(RuntimeError):
    """CATIA/COM operation failed."""


class RenderError(CatiaError):
    """A view could not be captured or the captured image is unusable."""
