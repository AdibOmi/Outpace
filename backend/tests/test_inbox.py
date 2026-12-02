import email

import inbox

KNOWN = {"<sent-1@outpace.test>"}


def _msg(raw: str):
    return email.message_from_string(raw)


def test_threaded_reply_matches_by_in_reply_to():
    msg = _msg(
        "From: Jane <jane@acme.com>\nSubject: Re: Quick idea\nIn-Reply-To: <sent-1@outpace.test>\n\n"
        "Sounds good, let's talk Tuesday.\n\nOn Mon, Alex wrote:\n> Hi Jane"
    )
    assert inbox.classify(msg, KNOWN, {}) == ("reply", "<sent-1@outpace.test>", "jane@acme.com")
    assert inbox.reply_snippet(msg) == "Sounds good, let's talk Tuesday."


def test_unthreaded_reply_matches_by_sender():
    msg = _msg("From: jane@acme.com\nSubject: hello\n\nHi")
    assert inbox.classify(msg, KNOWN, {"jane@acme.com": "<sent-1@outpace.test>"})[0] == "reply"


def test_unrelated_mail_is_ignored():
    msg = _msg("From: news@shop.com\nSubject: Sale\n\nBuy now")
    assert inbox.classify(msg, KNOWN, {}) is None


def test_bounce_matches_quoted_message_id():
    msg = _msg(
        "From: Mail Delivery Subsystem <mailer-daemon@googlemail.com>\nSubject: Delivery Status Notification\n\n"
        "Address not found.\n\nMessage-ID: <sent-1@outpace.test>\n"
    )
    assert inbox.classify(msg, KNOWN, {})[0] == "bounce"
