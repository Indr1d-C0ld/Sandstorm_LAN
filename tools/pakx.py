#!/usr/bin/env python3
"""Minimal UE4 pak v9 reader: list / extract (zlib or uncompressed) entries matching a regex."""
import struct, sys, re, zlib, os, glob
def rs(b,p):
    n=struct.unpack_from("<i",b,p)[0];p+=4
    if n<0: s=b[p:p-2*n].decode("utf-16le")[:-1];p+=-2*n
    else: s=b[p:p+n].decode("latin1")[:-1];p+=n
    return s,p
def entries(path):
    h=open(path,"rb");h.seek(0,2);n=h.tell();h.seek(n-221);t=h.read(221)
    i=t.find(struct.pack("<I",0x5A6F12E1));off,isz=struct.unpack_from("<qq",t,i+8)
    methods=[t[i+44+32*k:i+44+32*(k+1)].split(b"\0")[0].decode() for k in range(5)]
    h.seek(off);b=h.read(isz);mp,p=rs(b,0);cnt=struct.unpack_from("<i",b,p)[0];p+=4
    for _ in range(cnt):
        nm,p=rs(b,p);eo,cs,us=struct.unpack_from("<qqq",b,p);p+=24
        cm=struct.unpack_from("<i",b,p)[0];p+=4+20;blocks=[]
        if cm:
            nb=struct.unpack_from("<i",b,p)[0];p+=4
            blocks=[struct.unpack_from("<qq",b,p+16*k) for k in range(nb)];p+=16*nb
        enc=b[p];p+=1;bs=struct.unpack_from("<i",b,p)[0];p+=4
        yield h,mp+nm,eo,cs,us,(methods[cm-1] if cm else ""),blocks,enc
def main():
    paks,pat,dest=sys.argv[1],re.compile(sys.argv[2],re.I),(sys.argv[3] if len(sys.argv)>3 else None)
    for pk in sorted(glob.glob(os.path.join(paks,"*.pak"))):
        for h,nm,eo,cs,us,m,blocks,enc in entries(pk):
            if not pat.search(nm): continue
            if not dest: print(os.path.basename(pk),m or "-",us,nm); continue
            if enc: print("encrypted",nm); continue
            if m and m.lower()!="zlib": print("skip",m,nm); continue
            data=b""
            if not m:
                h.seek(eo);hdr=h.read(64)  # header size varies; data follows header: re-read entry header
                # uncompressed header: off,size,usize,cm,hash,enc,bs = 8*3+4+20+1+4=53
                h.seek(eo+53);data=h.read(us)
            else:
                for s,e in blocks:
                    h.seek(eo+s);data+=zlib.decompress(h.read(e-s))
            out=os.path.join(dest,nm.replace("../",""));os.makedirs(os.path.dirname(out),exist_ok=True)
            open(out,"wb").write(data);print("ok",len(data),nm)
main()
