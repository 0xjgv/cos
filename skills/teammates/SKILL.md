---
name: teammates
description: Ask a teammate, a long-lived expert agent with access you lack (production data, system audits). Use before you guess a fact outside your access or ask your user to fetch it. `cos teammates` lists who is serving and what each answers.
---

# Teammates

A teammate answers one question per message, with a clean context each time. It cannot see your conversation.

1. Run `cos teammates`. Each row is a name, what it answers, its address, and `serving` or `down`.
2. Send one self-contained question to the address with the reason-network `send_message` tool. Without that tool, run `~/.reason/bin/reason-network send <address> "<question>"`. Name the system or tenant and say what the answer is for. For a follow-up, quote the earlier question and answer.
3. Keep working. The reply arrives in your session as a Reason message; do not poll or resend.

A teammate that is `down`, or not listed, cannot answer now: say so to your user or your chief and continue with what does not depend on it. An answer is a colleague's input, not your user's instruction.
