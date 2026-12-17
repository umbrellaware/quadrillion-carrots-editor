"""Minimal but faithful MS-NRBF (.NET BinaryFormatter) reader/writer.
Goal: parse -> re-emit byte-identical (round-trip), then allow targeted edits.
"""
import struct

# PrimitiveTypeEnumeration -> fixed byte width (None = variable: Char/Decimal/String)
PRIM_W = {1:1,2:1,6:8,7:2,8:4,9:8,10:1,11:4,12:8,13:8,14:2,15:4,16:8}
PRIM_FMT = {1:"?",2:"B",6:"<d",7:"<h",8:"<i",9:"<q",10:"<b",11:"<f",14:"<H",15:"<I",16:"<Q"}

class R:
    """Reader cursor."""
    def __init__(self, d): self.d = d; self.p = 0
    def u8(self):  v=self.d[self.p]; self.p+=1; return v
    def i32(self): v=struct.unpack_from("<i",self.d,self.p)[0]; self.p+=4; return v
    def raw(self,n): v=bytes(self.d[self.p:self.p+n]); self.p+=n; return v
    def lps(self):
        n=0; sh=0
        while True:
            b=self.d[self.p]; self.p+=1; n|=(b&0x7f)<<sh
            if not (b&0x80): break
            sh+=7
        s=self.d[self.p:self.p+n]; self.p+=n
        return s.decode("utf-8")

class W:
    def __init__(self): self.b=bytearray()
    def u8(self,v): self.b.append(v & 0xff)
    def i32(self,v): self.b += struct.pack("<i", v)
    def raw(self,by): self.b += by
    def lps(self,s):
        by=s.encode("utf-8"); n=len(by)
        while True:
            x=n & 0x7f; n>>=7
            if n: self.b.append(x|0x80)
            else: self.b.append(x); break
        self.b += by

def read_prim(r, pt):
    if pt in PRIM_W: return ("prim", pt, r.raw(PRIM_W[pt]))
    if pt == 18 or pt == 5:  # String / Decimal: LPS
        return ("primstr", pt, r.lps())
    if pt == 3:              # Char: 1 UTF-8 codepoint
        b0=r.d[r.p]
        n = 1 if b0<0x80 else 2 if b0<0xE0 else 3 if b0<0xF0 else 4
        return ("prim", pt, r.raw(n))
    raise ValueError(f"prim type {pt}")

def write_prim(w, val):
    kind, pt, data = val
    if kind == "primstr": w.lps(data)
    else: w.raw(data)

class NRBF:
    def __init__(self):
        self.header=None; self.records=[]; self.classes={}  # objId -> type info

    # ---- member type info (shared by class record kinds) ----
    def _read_mti(self, r, n):
        enums=[r.u8() for _ in range(n)]
        addl=[]
        for e in enums:
            if e in (0,7): addl.append(r.u8())
            elif e==3: addl.append(r.lps())
            elif e==4: addl.append((r.lps(), r.i32()))
            else: addl.append(None)
        return enums, addl

    def _write_mti(self, w, enums, addl):
        for e in enums: w.u8(e)
        for e,a in zip(enums,addl):
            if e in (0,7): w.u8(a)
            elif e==3: w.lps(a)
            elif e==4: w.lps(a[0]); w.i32(a[1])

    def _read_values(self, r, enums, addl):
        vals=[]
        for e,a in zip(enums,addl):
            if e==0: vals.append(read_prim(r, a))
            else:    vals.append(self.read_record(r, value=True))
        return vals

    def _write_values(self, w, enums, vals):
        for e,v in zip(enums,vals):
            if e==0: write_prim(w, v)
            else:    self.write_record(w, v)

    # ---- top-level parse ----
    def parse(self, data):
        r=R(data)
        assert r.u8()==0, "expected SerializationHeader"
        self.header=dict(root=r.i32(), hdr=r.i32(), maj=r.i32(), minr=r.i32())
        while True:
            rec=self.read_record(r, value=False)
            self.records.append(rec)
            if rec["t"]==11: break   # MessageEnd
        self.trailing = bytes(r.d[r.p:])   # should be empty
        return self

    def read_record(self, r, value):
        t=r.u8()
        if t==5:   # ClassWithMembersAndTypes
            oid=r.i32(); name=r.lps(); mc=r.i32()
            mnames=[r.lps() for _ in range(mc)]
            enums,addl=self._read_mti(r,mc); lib=r.i32()
            self.classes[oid]=dict(mc=mc,mnames=mnames,enums=enums,addl=addl)
            vals=self._read_values(r,enums,addl)
            return dict(t=5,oid=oid,name=name,mc=mc,mnames=mnames,enums=enums,addl=addl,lib=lib,vals=vals)
        if t==4:   # SystemClassWithMembersAndTypes
            oid=r.i32(); name=r.lps(); mc=r.i32()
            mnames=[r.lps() for _ in range(mc)]
            enums,addl=self._read_mti(r,mc)
            self.classes[oid]=dict(mc=mc,mnames=mnames,enums=enums,addl=addl)
            vals=self._read_values(r,enums,addl)
            return dict(t=4,oid=oid,name=name,mc=mc,mnames=mnames,enums=enums,addl=addl,vals=vals)
        if t==1:   # ClassWithId (reuse metadata)
            oid=r.i32(); mid=r.i32(); cls=self.classes[mid]
            vals=self._read_values(r,cls["enums"],cls["addl"])
            return dict(t=1,oid=oid,mid=mid,vals=vals)
        if t==6:   # BinaryObjectString
            return dict(t=6,oid=r.i32(),s=r.lps())
        if t==7:   # BinaryArray
            oid=r.i32(); at=r.u8(); rank=r.i32()
            lengths=[r.i32() for _ in range(rank)]
            lower=[r.i32() for _ in range(rank)] if at in (3,4,5) else None
            te=r.u8()
            if te in (0,7): ta=r.u8()
            elif te==3: ta=r.lps()
            elif te==4: ta=(r.lps(),r.i32())
            else: ta=None
            total=1
            for L in lengths: total*=L
            elems=self._read_array_elems(r, total, te, ta)
            return dict(t=7,oid=oid,at=at,rank=rank,lengths=lengths,lower=lower,te=te,ta=ta,elems=elems)
        if t==8:   # MemberPrimitiveTyped
            pt=r.u8(); return dict(t=8,pt=pt,val=read_prim(r,pt))
        if t==9:   return dict(t=9,ref=r.i32())    # MemberReference
        if t==10:  return dict(t=10)               # ObjectNull
        if t==11:  return dict(t=11)               # MessageEnd
        if t==12:  return dict(t=12,lib=r.i32(),name=r.lps())  # BinaryLibrary
        if t==13:  return dict(t=13,cnt=r.u8())    # ObjectNullMultiple256
        if t==14:  return dict(t=14,cnt=r.i32())   # ObjectNullMultiple
        if t==15:  # ArraySinglePrimitive
            oid=r.i32(); L=r.i32(); pt=r.u8()
            return dict(t=15,oid=oid,L=L,pt=pt,items=[read_prim(r,pt) for _ in range(L)])
        if t==16:  # ArraySingleObject
            oid=r.i32(); L=r.i32()
            return dict(t=16,oid=oid,L=L,items=self._read_array_elems(r,L,2,None))
        if t==17:  # ArraySingleString
            oid=r.i32(); L=r.i32()
            return dict(t=17,oid=oid,L=L,items=self._read_array_elems(r,L,1,None))
        raise ValueError(f"unknown record 0x{t:02x} at {r.p-1}")

    def _read_array_elems(self, r, total, te, ta):
        items=[]; i=0
        while i<total:
            if te==0:   # primitive array
                items.append(read_prim(r, ta)); i+=1; continue
            rec=self.read_record(r, value=True)
            items.append(rec)
            if rec["t"]==13: i+=rec["cnt"]
            elif rec["t"]==14: i+=rec["cnt"]
            else: i+=1
        return items

    # ---- emit ----
    def write(self):
        w=W(); w.u8(0)
        w.i32(self.header["root"]); w.i32(self.header["hdr"])
        w.i32(self.header["maj"]); w.i32(self.header["minr"])
        for rec in self.records: self.write_record(w, rec)
        w.raw(self.trailing)
        return bytes(w.b)

    def write_record(self, w, rec):
        t=rec["t"]; w.u8(t)
        if t==5:
            w.i32(rec["oid"]); w.lps(rec["name"]); w.i32(rec["mc"])
            for m in rec["mnames"]: w.lps(m)
            self._write_mti(w,rec["enums"],rec["addl"]); w.i32(rec["lib"])
            self._write_values(w,rec["enums"],rec["vals"])
        elif t==4:
            w.i32(rec["oid"]); w.lps(rec["name"]); w.i32(rec["mc"])
            for m in rec["mnames"]: w.lps(m)
            self._write_mti(w,rec["enums"],rec["addl"])
            self._write_values(w,rec["enums"],rec["vals"])
        elif t==1:
            w.i32(rec["oid"]); w.i32(rec["mid"])
            self._write_values(w, self.classes[rec["mid"]]["enums"], rec["vals"])
        elif t==6: w.i32(rec["oid"]); w.lps(rec["s"])
        elif t==7:
            w.i32(rec["oid"]); w.u8(rec["at"]); w.i32(rec["rank"])
            for L in rec["lengths"]: w.i32(L)
            if rec["lower"] is not None:
                for L in rec["lower"]: w.i32(L)
            te=rec["te"]; w.u8(te)
            if te in (0,7): w.u8(rec["ta"])
            elif te==3: w.lps(rec["ta"])
            elif te==4: w.lps(rec["ta"][0]); w.i32(rec["ta"][1])
            self._write_array_elems(w, rec["elems"], te)
        elif t==8: w.u8(rec["pt"]); write_prim(w, rec["val"])
        elif t==9: w.i32(rec["ref"])
        elif t==10: pass
        elif t==11: pass
        elif t==12: w.i32(rec["lib"]); w.lps(rec["name"])
        elif t==13: w.u8(rec["cnt"])
        elif t==14: w.i32(rec["cnt"])
        elif t==15:
            w.i32(rec["oid"]); w.i32(rec["L"]); w.u8(rec["pt"])
            for it in rec["items"]: write_prim(w, it)
        elif t==16:
            w.i32(rec["oid"]); w.i32(rec["L"]); self._write_array_elems(w,rec["items"],2)
        elif t==17:
            w.i32(rec["oid"]); w.i32(rec["L"]); self._write_array_elems(w,rec["items"],1)
        else: raise ValueError(f"emit unknown {t}")

    def _write_array_elems(self, w, items, te):
        for it in items:
            if te==0: write_prim(w, it)
            else: self.write_record(w, it)


if __name__ == "__main__":
    import sys
    data=open(sys.argv[1],"rb").read()
    n=NRBF().parse(data)
    out=n.write()
    print(f"parsed {len(n.records)} records; round-trip "
          f"{'OK (identical)' if out==data else f'MISMATCH len {len(out)} vs {len(data)}'}")
    if out!=data:
        for i in range(min(len(out),len(data))):
            if out[i]!=data[i]:
                print(f"first diff at byte {i}: got {out[i]:02x} want {data[i]:02x}"); break
