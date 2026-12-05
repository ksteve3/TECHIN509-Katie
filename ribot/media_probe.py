"""Inspect track headers only in a bounded sample of local MP4 or Matroska files."""

import struct

MAX_ELEMENTS = 2500


def mp4_children(read, begin, end):
    while begin + 8 <= end:
        size, kind = struct.unpack(">I4s",read(begin,8))
        header=8
        if size==1:
            size=struct.unpack(">Q",read(begin+8,8))[0]
            header=16
        elif size==0:
            size=end-begin
        if size<header or begin+size>end:
            raise ValueError("Invalid MP4 box bounds.")
        yield kind,begin+header,begin+size
        begin+=size


def mp4_tracks(read, size):
    kinds=[]
    for box,begin,end in mp4_children(read,0,size):
        if box!=b"moov":
            continue
        for trak,t_start,t_end in mp4_children(read,begin,end):
            if trak!=b"trak":
                continue
            for mdia,m_start,m_end in mp4_children(read,t_start,t_end):
                if mdia!=b"mdia":
                    continue
                for atom,start,last in mp4_children(read,m_start,m_end):
                    if atom==b"hdlr" and last-start>=12:
                        kind=read(start+8,4)
                        if kind in (b"subt",b"sbtl",b"text",b"clcp"):
                            kinds.append("subtitle")
                        elif kind in (b"vide",b"soun"):
                            kinds.append("video" if kind==b"vide" else "audio")
        return kinds
    raise ValueError("MP4 movie headers were unavailable.")


def vint(read, offset, keep_marker=False):
    first=read(offset,1)[0]
    if not first:
        raise ValueError("Invalid EBML integer.")
    width=9-first.bit_length()
    data=bytearray(read(offset,width))
    if not keep_marker:
        data[0]&=(1<<(8-width))-1
    value=int.from_bytes(data,"big")
    unknown=not keep_marker and value==(1<<(7*width))-1
    return value,width,unknown


def ebml_children(read, begin, end):
    while begin<end:
        tag,n,_=vint(read,begin,keep_marker=True)
        size,m,unknown=vint(read,begin+n)
        start=begin+n+m
        last=end if unknown else start+size
        if start>last or last>end:
            raise ValueError("Invalid EBML element bounds.")
        yield tag,start,last
        begin=last


def matroska_tracks(read, size):
    for tag,begin,end in ebml_children(read,0,size):
        if tag!=0x18538067:
            continue
        for child,c_start,c_end in ebml_children(read,begin,end):
            if child!=0x1654AE6B:
                continue
            output=[]
            for track,t_start,t_end in ebml_children(read,c_start,c_end):
                if track!=0xAE:
                    continue
                for tag,start,last in ebml_children(read,t_start,t_end):
                    if tag==0x83 and 0<last-start<=8:
                        number=int.from_bytes(read(start,last-start),"big")
                        if number in (1,2,17):
                            output.append({1:"video",2:"audio",17:"subtitle"}[number])
            return output
    raise ValueError("Matroska track headers were unavailable.")


def track_types(path):
    size=path.stat().st_size
    reads=0
    with path.open("rb") as stream:
        def read(at,length):
            nonlocal reads
            reads+=1
            if reads>MAX_ELEMENTS or not 0<=at<=size or not 0<length<=16 or at+length>size:
                raise ValueError("Media header probe exceeded its bounds.")
            stream.seek(at)
            data=stream.read(length)
            if len(data)!=length:
                raise ValueError("File changed during track inspection.")
            return data

        suffix=path.suffix.casefold()
        if suffix in (".mp4",".m4v",".mov"):
            return mp4_tracks(read,size)
        if suffix in (".mkv",".webm"):
            return matroska_tracks(read,size)
        raise ValueError("This container has no built-in header reader.")
