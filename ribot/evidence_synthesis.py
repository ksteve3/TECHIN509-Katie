"""Arrange attributable, whole evidence passages under model guidance."""


def compose_evidence(question, evidence, model):
    """Permit ordering only. Clauses, conditions, and citations stay attached."""
    passages, citations = {}, {}
    remaining = 2350
    for hit in evidence[:4]:
        if hit.get("chunk_id") and hit.get("source_filename"):
            body = hit.get("text", "").partition("\n\n")[2] or hit.get("text", "")
            citation = f'[source: {hit["source_filename"]} | {hit["chunk_id"]}]'
        elif hit.get("uuid") and hit.get("article"):
            body = hit.get("passage", "")
            citation = f'[{hit["archive"]} · {hit["article"]}]'
        else:
            continue
        if not body or len(body) > remaining or citation in citations.values():
            continue
        key = f"E{len(passages)+1}"
        passages[key] = body
        citations[key] = citation
        remaining -= len(body)
    if len(passages) < 2:
        return None
    try:
        order = model.order_evidence(question[:260], passages)
    except RuntimeError:
        return None
    # Keep every verified passage to avoid dropping a safety condition or contradictory evidence.
    if (type(order) is not list or any(type(key) is not str for key in order)
            or len(order) != len(passages) or set(order) != set(passages)):
        return None
    if len(passages) != len(evidence):
        return None
    return "\n\n".join(f"{passages[key]}\n{citations[key]}" for key in order)
