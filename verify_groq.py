"""Offline Groq integration checks for Dellivery Flow.

Run from the project root with python verify_groq.py. Requires your project's
checklist folder and a local PostgreSQL development database. The existing
checklist creates disposable schemas. All model and courier responses are
simulated. These tests measure routing, privacy and effect handling, not model
quality. This script does not install changes and uses no Groq quota.
"""
if __name__ != "__main__":
    raise SystemExit("Run this as a standalone script.")
if not __debug__:
    raise SystemExit("Run without -O to keep test assertions enabled.")

import os,sys,json,threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import httpx
sys.path.insert(0,str(Path('checklist').resolve()))
from run_checklist import isolated, DAY, ADDR
from backend import delivery_ai as ai
from psycopg.conninfo import conninfo_to_dict
dsn=os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL")
if not dsn:
    raise SystemExit("Configure a local TEST_DATABASE_URL or local DATABASE_URL.")
cfg=conninfo_to_dict(dsn)
if (cfg.get("host") not in ("localhost", "127.0.0.1", "::1") or cfg.get("hostaddr")
    or cfg.get("service") or os.getenv("PGHOSTADDR") or os.getenv("PGSERVICE")):
    raise SystemExit("Use only a local development PostgreSQL database.")
print("Starting API tests with simulated Groq + courier responses and real local PostgreSQL.")
calls=[]
def answer(intent="reschedule",day="1",slot="evening",q="",lang="en"):
    return dict(intent=intent,day=day,window=slot,question=q,language=lang)
out=answer()
wait=None
real_post = httpx.Client.post
follow="Which day would work best for delivery?"
followups=[]
def post(self,url,**kw):
    if str(url)!=ai.URL:
        if not str(url).startswith("/"):
            raise AssertionError("Unexpected external request")
        return real_post(self,url,**kw)
    global out
    req=httpx.Request('POST',url)
    body=kw["json"]
    assert "fake-key" not in str(body)
    assert not any(x in str(body) for x in ("PKG1","400013","Mumbai","Hidden Road","999999","SyntheticPersonZ"))
    assert {x["function"]["name"] for x in body["tools"]}==set(ai.tools.TOOLS)|{"interpret_delivery"}
    if body["tool_choice"]=="none":
        assert body["messages"][-1]["role"]=="tool"
        followups.append(body["messages"][-1])
        if follow=="error":return httpx.Response(503,request=req)
        return httpx.Response(200,request=req,json={"choices":[{"finish_reason":"stop","message":{"content":follow}}]})
    assert body["tool_choice"]=="required"
    data=json.loads(body['messages'][1]['content'])
    assert 'calendar' in data and data['calendar'][1]['date']=='2026-12-24'
    calls.append(data)
    if wait:
        wait[0].set(); assert wait[1].wait(6)
    if isinstance(out,int):
        return httpx.Response(out,request=req,headers={'Retry-After':'75'})
    if isinstance(out,Exception):raise out
    name,args=out if isinstance(out,tuple) else ("interpret_delivery",out)
    call={"type":"function","id":"call_012","function":{"name":name,"arguments":json.dumps(args)}}
    return httpx.Response(200,request=req,json={"choices":[{"finish_reason":"tool_calls","message":{"tool_calls":[call]}}]})
def reset():
    calls.clear(); ai._calls.clear();ai._pause_until=0
with patch.dict(os.environ,{'DELIVERY_AI':'true','GROQ_API_KEY':'fake-key'}),patch.object(httpx.Client,'post',post):
    with isolated(dsn) as t:
        t.start()
        msg="I won't be home until tomorrow afternoon. Could you come sometime after that?"
        a=t.send(msg)
        assert calls and 'evening' in a and not t.sim.posts,(a,calls,ai.enabled(),ai.outbound(msg),list(ai._calls),t.logs.getvalue()[-450:])
        t.send('yes')
        assert t.slot(24,'evening') and len(calls)==1 and t.kinds()==['reattempt'],t.trace
        print('Simulated scheduling + explicit confirmation passed')
    reset()
    with isolated(dsn) as t:
        t.start()
        q='Which day would work best for delivery?'
        out=answer('clarify','unknown','unknown',q)
        assert t.send('I will be away')==q,(t.trace,calls)
        out=answer(day='1',slot='unknown')
        a=t.send('We are home tomorrow')
        assert '2026-12-24' in a, t.trace
        out=answer()
        t.send('after work please')
        assert calls[-1]['previous_day']=='2026-12-24',calls
        out=answer(day='2',slot='morning')
        t.send('Actually can we move that to the following morning')
        assert calls[-1]['previous_slot']=='evening' and not t.sim.posts
        t.send('yes')
        assert t.slot(25,'morning') and t.kinds()==['reattempt'],t.trace
        print('generated question, remembered day and revised pending proposal passed')
    reset()
    with isolated(dsn) as t:
        t.start()
        n=len(calls)
        for msg in ['1234567890','My name is SyntheticPersonZ','123 Something Road','hi@private.invalid','STOP','where is my package']:
            t.send(msg)
        assert len(calls)==n and t.kinds()==['opt-out'],(t.trace,calls)
        t.start(ADDR)
        t.send('Gorakhpur, near school')
        assert len(calls)==n
        print('phone, address, name, email, STOP and post-STOP stayed local')
    reset()
    with isolated(dsn) as t:
        t.start()
        out=answer("reschedule","unknown","morning","Which day works for a morning delivery?")
        assert t.send("Only mornings work for me")=="Which day works for a morning delivery?", t.trace
        out=answer("reschedule","1","morning")
        t.send("Can we do tomorrow")
        assert calls[-1]["previous_slot"]=="morning" and not t.sim.posts, calls
        t.send("yes")
        assert t.slot(24,"morning")
        print("Slot before day is carried into the next request")
    reset()
    with isolated(dsn) as t:
        t.start()
        out=answer("reschedule","1","morning")
        msg="I work late so can you bring the parcel early tomorrow"
        t.send(msg,external_id="x1")
        assert not t.send(msg,external_id="x1")
        t.send("yes",external_id="x2");t.send("yes",external_id="x2")
        assert t.kinds()==["reattempt"]
        print("Idempotent courier writes preserved")
    reset()
    with isolated(dsn) as t:
        t.start()
        out=answer("reschedule","1","evening")
        t.sh["status"]="DELIVERED"
        t.send("after work tomorrow"); t.send("yes")
        assert not t.sim.posts and t.state()[1]=="human"
        print("Closed shipment rejected before proposed AI change")
    for invalid in [429,503,httpx.ReadTimeout('slow'),{'intent':'confirm','ask':'yes'},answer('clarify','unknown','unknown','Can I promise you a free delivery?')]:
        reset()
        with isolated(dsn) as t:
            t.start(); out=invalid
            v=t.send('can you help me')
            assert len(calls)==1 and not t.sim.posts and 'free' not in v and t.state()[0]=='open'
            if invalid==429:
                t.send('can you help me');assert len(calls)==1
    print('429 cooldown, outage, timeout, invalid and unsafe output passed')
    reset()
    with isolated(dsn) as t:
        t.start();out=answer(day='outside')
        t.send('I am away till next week')
        t.send('yes')
        assert not t.sim.posts
        out=answer('return','unknown','unknown')
        t.send('I never asked for the parcel')
        assert not t.sim.posts
        out=answer('reject','unknown','unknown')
        t.send('on second thought no')
        t.send('yes')
        assert not t.sim.posts,t.trace
        print('out-of-range and rejected return passed')
    reset()
    with isolated(dsn) as t:
        t.start();out=answer()
        wait=[threading.Event(),threading.Event()]
        with ThreadPoolExecutor(1) as pool:
            future=pool.submit(t.send,'come after work tomorrow')
            assert wait[0].wait(5)
            try:
                t.send('STOP')
            finally:wait[1].set()
            assert not future.result() and t.kinds()==['opt-out']
        print('STOP won during slow model call')
    wait=None
    for name,msg,expected in [
        ("get_shipment_status","Where is my parcel?","last delivery attempt"),
        ("get_booking_details","Has my delivery been rescheduled?","no confirmed reattempt"),
        ("get_available_slots","Can you deliver on Sunday?","No deliveries on Sundays"),
        ("get_delivery_failure_reason","Why did my delivery fail?","could not reach"),
        ("get_address_policy","Can I change my delivery address?","address correction"),
        ("check_pincode_serviceability","Do you deliver to 400013?","serves this PIN"),
        ("check_pincode_serviceability","Is 999999 serviceable?","does not serve"),
        ("check_pincode_serviceability","Can you check delivery coverage?","six-digit"),
    ]:
        reset();followups.clear()
        with isolated(dsn) as t:
            t.start()
            out=(name,{"language":"en"})
            a=t.send(msg)
            assert len(calls)==1 and expected in a and not t.sim.posts and t.state()[0]=='open',(msg,a,calls,t.logs.getvalue()[-300:])
            if name in ('get_available_slots','get_shipment_status','get_booking_details','get_delivery_failure_reason'):
                assert followups and follow in a,(a,followups)
    print("All six lookups, verified answers, generated follow-ups and protected PIN passed")
    reset()
    with isolated(dsn) as t:
        t.start()
        t.send("tomorrow morning")
        out=("get_booking_details",{"language":"en"})
        prompt=t.send("Is my delivery already confirmed?")
        assert 'no confirmed' in prompt and not t.sim.posts and t.state()[0]=='awaiting_confirmation',prompt
        t.send("yes")
        assert t.slot(24,"morning")
        a=t.send("When is my parcel scheduled?")
        assert "2026-12-24" in a and "morning" in a and len(t.sim.posts)==1,a
    print("Question preserved pending proposal, confirmed booking retrieved after resolution")
    for bad in [('delete_order',{}),('get_shipment_status',{"language":"en","awb":"PKG2"})]:
        reset()
        with isolated(dsn) as t:
            t.start()
            out=bad
            n=len(t.sim.calls)
            a=t.send('Where is my parcel?')
            assert 'verify' in a and len(t.sim.calls)==n and not t.sim.posts
            assert 'only' in t.send('AWB PKG2 status') and len(calls)==1
    print('Unknown tool, unexpected AWB argument and cross-shipment request denied')
    for follow in ['I confirm your delivery is booked?', 'error', 'Please send your phone number?']:
        reset()
        with isolated(dsn) as t:
            t.start()
            out=("get_delivery_failure_reason",{"language":"en"})
            a=t.send("Why did delivery fail?")
            assert a=="The courier could not reach the customer.",a
    print('Verified fact survives follow-up provider outage or invalid text')

print("All offline checks passed. Live model quality still needs separate evaluation.")
