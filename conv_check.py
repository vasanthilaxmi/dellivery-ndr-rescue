"""Local Dellivery CONV update for projects with the TMS and DATE changes.

Run beside backend. Default operation is read-only. Use --diff to inspect the exact
edits and --apply to create a backup and install. No network, database or LLM is
used by this installer. Run the project checklist separately to exercise the API.
"""
import argparse
import difflib
import os
from pathlib import Path
import shutil
import sys
import tempfile

MODULE = r'''"""Deterministic conversation rules and verified follow-up proposals."""

import re
from datetime import date
from urllib.parse import quote

import httpx
from psycopg.types.json import Jsonb

from . import address, dialogue, slots


REPLIES = {
    "window": (
        "For {day}, which slot works for you — morning, afternoon or evening?",
        "{day} ke liye kaunsa slot chahiye — subah, dopahar ya shaam?",
        "{day} के लिए सुबह, दोपहर या शाम में से एक समय चुनें।",
        "{day} அன்று காலை, மதியம் அல்லது மாலை எது வசதி?",
    ),
    "correct": (
        "I haven’t applied that change. What should I correct?",
        "Abhi woh badlav nahi kiya. Kya sahi karna hai?",
        "अभी वह बदलाव नहीं किया है। क्या ठीक करना है?",
        "அந்த மாற்றம் செய்யப்படவில்லை. எதைத் திருத்த வேண்டும்?",
    ),
    "complaint": (
        "I’m sorry about the missed delivery. I’ve flagged it for our team. Which day and slot would you prefer for another attempt?",
        "Delivery na hone ke liye maaf karein. Maine team ko bata diya hai. Dobara delivery ke liye kaunsa din aur slot chahiye?",
        "असुविधा के लिए माफ़ करें। टीम को बता दिया है। दोबारा डिलीवरी के लिए कौन सा दिन और समय चाहिए?",
        "சிரமத்திற்கு மன்னிக்கவும். குழுவிடம் தெரிவித்துள்ளேன். மீண்டும் டெலிவரி செய்ய எந்த நாள் மற்றும் நேரம் வசதி?",
    ),
    "received": (
        "Sorry for the confusion. Our team will verify the delivery. I haven’t scheduled another attempt.",
        "Pareshani ke liye maaf karein. Team delivery check karegi. Dobara booking nahi ki hai.",
        "भ्रम के लिए माफ़ करें। टीम डिलीवरी जाँचेगी। नई बुकिंग नहीं की है।",
        "குழப்பத்திற்கு மன்னிக்கவும். குழு சரிபார்க்கும். புதிய டெலிவரி பதிவு செய்யவில்லை.",
    ),
    "closed": (
        "This shipment is already closed. I can’t change it. Our delivery team will review it.",
        "Yeh shipment band ho chuki hai. Delivery team check karegi.",
        "यह शिपमेंट बंद है। हमारी टीम जाँच करेगी।",
        "இந்த டெலிவரி முடிந்துவிட்டது. எங்கள் குழு சரிபார்க்கும்.",
    ),
    "separate": (
        "I’ll ask you to confirm the delivery slot separately after the address update.",
        "Pata badalne ke baad delivery slot alag se confirm karenge.",
        "पता बदलने के बाद डिलीवरी के समय की अलग से पुष्टि करेंगे।",
        "முகவரி மாற்றியபின் டெலிவரி நேரத்தைத் தனியே உறுதிப்படுத்தலாம்.",
    ),
}


def reply(lang, key, **fields):
    return REPLIES[key][dialogue.LANGS.index(lang or 'en')].format(**fields)


def landmark(text):
    """Reuse the current shipment address only for a specific landmark correction."""
    value = text.strip(" .!।")
    if re.search(r"[,;\n]|\d{5,}|\b(?:flat|house|plot|road|street|address)\b", value, re.I):
        return ""
    match = re.fullmatch(
        r"(?:near|opposite|landmark)\s*:?\s+(.+?)|"
        r"(.+?)\s+ke\s+(?:paas|bagal)(?:\s+(?:wali|wala)\s+(?:gali|ghar|building))?(?:\s+hai)?",
        value, re.I,
    )
    return (match[1] or match[2]).strip() if match else ""


def combined(text, current):
    """Accept a distinct scheduling clause after an address ending in one PIN."""
    parts = re.split(r"(?<=\d)\s*[,;]?\s+(?:aur|and|then)\s+", text, maxsplit=1, flags=re.I)
    if len(parts) == 2 and address.pin(parts[0]) and not address.pin(parts[1]):
        choice = slots.parse_slot(parts[1], current)
        if choice and slots.allowed(choice[0], current) and not dialogue.intent(parts[1]):
            return parts[0], slots.booking_payload(choice)
    return text, None


def classify(text):
    """Resolve a correction before interpreting the word 'cancel' as a return."""
    value = " ".join(text.casefold().replace("’", "'").split()).strip(" .!।")
    kind = dialogue.intent(text)
    if kind in ("no_promise", "close_politely", "review"):
        return kind, text
    if re.search(r"\b(?:already (?:delivered|received|got it)|received (?:it|the parcel)|mil gaya hai)\b", value):
        if not re.search(r"\b(?:not|never|haven't|didn't|nahi)\b", value):
            return "received", text
    if re.search(r"\b(?:aaya (?:hi )?nahi|(?:courier|driver|delivery (?:boy|agent)) (?:never|didn't|did not) (?:come|came|visit|arrive|show up))\b", value):
        return "complaint", text
    if re.fullmatch(r"(?:maine\s+)?(?:kuch\s+|yeh?\s+|koi\s+)?order\s+(?:nahi|nhi)\s+(?:kiya|kia)(?:\s+(?:hai|tha))?", value):
        return "rto", text
    keep = re.match(
        r"^(?:please\s+)?(?:(?:cancel|return) mat (?:karna|karo)|(?:don't|do not) (?:cancel|return)(?: (?:it|the order))?|ruko|wait)\b[, :]*",
        value,
    )
    if keep:
        rest = value[keep.end():]
        if rest and not dialogue.intent(rest) and slots.parse_request(rest, slots.today())[0]:
            return None, rest
        return "correct", text
    if re.fullmatch(r"(?:please )?(?:keep (?:it|my order|the order)|i (?:still )?want (?:it|the parcel|my order)|do not cancel|don't cancel)", value):
        return "correct", text
    if re.search(r"\b(?:don'?t|do not|never)\s+(?:book|reschedule|schedule|send|deliver|confirm|change|proceed)\b", value):
        return "correct", text
    if re.fullmatch(r"(?:no[, ]+)?(?:that(?:'s| is) )?(?:wrong|incorrect|not right)|(?:nahi[, ]+)?galat(?: hai)?|no[, ]+thanks|never mind|nevermind",value):
        return "correct", text
    if kind is None and landmark(text):
        return "address", text
    return kind, text


def malformed_pin(text):
    # A numeric correction should never overwrite line1 while reusing an older PIN.
    match = re.fullmatch(r"(?:pin(?:\s*code)?\s*[:=-]?\s*)?([0-9]{4,})[.! ]*", text, re.I)
    return bool(match and len(match[1]) != 6)


def window_word(text):
    value = text.casefold().strip(" .,!?।")
    for words in slots.WORDS.values():
        if value in words:
            return slots.SLOTS[words.index(value)]
    return None


def ask_window(db, case, day, event, say):
    """Bind the date to this exact question. No relative date is re-parsed later."""
    chat = case["id"]
    result = say(db, chat, reply(case["language"], "window", day=day.isoformat()))
    prompt = db.execute(
        "SELECT max(id) FROM messages WHERE conversation_id=%s AND sender='ai'", (chat,)
    ).fetchone()[0]
    event(db, case, "slot_window_requested", {"day": day.isoformat(), "prompt_id": prompt})
    return result


def previous_day(db, chat):
    # The newest row is the inbound message just inserted by turn().
    row = db.execute(
        """SELECT details->>'day' FROM timeline_events
           WHERE conversation_id=%s AND event_type='slot_window_requested'
           AND occurred_at > now()-interval '30 minutes'
           AND details->>'prompt_id' = (
               SELECT id::text FROM messages WHERE conversation_id=%s
               ORDER BY id DESC OFFSET 1 LIMIT 1)
           ORDER BY id DESC LIMIT 1""",
        (chat, chat),
    ).fetchone()
    return date.fromisoformat(row[0]) if row else None


def shipment(client, awb):
    try:
        data = client.get("/v1/shipments/" + quote(awb, safe="")).raise_for_status().json()
        if isinstance(data, dict) and data.get("awb") == awb and data.get("status"):
            return data
    except (httpx.HTTPError, ValueError):
        pass
    return None


def closed(data):
    return bool(data and data.get("status") in (
        "DELIVERED", "RTO_CONFIRMED", "RTO_DELIVERED", "RETURNED",
        "CANCELLED", "CANCELED", "CLOSED",
    ))


def terminal_handoff(db, case, *, notify=True, reason="closed"):
    # Local import avoids the scheduler's import of recovery.
    from .jobs import handoff

    if case["handled_by"] != "bot" or case["state"] in ("closed", "opted_out"):
        return []
    replies = []
    if notify:
        body = reply(case["language"], reason)
        db.execute("INSERT INTO messages(conversation_id,sender,body) VALUES (%s,'ai',%s)",
                   (case["id"], body))
        replies = [{"text":body}]
    handoff(db, case, "shipment_" + reason, notice=False)
    return replies


def stop_closed_write(db, action, notify):
    from .jobs import locked_chat

    with db.transaction():
        case = locked_chat(db, action["conversation_id"])
        changed = db.execute(
            """UPDATE actions SET status='failed', completed_at=clock_timestamp(),
               last_error='SHIPMENT_CLOSED', next_retry_at=NULL
               WHERE id=%s AND status IN ('pending','uncertain') RETURNING id""",
            (action["id"],),
        ).fetchone()
        if changed and case and case["state"] == "processing":
            replies = terminal_handoff(db, case, notify=notify)
            if replies:
                return replies[0]["text"]
    return "skipped"


def after_address(db, action, lang):
    """Queue only a proposal, in the same transaction that verifies the address."""
    chat = action["conversation_id"]
    row = db.execute(
        """SELECT details->'slot' FROM timeline_events
           WHERE conversation_id=%s AND event_type='slot_requested_with_address'
           AND details->>'address_id'=%s ORDER BY id DESC LIMIT 1""",
        (chat, str(action["id"])),
    ).fetchone()
    if not row:
        return ""
    payload = row[0]
    if not slots.allowed(date.fromisoformat(payload["date"]), slots.today()):
        return slots.reply(lang, 3)
    args = (action["tenant_id"], action["ndr_id"], action["awb"], chat)
    created = db.execute(
        """INSERT INTO actions(tenant_id,ndr_id,awb,conversation_id,kind,payload)
           VALUES (%s,%s,%s,%s,'reattempt',%s) ON CONFLICT DO NOTHING RETURNING id""",
        (*args, Jsonb(payload)),
    ).fetchone()
    if not created:
        return dialogue.line(lang,"already")
    db.execute("""UPDATE conversations SET state='awaiting_confirmation',
               outcome=NULL,resolved_at=NULL WHERE id=%s""", (chat,))
    db.execute("""INSERT INTO timeline_events(tenant_id,ndr_id,awb,conversation_id,event_type,actor)
               VALUES (%s,%s,%s,%s,'slot_proposed','system')""",args)
    return dialogue.prompt(lang,"reattempt",payload)
'''

def change_main(s):
    def edit(old, new):
        nonlocal s
        if s.count(old) != 1:
            raise ValueError('Unexpected code near ' + old.strip().splitlines()[0][:80])
        s = s.replace(old, new, 1)

    if 'from . import conversation as conv' in s:
        if all(k in s for k in ('conv.ask_window(', 'conv.terminal_handoff(', 'conv.combined(', 'conv.previous_day(', 'initial_proposal')):
            return s
        raise ValueError('Partial conversation update in main.py.')
    if 'slots.date_question(' not in s or 'def cancel_proposal(' not in s:
        raise ValueError('This version needs the previous DATE and TMS updates first.')
    edit('from .recovery import append_customer, dispatch',
         'from . import conversation as conv\nfrom .recovery import append_customer, dispatch')
    edit('    def propose(db, c, kind, payload, parent=None, *, ask=True):\n        db.execute(',
         '    def propose(db, c, kind, payload, parent=None, *, ask=True, followup=None):\n        proposal = db.execute(')
    edit('            VALUES (%s,%s,%s,%s,%s,%s,%s)""",\n            (\n                c["tenant_id"],',
         '            VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id""",\n            (\n                c["tenant_id"],')
    edit('''                parent,
            ),
        )
        db.execute(''', '''                parent,
            ),
        ).fetchone()[0]
        if followup:
            event(db, c, "slot_requested_with_address",
                  {"address_id": str(proposal), "slot": followup})
        db.execute(''')
    edit('''        if ask:
            return say(db, c["id"], dialogue.prompt(c["language"], kind, payload))''',
         '''        if ask:
            prompt = dialogue.prompt(c["language"], kind, payload)
            if followup:
                prompt += " " + conv.reply(c["language"], "separate")
            return say(db, c["id"], prompt)''')
    edit('    def respond(db, c, text, code, available):',
         '    def respond(db, c, text, code, available, snapshot):')
    edit('''        kind = dialogue.intent(text)
        current = slots.today()
        day, window = slots.parse_request(text, current)
        choice = (day, window) if day and window else None''',
         '''        kind, request = conv.classify(text)
        current = slots.today()
        day, window = slots.parse_request(request, current)
        if (c["proposal_id"] and kind is None
                and re.fullmatch(r"(no|nahi|नहीं|இல்லை)[.! ]*", text, re.I)):
            kind = "correct"
        if (conv.malformed_pin(text)
                and (c["reason_code"] == "ADDRESS_ISSUE" or c["proposed_action"] == "address"
                     or c["outcome"] == "address")):
            if c["proposal_id"]:
                cancel_proposal(db, c)
            event(db, c, "pincode_rejected")
            return say(db, chat, dialogue.line(lang, "pin"))
        if kind in ("correct", "complaint", "received"):
            if c["proposal_id"]:
                cancel_proposal(db, c)
            if kind in ("complaint", "received"):
                event(db, c, "complaint")
                if kind == "received":
                    return conv.terminal_handoff(db, c, reason="received")
            return say(db, chat, conv.reply(lang, kind))
        if kind is None and not day:
            fragment = conv.window_word(request)
            if fragment:
                day, window = conv.previous_day(db, chat), fragment
        choice = (day, window) if day and window else None
        followup = None
        if kind == "address" and choice:
            text, followup = conv.combined(text, current)
            if followup:
                choice = day = window = None''')
    edit('''                return say(db, chat, question)
        if c["proposal_id"]:''',
         '''                return say(db, chat, question)
            if day and not window:
                if c["proposal_id"]:
                    cancel_proposal(db, c)
                return conv.ask_window(db, c, day, event, say)
        if c["proposal_id"]:''')
    edit('''            fields = address.collect(text, previous)
            save_draft(db, chat, fields)''',
         '''            marker = conv.landmark(text)
            if marker:
                # Never use the old line/PIN to silently complete a new address.
                saved = (snapshot or {}).get("address") or {}
                fields = {k: str(previous.get(k) or saved.get(k) or "").strip()
                          for k in ("line1", "city", "pincode")}
                fields["landmark"] = marker
            else:
                fields = address.collect(text, previous)
            save_draft(db, chat, fields)''')
    edit('return propose(db, c, "address", fields, old[0] if old else None)',
         'return propose(db, c, "address", fields, old[0] if old else None, followup=followup)')
    edit('''                "SELECT c.*,t.tms_key_ciphertext FROM conversations c JOIN tenants t USING(tenant_id) WHERE id=%s",''',
         '''                """SELECT c.*,t.tms_key_ciphertext,
                          (SELECT id FROM actions WHERE conversation_id=c.id AND status='proposed') AS seen_proposal
                   FROM conversations c JOIN tenants t USING(tenant_id) WHERE c.id=%s""",''')
    edit('''            code = address.pin(text)
            available = False''',
         '''            initial_proposal = c["seen_proposal"]
            snapshot = None
            code = address.pin(text)
            available = False''')
    edit('''                if code:
                    try:
                        with client(key, tenant) as api:''',
         '''                # Look up only this chat's shipment and keep HTTP outside SQL locks.
                intent, request = conv.classify(text)
                if (intent in ("address", "rto", "prepaid", "complaint", "received")
                        or (intent is None and (slots.parse_request(request, slots.today())[0]
                                                or conv.window_word(request)))):
                    with client(key, tenant) as api:
                        snapshot = conv.shipment(api, c["awb"])
                    if conv.closed(snapshot):
                        code = ""
                    elif not code and conv.landmark(text):
                        code = str(((snapshot or {}).get("address") or {}).get("pincode") or "")
                if code:
                    try:
                        with client(key, tenant) as api:''')
    edit('''                    if c["state"] == "resolved" and slots.yes(text):''',
         '''                    if conv.closed(snapshot):
                        if conv.classify(text)[0] in ("received", "complaint"):
                            event(db, c, "complaint")
                        return conv.terminal_handoff(db, c)
                    if c["state"] == "resolved" and slots.yes(text):''')
    edit('''                        return respond(db, c, text, code, available)''',
         '''                        return respond(db, c, text, code, available, snapshot)
                    elif initial_proposal != c["proposal_id"]:
                        # A concurrent yes cannot approve the next step of a combined request.
                        return [{"text": dialogue.prompt(lang, c["proposed_action"], c["pending_outcome"])}]''')
    return s


def change_recovery(s):
    if 'from . import conversation as conv' in s:
        if 'conv.after_address(' in s and 'conv.stop_closed_write(' in s:
            return s
        raise ValueError('Partial conversation update in recovery.py.')
    def edit(old, new):
        nonlocal s
        if s.count(old) != 1:
            raise ValueError('Unexpected recovery code near ' + old.strip().splitlines()[0][:70])
        s = s.replace(old, new, 1)
    edit('from . import dialogue, slots', 'from . import conversation as conv\nfrom . import dialogue, slots')
    edit('''    if not verified and kind == "reattempt" and notify:''',
         '''    # Check again before a confirmed write, including worker retries.
    # A timeout is never evidence that an order is open.
    if notify and kind != "opt_out" and not verified:
        if a["status"] == "pending":
            shipment = conv.shipment(client, a["awb"])
        if not isinstance(shipment, dict) or shipment.get("awb") != a["awb"] or not shipment.get("status"):
            uncertain()
            return "uncertain"
        if conv.closed(shipment):
            return conv.stop_closed_write(db, a, notify)
        if not db.execute(
            """SELECT 1 FROM conversations c JOIN ndr_events n USING(tenant_id,ndr_id,awb)
               WHERE c.id=%s AND c.state='processing' AND c.handled_by='bot'
               AND NOT EXISTS (SELECT 1 FROM opt_outs o WHERE o.tenant_id=n.tenant_id
                               AND o.phone_hash=n.phone_hash)""",
            (a["conversation_id"],),
        ).fetchone():
            return "skipped"
    if not verified and kind == "reattempt" and notify:''')
    edit('''                body = dialogue.completed(row[0], kind, a["payload"], shipment)''',
         '''                body = dialogue.completed(row[0], kind, a["payload"], shipment)
                if kind == "address":
                    followup = conv.after_address(db, a, row[0])
                    if followup:
                        body += " " + followup''')
    return s


def plan(root):
    if not root.is_dir() or root.is_symlink():
        raise ValueError("Run from your project folder beside backend.")
    if 'def date_question(' not in (root/'slots.py').read_text(encoding='utf-8-sig'):
        raise ValueError("Apply the date update first.")
    edits=[]
    for name, transform in [('conversation.py',None),('recovery.py',change_recovery),('main.py',change_main)]:
        path=root/name
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f'Unexpected file type for {path}.')
        original=path.read_bytes() if path.exists() else None
        old=(original or b'').decode('utf-8-sig')
        newline='\r\n' if '\r\n' in old else '\n'
        if '\r' in old.replace(newline,'') or '\n' in old.replace(newline,''):
            raise ValueError(f'Mixed line endings in {path}.')
        norm=old.replace(newline,'\n')
        if transform is None:
            if original is not None and norm!=MODULE:
                raise ValueError('backend/conversation.py already exists with different code.')
            edited=MODULE
        else:
            if original is None:
                raise ValueError(f'{path} missing.')
            edited=transform(norm)
        compile(edited,str(path),'exec')
        if edited!=norm:
            encoding='utf-8-sig' if (original or b'').startswith(b'\xef\xbb\xbf') else 'utf-8'
            edits.append((path,original,edited.replace('\n',newline).encode(encoding)))
    return edits


def save(root,changes):
    backup=Path(tempfile.mkdtemp(prefix='Dellivery-conv-backup-',dir=Path.cwd().parent))
    print('Backup:', backup)
    staged=[]
    saved=[]
    try:
        for path,before,after in changes:
            if before is not None:
                (backup/path.name).write_bytes(before)
            with tempfile.NamedTemporaryFile(dir=root,delete=False) as fd:
                staged.append((path,Path(fd.name),before,after))
                fd.write(after)
            if before is not None:
                shutil.copymode(path,fd.name)
        for path,tmp,before,after in staged:
            current=path.read_bytes() if path.exists() else None
            if path.is_symlink() or current!=before:
                raise ValueError('Concurrent edit detected. Preview again.')
            if before is None:
                # Exclusive creation avoids clobbering a module created after preview.
                with path.open('xb') as new:
                    new.write(after)
            else:
                os.replace(tmp,path)
            saved.append((path,before,after))
    except BaseException:
        for path,before,after in reversed(saved):
            if path.exists() and path.read_bytes()==after:
                if before is None:
                    path.unlink()
                else:
                    shutil.copyfile(backup/path.name,path)
        raise
    finally:
        for _,tmp,_,_ in staged:
            tmp.unlink(missing_ok=True)
    print('CONV changes saved. Restart Uvicorn if it was running.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--diff',action='store_true',help='Show the proposed code changes locally.')
    parser.add_argument('--apply',action='store_true',help='Back up affected files and apply edits.')
    args=parser.parse_args()
    root=Path('backend')
    changes=plan(root)
    if not changes:
        print('Conversation update already installed. Nothing changed.')
        return
    for path,old,new in changes:
        print('Add' if old is None else 'Edit',path)
        if args.diff:
            before=(old or b'').decode('utf-8-sig').splitlines()
            after=new.decode('utf-8-sig').splitlines()
            for line in difflib.unified_diff(before,after,str(path),str(path),n=2,lineterm=''):
                print(line)
    if not args.apply:
        print('Preview only. No files changed. Use --apply to install.')
    else:
        save(root,changes)


if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'):
        sys.stdout.reconfigure(errors='backslashreplace')
    try:
        main()
    except (ValueError,OSError,SyntaxError) as exc:
        raise SystemExit('Stopped: '+str(exc))
