"""Conservative context resolution over the most recent successful turn only."""

import re

POSITION = {"first":1,"second":2,"third":3,"fourth":4,"fifth":5}
REFER_TO_RESULT = re.compile(
    r"(?:(?:reopen|open|show|play) (?:me )?(?:the )?(?:(?:video|result) )?"
    r"(first|second|third|fourth|fifth|\d{1,2})(?: (?:one|video|result))?|(?:show|reopen|play) (?:it|that video))[.?!]?",
    re.I)
QUALIFIER = re.compile(r"(?:and|what about|how about) ((?:in|near|above|below|at|during|without|with|if) .{1,90})",
                       re.I)


def previous_video(question,last):
    match=REFER_TO_RESULT.fullmatch(question.strip())
    if not match:
        return None
    hits=last.get("details",{}).get("catalog_records",[])
    label=(match[1] or "").casefold()
    position=int(label) if label.isdigit() else POSITION.get(label,1 if len(hits)==1 else 0)
    if not 1<=position<=len(hits):
        return None
    return hits[position-1]


def rewrite_qualifier(question,last):
    match=QUALIFIER.fullmatch(question.strip().rstrip("?.!"))
    prior=last.get("question","")
    if not match or len(prior)>300 or prior.count("?")>1 or not last.get("details",{}).get("evidence"):
        return question
    return f'{prior.strip().rstrip("?.!")} {match[1]}?'


def validated_model_rewrite(proposed, original, previous):
    """Keep a model rewrite only when it retains the new qualifier and a prior topic word."""
    if (not isinstance(proposed,str) or not 1<=len(proposed)<=240 or proposed.count("?")>1
            or "\n" in proposed):
        return None
    tokens=lambda value:set(re.findall(r"[A-Za-z0-9]{3,}",value.casefold()))
    stop={"what","about","how","does","where","should","could","would","the","and","within",
          "with","when","was","that","for","without","please"}
    new=tokens(original)-stop
    prior=tokens(previous)-stop-new
    words=tokens(proposed)
    return proposed if new and new<=words and words&prior else None
