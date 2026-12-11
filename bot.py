"""
psn profile bot
discord.py psnawp-api python-dotenv Pillow aiohttp

.env needs DISCORD_TOKEN + NPSSO
ops.json = operator ids
BOT_DEBUG=1 for spam
"""

from __future__ import annotations

import asyncio, json, logging, os, re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    import discord
    from discord import app_commands
    from psnawp_api import PSNAWP
    from psnawp_api.core import psnawp_exceptions as psnexc
    import requests
except ModuleNotFoundError as e:
    print("missing package:", e.name)
    print("pip install -U discord.py psnawp-api python-dotenv Pillow aiohttp requests")
    input("\npress enter...")
    raise SystemExit(1)

def _exc(*names):
    for n in names:
        c=getattr(psnexc,n,None)
        if isinstance(c,type): return c
    return getattr(psnexc,"PSNAWPException",Exception)

NotFound=_exc("PSNAWPNotFoundError","PSNAWPNotFound")
AuthErr=_exc("PSNAWPAuthenticationError","PSNAWPAuthenticationFailed","PSNAWPAuthenticationException")

CONN_ERR=(requests.exceptions.ConnectionError,ConnectionResetError,ConnectionAbortedError,ConnectionRefusedError,OSError)

try:
    from dotenv import set_key
except:
    set_key=None

def load_env():
    paths=[Path(__file__).resolve().with_name(".env"),Path.cwd()/".env"]
    seen=set()
    for p in paths:
        r=str(p.resolve())
        if r in seen or not p.is_file(): continue
        seen.add(r)
        try: lines=p.read_text(encoding="utf-8-sig").splitlines()
        except OSError as e:
            print("cant read %s: %s"%(p,e))
            continue
        for ln in lines:
            ln=ln.strip()
            if not ln or ln.startswith("#") or "=" not in ln: continue
            if ln.lower().startswith("export "): ln=ln[7:].lstrip()
            k,v=ln.split("=",1)
            k=k.strip(); v=v.strip().strip('"').strip("'")
            if k and k not in os.environ: os.environ[k]=v

load_env()

TOKEN=next((os.getenv(k,"").strip() for k in ("DISCORD_TOKEN","DISCORD_BOT_TOKEN","BOT_TOKEN","TOKEN") if os.getenv(k,"").strip()),"")
NPSSO=next((os.getenv(k,"").strip() for k in ("PSN_NPSSO","NPSSO","PSN_TOKEN") if os.getenv(k,"").strip()),"")

DEBUG=os.getenv("BOT_DEBUG","").strip() not in ("","0")
logging.basicConfig(level=logging.DEBUG if DEBUG else logging.ERROR,format="%(levelname)s: %(message)s")
log=logging.getLogger("psnbot")
if not DEBUG: logging.getLogger("discord").setLevel(logging.CRITICAL)

SEARCH_F=Path(__file__).with_name("psn_search_counts.json")
OPS_F=Path(__file__).with_name("ops.json")

def load_ops():
    try:
        d=json.loads(OPS_F.read_text(encoding="utf-8"))
        return {int(x) for x in d.get("ops",[])}
    except: return set()

def save_ops(ids):
    OPS_F.write_text(json.dumps({"ops":sorted(ids)},indent=2),encoding="utf-8")

ops=load_ops()
if not OPS_F.exists():
    try: save_ops(ops)
    except: log.error("ops.json create failed")

def is_op(uid): return uid in ops

# emojis - change ids if u want
E={
    "pc":"<:_pc:1371452983472160861>",
    "default":"<:default:1456917064169033892>",
    "friends":"<:friends:1456920141936853072>",
    "gold":"<:gold:1456916916324143179>",
    "level":"<:level:1456920340419706984>",
    "plat":"<:plat:1456916957789163591>",
    "psn":"<:psn:1371453232395849728>",
    "psplus":"<:psplus:1456916803690430618>",
    "silver":"<:silver:1456916887391699039>",
    "totaltrophies":"<:totaltrophies:1456920445667377263>",
    "verified":"<:verified:1456917190879215661>",
    "creation":"<:CREATION:1579739468670304277>",
    "game_total":"<:GAME_total:1579739625839140975>",
    "about_me":"<:about_me:1579739224243179520>",
    "games":"<:games:1456920579096580227>",
    "hex":"<:hex_acc:1579740017037680741>",
    "ps5":"<:icon_PS5:1579740167655268374>",
    "ps4":"<:icon_PS4:1579753893729144862>",
    "follower":"<:icon_follower:1579739404417638491>",
    "following":"<:icon_following:1579739369986588672>",
    "profile_color":"<:profil_color:1579740110558199839>",
    "bronze":"<:bronze:1456916854026145865>",
    "offline":"<:offline:1579749902785978482>",
    "online":"<:online:1579749863778689084>",
    "last_activity":"<:last_activity:1579748142658879621>",
    "last_trophy":"<:last_trophy:1579750239630397542>",
    "favorite_game":"⭐",
    "playtime":"⏱️",
}

psn=None

def bump(oid):
    try:
        d=json.loads(SEARCH_F.read_text(encoding="utf-8"))
        if not isinstance(d,dict): d={}
    except: d={}
    k=oid.casefold()
    d[k]=int(d.get(k,0))+1
    try: SEARCH_F.write_text(json.dumps(d,indent=2,ensure_ascii=False),encoding="utf-8")
    except: log.error("search count write fail")
    return d[k]

def tohex(aid):
    try: return format(int(aid),"016X")
    except: return str(aid)

def flag(c):
    c=(c or "").upper()
    if len(c)!=2 or not c.isalpha(): return ""
    return "".join(chr(127397+ord(x)) for x in c)

def lang_stuff(p,leg):
    cands=[p.get("primaryLanguage"),p.get("language"),leg.get("primaryLanguage"),leg.get("language"),
           p.get("languagesUsed"),p.get("languages"),leg.get("languagesUsed"),leg.get("languages")]
    def unpack(v):
        if isinstance(v,str):
            t=v.strip()
            loc=t if re.fullmatch(r"[a-zA-Z]{2,3}[-_][a-zA-Z]{2}",t) else None
            return t or None,loc,False
        if isinstance(v,dict):
            prim=bool(v.get("isPrimary") or v.get("primary") or v.get("isDefault"))
            raw=(v.get("languageName") or v.get("displayName") or v.get("language") or
                 v.get("name") or v.get("languageCode") or v.get("locale") or v.get("code"))
            if raw is None: return None,None,prim
            t=str(raw).strip()
            loc=t if re.fullmatch(r"[a-zA-Z]{2,3}[-_][a-zA-Z]{2}",t) else None
            reg=v.get("region") or v.get("countryCode") or v.get("country")
            if reg and re.fullmatch(r"[a-zA-Z]{2}",str(reg)): loc=f"{t}-{reg}" if not loc else loc
            return t,loc,prim
        if isinstance(v,list):
            for it in v:
                t,loc,prim=unpack(it)
                if t and prim: return t,loc,True
            for it in v:
                t,loc,_=unpack(it)
                if t: return t,loc,False
        return None,None,False
    names={"en":"English","ja":"Japanese","fr":"French","de":"German","es":"Spanish",
           "it":"Italian","pt":"Portuguese","ko":"Korean","zh":"Chinese","ru":"Russian","nl":"Dutch","pl":"Polish"}
    for c in cands:
        t,loc,_=unpack(c)
        if t:
            reg=None
            if loc:
                m=re.search(r"[-_]([a-zA-Z]{2})$",loc)
                if m: reg=m.group(1).upper()
            base=t.split("-",1)[0].split("_",1)[0].lower()
            return names.get(base,t),reg
    return "—",None

def gv(obj,*ns,default=None):
    for n in ns:
        if isinstance(obj,dict) and n in obj: return obj[n]
        v=getattr(obj,n,None)
        if v is not None: return v
    return default

def nested(data,keys):
    if isinstance(data,dict):
        for k,v in data.items():
            if str(k).casefold() in keys and v not in (None,""): return v
        for v in data.values():
            f=nested(v,keys)
            if f not in (None,""): return f
    elif isinstance(data,list):
        for v in data:
            f=nested(v,keys)
            if f not in (None,""): return f
    return None

def banner(data):
    want={"backgroundimageurl","backgroundurl","bannerurl","coverimageurl",
          "profilebackgroundimage","profilebackgroundimageurl","backgroundimage","coverimage","banner"}
    def pull(v):
        if isinstance(v,str):
            s=v.strip()
            if s.startswith(("https://","http://")) and any(x in s.lower() for x in (".jpg",".jpeg",".png",".webp","image","background","banner")):
                return s
        elif isinstance(v,dict):
            for k in ("url","imageUrl","imageURL","uri","href","value"):
                r=pull(v.get(k))
                if r: return r
            for n in v.values():
                r=pull(n)
                if r: return r
        elif isinstance(v,list):
            for n in v:
                r=pull(n)
                if r: return r
        return None
    def walk(n):
        if isinstance(n,dict):
            for k,v in n.items():
                if str(k).casefold() in want:
                    r=pull(v)
                    if r: return r
            for v in n.values():
                r=walk(v)
                if r: return r
        elif isinstance(n,list):
            for v in n:
                r=walk(v)
                if r: return r
        return None
    return walk(data)

def norm_col(v):
    if isinstance(v,int): return v if 0<=v<=0xFFFFFF else None
    if isinstance(v,dict):
        try:
            r=int(v.get("r",v.get("red"))); g=int(v.get("g",v.get("green"))); b=int(v.get("b",v.get("blue")))
            if all(0<=x<=255 for x in (r,g,b)): return (r<<16)|(g<<8)|b
        except: return None
    if isinstance(v,str):
        s=v.strip().lstrip("#")
        if re.fullmatch(r"[0-9a-fA-F]{6}",s): return int(s,16)
        if re.fullmatch(r"[0-9a-fA-F]{8}",s): return int(s[-6:],16)
    return None

def fetch(url):
    from urllib.request import Request,urlopen
    req=Request(url,headers={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36","Accept":"image/avif,image/webp,image/apng,image/*,*;q=0.8"})
    with urlopen(req,timeout=15) as r:
        data=r.read(12*1024*1024+1)
    if len(data)>12*1024*1024:
        log.debug("img too big %s",url)
        return None
    return data

async def get_img(url):
    if not url or not isinstance(url,str): return None
    try: return await asyncio.to_thread(fetch,url)
    except Exception as e:
        log.debug("dl fail %s %s %s",url,type(e).__name__,e)
        return None

def pick_col(payload):
    import colorsys,io
    from PIL import Image
    with Image.open(io.BytesIO(payload)) as src: img=src.convert("RGBA")
    img.thumbnail((160,160))
    raw=img.tobytes()
    buckets={}
    total=0
    for i in range(0,len(raw),4):
        r,g,b,a=raw[i],raw[i+1],raw[i+2],raw[i+3]
        if a<128: continue
        total+=1
        key=(r>>5,g>>5,b>>5)
        if key in buckets:
            buckets[key][0]+=1; buckets[key][1]+=r; buckets[key][2]+=g; buckets[key][3]+=b
        else: buckets[key]=[1,r,g,b]
    if not total: return None
    scored=[]
    for cnt,rs,gs,bs in buckets.values():
        r,g,b=rs/cnt,gs/cnt,bs/cnt
        _,sat,val=colorsys.rgb_to_hsv(r/255,g/255,b/255)
        w=cnt*(0.2+sat)**1.5
        if val<0.12: w*=0.15
        elif val>0.95 and sat<0.1: w*=0.3
        scored.append((w,cnt/total,(r,g,b)))
    good=[x for x in scored if x[1]>=0.03]
    best=max(good or scored,key=lambda x:x[0])
    r,g,b=[int(round(c)) for c in best[2]]
    return (r<<16)|(g<<8)|b

async def dom_col(url):
    data=await get_img(url)
    if not data: return None
    try: c=await asyncio.to_thread(pick_col,data)
    except ImportError:
        log.error("need Pillow")
        return None
    except:
        log.error("color fail %s",url)
        return None
    if c is not None: log.debug("got #%06X from %s",c,url)
    return c

async def try_cover(urls):
    for u in urls:
        data=await get_img(u)
        if not data: continue
        try: c=await asyncio.to_thread(pick_col,data)
        except Exception as e:
            log.debug("bad img %s %s",u,e)
            continue
        log.debug("cover ok %s %s",u,"#%06X"%c if c is not None else None)
        return u,c
    return None,None

def fdt(v):
    if not v: return None
    if isinstance(v,datetime): dt=v
    else:
        try: dt=datetime.fromisoformat(str(v).replace("Z","+00:00"))
        except: return str(v)
    if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

def txt(v,fb="—",lim=1024):
    if v is None: return fb
    s=str(v).strip()
    return s[:lim] if s else fb

def play_fmt(d):
    if not isinstance(d,timedelta): return "—"
    m=int(d.total_seconds()//60)
    return "%dh %dm"%(m//60,m%60)

def play_stats(titles):
    tot=timedelta(0)
    recent=None
    fav=None
    for t in titles:
        d=gv(t,"play_duration",default=None)
        if not isinstance(d,timedelta): d=timedelta(0)
        tot+=d
        p=gv(t,"last_played_date_time",default=None)
        if p and (recent is None or p>recent[0]): recent=(p,t)
        if fav is None or d>fav[0]: fav=(d,t)
    out={"total_games":str(len(titles)),"total_playtime":play_fmt(tot) if tot else "—","recent_game":"—","favorite_game":"—"}
    if recent:
        n=txt(gv(recent[1],"name","title_name"),"Unknown game",200)
        out["recent_game"]="%s\n<t:%d:R>"%(n,int(recent[0].timestamp()))
    if fav and fav[0]:
        n=txt(gv(fav[1],"name","title_name"),"Unknown game",200)
        out["favorite_game"]="%s\n%s"%(n,play_fmt(fav[0]))
    return out

ASIZES={"xl":5,"l":4,"m":3,"s":2,"xs":1}

def is_gif(u): return u.lower().split("?")[0].endswith(".gif")

def get_av(p,leg):
    found=[]
    for a in p.get("avatars") or []:
        if isinstance(a,dict) and a.get("url"):
            found.append((ASIZES.get(str(a.get("size","")).lower(),0),str(a["url"])))
    for a in leg.get("avatarUrls") or []:
        if isinstance(a,dict) and a.get("avatarUrl"):
            found.append((ASIZES.get(str(a.get("size","")).lower(),0),str(a["avatarUrl"])))
    if not found: return None
    pool=[x for x in found if is_gif(x[1])] or found
    return max(reversed(pool),key=lambda x:x[0])[1]

intents=discord.Intents.default()
bot=discord.Client(intents=intents)
tree=app_commands.CommandTree(bot)

psn_status="no NPSSO"

# reconnection if idle
async def get_client(force=False):
    global psn,NPSSO
    if psn is None or force:
        if not NPSSO: raise AuthErr("no npsso")
        psn=PSNAWP(NPSSO)
    return psn

async def psn_retry(fn,tries=2):
    global psn
    last=None
    for i in range(tries+1):
        try:
            c=await get_client(force=i>0)
            return await fn(c)
        except CONN_ERR as e:
            last=e
            log.warning("conn reset %d %s",i+1,e)
            psn=None
            if i==tries: raise
            await asyncio.sleep(0.8*(i+1))
    raise last

@bot.event
async def on_ready():
    try:
        synced=await tree.sync()
        cmds=", ".join("/%s"%c.name for c in synced) or "none"
    except Exception as e:
        cmds="sync fail (%s)"%type(e).__name__
    # clear terminal then print status
    print("\033[2J\033[H",end="")
    print("\033[92mOnline: %s\033[0m"%bot.user)
    nstat="Valid" if psn_status=="ok" else "Invalid"
    ncol="\033[92m" if psn_status=="ok" else "\033[91m"
    print("\033[94mNPSSO: %s%s\033[0m"%(ncol,nstat))
    print("\033[38;5;208mActive Slash Commands:  /psn, /hex, /change-env, /add-op, /list-ops\033[0m")

@tree.command(name="psn",description="Full PSN profile lookup")
@app_commands.allowed_contexts(guilds=True,dms=True,private_channels=True)
@app_commands.allowed_installs(guilds=True,users=True)
@app_commands.describe(username="PSN Online ID")
async def psn_cmd(interaction:discord.Interaction,username:str):
    global psn
    await interaction.response.defer(thinking=True)
    username=username.strip()
    if not username:
        await interaction.followup.send("need a name")
        return

    async def _do(c):
        u=c.user(online_id=username)
        aid=str(u.account_id)
        oid=u.online_id
        hx=tohex(aid)
        cnt=bump(oid)
        p={}; leg={}
        try: p=u.profile() or {}
        except Exception as e: log.debug("profile fail %s %s",oid,e)
        try:
            tmp=u.get_profile_legacy() or {}
            leg=tmp.get("profile",tmp)
        except Exception as e: log.debug("legacy fail %s %s",oid,e)
        plat=gold=silv=bron=tot=0
        lvl="?"; prog=0
        try:
            s=u.trophy_summary()
            if s:
                lvl=gv(s,"trophy_level","level",default="?")
                prog=gv(s,"progress",default=0) or 0
                earned=gv(s,"earned_trophies")
                if earned:
                    plat=int(gv(earned,"platinum",default=0) or 0)
                    gold=int(gv(earned,"gold",default=0) or 0)
                    silv=int(gv(earned,"silver",default=0) or 0)
                    bron=int(gv(earned,"bronze",default=0) or 0)
                    tot=plat+gold+silv+bron
        except Exception as e:
            log.debug("trophy fail %s %s",oid,e)
            ts=leg.get("trophySummary",{}) or {}
            earned=ts.get("earnedTrophies",{}) or {}
            lvl=ts.get("level","?")
            prog=ts.get("progress",0)
            plat=int(earned.get("platinum",0) or 0)
            gold=int(earned.get("gold",0) or 0)
            silv=int(earned.get("silver",0) or 0)
            bron=int(earned.get("bronze",0) or 0)
            tot=plat+gold+silv+bron
        lang,lreg=lang_stuff(p,leg)
        if lreg:
            region=("%s %s"%(lreg,flag(lreg))).strip()
        else:
            region=lang
        status="Offline"; sem=E["offline"]; sdisp="Offline"; last="Private / Unknown"
        try:
            pres=u.get_presence() or {}
            prim=(pres.get("primaryPlatformInfo") or pres.get("basicPresence",{}).get("primaryPlatformInfo") or {})
            status=txt(prim.get("onlineStatus"),"Offline").title()
            online=status.casefold()=="online"
            sem=E["online"] if online else E["offline"]
            praw=txt(prim.get("platform"),"")
            pk=praw.casefold().replace(" ","").replace("_","")
            if online:
                if "ps5" in pk or "playstation5" in pk: sdisp="Online %s"%E["ps5"]
                elif "ps4" in pk or "playstation4" in pk: sdisp="Online %s"%E["ps4"]
                elif pk in ("pc","windows","computer"): sdisp="Online %s"%E["pc"]
                else: sdisp="Online"
            else: sdisp="Offline"
            lo=prim.get("lastOnlineDate")
            if lo: last=fdt(lo) or "Private / Unknown"
        except Exception as e: log.debug("presence fail %s %s",oid,e)
        tgames="—"; lact="—"
        try:
            it=u.trophy_titles(limit=5)
            titles=list(it)
            c=getattr(it,"_total_item_count",None)
            if c is not None: tgames=str(c)
            elif titles: tgames="5+"
            if titles:
                latest=titles[0]
                gname=gv(latest,"title_name",default="Unknown game")
                upd=gv(latest,"last_updated_datetime")
                dt=fdt(upd)
                lact="%s\n%s"%(gname,dt) if dt else str(gname)
        except Exception as e: log.debug("titles fail %s %s",oid,e)
        recent="—"; fav="—"; tplay="—"
        try:
            played=list(u.title_stats())
            if played:
                st=play_stats(played)
                tgames=st["total_games"]
                tplay=st["total_playtime"]
                recent=st["recent_game"]
                fav=st["favorite_game"]
        except Exception as e: log.debug("playstats fail %s %s",oid,e)
        about=txt(p.get("aboutMe") or leg.get("aboutMe"))
        isplus=bool(p.get("isPlus") or leg.get("plus"))
        isver=bool(leg.get("isOfficiallyVerified") or p.get("isOfficiallyVerified"))
        av=get_av(p,leg)
        stamp=int(datetime.now().timestamp())
        base="https://image.api.playstation.com/profile/images/acct/prod/%s/profile.JPEG"%aid
        cands=[]
        burl=banner(p) or banner(leg)
        if burl:
            sep="&" if "?" in burl else "?"
            cands.append("%s%scacheBuster=%d"%(burl,sep,stamp))
            cands.append(burl)
        cands+=["%s?img="%base,"%s?cacheBuster=%d"%(base,stamp),base]
        rawc=nested(p,{"profilecolor","backgroundcolor","backgroundcolour","profilecolour"})
        if rawc is None: rawc=nested(leg,{"profilecolor","backgroundcolor","backgroundcolour","profilecolour"})
        ban_url,ban_col=await try_cover(cands)
        if ban_url is None: ban_url="%s?img="%base
        av_col=None
        if ban_col is None: av_col=await dom_col(av)
        pcol=norm_col(rawc)
        if ban_col is not None: ecol=ban_col
        elif av_col is not None: ecol=av_col
        elif pcol is not None: ecol=pcol
        else: ecol=0x003791
        if ecol==0: ecol=0x010101
        created=nested(p,{"customersince","creationdate","createddate","accountcreateddate"})
        if created is None: created=nested(leg,{"customersince","creationdate","createddate","accountcreateddate"})
        year=""
        if created:
            try: year=str(datetime.fromisoformat(str(created).replace("Z","+00:00")).year)
            except:
                m=re.search(r"\b(19|20)\d{2}\b",str(fdt(created)))
                if m: year=m.group(0)
        friends="—"
        try:
            fr=u.friendship() or {}
            rf=gv(fr,"friendsCount","friends_count",default=None)
            if rf is not None: friends=str(max(0,int(rf)))
        except Exception as e: log.debug("friends fail %s %s",oid,e)
        prev=gv(u,"prev_online_id")
        if prev==oid: prev=None
        emb=discord.Embed(title="%s **%s**"%(E["psn"],oid),color=ecol)
        if isplus: emb.title+=" %s"%E["psplus"]
        if isver: emb.title+=" %s"%E["verified"]
        if av: emb.set_thumbnail(url=av)
        if ban_url: emb.set_image(url=ban_url)
        emb.add_field(name="Region",value=region,inline=True)
        emb.add_field(name="%s PS+"%E["psplus"],value="Active" if isplus else "Inactive",inline=True)
        emb.add_field(name="%s Status"%sem,value=sdisp,inline=True)
        emb.add_field(name="%s About me"%E["about_me"],value=about,inline=False)
        emb.add_field(name="AID",value="`%s`"%aid,inline=True)
        emb.add_field(name="%s HEX"%E["hex"],value="`%s`"%hx,inline=True)
        emb.add_field(name="Language",value=lang[:1024],inline=True)
        if prev: emb.add_field(name="Previous ID",value=str(prev),inline=False)
        emb.add_field(name="%s Last Activity"%E["last_activity"],value=last,inline=True)
        emb.add_field(name="%s Total Games"%E["game_total"],value=tgames,inline=True)
        emb.add_field(name="%s Last Trophy"%E["last_trophy"],value=lact,inline=True)
        emb.add_field(name="%s Recent Game"%E["games"],value=recent,inline=True)
        emb.add_field(name="%s Favorite Game"%E["favorite_game"],value=fav,inline=True)
        emb.add_field(name="%s Total Play Time"%E["playtime"],value=tplay,inline=True)
        emb.add_field(name="%s Account Creation Year"%E["creation"],value=year or "\u200b",inline=True)
        emb.add_field(name="%s Cover Color"%E["profile_color"],value="`#%06X`"%ban_col if ban_col is not None else "\u200b",inline=True)
        emb.add_field(name="%s Friends"%E["friends"],value=friends,inline=True)
        emb.add_field(name="\u200b",value="**Trophies**",inline=False)
        emb.add_field(name="%s Platinum"%E["plat"],value=str(plat),inline=True)
        emb.add_field(name="%s Gold"%E["gold"],value=str(gold),inline=True)
        emb.add_field(name="%s Silver"%E["silver"],value=str(silv),inline=True)
        emb.add_field(name="%s Bronze"%E["bronze"],value=str(bron),inline=True)
        emb.add_field(name="%s Level"%E["level"],value="%s | %s%%"%(lvl,prog),inline=True)
        emb.add_field(name="%s Total"%E["totaltrophies"],value=str(tot),inline=True)
        now=datetime.now(timezone.utc).strftime("%m/%d/%Y %I:%M:%S %p UTC")
        emb.set_footer(text="Searched %d time(s) | Hosted by v | %s"%(cnt,now))
        view=discord.ui.View()
        view.add_item(discord.ui.Button(label="Add As Friend",style=discord.ButtonStyle.link,url="https://profile.playstation.com/%s/add"%oid))
        return emb,view

    try:
        emb,view=await psn_retry(_do)
        await interaction.followup.send(embed=emb,view=view)
    except NotFound:
        await interaction.followup.send("❌ `%s` not found"%discord.utils.escape_markdown(username))
    except AuthErr:
        await interaction.followup.send("⚠️ npsso bad/expired")
    except CONN_ERR:
        await interaction.followup.send("⚠️ temporary connection issue, try again in a moment")
    except Exception as e:
        name=type(e).__name__
        log.error("psn fail %r",username)
        if "NotFound" in name: await interaction.followup.send("❌ `%s` not found"%discord.utils.escape_markdown(username))
        elif "Authentication" in name or "Unauthorized" in name: await interaction.followup.send("⚠️ npsso bad/expired")
        elif "Forbidden" in name: await interaction.followup.send("⚠️ private or blocked")
        else: await interaction.followup.send("⚠️ temporary issue, try again")

@tree.command(name="hex",description="Get only the Account ID hex for a PSN username")
@app_commands.allowed_contexts(guilds=True,dms=True,private_channels=True)
@app_commands.allowed_installs(guilds=True,users=True)
@app_commands.describe(username="PSN Online ID")
async def hex_cmd(interaction:discord.Interaction,username:str):
    await interaction.response.defer(thinking=True)
    username=username.strip()

    async def _do(c):
        u=c.user(online_id=username)
        return "%s **%s**: %s"%(E["hex"],u.online_id,tohex(u.account_id))

    try:
        msg=await psn_retry(_do)
        await interaction.followup.send(msg)
    except NotFound:
        await interaction.followup.send("%s **%s**: Not found"%(E["hex"],discord.utils.escape_markdown(username)))
    except AuthErr:
        await interaction.followup.send("⚠️ npsso missing/expired. ops can /change-env")
    except CONN_ERR:
        await interaction.followup.send("⚠️ temporary connection issue, try again in a moment")
    except Exception as e:
        log.error("hex fail %r",username)
        await interaction.followup.send("⚠️ temporary issue, try again")

def save_npsso(val):
    envp=Path(__file__).resolve().with_name(".env")
    key="NPSSO"
    if envp.exists():
        try:
            for ln in envp.read_text(encoding="utf-8-sig").splitlines():
                if "=" in ln and not ln.lstrip().startswith("#"):
                    cand=ln.split("=",1)[0].strip()
                    if cand in ("NPSSO","PSN_NPSSO","PSN_TOKEN"):
                        key=cand
                        break
        except: pass
    if set_key is not None:
        set_key(str(envp),key,val)
        return
    lines=envp.read_text(encoding="utf-8-sig").splitlines() if envp.exists() else []
    out=[]; done=False
    for ln in lines:
        if "=" in ln and not ln.lstrip().startswith("#") and ln.split("=",1)[0].strip()==key:
            out.append("%s=%s"%(key,val)); done=True
        else: out.append(ln)
    if not done: out.append("%s=%s"%(key,val))
    envp.write_text("\n".join(out)+"\n",encoding="utf-8")

@app_commands.default_permissions(administrator=True)
@tree.command(name="change-env",description="Hot-swap the NPSSO token (Operator only)")
@app_commands.describe(new_npsso="The new NPSSO value")
async def change_env(interaction:discord.Interaction,new_npsso:str):
    global NPSSO,psn
    if not is_op(interaction.user.id):
        await interaction.response.send_message("not authorized",ephemeral=True)
        return
    new_npsso=new_npsso.strip()
    if len(new_npsso)<50:
        await interaction.response.send_message("doesnt look valid",ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True,thinking=True)
    try:
        cand=PSNAWP(new_npsso)
        me=cand.me()
        name=getattr(me,"online_id","authenticated account")
        save_npsso(new_npsso)
        NPSSO=new_npsso
        os.environ["NPSSO"]=new_npsso
        os.environ["PSN_NPSSO"]=new_npsso
        psn=cand
        await interaction.followup.send("✅ updated\nauth as: **%s**"%discord.utils.escape_markdown(str(name)),ephemeral=True)
    except Exception as e:
        log.error("npsso update fail")
        await interaction.followup.send("❌ fail: `%s: %s`"%(type(e).__name__,str(e)[:500]),ephemeral=True)

@app_commands.default_permissions(administrator=True)
@tree.command(name="add-op",description="Add a Discord user ID as operator (Operator only)")
@app_commands.describe(user_id="Discord user ID to add as operator")
async def add_op(interaction:discord.Interaction,user_id:str):
    if not is_op(interaction.user.id):
        await interaction.response.send_message("not authorized",ephemeral=True)
        return
    try:
        uid=int(user_id.strip())
        if uid<=0: raise ValueError
    except:
        await interaction.response.send_message("bad id",ephemeral=True)
        return
    ops.add(uid)
    try: save_ops(ops)
    except OSError as e:
        log.error("ops save fail")
        await interaction.response.send_message("save fail: `%s`"%e,ephemeral=True)
        return
    await interaction.response.send_message("✅ added `%d`\nops: `%s`"%(uid,sorted(ops)),ephemeral=True)

@app_commands.default_permissions(administrator=True)
@tree.command(name="list-ops",description="List current operators (Operator only)")
async def list_ops(interaction:discord.Interaction):
    if not is_op(interaction.user.id):
        await interaction.response.send_message("not authorized",ephemeral=True)
        return
    await interaction.response.send_message("ops:\n```%s```"%sorted(ops),ephemeral=True)

def main():
    global psn,psn_status
    if not TOKEN:
        print("no discord token")
        return 1
    if NPSSO:
        try:
            psn=PSNAWP(NPSSO)
            psn_status="ok"
        except Exception as e:
            psn_status="failed (%s), use /change-env"%type(e).__name__
    print("Starting...\n")
    try:
        bot.run(TOKEN,log_handler=None)
        return 0
    except discord.LoginFailure:
        print("bad discord token")
    except Exception as e:
        print("startup fail: %s: %s"%(type(e).__name__,e))
    return 1

if __name__=="__main__":
    try: code=main()
    except KeyboardInterrupt:
        print("\nstopped")
        code=0
    if code: input("\npress enter...")
    raise SystemExit(code)
