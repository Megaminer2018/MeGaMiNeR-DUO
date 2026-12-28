"""Eight logical console rows. Rates are in H/s until formatted for display."""
from collections import deque
from pathlib import Path
import math
import re
from urllib.parse import urlsplit

MISSING = "—"
WINDOWS = (60, 900, 3600, 21600)
# Use the same installed version identifier that HiveOS reports.
MANIFEST = Path(__file__).with_name("h-manifest.conf")
PACKAGE_VERSION = next(line.split("=", 1)[1] for line in MANIFEST.read_text().splitlines()
                       if line.startswith("CUSTOM_VERSION="))


def display_terms(text):
    return re.sub(r"\b(developer|difficulty)\b",
                  lambda m: "Dev" if m[0].lower()=="developer" else "Diff",
                  text, flags=re.IGNORECASE)


def display_event(text):
    """Format engine measurements without interpreting worker names, job IDs or endpoints."""
    prefix, separator, body = text.partition("  ")
    if not separator or not body.startswith(("JOB ", "ACCEPTED ", "REJECTED ", "STALE ")):
        return text
    body = re.sub(r"(?<!\S)(\d+(?:\.\d+)?)(?= ms\b)",
                  lambda m: num(float(m[1])), body)
    body = re.sub(r"(?i)(\b(?:diff|difficulty)\s+)(\d+(?:\.\d+)?)([KMGT]?)(?=\s|$)",
                  lambda m: m[1] + num(float(m[2])) + m[3], body)
    return prefix + separator + body


class PearlWindows:
    """Time-weighted miner observations; uncovered intervals remain partial."""
    def __init__(self):
        self.samples = deque()
        self.previous = None

    def update(self, stamp, hs):
        if not stamp or (self.previous and stamp <= self.previous[0]):
            return
        if self.previous:
            start, previous_hs = self.previous
            self.samples.append((start, min(stamp, start + 20), previous_hs))
        self.previous = stamp, hs
        while self.samples and self.samples[0][1] <= stamp - max(WINDOWS):
            self.samples.popleft()

    def averages(self, now):
        intervals = list(self.samples)
        if self.previous:
            stamp, hs = self.previous
            intervals.append((stamp, min(now, stamp + 20), hs))
        values, complete = [], []
        for window in WINDOWS:
            work = seconds = 0
            for start, end, hs in reversed(intervals):
                if end <= now-window:
                    break
                dt = max(0, min(end, now)-max(start, now-window))
                work += dt * hs
                seconds += dt
            values.append(work/seconds if seconds else None)
            complete.append(seconds >= window - .001)
        return values, complete


def num(v, places=2):
    return f"{v:.{places}f}" if isinstance(v, (float, int)) and math.isfinite(v) else MISSING


def age(seconds):
    if not isinstance(seconds, (int, float)) or seconds < 0:
        return MISSING
    t=int(seconds)
    return f"{t//3600:02}:{t//60%60:02}:{t%60:02}"


def total(values):
    if values and all(isinstance(v,(int,float)) for v in values):
        return sum(values)
    return None


def scale(hs):
    for factor,unit in ((1e12,"TH/s"),(1e9,"GH/s"),(1e6,"MH/s"),(1e3,"kH/s")):
        if hs is not None and hs>=factor:
            return factor,unit
    return 1,"H/s"


def performance(coin, hs, watts):
    factor,unit=(1e6,"MH/s") if coin=="Z0" else scale(hs)
    speed=hs/factor if hs is not None else None
    eff=speed/watts if speed is not None and watts and watts>0 else None
    return f"{coin} {num(speed)} {unit}  {num(watts)} W  {num(eff)} {unit}/W"


def shares(coin, pair, stale):
    a,r=(pair or [None,None])[:2]
    pct=100*a/(a+r) if a is not None and r is not None and a+r else None
    return f"{coin} Accepted {num(a,0)} Rejected {num(r,0)} Stale {num(stale,0)} {num(pct)}%"


def windows(coin, official, local, complete):
    chosen=[v if v is not None else estimate for v,estimate in zip(official,local)]
    factor,unit=(1e6,"MH/s") if coin=="Z0" else scale(max((v for v in chosen if v is not None),default=None))
    fields=[]
    for i,label in enumerate(("1m","15m","1h","6h")):
        v=chosen[i]
        marker=""
        if v is not None and official[i] is None:
            marker="~"
        partial="*" if marker and not complete[i] else ""
        fields.append(f"{label} {marker}{num(v/factor) if v is not None else MISSING}{partial}")
    return f"{coin} Pool "+ "  ".join(fields)+" "+unit


def diff(value):
    if value is None: return MISSING
    for factor,unit in ((1e12,"T"),(1e9,"G"),(1e6,"M"),(1e3,"K")):
        if value>=factor: return num(value/factor)+unit
    return num(value)


def connection(online, endpoint, protocol, seconds, latency):
    state="ONLINE" if online else ("OFFLINE" if online is False else "CONNECTING")
    return f"{state} {endpoint or MISSING} {protocol or MISSING}  {age(seconds)}  {num(latency)} ms"


def timing(coin, clock, achieved, next_ms):
    u,d=clock or [None,None]
    return (f"{coin} User {age(u/1000 if u is not None else None)} Dev {age(d/1000 if d is not None else None)}"
            f" Achieved {num(achieved)}% Next Dev {age(math.ceil(next_ms/1000) if next_ms is not None else None)}")


def header(v, z0_login=None):
    p=v["pearl"]
    wallets=v.get("wallets",{})
    z0_label = "Z0" + (wallets.get("z0") or MISSING)
    if not wallets.get("z0") and z0_login:
        z0_label = f"Z0 ID {z0_login}"
    gpus=v.get("gpus") or []
    watts=total([(g or {}).get("power") for g in gpus]) if len(gpus)==len(v["hs"]) else None
    za=v.get("averages") or []
    zavg=[total(za[i]) if i<len(za) else None for i in range(4)]
    unknown=[None]*4
    zcomplete=(v.get("complete") or [])+[False]*4
    prl_url=urlsplit(p.get("pool",""))
    transport={"stratum+tcp":"Stratum/TCP","stratum+ssl":"Stratum/TLS"}.get(prl_url.scheme)
    blocks=v.get("blocks") or [None,None]
    zdev=v.get("developer_ar") or [None,None]
    pdev=p["developer"]
    zfee=display_terms(v.get("fee") or MISSING)
    pfee=display_terms(p.get("fee") or MISSING)
    def ar(pair): return "/".join(num(n,0) for n in pair[:2])
    return [
        [f"Mega-Duo v{PACKAGE_VERSION}",f"QPoW/cuda {age(v.get('z0_uptime'))}",
         f"PearlHash/cuda {age(p.get('uptime'))}",v.get("worker_name") or v.get("rig") or MISSING,
         z0_label,"Pearl"+(wallets.get("pearl") or MISSING)],
        [performance("Z0",total(v["hs"]),watts),performance("Pearl",total(p.get("hs")),watts),"Fee "+zfee],
        [shares("Z0",v.get("ar"),v.get("stale")),shares("Pearl",p["user"],p.get("stale")),
         f"Blocks Z0 {num(blocks[0],0)}  Quantus {num(blocks[1],0)} Pearl {num(p.get('blocks'),0)}"],
        [windows("Z0",[None,None,v.get("pool_1h"),None],zavg,zcomplete),
         windows("Pearl",unknown,p.get("averages",unknown),p.get("complete",[False]*4))+"  *partial ~local"],
        [connection(v.get("connected"),v.get("pool"),v.get("transport"),v.get("connection_secs"),v.get("latency_ms")),
         connection(p.get("connected"),prl_url.netloc,transport,p.get("connection_secs"),p.get("latency_ms"))],
        [f"Z0 Diff {diff(v.get('difficulty'))}  Last job {age(v.get('job_age'))}  Last accepted {age(v.get('share_age'))}",
         f"Pearl Diff {diff(p.get('difficulty'))}  Last job {age(p.get('job_age'))}  Last accepted {age(p.get('share_age'))}"],
        [f"Z0 Dev A/R {ar(zdev)}  {zfee}",f"Pearl Dev A/R {ar(pdev)}  {pfee}",
         "GPU unattributed "+num(v.get("gpu_unassigned"),0)],
        [timing("Z0",v.get("active_ms"),v.get("fee_achieved_pct"),v.get("fee_next_ms")),
         timing("Pearl",p.get("active_ms"),p.get("fee_achieved_pct"),p.get("fee_next_ms"))],
    ]
