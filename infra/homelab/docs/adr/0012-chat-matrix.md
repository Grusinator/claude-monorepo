# 0012. Chat: Matrix, self-hosted

Status: Accepted (by the owner, 2026-12-18)
Date: 2026-12-18

## In plain words
Matrix is an open standard for chat - like e-mail, but for chat: anyone can run a server, and
servers can (if we want) talk to each other. We run our own server; you use the **Element**
app on phone and PC, which looks and feels like Slack/WhatsApp (rooms, direct messages,
files, voice). Agents and the monitoring system are just "users" that post in rooms, and you
can answer them there.

## Context
The owner wants self-hosted chat that is open source or ethically sound, and asked about
Telegram. For now only the owner uses it (talking to agents, alerts, digests); more people may join
later.

## Decision
Self-host **Matrix** with a lightweight server (**Continuwuity**/Conduit family, Rust, ~100 MB
RAM) and the **Element** apps on phone and desktop. Rooms for alerts, agents and people;
end-to-end encryption on by default. Federation off at first (can be turned on to talk to
others). Reachable over the tailnet; public access only via the tunnel later.

- Agents and Alertmanager post via bots; OpenClaw can connect to Matrix as a channel
  (verify the current plugin when we get there).
- If Telegram is wanted for convenience, a bridge (mautrix-telegram) can link a few rooms -
  for non-sensitive content only.
- Push alerts stay on **ntfy** as well (simplest reliable phone push).

## Alternatives considered
- **Telegram** - easy and popular, bot API is great, but the server is closed and normal chats
  are not end-to-end encrypted; content sits on Telegram's servers.
- **Signal** - best privacy, but not self-hostable and bots are unofficial (signal-cli).
- **Mattermost / Zulip / Rocket.Chat** - good team chat, but heavier and focused on work teams;
  Zulip is a good choice if threaded work discussions become the main use.
- **Synapse** (reference Matrix server) - mature but heavier (Python + PostgreSQL).

## Consequences
One more service to back up (its database and media). Phone notifications for Element need a
push gateway; using the public matrix.org/Element push service leaks only metadata
(that a message arrived), acceptable for a start.
