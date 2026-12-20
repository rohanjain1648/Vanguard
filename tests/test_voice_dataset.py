import mailbox
from email.message import EmailMessage

from app.voice import dataset as ds

OWNER = {"rohan@mystartup.io"}


def test_strip_quoted_gmail():
    text = "Sounds good, Thursday works.\n\nOn Mon, Jan 4, 2027 at 10:00 AM Dana <dana@acme.com> wrote:\n> Can we meet?"
    assert ds.strip_quoted(text) == "Sounds good, Thursday works."


def test_strip_quoted_outlook_and_signature():
    text = "Will do.\n-- \nRohan\n\n-----Original Message-----\nFrom: Vince\nSent: Monday\nSubject: x\n\nPlease review."
    assert ds.strip_quoted(text) == "Will do."


def test_split_reply_returns_quoted_part():
    reply, quoted = ds.split_reply("Yes.\n\n-----Original Message-----\nFrom: A\nSent: B\nSubject: C\n\nCan you send the deck?")
    assert reply == "Yes." and "send the deck" in quoted


def test_strip_quoted_gt_lines():
    assert ds.strip_quoted("ok!\n> earlier\n> more") == "ok!"


def test_scrub_keeps_owner_email():
    out = ds.scrub_pii("Mail rohan@mystartup.io or dana@acme.com, call +1 (415) 555-0134, at 12 Main Street.", keep=OWNER)
    assert "rohan@mystartup.io" in out and "dana@acme.com" not in out
    assert "<email>" in out and "<phone>" in out and "<address>" in out


def test_split_is_deterministic_and_about_20pct():
    splits = [ds.assign_split(f"key-{i}") for i in range(1000)]
    assert 150 <= splits.count("test") <= 250
    assert ds.assign_split("key-7") == ds.assign_split("key-7")


def _msg(mid, frm, text, reply_to="", thread="t1", date="2027-01-01T10:00:00"):
    return {"id": mid, "thread_id": thread, "from": frm, "to": [], "subject": "s", "text": text,
            "in_reply_to": reply_to, "date_iso": date}


def test_pairs_from_thread():
    msgs = [
        _msg("<a>", "dana@acme.com", "Can you send the pilot pricing by Friday? Thanks!"),
        _msg("<b>", "rohan@mystartup.io", "Hey Dana — yes, you'll have it Thursday. Cheers, R", reply_to="<a>",
             date="2027-01-01T11:00:00"),
        _msg("<c>", "rohan@mystartup.io", "Following up on my own note here, adding detail.", reply_to="<b>",
             date="2027-01-01T12:00:00"),
    ]
    pairs = ds.pairs_from_messages(msgs, OWNER)
    assert len(pairs) == 1
    assert pairs[0]["context"].startswith("Can you send") and pairs[0]["reply"].startswith("Hey Dana")


def test_pairs_from_quoted_text_when_original_missing():
    msgs = [_msg("<x>", "rohan@mystartup.io",
                 "Happy to help with the intro next week.\n\nOn Tue, Dana <dana@acme.com> wrote:\n> Could you intro me to your investor?")]
    pairs = ds.pairs_from_messages(msgs, OWNER)
    assert pairs and "intro me" in pairs[0]["context"]


def test_read_mbox_roundtrip(tmp_path):
    path = tmp_path / "sent.mbox"
    box = mailbox.mbox(str(path))
    for mid, frm, body, irt in [("<1@x>", "Dana <dana@acme.com>", "Question about pricing?", ""),
                                ("<2@x>", "Rohan <rohan@mystartup.io>", "Answer: it is $500/mo. Rohan", "<1@x>")]:
        m = EmailMessage()
        m["Message-ID"], m["From"], m["To"], m["Subject"] = mid, frm, "someone@x.com", "Pricing"
        if irt:
            m["In-Reply-To"] = irt
        m.set_content(body)
        box.add(m)
    box.flush()
    msgs = ds.read_mbox(str(path))
    assert [m["from"] for m in msgs] == ["dana@acme.com", "rohan@mystartup.io"]
    assert msgs[1]["in_reply_to"] == "<1@x>"
    assert len(ds.pairs_from_messages(msgs, OWNER)) == 1


def test_add_examples_idempotent():
    pairs = [{"context": "c1 context here", "reply": "r1 reply text here", "key": "k1"}]
    assert ds.add_examples(pairs, dataset="rohan", source="sent_history") == 1
    assert ds.add_examples(pairs, dataset="rohan", source="sent_history") == 0
    assert ds.counts("rohan")["total"] == 1


def test_add_feedback_example_uses_configured_dataset():
    ds.add_feedback_example("Can we talk?", "Sure — Thursday 10am?")
    assert ds.counts("rohan")["total"] == 1
