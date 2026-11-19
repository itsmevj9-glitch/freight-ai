"""Draws the page background scenes (original vector art, no licensing issues).
To use real photographs instead, put your own files in public/backgrounds/ and change the
--bg-* variables at the top of src/index.css."""
import math
import random
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / 'frontend' / 'public' / 'backgrounds'
W, H = 1600, 900


def svg(body, defs=''):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" preserveAspectRatio="xMidYMid slice">'
            f'<defs>{defs}</defs>{body}</svg>')


def sky(stops, id='sky'):
    s = ''.join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in stops)
    return f'<linearGradient id="{id}" x1="0" y1="0" x2="0" y2="1">{s}</linearGradient>'


def hills(y, amp, color, seed, step=80):
    rnd = random.Random(seed)
    pts = [(x, y - rnd.uniform(0, amp)) for x in range(-step, W + 2 * step, step)]
    d = f'M{pts[0][0]},{H} L{pts[0][0]},{pts[0][1]:.0f} '
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        d += f'Q{x0 + step / 2:.0f},{min(y0, y1) - amp * .25:.0f} {x1},{y1:.0f} '
    return f'<path d="{d} L{pts[-1][0]},{H} Z" fill="{color}"/>'


# ------------------------------------------------------------------ 1. freight train at dusk
def hero():
    b = '<rect width="1600" height="900" fill="url(#sky)"/>'
    b += '<circle cx="1180" cy="600" r="420" fill="url(#glow)"/>'
    for i, (y, a, c) in enumerate([(640, 110, '#14487e'), (655, 80, '#0f3a69'), (668, 55, '#0b2c52')]):
        b += hills(y, a, c, i + 3)
    b += '<rect y="690" width="1600" height="210" fill="#08182f"/>'
    b += '<rect y="690" width="1600" height="6" fill="#1a4d80" opacity=".6"/>'
    # catenary masts and wire
    for x in range(40, 1700, 230):
        b += f'<rect x="{x}" y="470" width="8" height="230" fill="#0a1d38"/><rect x="{x - 40}" y="474" width="88" height="6" fill="#0a1d38"/>'
    b += '<path d="M0,500 ' + ' '.join(f'Q{x + 115},{528} {x + 230},500' for x in range(0, 1700, 230)) + '" stroke="#16365e" stroke-width="3" fill="none"/>'
    # rails and sleepers
    b += '<rect y="752" width="1600" height="5" fill="#2b5c8f"/><rect y="778" width="1600" height="5" fill="#2b5c8f"/>'
    b += ''.join(f'<rect x="{x}" y="750" width="18" height="36" fill="#0d2b4f"/>' for x in range(-10, 1600, 46))
    # train: locomotive then wagons, moving left
    colors = ['#0e7490', '#1d4ed8', '#9a5b16', '#475569', '#0f766e', '#2563eb', '#a16207', '#0891b2']
    x = 1560
    b += f'<g transform="translate({x - 250},0)"><rect y="690" width="240" height="64" rx="8" fill="#0a2f5e"/><rect x="150" y="664" width="90" height="40" rx="6" fill="#0d3d78"/><rect x="164" y="672" width="30" height="20" fill="#7dd3fc" opacity=".8"/><rect y="716" width="240" height="8" fill="#22d3ee"/><circle cx="244" cy="722" r="9" fill="#fde68a"/><path d="M244,722 L420,700 L420,746 Z" fill="#fde68a" opacity=".16"/></g>'
    x -= 262
    for i in range(10):
        c = colors[i % len(colors)]
        b += f'<g transform="translate({x - 150},0)"><rect y="696" width="150" height="58" rx="3" fill="{c}"/>' \
             + ''.join(f'<rect x="{12 + k * 15}" y="700" width="4" height="50" fill="#000" opacity=".18"/>' for k in range(9)) + '</g>'
        x -= 158
    for cx in range(-100, 1700, 150):
        b += f'<circle cx="{cx}" cy="760" r="7" fill="#05101f"/>'
    b += '<rect y="800" width="1600" height="100" fill="#050f1f" opacity=".9"/>'
    b += '<rect width="1600" height="900" fill="url(#haze)"/>'
    defs = sky([(0, '#050f26'), (.5, '#0c3170'), (.78, '#1b7fb4'), (1, '#6fd0e8')]) \
        + '<radialGradient id="glow"><stop offset="0" stop-color="#9be7f5" stop-opacity=".75"/><stop offset="1" stop-color="#9be7f5" stop-opacity="0"/></radialGradient>' \
        + '<linearGradient id="haze" x1="0" y1="0" x2="0" y2="1"><stop offset=".6" stop-color="#6fd0e8" stop-opacity="0"/><stop offset=".78" stop-color="#6fd0e8" stop-opacity=".12"/><stop offset="1" stop-color="#050f1f" stop-opacity=".5"/></linearGradient>'
    return svg(b, defs)


# ------------------------------------------------------------------ 2. container terminal
def terminal():
    rnd = random.Random(11)
    pal = ['#0e7490', '#1d4ed8', '#b45309', '#475569', '#0f766e', '#be123c', '#4338ca', '#a16207', '#0369a1']
    b = '<rect width="1600" height="900" fill="url(#sky)"/>'
    b += hills(520, 40, '#9dc6e0', 5) + hills(540, 24, '#7fb2d4', 9)
    b += '<rect y="560" width="1600" height="340" fill="#9fb4c8"/><rect y="560" width="1600" height="8" fill="#7e97ae"/>'
    for row, (y, cw, ch) in enumerate([(578, 92, 40), (640, 118, 50), (722, 150, 64)]):
        x = -rnd.randint(0, cw)
        while x < W:
            stack = rnd.randint(1, 4 if row < 2 else 3)
            for s in range(stack):
                c = rnd.choice(pal)
                top = y + (3 - s) * ch - ch * 0.0
                ty = y + ch * 3 - (s + 1) * ch
                b += f'<rect x="{x}" y="{ty:.0f}" width="{cw - 4}" height="{ch - 3}" fill="{c}"/>'
                b += ''.join(f'<rect x="{x + 6 + k * (cw / 8):.0f}" y="{ty + 3:.0f}" width="{max(2, cw / 40):.0f}" height="{ch - 9}" fill="#000" opacity=".16"/>' for k in range(7))
            x += cw
    # gantry crane
    b += '<g fill="#0b2447"><rect x="360" y="250" width="14" height="420"/><rect x="760" y="250" width="14" height="420"/><rect x="340" y="236" width="470" height="18"/><rect x="760" y="250" width="14" height="420"/><rect x="300" y="244" width="60" height="6"/>'
    b += '<path d="M367,250 L560,170 L774,250 Z" opacity=".9"/><rect x="540" y="254" width="40" height="30"/><rect x="558" y="284" width="4" height="120"/><rect x="545" y="404" width="30" height="22" fill="#22d3ee"/></g>'
    b += '<rect y="840" width="1600" height="60" fill="#6f8aa3" opacity=".5"/>'
    defs = sky([(0, '#7cc3ee'), (.6, '#cfeaf8'), (1, '#eef7fc')])
    return svg(b, defs)


# ------------------------------------------------------------------ 3. rail network map
def network():
    cities = {'Kochi': (9.93, 76.27), 'Coimbatore': (11.02, 76.96), 'Chennai': (13.08, 80.27), 'Bangalore': (12.97, 77.59),
              'Hyderabad': (17.38, 78.49), 'Mumbai': (19.08, 72.88), 'Pune': (18.52, 73.86), 'Delhi': (28.61, 77.21),
              'Kolkata': (22.57, 88.36), 'Nagpur': (21.15, 79.09), 'Ahmedabad': (23.02, 72.57), 'Jaipur': (26.91, 75.79),
              'Visakhapatnam': (17.69, 83.22), 'Thiruvananthapuram': (8.52, 76.94)}
    P = lambda lat, lon: (300 + (lon - 70) / 21 * 1000, 840 - (lat - 7) / 24 * 780)
    pts = {k: P(*v) for k, v in cities.items()}
    links = [('Kochi', 'Coimbatore'), ('Coimbatore', 'Chennai'), ('Coimbatore', 'Bangalore'), ('Bangalore', 'Chennai'),
             ('Chennai', 'Hyderabad'), ('Bangalore', 'Hyderabad'), ('Hyderabad', 'Nagpur'), ('Nagpur', 'Kolkata'),
             ('Mumbai', 'Pune'), ('Pune', 'Hyderabad'), ('Mumbai', 'Ahmedabad'), ('Ahmedabad', 'Jaipur'), ('Jaipur', 'Delhi'),
             ('Nagpur', 'Delhi'), ('Chennai', 'Visakhapatnam'), ('Visakhapatnam', 'Kolkata'), ('Kochi', 'Thiruvananthapuram'),
             ('Mumbai', 'Kochi'), ('Mumbai', 'Nagpur')]
    b = '<rect width="1600" height="900" fill="url(#sky)"/>'
    b += ''.join(f'<line x1="{x}" y1="0" x2="{x}" y2="900" stroke="#38bdf8" stroke-opacity=".06"/>' for x in range(0, 1600, 80))
    b += ''.join(f'<line x1="0" y1="{y}" x2="1600" y2="{y}" stroke="#38bdf8" stroke-opacity=".06"/>' for y in range(0, 900, 80))
    for i, (a, c) in enumerate(links):
        (x1, y1), (x2, y2) = pts[a], pts[c]
        mx, my = (x1 + x2) / 2 + (y2 - y1) * .12, (y1 + y2) / 2 - (x2 - x1) * .12
        d = f'M{x1:.0f},{y1:.0f} Q{mx:.0f},{my:.0f} {x2:.0f},{y2:.0f}'
        b += f'<path d="{d}" stroke="#22d3ee" stroke-opacity=".18" stroke-width="9" fill="none"/><path d="{d}" stroke="#7dd3fc" stroke-opacity=".7" stroke-width="2" fill="none" stroke-dasharray="{6 + i % 3 * 3} 7"/>'
    for k, (x, y) in pts.items():
        b += f'<circle cx="{x:.0f}" cy="{y:.0f}" r="24" fill="#22d3ee" opacity=".12"/><circle cx="{x:.0f}" cy="{y:.0f}" r="8" fill="#e0f2fe"/><circle cx="{x:.0f}" cy="{y:.0f}" r="4" fill="#0891b2"/>'
        b += f'<text x="{x + 14:.0f}" y="{y - 12:.0f}" fill="#bae6fd" fill-opacity=".75" font-family="Arial, sans-serif" font-size="17">{k}</text>'
    defs = sky([(0, '#06142e'), (1, '#0d2f63')])
    return svg(b, defs)


# ------------------------------------------------------------------ 4. track perspective
def corridor():
    vx, vy = 800, 430
    b = '<rect width="1600" height="900" fill="url(#sky)"/>'
    b += '<circle cx="800" cy="440" r="380" fill="url(#glow)"/>' + hills(450, 50, '#0f3a69', 4) + hills(458, 26, '#0b2c52', 8)
    b += f'<polygon points="0,900 0,{vy + 20} 1600,{vy + 20} 1600,900" fill="#08182f"/>'
    # ballast
    b += f'<polygon points="{vx - 6},{vy + 20} {vx + 6},{vy + 20} 1250,900 350,900" fill="#16304f"/>'
    # sleepers: spacing shrinks toward the horizon
    t = 0.0
    while t < 1:
        y = vy + 20 + (900 - vy - 20) * (t ** 2.2)
        half = 6 + (900 - 0) * 0.5 * 0 + (y - vy - 20) / (900 - vy - 20) * 400
        h = 2 + (y - vy - 20) / 40
        b += f'<rect x="{vx - half * 1.15:.0f}" y="{y:.0f}" width="{half * 2.3:.0f}" height="{h:.1f}" fill="#0b2342"/>'
        t += 0.028
    for sx in (-1, 1):
        b += f'<polygon points="{vx + sx * 2},{vy + 20} {vx + sx * 6},{vy + 20} {vx + sx * 330},900 {vx + sx * 286},900" fill="#4b7fb3"/>'
    # masts and signals
    for i, t in enumerate([0.12, 0.25, 0.42, 0.65, 0.95]):
        y = vy + 20 + (900 - vy - 20) * t ** 1.4
        s = 0.12 + t * 1.2
        for sx in (-1, 1):
            x = vx + sx * (40 + 560 * t ** 1.4)
            b += f'<rect x="{x - 4 * s:.0f}" y="{y - 260 * s:.0f}" width="{8 * s:.0f}" height="{260 * s:.0f}" fill="#0a1d38"/>'
        b += f'<rect x="{vx - (40 + 560 * t ** 1.4):.0f}" y="{y - 255 * s:.0f}" width="{2 * (40 + 560 * t ** 1.4):.0f}" height="{5 * s:.1f}" fill="#0a1d38"/>'
        b += f'<circle cx="{vx - 20 * s * 3:.0f}" cy="{y - 215 * s:.0f}" r="{7 * s:.1f}" fill="#4ade80"/>'
    b += '<rect width="1600" height="900" fill="url(#haze)"/>'
    defs = sky([(0, '#050f26'), (.45, '#0c3170'), (.8, '#2b9ac2'), (1, '#9be7f5')]) \
        + '<radialGradient id="glow"><stop offset="0" stop-color="#bff1fb" stop-opacity=".8"/><stop offset="1" stop-color="#bff1fb" stop-opacity="0"/></radialGradient>' \
        + '<linearGradient id="haze" x1="0" y1="0" x2="0" y2="1"><stop offset=".4" stop-color="#9be7f5" stop-opacity="0"/><stop offset=".5" stop-color="#9be7f5" stop-opacity=".16"/><stop offset="1" stop-color="#050f1f" stop-opacity=".45"/></linearGradient>'
    return svg(b, defs)


# ------------------------------------------------------------------ 5. operations control room
def controlroom():
    rnd = random.Random(21)
    b = '<rect width="1600" height="900" fill="url(#sky)"/>'
    panels = [(80, 90, 420, 250), (540, 90, 520, 250), (1100, 90, 420, 250), (80, 380, 330, 400), (450, 380, 480, 190), (450, 590, 480, 190), (970, 380, 550, 400)]
    for i, (x, y, w, h) in enumerate(panels):
        b += f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="#0f2f5e" fill-opacity=".55" stroke="#38bdf8" stroke-opacity=".35" stroke-width="2"/>'
        kind = i % 4
        if kind == 0:     # line chart
            pts = ' '.join(f'{x + 24 + k * (w - 48) / 14:.0f},{y + h - 30 - rnd.uniform(10, h - 80):.0f}' for k in range(15))
            b += f'<polyline points="{pts}" fill="none" stroke="#22d3ee" stroke-width="3"/>'
        elif kind == 1:   # bars
            n = 12
            b += ''.join(f'<rect x="{x + 24 + k * (w - 48) / n:.0f}" y="{y + h - 24 - (bh := rnd.uniform(20, h - 70)):.0f}" width="{(w - 48) / n - 8:.0f}" height="{bh:.0f}" fill="#38bdf8" fill-opacity=".6"/>' for k in range(n))
        elif kind == 2:   # radar / dial
            cx, cy, r = x + w / 2, y + h / 2, min(w, h) / 2 - 24
            b += f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#38bdf8" stroke-opacity=".5" stroke-width="3"/><circle cx="{cx}" cy="{cy}" r="{r * .6}" fill="none" stroke="#38bdf8" stroke-opacity=".35" stroke-width="2"/><path d="M{cx},{cy} L{cx + r * .8:.0f},{cy - r * .5:.0f}" stroke="#22d3ee" stroke-width="4"/>'
        else:             # list rows
            b += ''.join(f'<rect x="{x + 24}" y="{y + 28 + k * 28}" width="{rnd.randint(int(w * .4), int(w - 48))}" height="10" rx="5" fill="#7dd3fc" fill-opacity=".4"/>' for k in range((h - 50) // 28))
    b += '<rect y="820" width="1600" height="80" fill="#050f26"/>'
    defs = sky([(0, '#050f26'), (1, '#0a2a5c')])
    return svg(b, defs)


# ------------------------------------------------------------------ 6. industrial skyline
def about():
    rnd = random.Random(31)
    b = '<rect width="1600" height="900" fill="url(#sky)"/>' + hills(600, 60, '#9ec3df', 2) + hills(620, 30, '#7fa9cb', 6)
    b += '<rect y="640" width="1600" height="260" fill="#33506e"/>'
    x = 60
    while x < 1560:
        w = rnd.randint(110, 220)
        h = rnd.randint(90, 190)
        b += f'<rect x="{x}" y="{640 - h}" width="{w}" height="{h}" fill="#1c3a5c"/>'
        for k in range(0, w - 30, 36):                       # sawtooth roofs
            b += f'<polygon points="{x + k},{640 - h} {x + k + 36},{640 - h} {x + k + 36},{640 - h - 26}" fill="#244a73"/>'
        if rnd.random() < .6:
            cx = x + rnd.randint(20, w - 30)
            ch = rnd.randint(120, 260)
            b += f'<rect x="{cx}" y="{640 - h - ch}" width="22" height="{ch}" fill="#16304f"/><rect x="{cx - 3}" y="{640 - h - ch}" width="28" height="9" fill="#e5e7eb" opacity=".6"/>'
            b += f'<ellipse cx="{cx + 26}" cy="{640 - h - ch - 26}" rx="46" ry="20" fill="#dbe7f2" opacity=".55"/><ellipse cx="{cx + 70}" cy="{640 - h - ch - 52}" rx="58" ry="22" fill="#dbe7f2" opacity=".4"/>'
        x += w + rnd.randint(8, 30)
    b += '<rect y="700" width="1600" height="14" fill="#0e2744"/><rect y="716" width="1600" height="4" fill="#4a7aa8"/>'
    xx = 1540
    for i in range(9):
        b += f'<rect x="{xx - 140}" y="662" width="136" height="38" fill="{["#0e7490", "#1d4ed8", "#b45309", "#475569"][i % 4]}"/>'
        xx -= 142
    b += '<rect y="740" width="1600" height="160" fill="#2a4766"/>'
    defs = sky([(0, '#8cc8ef'), (.7, '#d6ebf8'), (1, '#f1f8fd')])
    return svg(b, defs)


if __name__ == '__main__':
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in [('hero-freight', hero), ('terminal', terminal), ('network', network), ('corridor', corridor),
                     ('control-room', controlroom), ('industry', about)]:
        (OUT / f'{name}.svg').write_text(fn(), encoding='utf-8')
        print(f'{name}.svg  {(OUT / f"{name}.svg").stat().st_size // 1024} KB')
