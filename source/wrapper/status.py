"""One rig view, with independent pool acknowledgements and work units per coin."""
from collections import OrderedDict
from datetime import datetime, timezone
from html import escape
from pathlib import Path
import re
import time
import math
from header import PACKAGE_VERSION, diff, display_terms

def now():
    return datetime.now(timezone.utc).strftime("%H:%M:%S")

class RigState(dict):
    """Keep receipt correlation local to this run, outside published stats."""
    def __init__(self, fields):
        super().__init__(fields)
        self.pearl_jobs = OrderedDict()


def initial(cfg):
    state=RigState({"events":[],"running":True,"timestamp":int(time.time()),"uptime":0,"temp":0,"fan":0,"bus":0})
    count=len(cfg["gpu"]) if isinstance(cfg.get("gpu"),list) else 1
    for coin in ("pearl","z0"):
        state[coin]={"worker":cfg[coin]["worker"],"pool":cfg[coin]["pool"],"wallet":cfg[coin].get("wallet"),"phase":"Connecting","jobs":0,
                     "user":[0,0],"developer":[0,0],"hs":0,"rates":[0]*count,"rate_timestamp":0,"last":"—"}
    return state

def refresh_rates(state, current):
    # Pearl emits a summary every five seconds. Z0 timestamps its file every second.
    for coin in ("pearl", "z0"):
        row = state[coin]
        stamp = row["rate_timestamp"]
        if not isinstance(stamp, (float, int)) or not 0 <= current - stamp < 20:
            row["hs"] = 0
            row["rates"] = [0]*len(row["rates"])

def observe_z0_stats(row, sample):
    rates = sample.get("hs")
    count=len(row["rates"])
    valid=(isinstance(rates,list) and len(rates)==count and sample.get("connected") is not False
           and all(isinstance(v,(int,float)) and math.isfinite(v) and v>=0 for v in rates))
    rates=rates if valid else [0]*count
    row.update(hs=sum(rates), rates=rates, rate_timestamp=sample.get("timestamp"))
    for key, source in (("user", "ar"), ("developer", "developer_ar")):
        counts = sample.get(source)
        if isinstance(counts, list) and len(counts) >= 2:
            row[key] = counts[:2]

def record(s,coin,kind,detail,stamp=None):
    s["events"].insert(0,[stamp or now(),coin,kind,detail])
    del s["events"][24:]

def pci_key(value):
    """Normalize the domain width used by NVML and the Pearl engine."""
    match = re.fullmatch(r"([0-9a-f]+):([0-9a-f]{2}:[0-9a-f]{2}\.[0-7])", value.lower())
    if match:
        return f"{int(match[1],16):04x}:{match[2]}"


# Only forward known Stratum messages. Raw tracing fields can contain login data.
PEARL_POOL_MESSAGES = (
    ("authorized Pearl Stratum v2 session", "Connected via Pearl Stratum v2"),
    ("authorized legacy Stratum V1 session", "Connected via Stratum V1"),
    ("pool connect/authorize failed", "Pool connection or authorization failed"),
    ("Stratum session ended unexpectedly", "Pool session ended, reconnect scheduled"),
    ("Pearl fee login unavailable", "Dev login unavailable, restoring user"),
    ("primary pool recovered", "Primary pool recovered, switching back"),
    ("switching to failover pool", "Switching to failover pool"),
    ("updated Pearl mining geometry", "Pool updated mining parameters"),
    ("pool message", "Pool sent a message"),
)


def pearl_pool_info(line):
    match = re.search(r"\btominer_stratum::(?:failover|session):\s+(.+)", line)
    if match:
        body = match[1]
        if body.startswith("Pearl authorized session payee="):
            role = re.match(r"Pearl authorized session payee=(user|developer)\b", body)
            if role:
                return "Authorized " + ("Dev" if role[1] == "developer" else "user") + " session"
        for prefix, detail in PEARL_POOL_MESSAGES:
            if body.startswith(prefix):
                return detail


def pearl_event_detail(state, line, kind, role, job_diff=None):
    job = re.search(r"\bjob_number=(\d+)\b", line)
    generation = int(job[1]) if job else None
    if kind == "Job":
        number = state["pearl"]["jobs"]
        if generation is not None:
            state.pearl_jobs[generation] = (number, role)
            if len(state.pearl_jobs) > 1024:
                state.pearl_jobs.popitem(last=False)
        message = f"JOB #{number}"
        if job_diff is not None:
            message += f"  Diff {diff(job_diff)}"
        if generation is not None and generation != number:
            message += f"  engine gen {generation}"
        return message, role
    if generation is None:
        number = None
    else:
        number, role = state.pearl_jobs.get(generation, (None, "Unknown"))
    pci = re.search(r"\bpci=([a-fA-F0-9:.]+)\b", line)
    device = state.get("gpu_indices", {}).get(pci_key(pci[1])) if pci else None
    gpu = str(device) if device is not None else "—"
    label = number if number is not None else "—"
    message = f"{kind.upper()} {role.lower()} job #{label} GPU {gpu}"
    latency = re.search(r"\back_ms=(\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)(?=\s|$)", line)
    if latency and math.isfinite(ms := float(latency[1])):
        message += f" {ms:.2f} ms"
    if generation is not None and generation != number:
        message += f"  engine gen {generation}"
    return message, role


def observe(s,coin,line):
    row=s[coin]
    # Preserve receipt time even when a monitor poll batches several events.
    stamp=now()
    sampled=time.time()
    if coin=="pearl":
        parsed=re.match(r"^\d{4}-\d{2}-\d{2}T(\d{2}:\d{2}:\d{2})",line)
        if parsed:
            stamp=parsed[1]
            try:
                sampled=datetime.fromisoformat(line.split()[0].replace("Z","+00:00")).timestamp()
            except ValueError:
                pass
    elif re.match(r"^\d{10} ",line):
        stamp=datetime.fromtimestamp(int(line[:10]),timezone.utc).strftime("%H:%M:%S")
    if coin=="pearl":
        if "Pearl authorized session payee=" in line:
            row["phase"]="Developer" if "payee=developer" in line else "User"
        if "Pearl authorized session payee=" in line or "connected=true" in line:
            if not row.get("connected"):
                row["connected_since"]=sampled
            row["connected"]=True
        elif "connected=false" in line:
            row.update(connected=False,connected_since=None)
        line_diff = None
        if "status summary" in line or "received new mining job" in line:
            difficulty=re.search(r"\bdiff=(?:Some\()?([0-9.eE+-]+)",line)
            if difficulty:
                try:
                    value=float(difficulty[1])
                    if math.isfinite(value) and value>=0:
                        line_diff = row["difficulty"] = value
                except ValueError:
                    pass
            stale=re.search(r"\bstale=(\d+)",line)
            if stale: row["stale"]=int(stale[1])
        if "received new mining job" in line: kind="Job"
        elif "share ACCEPTED by pool" in line: kind="Accepted"
        elif "share REJECTED by pool" in line: kind="Rejected"
        else:
            matches=re.findall(r"GPU(\d+)=(\d+(?:\.\d+)?)([TGMK]?)H/s",line)
            if matches:
                rates=[0]*len(row["rates"])
                for idx,value,unit in matches:
                    hs=float(value)*1000**" KMGT".index(unit or " ")
                    if int(idx)<len(rates) and math.isfinite(hs) and "connected=false" not in line:
                        rates[int(idx)]=hs
                row.update(hs=sum(rates),rates=rates,rate_timestamp=sampled)
            info = pearl_pool_info(line)
            if info:
                record(s, coin, "Info", info, stamp)
                return s["events"][0]
            return
    else:
        if "session connecting" in line:
            row["phase"]="Developer" if "DEVELOPER 2%" in line else "User"
        if re.search(r"\bJOB #",line): kind="Job"
        elif re.search(r"\bACCEPTED (user|developer) job",line,re.I): kind="Accepted"
        elif re.search(r"\bREJECTED (user|developer) job",line,re.I): kind="Rejected"
        else: return
    if kind=="Job":
        row["jobs"]+=1
        row["last_job"]=stamp
        row["job_time"]=sampled
    if coin=="pearl":
        detail, owner = pearl_event_detail(s,line,kind,row["phase"],line_diff)
    else:
        detail, owner = row["phase"]+" session", row["phase"]
    if kind!="Job":
        role=owner.lower()
        if coin=="pearl" and role in ("user","developer"): row[role][kind=="Rejected"]+=1
        if kind=="Accepted": row.update(last=stamp,accepted_time=sampled)
    record(s,coin,kind,detail,stamp)
    return s["events"][0]

def rate(hs):
    for unit,divisor in [("TH/s",1e12),("GH/s",1e9),("MH/s",1e6),("kH/s",1e3)]:
        if hs>=divisor: return f"{hs/divisor:,.2f} {unit}"
    return f"{hs:.2f} H/s"

def page(state, rig, preview=False):
    cards=[]
    for coin,title,algo in [("pearl","Pearl","PearlHash"),("z0","Z0","QPoW")]:
        v=state[coin]
        e=lambda k: escape(str(v[k]))
        u,d=v['user'],v['developer']
        cards.append(f"""<section class="{coin}"><div class="top"><h2>{title}</h2><span>{algo}</span></div>
        <div class="rate">{rate(v['hs'])}</div><small>Miner-reported hashrate</small>
        <dl><dt>Worker</dt><dd>{e('worker')}</dd><dt>Pool</dt><dd>{e('pool')}</dd>
        <dt>Session</dt><dd>{escape(display_terms(v['phase']))}</dd><dt>Jobs received</dt><dd>{e('jobs')}</dd>
        <dt>Last acceptance (UTC)</dt><dd>{e('last')}</dd></dl>
        <table><tr><th>Shares</th><th>Accepted</th><th>Rejected</th></tr>
        <tr><td>User</td><td>{u[0]}</td><td>{u[1]}</td></tr><tr><td>Dev</td><td>{d[0]}</td><td>{d[1]}</td></tr></table></section>""")
    rows="".join("<tr>"+"".join("<td>"+escape(str(x))+"</td>" for x in (t,c.upper(),k,display_terms(m)))+"</tr>" for t,c,k,m in state["events"][:8])
    if not rows: rows='<tr><td colspan="4">Waiting for a pool event</td></tr>'
    html=(Path(__file__).with_name("dashboard.html")).read_text()
    return (html.replace("{{version}}",PACKAGE_VERSION).replace("{{refresh}}",'' if preview else '<meta http-equiv="refresh" content="5">')
            .replace("{{mode}}","Preview · sample data" if preview else ("Running" if state["running"] else "Stopped"))
            .replace("{{rig}}",escape(rig)).replace("{{uptime}}",time.strftime("%H:%M:%S",time.gmtime(state["uptime"])))
            .replace("{{cards}}","".join(cards)).replace("{{events}}",rows))

def preview():
    cfg={"pearl":{"worker":"Example-Rig","pool":"stratum+tcp://ca.pearlski.jetskipool.ai:6970"},
         "z0":{"worker":"Example-Rig","pool":"stratum+tcp://z0.rabidmining.com:23335"}}
    state=initial(cfg)
    state["uptime"]=508
    for coin,hs,jobs,accepted,last in [("pearl",44.96e12,5,1,"23:48:58"),("z0",943718,80,3,"23:47:22")]:
        state[coin].update(hs=hs,jobs=jobs,user=[accepted,0],last=last,phase="User")
    for t,c,k in [("23:46:56","z0","Accepted"),("23:47:03","z0","Accepted"),("23:47:22","z0","Accepted"),("23:48:58","pearl","Accepted"),("23:49:29","pearl","Job")]:
        record(state,c,k,"User session",t)
    return page(state,"Example-Rig",True)
if __name__=="__main__": print(preview())
