"""Genera PDF e immagini di una canzone da sorgenti/<id>.txt, trasponendo alla
tonalità indicata in canzoni.json.   Uso:  python3 tools/canzoni.py <id> [<id> ...]
Formato sorgente: intestazione 'chiave: valore' (titolo, artista, tonalita, versione),
una riga '---', poi testo con le righe di accordi sopra le righe di testo."""
import json, re, sys, subprocess, os
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas
from PIL import Image, ImageOps

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTE = {"DO":0,"DO#":1,"REb":1,"RE":2,"RE#":3,"MIb":3,"MI":4,"FA":5,"FA#":6,"SOLb":6,
        "SOL":7,"SOL#":8,"LAb":8,"LA":9,"LA#":10,"SIb":10,"SI":11,"DOb":11,"MI#":5,"FAb":4,"SI#":0}
SHARP = ["DO","DO#","RE","RE#","MI","FA","FA#","SOL","SOL#","LA","LA#","SI"]
FLAT  = ["DO","REb","RE","MIb","MI","FA","SOLb","SOL","LAb","LA","SIb","SI"]
RX = re.compile(r"^(DO|RE|MI|FA|SOL|LA|SI)([#b]?)((?:[^/\s]|/(?=[0-9]))*)(?:/(DO|RE|MI|FA|SOL|LA|SI)([#b]?))?$")
FLAT_KEYS = {"FA","SIb","MIb","LAb","REb","SOLb","REm","SOLm","DOm","FAm","SIbm","MIbm"}

def root(r, acc): return NOTE[r+acc]
def is_chord(tok): return bool(RX.match(tok))
def is_chord_line(line):
    t = line.split(); return bool(t) and all(is_chord(x) for x in t)

def key_semi(k):
    m = re.match(r"^(DO|RE|MI|FA|SOL|LA|SI)([#b]?)(m?)$", k); return NOTE[m.group(1)+m.group(2)]

def tr_chord(tok, st, names):
    m = RX.match(tok)
    r, a, suf, br, ba = m.groups()
    s = names[(root(r, a)+st) % 12] + suf
    if br: s += "/" + names[(root(br, ba or "")+st) % 12]
    return s

def tr_line(line, st, names):
    out = ""
    for mm in re.finditer(r"\S+", line):
        c = tr_chord(mm.group(), st, names)
        col = max(mm.start(), len(out)+1 if out else 0)
        out = out.ljust(col) + c
    return out

def load(sid):
    head, body = open(f"{ROOT}/sorgenti/{sid}.txt", encoding="utf-8").read().split("\n---\n", 1)
    meta = dict(l.split(":",1) for l in head.strip().splitlines())
    meta = {k.strip(): v.strip() for k,v in meta.items()}
    return meta, body.rstrip("\n").split("\n")

def build(sid):
    data = json.load(open(f"{ROOT}/canzoni.json", encoding="utf-8"))
    song = next(c for c in data["canzoni"] if c["id"] == sid)
    meta, lines = load(sid)
    target = song.get("trasponi_a") or meta["tonalita"]   # di base: tonalità originale del sito
    st = (key_semi(target) - key_semi(meta["tonalita"])) % 12
    names = FLAT if target in FLAT_KEYS else SHARP
    L = []
    mode = names
    skip = False
    for l in lines:
        if l.startswith("@solo "):   # blocco (es. tablatura) usato solo se la tonalità finale è questa
            skip = l.split()[1] != target
            continue
        if l.strip() == "@fine":
            skip = False
            continue
        if skip: continue
        if l.startswith("@sorgente "):   # da qui gli accordi scritti valgono per questa tonalità di base
            st = (key_semi(target) - key_semi(l.split()[1])) % 12
            continue
        t = l.split()
        if is_chord_line(l):   # parti in bemolle nell'originale restano in bemolle
            if any(RX.match(x).group(2)=="b" or (RX.match(x).group(5) or "")=="b" for x in t): mode = FLAT
            elif any(RX.match(x).group(2)=="#" or (RX.match(x).group(5) or "")=="#" for x in t): mode = names
        if t and not is_chord_line(l) and sum(is_chord(x) for x in t) >= len(t)/2:
            print("ATTENZIONE riga dubbia:", l)
        if is_chord_line(l): L.append(("C", tr_line(l, st, mode) if st else l))
        elif l.strip()=="" : L.append(("B",""))
        else: L.append(("T", l))
    ver = "v" + meta.get("versione","1.0")
    pdf = f"{ROOT}/{song['pdf']}"
    W, H = landscape(A4)
    m, gut, top, bot = 28, 22, H-28, 18
    y0 = top-20
    maxlen = max(len(t) for _,t in L)
    ok = lambda i: L[i][0] in ("C","B") and L[i-1][0] != "C"   # mai fra accordi e testo
    def trim(c):
        c = list(c)
        while c and c[0][0]=="B": c.pop(0)
        while c and c[-1][0]=="B": c.pop()
        return c
    def split(n):
        import itertools
        cuts = [j for j in range(1, len(L)) if ok(j)]
        best = None
        for cc in itertools.combinations(cuts, n-1):
            b = [0, *cc, len(L)]
            cols = [trim(L[b[k]:b[k+1]]) for k in range(n)]
            score = (max(len(c) for c in cols), -sum(L[j][0]=="B" for j in cc))
            if best is None or score < best[0]: best = (score, cols)
        return best[1]
    best = None
    for n in (2, 3):
        cols = split(n)
        colw = (W-2*m-gut*(n-1))/n
        lead = min(14, (y0-bot)/max(len(c) for c in cols))
        fs = min(lead*0.86, colw/(maxlen*0.6))
        if best is None or fs > best[0] + 0.3: best = (fs, n, cols, colw, lead)
    fs, n, cols, colw, lead = best
    pdf = f"{ROOT}/{song['pdf']}"
    cv = canvas.Canvas(pdf, pagesize=(W,H)); cv.setTitle(f"{song['titolo']} - {song['artista']} {ver}")
    cv.setFont("Helvetica-Bold",15); cv.drawString(m, top, song["titolo"])
    tw = cv.stringWidth(song["titolo"],"Helvetica-Bold",15)
    cv.setFont("Helvetica",10); cv.drawString(m+tw+12, top, f"{song['artista']}  ·  tonalità {target}  ·  {ver}")
    xs = []
    for k,col in enumerate(cols):
        x = m+k*(colw+gut); y = y0; xs.append(x)
        for t, txt in col:
            if t=="C": cv.setFont("Courier-Bold",fs); cv.setFillColorRGB(0.1,0.25,0.6)
            else: cv.setFont("Courier",fs); cv.setFillColorRGB(0,0,0)
            cv.drawString(x,y,txt); y -= lead
    cv.save()
    # immagini per il telefono: una per colonna, da mostrare una sotto l'altra
    tmp = f"/tmp/{sid}"
    subprocess.run(["pdftoppm","-r","170","-png","-singlefile",pdf,tmp],check=True)
    im = Image.open(tmp+".png").convert("RGB"); w,h = im.size; pt = w/842
    for f in os.listdir(f"{ROOT}/img"):
        if f.startswith(sid+"-"): os.remove(f"{ROOT}/img/{f}")
    for k,x in enumerate(xs):
        x0 = int((x-12)*pt); x1 = int(min(W-16, x+colw+10)*pt)
        part = im.crop((x0,0,x1,h)); bb = ImageOps.invert(part.convert("L")).getbbox()
        if bb: part = part.crop((0, max(0,bb[1]-int(10*pt)) if k else 0, part.size[0], min(h,bb[3]+int(12*pt))))
        part.quantize(colors=32).save(f"{ROOT}/img/{sid}-{k+1}.png")
    song["immagini"] = len(xs)
    json.dump(data, open(f"{ROOT}/canzoni.json","w",encoding="utf-8"), ensure_ascii=False, indent=1)
    return target, ver, fs

def unisci():   # PDF unico con tutte le canzoni, nell'ordine della scaletta
    import subprocess
    data = json.load(open(f"{ROOT}/canzoni.json", encoding="utf-8"))
    subprocess.run(["pdfunite", *[f"{ROOT}/{c['pdf']}" for c in data["canzoni"]], f"{ROOT}/tutti-i-testi.pdf"], check=True)

if __name__ == "__main__":
    for sid in sys.argv[1:]:
        print(sid, *build(sid))
    unisci()
