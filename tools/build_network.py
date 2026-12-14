"""Build data/network.json for "Helsinki en direct" from HSL's official GTFS zip.

Usage: python3 build_network.py hsl.zip out/network.json [YYYY-MM-DD start date, default: today in Helsinki]
Keeps metro, tram (incl. light rail 15), commuter trains and ferries; one entry per real date
from the day before the start date to the feed end (max 70 days).
"""
import csv, io, json, math, re, sys, zipfile, collections, datetime
from zoneinfo import ZoneInfo

ZIP, OUT = sys.argv[1], sys.argv[2]
Z = zipfile.ZipFile(ZIP)
def rd(name):
    return csv.DictReader(io.TextIOWrapper(Z.open(name), encoding='utf-8-sig'))
TYPES = {'0': 'tram', '900': 'tram', '1': 'metro', '109': 'train', '4': 'ferry'}
D = lambda s: datetime.date(int(s[:4]), int(s[4:6]), int(s[6:8]))

feed = next(rd('feed_info.txt'))
fstart, fend = D(feed['feed_start_date']), D(feed['feed_end_date'])
today = datetime.date.fromisoformat(sys.argv[3]) if len(sys.argv) > 3 else datetime.datetime.now(ZoneInfo('Europe/Helsinki')).date()
first = max(fstart, today - datetime.timedelta(days=1))
last = min(fend, first + datetime.timedelta(days=70))
if first > last:  # stale feed: keep its whole range, the page falls back on weekdays
    first, last = fstart, min(fend, fstart + datetime.timedelta(days=70))
dates = [first + datetime.timedelta(days=i) for i in range((last - first).days + 1)]
dkey = {d.strftime('%Y%m%d'): i for i, d in enumerate(dates)}

routes = {r['route_id']: r for r in rd('routes.txt') if r['route_type'] in TYPES}
wd = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
svcdates = collections.defaultdict(set)
for c in rd('calendar.txt'):
    a, b = D(c['start_date']), D(c['end_date'])
    for i, d in enumerate(dates):
        if a <= d <= b and c[wd[d.weekday()]] == '1':
            svcdates[c['service_id']].add(i)
for c in rd('calendar_dates.txt'):
    i = dkey.get(c['date'])
    if i is None: continue
    (svcdates[c['service_id']].add if c['exception_type'] == '1' else svcdates[c['service_id']].discard)(i)

trips = {}
for t in rd('trips.txt'):
    if t['route_id'] in routes and svcdates.get(t['service_id']):
        trips[t['trip_id']] = t
print('trips', len(trips), file=sys.stderr)

def tsec(s):
    h, m, x = s.split(':'); return int(h) * 3600 + int(m) * 60 + int(x)
st = collections.defaultdict(list)
for r in rd('stop_times.txt'):
    if r['trip_id'] in trips:
        st[r['trip_id']].append((int(r['stop_sequence']), r['stop_id'], tsec(r['arrival_time']), tsec(r['departure_time'])))
stops = {}
used = {s[1] for v in st.values() for s in v}
for s in rd('stops.txt'):
    if s['stop_id'] in used: stops[s['stop_id']] = s
shape_ids = {t['shape_id'] for t in trips.values()}
shapes_raw = collections.defaultdict(list)
for s in rd('shapes.txt'):
    if s['shape_id'] in shape_ids:
        shapes_raw[s['shape_id']].append((int(s['shape_pt_sequence']), float(s['shape_pt_lon']), float(s['shape_pt_lat'])))

R = 6371000.0
def xy(lon, lat, lat0=60.17):
    return (math.radians(lon) * R * math.cos(math.radians(lat0)), math.radians(lat) * R)
def dp(pts, tol):
    if len(pts) < 3: return pts
    P = [xy(*p) for p in pts]; keep = [False] * len(pts); keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop(); ax, ay = P[a]; bx, by = P[b]; dx, dy = bx - ax, by - ay; L = dx * dx + dy * dy
        best, bi = -1, -1
        for i in range(a + 1, b):
            px, py = P[i]
            if L == 0: d = math.hypot(px - ax, py - ay)
            else:
                t = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L)); d = math.hypot(px - ax - t * dx, py - ay - t * dy)
            if d > best: best, bi = d, i
        if best > tol: keep[bi] = True; stack += [(a, bi), (bi, b)]
    return [p for p, k in zip(pts, keep) if k]
def base(short, mode):
    s = short.strip()
    if mode == 'metro': return s[:2]
    if mode in ('tram', 'ferry'):
        m = re.match(r'^(\d+)', s); return m.group(1) if m else s
    return s

rids = sorted(routes); rindex = {}; R_OUT = []
for rid in rids:
    r = routes[rid]; mode = TYPES[r['route_type']]
    rindex[rid] = len(R_OUT); R_OUT.append([base(r['route_short_name'], mode), r['route_long_name'].strip(), mode, r['route_short_name'].strip(), rid])
SH_OUT = []; shindex = {}; shxy = {}
for sid in sorted(shapes_raw):
    pts = dp([(p[1], p[2]) for p in sorted(shapes_raw[sid])], 2.5)
    P = [xy(*p) for p in pts]; cum = [0.0]
    for i in range(1, len(P)): cum.append(cum[-1] + math.hypot(P[i][0] - P[i - 1][0], P[i][1] - P[i - 1][1]))
    shindex[sid] = len(SH_OUT); shxy[sid] = (P, cum)
    enc = []; px = py = 0
    for lon, lat in pts:
        x, y = round(lon * 1e5), round(lat * 1e5); enc += [x - px, y - py]; px, py = x, y
    SH_OUT.append([enc, [round(c) for c in cum]])
sids = sorted(stops); sindex = {s: i for i, s in enumerate(sids)}
def project(sid, stopseq):
    P, cum = shxy[sid]; out = []; start = 0
    for stp in stopseq:
        s = stops[stp]; qx, qy = xy(float(s['stop_lon']), float(s['stop_lat']))
        best = (1e18, start, 0.0); found = False
        for i in range(start, len(P) - 1):
            ax, ay = P[i]; bx, by = P[i + 1]; dx, dy = bx - ax, by - ay; L = dx * dx + dy * dy
            t = 0 if L == 0 else max(0, min(1, ((qx - ax) * dx + (qy - ay) * dy) / L))
            d = math.hypot(qx - ax - t * dx, qy - ay - t * dy)
            if d < best[0]: best = (d, i, t)
            if best[0] < 60: found = True
            if found and d > best[0] + 400: break
        d, i, t = best; start = i
        out.append(round(cum[i] + t * (cum[i + 1] - cum[i]) if i + 1 < len(cum) else cum[i]))
    for k in range(1, len(out)): out[k] = max(out[k], out[k - 1])
    return out

projcache = {}; PAT = []; pindex = {}; svcidx = {}; SVC = []; TR = []
for tid in sorted(st, key=lambda t: min(r[3] for r in st[t])):
    rows = sorted(st[tid]); t = trips[tid]
    if len(rows) < 2: continue
    stopseq = tuple(r[1] for r in rows); t0 = rows[0][3]
    arr = tuple(r[2] - t0 for r in rows); dep = tuple(r[3] - t0 for r in rows)
    key = (t['route_id'], t['shape_id'], t['trip_headsign'], stopseq, arr, dep)
    if key not in pindex:
        pk = (t['shape_id'], stopseq)
        if pk not in projcache: projcache[pk] = project(t['shape_id'], stopseq)
        pindex[key] = len(PAT)
        PAT.append([rindex[t['route_id']], shindex[t['shape_id']], t['trip_headsign'].strip(), [sindex[s] for s in stopseq], projcache[pk], list(arr), list(dep), int(t['direction_id'] or 0)])
    sv = t['service_id']
    if sv not in svcidx: svcidx[sv] = len(SVC); SVC.append(sorted(svcdates[sv]))
    TR += [pindex[key], t0, svcidx[sv]]

modes_of_stop = collections.defaultdict(set)
for p in PAT:
    for s in p[3]: modes_of_stop[s].add(R_OUT[p[0]][2])
ST_OUT = []
for s in sids:
    x = stops[s]
    ST_OUT.append([x['stop_name'].strip(), round(float(x['stop_lon']), 5), round(float(x['stop_lat']), 5), x['parent_station'].strip(), (x.get('platform_code') or '').strip()])
groups = []
for i, s in enumerate(ST_OUT):
    mode = sorted(modes_of_stop[i])[0] if modes_of_stop[i] else 'tram'
    key = s[3] or None; placed = False
    for g in groups:
        if (key and g['key'] == key) or (g['name'] == s[0] and g['mode'] == mode and abs(g['lon'] - s[1]) < 0.009 and abs(g['lat'] - s[2]) < 0.0045):
            g['ids'].append(i); placed = True; break
    if not placed:
        groups.append({'key': key, 'name': s[0], 'mode': mode, 'lon': s[1], 'lat': s[2], 'ids': [i]})
STA = []
for g in groups:
    lon = sum(ST_OUT[i][1] for i in g['ids']) / len(g['ids']); lat = sum(ST_OUT[i][2] for i in g['ids']) / len(g['ids'])
    STA.append([g['name'], round(lon, 5), round(lat, 5), sorted(set(m for i in g['ids'] for m in modes_of_stop[i])), g['ids']])

# reference date per weekday, for dates outside the window: a regular day with the median trip count
HOLI = {(12, 6), (12, 24), (12, 25), (12, 26), (12, 31), (1, 1), (1, 6)}
count = collections.Counter()
for k in range(0, len(TR), 3):
    for i in SVC[TR[k + 2]]: count[i] += 1
WDREF = []
for w in range(7):
    c = sorted((count[i], i) for i, d in enumerate(dates) if d.weekday() == w and (d.month, d.day) not in HOLI)
    WDREF.append(c[len(c) // 2][1] if c else 0)

out = {'feed': {'version': feed['feed_version'], 'start': fstart.isoformat(), 'end': fend.isoformat()},
       'dates': [d.isoformat() for d in dates], 'wdref': WDREF,
       'routes': R_OUT, 'stops': [s[:3] + [s[4], sids[i]] for i, s in enumerate(ST_OUT)], 'stations': STA,
       'shapes': SH_OUT, 'patterns': PAT, 'svc': SVC, 'trips': TR}
json.dump(out, open(OUT, 'w'), separators=(',', ':'), ensure_ascii=False)
print('dates', dates[0], dates[-1], 'routes', len(R_OUT), 'stations', len(STA), 'shapes', len(SH_OUT), 'patterns', len(PAT), 'trips', len(TR) // 3, 'svc', len(SVC), file=sys.stderr)
