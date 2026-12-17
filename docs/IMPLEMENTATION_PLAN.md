# JavobBot — implementation plan

## Product decisions
- One shared Telegram bot supports multiple Telegram Business owners.
- Each Business connection has isolated settings, chats, FAQ, archive and analytics.
- Auto-reply defaults to enabled for newly connected owners; each owner can change it.
- Each owner configures their own first-message text. The template supports {name}.
- The built-in answer engine works without Gemini: configured FAQ plus conservative rules. Unknown questions are escalated, never guessed.
- Incoming messages are archived before answering. Deletion updates can only be matched to messages received and archived earlier.
- The bot notifies the relevant Business owner, never a global ADMIN_ID, about that owner's incoming/deleted messages.
- No content from one owner's connection may be used to answer another owner's customers.

## Implementation sequence
1. Multi-tenant database schema and per-connection settings.
2. API-free answer engine and configurable first reply / FAQ.
3. Generic Business message handler for text and media; archive metadata and notify owner.
4. Deleted Business message handler; look up archived copy and notify owner.
5. Telegram settings menus and per-owner daily analytics.
6. Automated tests, Telegram integration checks, then deployment.

## Important Telegram limitations
- The bot must be started by each owner in the bot's private chat to receive owner notifications.
- The owner must explicitly connect the bot in Telegram Business and grant the required permissions.
- A deletion update identifies the chat and deleted message IDs; it does not include the deleted message body. The bot can only show a previous copy if it archived the original update.
- Telegram Business permissions and platform messaging limits still apply.
- The application must not promise access to private data that Telegram does not expose.

## Current status
- Branch: feat/multi-tenant-business-assistant.
- API-free deterministic answer engine added.
- Multi-tenant migration added; not yet applied to production Supabase.
- Runtime handlers and Telegram menus are the next implementation step.
