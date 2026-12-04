"""Rebuild the three native .eprj3 fixtures. Python 3.8+, standard library only.

TMP102AIDRLR pinout and SOT563 pads: TI SBOS397I, table 4-1 and DRL0006A.
https://www.ti.com/lit/ds/symlink/tmp102.pdf
"""
import json
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "examples" / "boards"
STAMP = 1796306293375  # Stable fixture metadata for byte-for-byte regeneration.
VERSION = dict(version=str(STAMP), updateTime=STAMP)
INK, TEAL, RUST = "#183756", "#08746E", "#AC4821"


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def parts(board):
    suffix = "" if board == "H" else "_" + board
    v, g, d, c = "3V3", "GND", "SDA" + suffix, "SCL" + suffix
    r = "2.2k" if board == "H" else "3.3k"
    design = {"J1": ("HDR4", "HDR4", [v, g, d, c]),
              "R1": ("R0805", r, [v, d]), "R2": ("R0805", r, [v, c])}
    if board == "H":
        design.update(J2=design["J1"], J3=design["J1"])
    else:
        design.update(U1=("SOT563", "TMP102AIDRLR", [c,g,"ALERT","ADD0",v,d]),
                      JP1=("HDR3", "HDR3", [g,"ADD0",v]), C1=("C0805","100nF",[v,g]),
                      R3=("R0805","10k",[v,"ALERT"]))
    return design


class Project:
    def __init__(self, board, challenge=False):
        self.board = board
        self.parts = parts(board)
        self.rows = []
        self.challenge = challenge
        self.reverse = challenge and board=="B"
        self.names = {}
        if challenge and board!="H":
            self.names = dict(R1="R17",R2="R31") if board=="A" else dict(R1="R31",R2="R17")
            aliases = {"SDA_"+board:"P_"+board,"SCL_"+board:"Q_"+board}
            for ref,(fp,val,nets) in self.parts.items():
                if self.names.get(ref)=="R31":
                    val = "4.7k" if board=="A" else "5.6k"
                self.parts[ref] = fp,val,[aliases.get(n,n) for n in nets]

    def uid(self, key):
        if self.challenge:
            key = 'challenge/'+key
        return sha256(f"BoardWeaver/{self.board}/{key}".encode()).hexdigest()[:16]

    def row(self, kind, rid=None, **fields):
        number = len(self.rows) + 1
        tag = dict(type=kind, ticket=number)
        if kind != "DOCHEAD":
            tag["id"] = rid or self.uid("row" + str(number))
        if "layerId" in fields:
            fields.update(groupId="", locked=False, zIndex=number, partitionId=None)
        elif kind in ("POLY","PIN","ATTR","TEXT","WIRE","COMPONENT"):
            fields.update(locked=False, zIndex=number, yAxisDirection="up")
        elif kind == "LINE":
            fields["yAxisDirection"] = "up"
        self.rows.append(dump(tag) + "||" + dump(fields) + "|\n")
        return tag.get("id")

    def head(self, kind, key, title, **meta):
        self.row("DOCHEAD", docType=kind, uuid=self.uid(key), client=self.uid("client"),
                 editVersion="4.1.117", **VERSION)
        self.row("META", "META", title=title, source="", **meta)
        if kind in ("SCH_PAGE", "SYMBOL"):
            self.row("CANVAS", "CANVAS", originX=0, originY=0, yAxisDirection="up")
        if kind in ("FOOTPRINT", "PCB"):
            self.row("CANVAS","CANVAS",originX=0,originY=0,unit="mil",gridXSize=5,gridYSize=5,
                     snapXSize=5,snapYSize=5,gridType="NONE",multiGridType="NONE",
                     highlightValue=0.5,layerBrightness="NORMAL")

    def write(self, name):
        path = ROOT / self.board / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes("".join(self.rows).encode())
        self.rows.clear()

    def index(self):
        u = self.uid
        def entry(key, **fields):
            return {u(key):dict(uuid=u(key), source="", **fields, **VERSION)}
        profile = dict(boards=entry("board",title=self.board,zIndex=1),
            schematics=entry("sch",name="Schematic1",board=u("board")),
            sheets=entry("sheet",title="P1",schematic_uuid=u("sch"),zIndex=1),
            pcbs=entry("pcb",title="PCB1",board=u("board"),parent_uuid=""),
            panels={},blockSymbols={},simSchematics={},simulations={})
        obj = dict(name=self.board,format="folder",archive=False,ticket=1,g_ticket=1,
                   boards=[],pcb_count=1,default_sheet=u("sheet"),profile=profile,
                   config=dict(defaultSheet=u("sheet")),content="BoardWeaver  /  " + self.board)
        self.rows.append(json.dumps(obj, indent=2) + "\n")
        self.write(self.board + ".eprj3")


def schematic(p):
    host = p.board == "H"
    u, row = p.uid, p.row
    left = "J3" if host else "J1"
    middle = "J1" if host else "U1"
    right = "J2" if host else "JP1"
    loc = {left:(65,165), middle:(495,165), right:(770,165), "R1":(230,225),
           "R2":(310,225), "C1":(385,225), "R3":(655,225)}
    def style(color):
        return dict(strokeColor=color,strokeStyle="SOLID",strokeWidth=1,fillColor=None,fillStyle="NONE")
    def lettering(x=None,y=None,size=11,align="LEFT_MIDDLE",color=INK,bold=False):
        return dict(x=x,y=y,fontSize=size,align=align,color=color,fontWeight=bold,
                    strikeout=False,underline=False,italic=False,rotation=0,fontFamily="default",fillColor=None)
    def attr(parent,key,value,*pos,part=""):
        row("ATTR",partId=part,parentId=parent,key=key,value=value,
            keyVisible=False,valueVisible=bool(pos),**lettering(*pos))
    def poly(*points, part="A", color=INK):
        row("POLY",partId=part,closed=False,points=[dict(x=x,y=y) for x,y in points],**style(color))
    anchors = {}
    for ref,(fp,value,nets) in p.parts.items():
        attrs = {"Symbol":u("sym"+ref),"Footprint":u("fp"+fp),"Value":value,
                 "Add into BOM":"yes","Convert to PCB":"yes"}
        p.head("DEVICE","dev"+ref,fp,attributes=attrs,tags=[],images=[])
        p.head("SYMBOL","sym"+ref,ref+"_"+fp,description="",docType=2,tags=[])
        row("PART","A",title="A")
        cx,cy = loc[ref]
        def pin(n,x,y,deg,length,label=""):
            pid = row("PIN","p"+str(n),partId="A",display=True,x=x,y=y,rotation=deg,
                      length=length,color=INK,pinShape="NONE")
            sign = 1 if deg==0 else -1
            num = (x+sign*length/2,y+8,9,"CENTER_MIDDLE",RUST)
            pos = (x+sign*(length+5),y,11,"LEFT_MIDDLE" if sign==1 else "RIGHT_MIDDLE")
            attr(pid,"Pin Number",str(n),*(num if label else ()),part="A")
            attr(pid,"Pin Name",label or str(n),*(pos if label else ()),part="A")
            typ = ["IN","Ground","Open Collector","IN","Power","I/O"][n-1] if ref=="U1" else "Passive"
            attr(pid,"Pin Type",typ,part="A")
        if ref[0] in "RC":
            if ref[0]=="R":
                poly((-5,-12),(-5,12),(5,12),(5,-12),(-5,-12))
            else:
                for y in (-3,3):
                    poly((-10,y),(10,y))
            for n,y,angle in [(1,25,270),(2,-25,90)]:
                pin(n,0,y,angle,13 if ref[0]=="R" else 22)
            anchors[ref]=(cx+15,cy-8,"LEFT_MIDDLE")
            continue
        w = 50 if ref=="U1" else 35
        poly((-w,-115),(-w,115),(w,115),(w,-115),(-w,-115))
        anchors[ref]=(cx,cy+129,"CENTER_MIDDLE")
        if ref=="U1":
            pins = [(5,95,"V+"),(6,25,"SDA"),(1,-35,"SCL"),(2,-95,"GND")]
            pin(3,70,25,180,20,"ALERT")
            pin(4,70,-35,180,20,"ADD0")
        elif ref=="JP1":
            pins = [(3,95,"3V3"),(2,-35,"ADD0"),(1,-95,"GND")]
        else:
            pins = [(1,95,"3V3"),(3,25,"SDA"),(4,-35,"SCL"),(2,-95,"GND")]
        for n,y,name in pins:
            if p.reverse and ref=="J1":
                n = 5-n
            pin(n,w+20 if ref==left else -w-20,y,180 if ref==left else 0,20,name)

    p.head("SCH_PAGE","sheet","P1",schematic=u("sch"),zIndex=1)
    for ref,(fp,value,nets) in p.parts.items():
        keys = {"Device":("dev"+ref,fp),"Symbol":("sym"+ref,ref+"_"+fp),"Footprint":("fp"+fp,fp)}
        attrs = {"Unique ID":u("comp"+ref)}
        for k,(key,title) in keys.items():
            attrs[k+"Name"]=dump(dict(uuid=u(key),source="",name=title))
        x,y = loc[ref]
        cid = row("COMPONENT","cmp_"+ref,x=x,y=y,partId="A",rotation=0,isMirror=False,attrs=attrs)
        for k,(key,_) in keys.items():
            attr(cid,k,u(key))
        attr(cid,"Unique ID",attrs["Unique ID"])
        attr(cid,"Name",fp)
        x,y,align = anchors[ref]
        attr(cid,"Designator",p.names.get(ref,ref),x,y+16,12,align,RUST,True)
        attr(cid,"Value",value,x,y,11,align)

    def wire(net,y,xs,branches=()):
        wid = row("WIRE")
        for x1,x2 in zip(xs,xs[1:]):
            row("LINE",lineGroup=wid,startX=x1,startY=y,endX=x2,endY=y,**style(TEAL))
        for x,y2 in branches:
            row("LINE",lineGroup=wid,startX=x,startY=y,endX=x,endY=y2,**style(TEAL))
        attr(wid,"NET",net,xs[0]+5,y,11,"LEFT_BOTTOM",TEAL)
    v,g,d,c = p.parts[left][2]
    end = 440 if host else 425
    top = [230,310] if host else [230,310,385]
    wire(v,260,[120]+top+[end],[(x,250) for x in top])
    wire(d,190,[120,230,end],[(230,200)])
    wire(c,130,[120,310,end],[(310,200)])
    if host:
        wire(g,70,[120,end])
        for n,y in [(v,260),(g,70),(d,190),(c,130)]:
            wire(n,y,[605,715])
    else:
        wire(g,70,[120,385,end],[(385,200)])
        wire(v,260,[565,655,715],[(655,250)])
        wire("ALERT",190,[565,655],[(655,200)])
        wire("ADD0",130,[565,715])
        wire(g,70,[565,715])
    for y in (331,32):
        poly((30,y),(805,y),part="",color=TEAL)
    title = "3.3 V 主控转接板" if host else "TMP102 温度传感器"
    row("TEXT",value=p.board+"   /   "+title,**lettering(30,360,22,"LEFT_MIDDLE",INK,True))
    row("TEXT",value="BOARDWEAVER    /    I²C    /    1 OF 1",**lettering(805,355,12,"RIGHT_MIDDLE",TEAL))
    note = ("J3 接外部 3.3 V 主控，J1 接板 A，J2 接板 B。三组插针同序，核对针号后接线。" if host
            else "JP1 仅装一只跳帽。短接 1–2 选 0x48，短接 2–3 选 0x49。R3 上拉 ALERT。")
    row("TEXT",value=note,**lettering(30,12,12))
    p.write("sch/Schematic1/P1.esch2")
    p.head("SCH","sch","Schematic1",board=u("board"),zIndex=1)
    p.write("sch/Schematic1/Schematic1.ecfg")


# Top view, mil, positive Y up. TI DRL pad centers: +/-0.74 mm, pitch 0.5 mm.
DX, DY = 29.134, 19.685


def silk(p, *points, width=7):
    path = list(points[0])+["L"]+[v for point in points[1:] for v in point]
    p.row("POLY",layerId=3,polyType="NORMAL",netName="",width=width,path=path)


def footprint(p, name):
    p.head("FOOTPRINT","fp"+name,name,description=name,tags=[])
    hdr = name.startswith("HDR")
    if hdr:
        count = int(name[-1])
        pads = [(0,(count-1)*50-n*100,68,68) for n in range(count)]
        h = count*50+4
        silk(p,(-54,h),(54,h),(54,-h),(-54,-h),(-54,h))
    elif name=="SOT563":
        pads = [(x,y,26.378,11.811) for x,ys in [(-DX,[DY,0,-DY]),(DX,[-DY,0,DY])] for y in ys]
        for y in (43,-43):
            silk(p,(-22,y),(22,y))
        silk(p,(-47,46),(-45,46),width=12)
    else:
        pads = [(-40,0,45,58),(40,0,45,58)]
    for i,(x,y,w,h) in enumerate(pads,1):
        shape = dict(padType="RECT",width=w,height=h,radius=0)
        if hdr and i>1:
            shape = dict(padType="ELLIPSE",width=w,height=h)
        p.row("PAD","ie"+str(i),layerId=12 if hdr else 1,netName="",num=str(i),
              centerX=x,centerY=y,padAngle=0,hole=dict(holeType="ROUND",width=40,height=40) if hdr else None,
              defaultPad=shape,specialPad=[],padOffsetX=0,padOffsetY=0,relativeAngle=0,
              plated=hdr,padType="NORMAL",topSolderExpansion=2,bottomSolderExpansion=2,
              topPasteExpansion=0,bottomPasteExpansion=0,connectMode=None,spokeSpace=None,
              spokeWidth=None,spokeAngle=None,unusedInnerLayers=[],padLen=0,refs=[])


def pcb(p):
    u,row = p.uid,p.row
    def text(x,y,size=36):
        return dict(layerId=3,x=x,y=y,angle=0,fontFamily="Arial",fontSize=size,strokeWidth=6,
                    bold=False,italic=False,origin="CENTER_MIDDLE",reverse=False,expansion=0,mirror=False)
    def legend(x,y,s,size=36):
        row("STRING",text=s,**text(x,y,size))
    def line(net,*points,layer=1,width=14):
        for (a,b),(c,d) in zip(points,points[1:]):
            row("LINE",layerId=layer,netName=net,startX=a,startY=b,endX=c,endY=d,width=width)
    def via(net,x,y):
        row("VIA",layerId=12,netName=net,ruleName=None,centerX=x,centerY=y,
            holeDiameter=16,viaDiameter=34,viaType="NORMAL",topSolderExpansion=-1000,
            bottomSolderExpansion=-1000,unusedInnerLayers=[])

    p.head("PCB","pcb","PCB1",parent="",board=u("board"),zIndex=1)
    row("POLY",layerId=11,polyType="BOARD_OUTLINE",netName="",width=0,
        path=[0,0,"L",1060,0,1060,740,0,740,0,0])
    for net in sorted({n for _,_,nets in p.parts.values() for n in nets}):
        row("NET",dump(["NET",net]),netType=None,specialColor=None,retLine=True,
            differentialName=None,isPositiveNet=False,equalLengthGroupName=None)
    v,g,d,c = p.parts["J1"][2]
    if p.board=="H":
        loc = {"J3":(100,300,0,100,554),"J1":(480,300,0,480,554),"J2":(860,300,0,860,554),
               "R1":(300,340,270,300,486),"R2":(680,340,270,680,486)}
        legend(530,660,"H   /   I2C   HUB",52)
        for x,label in [(100,"HOST"),(480,"PORT A"),(860,"PORT B")]:
            legend(x+25,46,label)
        line(v,(100,450),(300,450),(480,450),(680,450),(860,450),width=20)
        line(g,(100,350),(480,350),(860,350),layer=2,width=24)
        line(d,(100,250),(300,250),(480,250),(860,250))
        line(c,(100,150),(480,150),(750,150),(860,150),layer=2)
        for x in (300,680):
            line(v,(x,450),(x,380))
        line(d,(300,300),(300,250))
        line(c,(680,300),(750,300))
        via(c,750,300)
        line(c,(750,300),(750,150),layer=2)
    else:
        loc = {"J1":(100,300,0,100,554),"JP1":(970,310,0,970,515),
               "R1":(580,510,180,580,567),"R2":(360,510,0,360,567),
               "R3":(400,190,0,360,95),"U1":(530,330,0,530,242),
               "C1":(705,395,0,685,468)}
        legend(530,660,p.board+"   /   TMP102",52)
        for y,mark in [(410,"GND"),(310,"ADD0"),(210,"3V3")]:
            legend(848,y+28,mark,32)
        legend(693,62,"1-2  0x48     /     2-3  0x49")
        left,right,hi,lo = 530-DX,530+DX,330+DY,330-DY
        line(v,(100,450),(160,510),(320,510),(320,599),(620,599),(620,510),(665,465),(665,395))
        line(v,(right,330),(600,330),(665,395),width=9)
        via(v,705,345)
        line(v,(665,395),(665,385),(705,345))
        line(v,(705,345),(840,210),(970,210),layer=2)
        line(v,(970,210),(875,115),(435,115),(360,190))
        line(c,(100,150),(180,150),(30+hi,hi),(400,hi))
        line(c,(400,510),(400,hi))
        line(c,(400,hi),(left,hi),width=9)
        line(d,(100,250),(485,250),(540,305),(540,450),layer=2)
        via(d,540,450)
        line(d,(540,510),(540,450))
        line(d,(540,450),(right,990-right),(right,hi),width=9)
        line("ALERT",(left,lo),(left,left-250),(440,190),width=9)
        line("ADD0",(right,lo),(970-(lo-310),lo),(970,310),width=9)
        line(g,(left,330),(455,330),(425,300),width=9)
        via(g,425,300)
        line(g,(100,350),(375,350),(425,300),(425,425),(500,500),(705,500),(745,460),layer=2,width=22)
        via(g,745,460)
        line(g,(745,460),(745,395),(760,410),(970,410),width=18)
    silk(p,(45,604),(1015,604))
    for ref,(fp,value,nets) in p.parts.items():
        x,y,angle,tx,ty = loc[ref]
        if p.reverse and ref=="J1":
            angle, nets = 180,nets[::-1]
        if fp=="HDR4":
            for i,mark in enumerate(["3V3","GND","SDA","SCL"]):
                legend(x+112,y+178-100*i,mark,32)
        dev = u("dev"+ref)
        attrs = {"Name":fp,"Unique ID":u("comp"+ref),"Channel ID":"",
                 "Reuse Block":u("sch")+"_$"+u("sheet")+"~cmp_"+ref,
                 "DeviceName":dump(dict(name=fp,uuid=dev,source=""))}
        cid = row("COMPONENT",u("pcb"+ref),layerId=1,x=x,y=y,angle=angle,attrs=attrs,footprintPrimitives=True)
        for k,val in [("Device",dev),("Footprint",u("fp"+fp)),("Designator",p.names.get(ref,ref)),("Name",fp),("Value",value)]:
            show = k=="Designator"
            row("ATTR",parentId=cid,key=k,value=val,keyVisible=False,valueVisible=show,
                **text(tx if show else x,ty if show else y))
        for i,n in enumerate(nets,1):
            row("PAD_NET",dump(["PAD_NET",cid,str(i),"ie"+str(i)]),padNet=n,padLen=0)
    p.write("pcb/PCB1.epcb2")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--challenge', action='store_true')
    args = parser.parse_args()
    if args.challenge:
        ROOT = ROOT.parent/'lines'/'boards'
    for name in "HAB":
        project = Project(name,args.challenge)
        for fp in sorted({fp for fp,_,_ in project.parts.values()}):
            footprint(project,fp)
        schematic(project)
        pcb(project)
        project.index()
