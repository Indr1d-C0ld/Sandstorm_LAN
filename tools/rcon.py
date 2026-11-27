import socket,struct,sys,time
def pkt(i,t,body): b=struct.pack("<ii",i,t)+body.encode()+b"\0\0"; return struct.pack("<i",len(b))+b
def recv(s):
    hdr=b""
    while len(hdr)<4: hdr+=s.recv(4-len(hdr))
    n=struct.unpack("<i",hdr)[0]; d=b""
    while len(d)<n: d+=s.recv(n-len(d))
    i,t=struct.unpack_from("<ii",d); return i,t,d[8:-2].decode("utf-8","replace")
s=socket.create_connection((sys.argv[1],int(sys.argv[2])),timeout=10)
s.sendall(pkt(1,3,sys.argv[3]))
while True:
    i,t,b=recv(s)
    if t==2: break
print("auth", "ok" if i==1 else "FAIL")
for k,c in enumerate(sys.argv[4:],start=10):
    s.sendall(pkt(k,2,c)); out=""
    s.settimeout(3)
    try:
        while True:
            i,t,b=recv(s); out+=b
            if len(b)<4000: break
    except socket.timeout: pass
    print(f"### {c}\n{out}")
