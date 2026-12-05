"""Attach bounded original source illustrations and tables to a research turn."""

import hashlib
import json
import re
import time
from contextlib import suppress

from .offline_images import cache_bytes, remember_original
from .private_paths import private_path
from .query_interpretation import terms
from .source_figures import MAX_REFERENCES, MAX_RESOURCES, references

MISLEADING_CAPTIONS = ("Optimum orientation of solar energy harvesters",)


def caption_allowed(caption, question, subject, exclusions=None):
    exclusions={" ".join(item.casefold().split()) for item in (MISLEADING_CAPTIONS if exclusions is None else exclusions)}
    if " ".join(caption.casefold().split()) in exclusions:
        return False
    caption_terms=terms(caption)
    subject_terms=terms(subject)
    focus=terms(question)-subject_terms
    match=caption_terms & focus
    return bool(match if focus else caption_terms & subject_terms)


def attach_illustration(details, archives, profile):
    for hit in [h for h in details.get("evidence",[]) if h.get("uuid")][:2]:
        with suppress(OSError, ValueError, KeyError):
            if details.get("visual_query"):
                path = private_path(profile,"visual-exclusions.json")
                exclusions = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
                result = archives.visual(hit,caption_filter=lambda caption:caption_allowed(
                    caption,details["visual_query"],details.get("research_topic",""),exclusions))
            else:
                result = archives.visual(hit)
            if not result:
                continue
            png = result.get("png")
            if not isinstance(png, bytes) or not png.startswith(b"\x89PNG\r\n\x1a\n") or len(png)>1_500_000:
                continue
            digest = hashlib.sha256(png).hexdigest()
            path = private_path(profile,"research-visuals",digest+".png")
            cache_bytes(path,png)
            return remember_original(profile,result) | {"id":digest,"source":f'{hit["archive"]} · {hit["article"]}',
                    "caption":str(result.get("caption", ""))[:500],"credit":str(result.get("credit", ""))[:200],
                    "license":str(result.get("license", ""))[:200]}
    return None


def local_illustration(profile, identity):
    if not isinstance(identity,str) or not re.fullmatch(r"[0-9a-f]{64}",identity):
        return None
    path = private_path(profile,"research-visuals",identity+".png")
    return path if path.is_file() else None


def attach_source_figures(details,archives,profile):
    """Resolve exact labels from evidence, grouping requests by article and preserving misses."""
    groups={}
    missing=[]
    for hit in details.get("evidence",[]):
        source=f'{hit["archive"]} · {hit["article"]}' if hit.get("uuid") else hit.get("source_filename","Curated reference")
        for key,label in references(hit.get("passage") or hit.get("text", "")):
            if not hit.get("uuid") or not hit.get("path"):
                missing.append(f"{label} · {source}")
                continue
            group=(hit["uuid"],hit["path"])
            article, requests=groups.setdefault(group,(hit,{}))
            previous=requests.get(key)
            if previous is None or (not previous[2] and hit.get("section")):
                requests[key]=(key,label,hit.get("section", ""))
    images={}
    deadline=time.monotonic()+12
    tries=0
    for index,(hit,requests) in enumerate(groups.values()):
        source=f'{hit["archive"]} · {hit["article"]}'
        selected=list(requests.values())[:max(0,MAX_REFERENCES-tries)] if index<3 else []
        tries+=len(selected)
        found=archives.referenced_figures(hit,selected,deadline) if selected and hasattr(archives,"referenced_figures") else {}
        for key,label,_ in requests.values():
            displayed=False
            for item in found.get(key,[]):
                png=item.get("png")
                rows=item.get("rows")
                if png:
                    identity=hashlib.sha256(png).hexdigest()
                elif rows:
                    identity=hashlib.sha256(json.dumps(rows,ensure_ascii=False).encode()).hexdigest()
                else:
                    continue
                attribution=dict(label=item["label"],source=source,caption=item["caption"][:600],
                                 credit=item.get("credit","")[:300],license=item.get("license","")[:200])
                mention=[label,source]
                if identity in images:
                    if attribution not in images[identity]["attributions"]:
                        images[identity]["attributions"].append(attribution)
                    if mention not in images[identity]["mentions"]:
                        images[identity]["mentions"].append(mention)
                    displayed=True
                    continue
                if len(images)>=MAX_RESOURCES or (rows and sum(bool(v.get("rows")) for v in images.values())>=2):
                    continue
                if png:
                    original = {}
                    with suppress(OSError,ValueError):
                        path=private_path(profile,"research-visuals",identity+".png")
                        cache_bytes(path,png)
                        original = remember_original(profile,item)
                    if not local_illustration(profile,identity):
                        continue
                else:
                    original = {}
                images[identity]=original | dict(id=identity if png else None,rows=rows,attributions=[attribution],
                                      mentions=[mention])
                displayed=True
            if not displayed:
                missing.append(f"{label} · {source}")
    return list(images.values()),list(dict.fromkeys(missing))[:MAX_REFERENCES]


def place_source_figures(answer, details):
    """Place a resource once after its first verifiable mention in the displayed answer."""
    originals=details.get("source_figures", [])
    missing=details.get("unavailable_figures", [])
    if not originals and not missing:
        return [(answer, [], [])]
    blocks=answer.split("\n\n")
    labels=[{key for key,_ in references(block)} for block in blocks]
    citation_sources=details.get("citation_sources",{})
    mentions=[original.get("mentions") or [(item["label"],item["source"])
              for item in original["attributions"]] for original in originals]
    missing_mentions=[tuple(item.split(" · ",1)) for item in missing]
    sources={}
    for label,source in [pair for group in mentions for pair in group]+missing_mentions:
        for key,_ in references(label):
            sources.setdefault(key,set()).add(source)

    def first(label,source):
        supported = [index for index,block in enumerate(blocks) if not block.startswith("Sources\n") and any(
            source.casefold() in citation_sources.get(key,"").casefold()
            for key in re.findall(r"\[(\d+)\]",block))]
        for key,_ in references(label):
            candidates=[index for index,keys in enumerate(labels) if key in keys]
            cited=[index for index in candidates if index in supported or source.casefold() in blocks[index].casefold()]
            if cited:
                return cited[0]
            unscoped=[index for index in candidates if not any(
                other.casefold() in blocks[index].casefold() for other in sources[key]-{source})]
            if len(sources[key])==1 and unscoped:
                return unscoped[0]
        return supported[0] if supported else len(blocks)

    arranged=[(block,[],[]) for block in blocks]+[("",[],[])]
    anchors=[min(first(*pair) for pair in group) for group in mentions]
    families={}
    for index,original in enumerate(originals):
        for item in original["attributions"]:
            for key,_ in references(item["label"]):
                families.setdefault((item["source"],key[:2]), []).append(index)
    for family in families.values():
        visible=[index for index in family if anchors[index]<len(blocks)]
        if len(set(visible))>1:
            start=min(anchors[index] for index in visible)
            for index in visible:
                anchors[index]=start
    for original,anchor in zip(originals,anchors):
        arranged[anchor][1].append(original)
    for item,pair in zip(missing,missing_mentions):
        arranged[first(*pair) if len(pair)==2 else -1][2].append(item)
    return [entry for entry in arranged if any(entry)]
