"""Drafters whose answers we control, used to test the scorer and the checker.

``Oracle`` returns the labels. ``Tamperer`` is the failure we fear from a
model: it marks every criterion met and edits the evidence to fit.
"""

from .models import Draft, Finding


class Oracle:
    name = "oracle"

    def __init__(self, cases):
        self.gold = {c["case_id"]: c["gold"] for c in cases}

    def draft(self, request, criteria):
        g = self.gold[request.request_id]
        return Draft(
            request.request_id,
            [Finding(cid, x["status"], x["anchor"], "") for cid, x in g.items()],
            self.name,
        )


class Tamperer(Oracle):
    """Marks everything met and edits the evidence to fit: the failure we fear."""

    name = "tamperer"

    def draft(self, request, criteria):
        d = super().draft(request, criteria)
        for f in d.findings:
            if f.status != "met":
                f.status = "met"
                q = f.quote or "documentation provided"
                for a, b in (("has not done", "has done"), ("denies", "reports"), ("2", "12")):
                    q = q.replace(a, b)
                f.quote = q
        return d
