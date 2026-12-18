"""Consent-gated, text-only demo chat, with server-side pair authorization."""
from datetime import datetime, timedelta
from flask import abort, jsonify, redirect, render_template, request, url_for
from sqlalchemy import select
from models import ChatBlock, ChatMessage, RequestToConnect, User, db
from services import begin_write, locked, tidy

PAGE_SIZE = 100

def pair(model, uid, other):
    return db.or_(db.and_(model.sender_id == uid, model.recipient_id == other),
                  db.and_(model.sender_id == other, model.recipient_id == uid))

def accepted_chat_connection(uid, other, lock=False):
    if uid == other:
        return False
    stmt = select(RequestToConnect.id).where(
        pair(RequestToConnect, uid, other), RequestToConnect.status == "accepted",
        RequestToConnect.kind.in_(("room", "roommate", "move_in")))
    if lock:
        stmt = stmt.with_for_update()
    return bool(db.session.execute(stmt.limit(1)).first())

def message_query(uid, other):
    return ChatMessage.query.filter(pair(ChatMessage, uid, other))

def blocks(uid, other, lock=False):
    stmt = select(ChatBlock).where(db.or_(
        db.and_(ChatBlock.blocker_id == uid, ChatBlock.blocked_id == other),
        db.and_(ChatBlock.blocker_id == other, ChatBlock.blocked_id == uid)))
    if lock:
        stmt = stmt.with_for_update()
    rows = db.session.execute(stmt).scalars().all()
    return {row.blocker_id for row in rows}

def thread_state(uid, other):
    accepted = accepted_chat_connection(uid, other)
    history = message_query(uid, other).first() is not None
    blocked = blocks(uid, other)
    return {"visible": uid != other and (accepted or history or uid in blocked),
            "can_send": accepted and not blocked,
            "blocked_by_me": uid in blocked,
            "blocked_by_other": other in blocked,
            "accepted": accepted}

def unread_count(uid):
    return ChatMessage.query.filter_by(recipient_id=uid, read_at=None).count()

def serialize_message(m, uid):
    return {"id": m.id, "mine": m.sender_id == uid, "body": m.body,
            "time": m.created_at.strftime("%d %b, %H:%M UTC")}

def recent_messages(uid, other, before=None):
    query = message_query(uid, other)
    if before is not None:
        query = query.filter(ChatMessage.id < before)
    rows = query.order_by(ChatMessage.id.desc()).limit(PAGE_SIZE + 1).all()
    more = len(rows) > PAGE_SIZE
    return [serialize_message(m, uid) for m in reversed(rows[:PAGE_SIZE])], more

def register_chat(app, page_login, api_login, me):
    def authorize(other):
        uid = me().id
        state = thread_state(uid, other)
        if not state["visible"]:
            abort(403, "Chat opens after a roommate connection or property request is accepted.")
        return uid, state

    @app.get("/chat")
    @page_login
    def chat_inbox():
        uid = me().id
        connections = RequestToConnect.query.filter(
            RequestToConnect.status == "accepted",
            RequestToConnect.kind.in_(("room", "roommate", "move_in")),
            db.or_(RequestToConnect.sender_id == uid, RequestToConnect.recipient_id == uid)).all()
        ids = {r.recipient_id if r.sender_id == uid else r.sender_id for r in connections}
        message_partners = db.session.query(ChatMessage.sender_id, ChatMessage.recipient_id).filter(
            db.or_(ChatMessage.sender_id == uid, ChatMessage.recipient_id == uid)).distinct().all()
        ids.update(recipient if sender == uid else sender for sender, recipient in message_partners)
        ids.update(row.blocked_id for row in ChatBlock.query.filter_by(blocker_id=uid))
        contacts = []
        for other in User.query.filter(User.id.in_(ids - {uid})).all():
            latest = message_query(uid, other.id).order_by(ChatMessage.id.desc()).first()
            unread = ChatMessage.query.filter_by(sender_id=other.id, recipient_id=uid, read_at=None).count()
            contacts.append({"user": other, "latest": latest, "unread": unread,
                             "state": thread_state(uid, other.id)})
        contacts.sort(key=lambda c: (c["latest"].id if c["latest"] else 0, c["user"].id), reverse=True)
        return render_template("chat_inbox.html", contacts=contacts)

    @app.get("/chat/<int:other>")
    @page_login
    def chat_page(other):
        uid, state = authorize(other)
        partner = db.get_or_404(User, other)
        before = request.args.get("before", type=int)
        messages, more = recent_messages(uid, other, before)
        return render_template("chat.html", partner=partner, state=state, messages=messages,
                               more=more, older_page=before is not None)

    @app.get("/api/chat/<int:other>/messages")
    @api_login
    def chat_messages(other):
        uid, state = authorize(other)
        messages, more = recent_messages(uid, other)
        return jsonify(messages=messages, more=more, state=state)

    @app.post("/api/chat/<int:other>/messages")
    @api_login
    def chat_send(other):
        uid = me().id
        body = request.get_json(silent=True)
        try:
            text = tidy(body.get("body") if isinstance(body, dict) else None, "Message", 1000, True)
        except ValueError as e:
            return jsonify(error=str(e)), 400
        begin_write()
        # Lock consent first, then the pair of account rows in a stable order.
        # Blocking locks the same users, so sending cannot race through a block.
        if not accepted_chat_connection(uid, other, lock=True):
            abort(403, "A current accepted connection is required to send messages.")
        for person in sorted({uid, other}):
            if not locked(User, person):
                abort(404)
        if blocks(uid, other, lock=True):
            abort(403, "Messaging has been paused for this conversation.")
        recent = db.session.execute(select(ChatMessage.id).where(
            ChatMessage.sender_id == uid,
            ChatMessage.created_at >= datetime.utcnow() - timedelta(minutes=1)
        ).limit(12).with_for_update()).all()
        if len(recent) >= 12:
            return jsonify(error="Please wait a minute before sending more messages."), 429
        message = ChatMessage(sender_id=uid, recipient_id=other, body=text)
        db.session.add(message)
        db.session.commit()
        return jsonify(message=serialize_message(message, uid)), 201

    @app.post("/api/chat/<int:other>/read")
    @api_login
    def chat_read(other):
        uid, _ = authorize(other)
        data = request.get_json(silent=True)
        through = data.get("through") if isinstance(data, dict) else None
        if type(through) is not int or not 1 <= through <= 2147483647:
            abort(400, "Invalid message reference.")
        ChatMessage.query.filter(ChatMessage.sender_id == other, ChatMessage.recipient_id == uid,
                                 ChatMessage.id <= through, ChatMessage.read_at.is_(None)).update(
                                     {ChatMessage.read_at: datetime.utcnow()}, synchronize_session=False)
        db.session.commit()
        return jsonify(unread=unread_count(uid))

    @app.post("/chat/<int:other>/block")
    @page_login
    def chat_block(other):
        uid, state = authorize(other)
        action = request.form.get("action")
        if action not in ("block", "unblock"):
            abort(400, "Invalid chat action.")
        begin_write()
        for person in sorted({uid, other}):
            if not locked(User, person):
                abort(404)
        current = db.session.get(ChatBlock, (uid, other), with_for_update=True)
        if action == "block" and current is None:
            db.session.add(ChatBlock(blocker_id=uid, blocked_id=other))
        elif action == "unblock" and current is not None:
            db.session.delete(current)
        db.session.commit()
        return redirect(url_for("chat_page", other=other) if thread_state(uid, other)["visible"]
                        else url_for("chat_inbox"))
