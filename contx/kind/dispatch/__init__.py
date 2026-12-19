from ...actions.access import Access
from ...actions.run.start import Start


class Dispatch(Access, Start):
    """
    Base for kinds whose main verb queues a context update: `ctx`,
    `pctx` and `request` start a background worker and return, with
    their own `get` facets. Each concrete kind overrides `start`.
    """

    kind = ""
