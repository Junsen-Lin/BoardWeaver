"""Build a separately drawn three-board fixture using the existing file writer and pads.

Run from any directory with Python 3.8+. All distances on PCB are in mil.
"""
import json
from hashlib import sha256
from pathlib import Path

from generate_boards import Project, DX, DY, dump, footprint


OUTPUT = Path(__file__).resolve().parents[1] / "examples" / "portable"
ROLES = {
    "H": dict(controller="X9", port_a="CN3", port_b="P8"),
    "A": dict(sensor="U7", jumper="W4", decoupling="C9", connector="X2", alert_pullup="R18"),
    "B": dict(sensor="IC4", jumper="JP6", decoupling="C14", connector="CN11", alert_pullup="R20"),
}
PORTS = {
    "H": {"X9": "VDKC", "CN3": "CVKD", "P8": "DKVC"},
    "A": {"X2": "DVCK"},
    "B": {"CN11": "CDKV"},
}
LABEL = dict(V="VDD", D="GND", K="SDA", C="SCL", I="ADD0", T="ALERT")


class PortableProject(Project):
    def __init__(self, board):
        self.board = board
        self.rows = []
        self.parts = {}
        self.pin_roles = {}
        role = ROLES[board]
        for ref, pins in PORTS[board].items():
            self.component(ref, "HDR4", "HDR4", pins)
        if board == "H":
            self.component("R51", "R0805", "2.2k", "VK")
            self.component("R62", "R0805", "2.2k", "VC")
        else:
            self.component(role["sensor"], "SOT563", "TMP102AIDRLR", "CDTIVK")
            self.component(role["jumper"], "HDR3", "HDR3", "DIV")
            self.component(role["decoupling"], "C0805", "100nF", "VD")
            self.component(role["alert_pullup"], "R0805", "10k", "VT")
            self.component("R1", "R0805", "3.3k", "VC")
            self.component("R2", "R0805", "3.3k", "VK")

    def component(self, ref, package, value, pins):
        self.pin_roles[ref] = pins
        self.parts[ref] = (package, value, [self.board+"_"+LABEL[n] for n in pins])

    def uid(self, key):
        return sha256(f"BoardWeaver/portable/{self.board}/{key}".encode()).hexdigest()[:16]

    def write(self, name):
        path = OUTPUT / "boards" / self.board / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes("".join(self.rows).encode())
        self.rows.clear()


def schematic(p):
    role = ROLES[p.board]
    loc = ({"X9": (150,310), "CN3": (450,310), "P8": (750,310),
            "R51": (280,110), "R62": (610,110)} if p.board == "H" else
           {role["connector"]: (140,310), role["sensor"]: (450,310), role["jumper"]: (760,310),
            "R1": (130,110), "R2": (350,110), role["decoupling"]: (570,110),
            role["alert_pullup"]: (780,110)})
    ink, copper = "#173E49", "#096D62"

    def lettering(x=None, y=None, size=10, align="LEFT_MIDDLE", color=ink):
        return dict(x=x,y=y,fontSize=size,align=align,color=color,fontWeight=False,
                    strikeout=False,underline=False,italic=False,rotation=0,fontFamily="default",fillColor=None)

    def attr(parent, key, value, pos=(), part=""):
        p.row("ATTR", partId=part,parentId=parent,key=key,value=value,
              keyVisible=False,valueVisible=bool(pos),**lettering(*pos))

    style = dict(strokeColor=ink,strokeStyle="SOLID",strokeWidth=1,fillColor=None,fillStyle="NONE")
    def stroke(points):
        p.row("POLY",partId="A",closed=False,points=[dict(x=x,y=y) for x,y in points],**style)

    pins = {}
    for ref,(fp,val,nets) in p.parts.items():
        p.head("DEVICE","dev"+ref,fp,attributes={"Symbol":p.uid("sym"+ref),"Footprint":p.uid("fp"+fp),
                "Value":val,"Add into BOM":"yes","Convert to PCB":"yes"},tags=[],images=[])
        p.head("SYMBOL","sym"+ref,ref+"_"+fp,description="",docType=2,tags=[])
        p.row("PART","A",title="A")
        if len(nets) == 2:
            if fp == "R0805":
                stroke([(-15,-5),(15,-5),(15,5),(-15,5),(-15,-5)])
            else:
                stroke([(-3,-10),(-3,10)])
                stroke([(3,-10),(3,10)])
            ports = [(-30,0,1), (30,0,2)]
        else:
            half = 63 if fp == "SOT563" else 43
            rows = ((1,2,3),(6,5,4)) if fp == "SOT563" else (tuple(range(1,len(nets)+1)),())
            stroke([(-half,-83),(half,-83),(half,83),(-half,83),(-half,-83)])
            ports = [(s*(half+17),60-i*40,n) for s,ns in zip((-1,1),rows) for i,n in enumerate(ns)]
        pins[ref] = ports
        for x,y,n in ports:
            right = x>0
            length = (15 if fp=="R0805" else 27) if len(nets)==2 else 17
            pid = p.row("PIN","p"+str(n),partId="A",display=True,x=x,y=y,
                        rotation=180 if right else 0,length=length,color=ink,pinShape="NONE")
            attr(pid,"Pin Number",str(n),() if len(nets)==2 else (x+(-7 if right else 7),y+8,8,"CENTER_MIDDLE"),"A")
            label = LABEL[p.pin_roles[ref][n-1]]
            attr(pid,"Pin Name",label,() if len(nets)==2 else
                 (x+(-21 if right else 21),y,10,"RIGHT_MIDDLE" if right else "LEFT_MIDDLE"),"A")
            pin_type = ["IN","Ground","Open Collector","IN","Power","I/O"][n-1] if fp=="SOT563" else "Passive"
            attr(pid,"Pin Type",pin_type,part="A")

    p.head("SCH_PAGE","sheet","P1",schematic=p.uid("sch"),zIndex=1)
    for ref,(fp,val,nets) in p.parts.items():
        x,y = loc[ref]
        targets = dict(Device=("dev"+ref,fp), Symbol=("sym"+ref,ref+"_"+fp), Footprint=("fp"+fp,fp))
        inline = {k+"Name":dump(dict(uuid=p.uid(key),name=title,source="")) for k,(key,title) in targets.items()}
        inline["Unique ID"] = p.uid("comp"+ref)
        cid = p.row("COMPONENT","cmp_"+ref,x=x,y=y,partId="A",rotation=0,isMirror=False,attrs=inline)
        for k,(key,_) in targets.items():
            attr(cid,k,p.uid(key))
        attr(cid,"Unique ID",p.uid("comp"+ref))
        attr(cid,"Name",fp)
        dy = 40 if len(nets)==2 else 111
        attr(cid,"Designator",ref,(x,y+dy,12,"CENTER_MIDDLE"))
        attr(cid,"Value",val,(x,y+dy-16,10,"CENTER_MIDDLE"))
        for px,py,n in pins[ref]:
            dx = 30 if px>0 else -30
            tip,yy = x+px+dx,y+py
            wire = p.row("WIRE")
            p.row("LINE",lineGroup=wire,startX=x+px,startY=yy,endX=tip,endY=yy,**dict(style,strokeColor=copper))
            attr(wire,"NET",nets[n-1],(tip,yy,9,"RIGHT_BOTTOM" if dx>0 else "LEFT_BOTTOM",copper))
    title = {"H":"Host breakout and two keyed ports","A":"Enclosure air probe","B":"Inlet air probe"}[p.board]
    p.row("TEXT",value=p.board+"    /    "+title,**lettering(45,472,23))
    p.row("TEXT",value="BoardWeaver       |       3.3 V I2C       |       Portable fixture",**lettering(45,440,12))
    p.write("sch/Schematic1/P1.esch2")
    p.head("SCH","sch","Schematic1",board=p.uid("board"),zIndex=1)
    p.write("sch/Schematic1/Schematic1.ecfg")


def pcb(p):
    # Each signal has one bottom-layer horizontal bus. Top-layer pin breakouts
    # rise in distinct columns. A pair of vias terminates a two-pin bus.
    positions = {
        "H":{"X9": (320,340,90),"R51":(640,300,0),"CN3":(970,345,270),"R62":(1280,280,0),"P8":(1640,320,90)},
        "A":{"X2":(280,335,90),"R2":(580,300,0),"C9":(740,300,0),"U7":(1000,290,0),
             "R1":(1260,310,0),"R18":(1430,305,0),"W4":(1730,330,90)},
        "B":{"JP6":(235,340,270),"IC4":(545,285,0),"C14":(790,290,0),"R20":(960,320,0),
             "R2":(1140,305,0),"R1":(1320,310,0),"CN11":(1710,315,270)}}
    bus_y = {p.board+"_"+LABEL[s]:y for s,y in zip("VDKCTI",(550,635,720,805,890,975))}
    width,height = (1980,950) if p.board=="H" else (2000,1120)
    p.head("PCB","pcb","PCB1",parent="",board=p.uid("board"),zIndex=1)
    p.row("POLY",layerId=11,polyType="BOARD_OUTLINE",netName="",width=0,
          path=[0,50,"L",50,0,width-50,0,width,50,width,height-50,width-50,height,50,height,0,height-50,0,50])
    stops = {n:[] for _,_,nets in p.parts.values() for n in nets}
    for net in sorted(stops):
        p.row("NET",dump(["NET",net]),netType=None,specialColor=None,retLine=True,
              differentialName=None,isPositiveNet=False,equalLengthGroupName=None)

    def text(x,y,size):
        return dict(layerId=3,x=x,y=y,angle=0,fontFamily="Arial",fontSize=size,strokeWidth=5,bold=False,
                    italic=False,origin="CENTER_MIDDLE",reverse=False,expansion=0,mirror=False)
    def trace(net,a,b,layer=1,width=11):
        if a!=b:
            p.row("LINE",layerId=layer,netName=net,startX=a[0],startY=a[1],endX=b[0],endY=b[1],width=width)
    p.row("STRING",text="PORTABLE  /  "+p.board+"  /  TMP102 I2C",**text(width/2,height-60,47))
    for ref,(fp,val,nets) in p.parts.items():
        x,y,angle = positions[p.board][ref]
        dev, cid = p.uid("dev"+ref), p.uid("pcb"+ref)
        attrs = {"Name":fp,"Unique ID":p.uid("comp"+ref),"Channel ID":"",
                 "Reuse Block":p.uid("sch")+"_$"+p.uid("sheet")+"~cmp_"+ref,
                 "DeviceName":dump(dict(name=fp,uuid=dev,source=""))}
        p.row("COMPONENT",cid,layerId=1,x=x,y=y,angle=angle,attrs=attrs,footprintPrimitives=True)
        for k,value in (("Device",dev),("Footprint",p.uid("fp"+fp)),("Designator",ref),("Name",fp),("Value",val)):
            p.row("ATTR",parentId=cid,key=k,value=value,keyVisible=False,valueVisible=k=="Designator",
                  **text(x,y-100 if k=="Designator" else y,31))
        if fp.startswith("HDR"):
            direction = -1 if angle == 90 else 1
            offsets = [(direction*((len(nets)-1)*50-i*100),0) for i in range(len(nets))]
        elif fp=="SOT563":
            offsets = [(-DX,DY),(-DX,0),(-DX,-DY),(DX,-DY),(DX,0),(DX,DY)]
        else:
            offsets = [(-40,0),(40,0)]
        for i,(net,(dx,dy)) in enumerate(zip(nets,offsets),1):
            p.row("PAD_NET",dump(["PAD_NET",cid,str(i),"ie"+str(i)]),padNet=net,padLen=0)
            lane = round(x+dx,3)
            start = (lane,y+dy)
            if fp=="SOT563":
                lane = x+(-1 if dx<0 else 1)*({DY:62,0:97,-DY:132}[dy])
                trace(net,start,(lane,start[1]),width=8)
            yy = bus_y[net]
            trace(net,(lane,start[1]),(lane,yy),width=8 if fp=="SOT563" else 12)
            p.row("VIA",layerId=12,netName=net,ruleName=None,centerX=lane,centerY=yy,
                  holeDiameter=16,viaDiameter=34,viaType="NORMAL",topSolderExpansion=-1000,
                  bottomSolderExpansion=-1000,unusedInnerLayers=[])
            stops[net].append(lane)
    for net, xs in stops.items():
        xs.sort()
        for a,b in zip(xs,xs[1:]):
            trace(net,(a,bus_y[net]),(b,bus_y[net]),layer=2,width=16)
    p.write("pcb/PCB1.epcb2")


def write_cases():
    cross = json.loads((OUTPUT.parent/"lines"/"cross.json").read_text("utf-8"))
    f = cross["facts"]
    f["roles"] = ROLES
    f["source"] = ("教学算例，复用交叉负载预算比较迁移前后结果。原理图和 PCB 单独构建。"
                   "额定 3.3 V ±5%，400 kHz，主板每线假定 140 pF，"
                   "A 的 SDA/SCL 增量 100/10 pF，B 为 10/100 pF。外部主控和线束无附加上拉。")
    f["bijective"] = True
    for variant in ("mapped","miswired","unknown"):
        f["wires"] = {b:[PORTS[b][ROLES[b]["connector"]].index(signal)+1
                            for signal in PORTS["H"][ROLES["H"]["port_"+b.lower()]]] for b in "AB"}
        if variant=="miswired":
            f["wires"]["B"][1],f["wires"]["B"][3] = f["wires"]["B"][3],f["wires"]["B"][1]
        elif variant=="unknown":
            f["wires"]["A"][0]=f["wires"]["A"][2]=None
        (OUTPUT/(variant+".json")).write_bytes((json.dumps(cross,ensure_ascii=False,indent=2)+"\n").encode())


if __name__ == "__main__":
    for name in "HAB":
        project = PortableProject(name)
        for family in sorted({s[0] for s in project.parts.values()}):
            footprint(project,family)
        schematic(project)
        pcb(project)
        project.index()
    write_cases()
