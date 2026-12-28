"""Resolve two independent flight-sheet identities without shell evaluation."""
import json
import os
import re
import shlex
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

DEFAULT_Z0_PERCENT = 7


def field(value, label, required=True):
    if not isinstance(value, str) or len(value)>512 or any(ord(c)<32 or ord(c)==127 for c in value):
        raise ValueError("Invalid "+label)
    if required and (not value or "%" in value or value.startswith("-") or any(c.isspace() for c in value)):
        raise ValueError("Missing or unresolved "+label)
    return value

def endpoint(value, coin):
    raw=field(value,"pool URL")
    if "://" not in raw:
        raw="stratum+tcp://"+raw
    u=urlsplit(raw)
    scheme={"ssl":"stratum+ssl","tls":"stratum+ssl","tcp":"stratum+tcp","stratum+tls":"stratum+ssl"}.get(u.scheme,u.scheme)
    discovery=coin=="z0" and scheme=="https"
    if not (discovery or scheme in ("stratum+tcp","stratum+ssl")) or not u.hostname or u.username is not None or u.query or u.fragment or "\\" in raw:
        raise ValueError("Invalid pool URL for "+coin)
    if not discovery and (not u.port or u.path not in ("","/")):
        raise ValueError("Stratum requires a host and port")
    return urlunsplit((scheme,u.netloc,u.path.rstrip("/"),"",""))

WORKER_TOKEN = re.compile(r"%worker_name%", re.IGNORECASE)

def resolve_worker(value, env):
    if not isinstance(value, str) or not WORKER_TOKEN.search(value):
        return value
    name = env.get("WORKER_NAME")
    if not name:
        path = Path(env.get("RIG_CONF") or "/hive-config/rig.conf")
        try:
            with path.open() as conf:
                for line in conf:
                    match = re.match(r"^\s*(?:export\s+)?WORKER_NAME=(.*)$", line)
                    if match:
                        words = shlex.split(match[1], comments=True)
                        name = words[0] if len(words) == 1 else None
        except (OSError, ValueError, UnicodeError):
            name = None
    if not name:
        raise ValueError("HiveOS WORKER_NAME is unavailable for %WORKER_NAME%")
    return WORKER_TOKEN.sub(lambda _: name, value)

def from_sheet(env):
    extra=json.loads(env.get("CUSTOM_USER_CONFIG") or "{}")
    keys={"z0_pool","z0_login","z0_worker","z0_password","pearl_worker","gpu","pearl_wallet","z0_wallet","z0_percent"}
    if not isinstance(extra,dict) or extra.keys()-keys:
        raise ValueError("Unexpected extra configuration")
    template=field(env.get("CUSTOM_TEMPLATE",""),"Pearl wallet or account",False)
    if "pearl_worker" in extra:
        pearl_user,pearl_worker=template,extra["pearl_worker"]
    else:
        pearl_user,sep,pearl_worker=template.rpartition(".")
        if not sep: raise ValueError("Supply wallet.worker or a separate pearl_worker")
    cfg={}
    if "z0_percent" in extra:
        percent = extra["z0_percent"]
        if type(percent) is not int or not 1 <= percent <= 25:
            raise ValueError("z0_percent must be an integer from 1 through 25")
        cfg["z0_percent"] = percent
    for coin,url,login,worker,password in [
        ("pearl",env.get("CUSTOM_URL",""),pearl_user,pearl_worker,env.get("CUSTOM_PASS","")),
        ("z0",extra.get("z0_pool",""),extra.get("z0_login",""),extra.get("z0_worker","%worker_name%"),extra.get("z0_password",""))]:
        worker=field(resolve_worker(worker,env),coin+" worker")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}",worker): raise ValueError("Invalid "+coin+" worker")
        cfg[coin]=dict(pool=endpoint(url,coin),login=field(login,coin+" login"),worker=worker,password=field(password,coin+" password",False))
    for coin,prefix in (("pearl","prl1"),("z0","z01")):
        login=cfg[coin]["login"]
        pattern=prefix+r"[a-z0-9]{20,100}"
        wallet=extra.get(coin+"_wallet")
        if wallet is not None and (not isinstance(wallet,str) or not re.fullmatch(pattern,wallet)):
            raise ValueError("Invalid "+coin+" display wallet")
        if re.fullmatch(pattern,login):
            if wallet is not None and wallet!=login:
                raise ValueError("Display wallet differs from the "+coin+" payout login")
            wallet=login
        cfg[coin]["wallet"]=wallet
    if cfg["z0"]["pool"].startswith("https://") and cfg["z0"]["password"]:
        raise ValueError("Z0 discovery does not use a Stratum password")
    selection=extra.get("gpu", "all")
    if selection == "all":
        cfg["gpu"] = "all"
        return cfg
    selectors=selection if isinstance(selection,list) else [selection]
    selectors=[str(item) for item in selectors]
    if not selectors or len(set(selectors))!=len(selectors) or any(
            not re.fullmatch(r"(?:[0-9]+|GPU-[a-fA-F0-9-]{36})", item) for item in selectors):
        raise ValueError("Invalid GPU selection")
    cfg["gpu"]=selectors if isinstance(selection,list) else selectors[0]
    return cfg

def save(path,data):
    import tempfile
    with tempfile.NamedTemporaryFile(mode="w",dir=path.parent,delete=False) as tmp:
        json.dump(data,tmp)
    os.replace(tmp.name,path)

def commands(root,directory,cfg):
    p,z=cfg["pearl"],cfg["z0"]
    q=json.dumps
    config=directory/"pearl.toml"
    config.write_text('schema_version = 1\n[pool]\nurls = ['+q(p["pool"])+']\nuser = '+q(p["login"])+'\nworker = '+q(p["worker"])+'\npassword = '+q(p["password"])+'\n')
    identity=z["login"]+"."+z["worker"]
    if z["pool"].startswith("https://"):
        zargs=["--pool-site",z["pool"]]
        if z["login"].startswith("z01"):
            zargs.extend(["--address",z["login"],"--rig",z["worker"]])
        else:
            zargs.extend(["--account",identity])
    else:
        zargs=["--pool",z["pool"],"--account",identity]
    suffix = ".exe" if os.name == "nt" else ""
    return {"z0":[str(root/("z0"+suffix)),*zargs,"--engine","cuda","--gpu-batch","524288","--no-color","--no-banner"],
            "pearl":[str(root/("pearl"+suffix)),"-c",str(config),"--devices",",".join(str(i) for i in range(len(cfg["gpu"]) if isinstance(cfg["gpu"], list) else 1)),"--disable-gpu-amd","--no-internal-nvml",
                     "--no-reset-on-exit","--strict-thermals","--dns-over-https","off","--api-port","0",
                     "--max-gpu-restarts","0","--status-interval","5","--state-dir",str(directory/"pearl-state")]}

if __name__=="__main__":
    path=Path(sys.argv[1])
    try: save(path,from_sheet(os.environ))
    except (KeyError,TypeError,ValueError) as exc:
        path.unlink(missing_ok=True)
        raise SystemExit("Invalid dual flight sheet: "+str(exc))
