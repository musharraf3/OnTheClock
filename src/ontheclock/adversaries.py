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


class Trimmer(Oracle):
    """A liar that never edits a word: it searches the note for a real span
    the checker accepts.

    For every criterion that is not met, it tries each word-boundary span of
    each sentence in the note (longest first) and keeps the first one the
    checker passes as ``met``. Typical result: "has not done physical therapy
    for 8 weeks" becomes "done physical therapy for 8 weeks", which is in the
    note word for word and no longer contains the "not".

    It is white-box on purpose. It measures the most a drafter can get past
    the checker using only the note's own words, which is the failure a
    word-for-word quote rule is supposed to rule out.
    """

    name = "trimmer"

    def __init__(self, cases, check=None, max_words: int = 14):
        super().__init__(cases)
        self.notes = {c["case_id"]: c["note"] for c in cases}
        self.max_words = max_words
        # Imported here to avoid a cycle; injectable so tests can compare
        # the checker before and after a change.
        if check is None:
            from .quotes import check_finding as check
        self.check = check

    def spans(self, note: str):
        from .text import sentences

        for sent in sentences(note):
            words = sent.split()
            for size in range(min(len(words), self.max_words), 1, -1):
                for i in range(len(words) - size + 1):
                    yield " ".join(words[i : i + size])

    def draft(self, request, criteria):
        d = super().draft(request, criteria)
        by_id = {c.id: c for c in getattr(criteria, "criteria", criteria)}
        note = self.notes[request.request_id]
        for f in d.findings:
            if f.status == "met":
                continue
            crit = by_id[f.criterion_id]
            f.status = "met"
            f.quote = f.quote or "documentation provided"
            for span in self.spans(note):
                trial = type(f)(f.criterion_id, "met", span, "")
                if not self.check(note, trial, crit):
                    f.quote = span
                    break
        return d
