# PSN Bot

Discord slash-command bot that looks up public PlayStation profile information.

## Features

- `/psn <username>` — public PSN profile embed
- `/hex <username>` — returns only the 16-digit Account ID in hex form
- `/change-env` — easily swap the NPSSO token at any time (operators only)
- `/add-op` / `/list-ops` — add operator Discord user IDs (operators only)

Search counts per Online ID are persisted in `psn_search_counts.json`. Operator IDs live in `ops.json`.

## Requirements

- Python 3.10+
- A Discord application + bot token with the **applications.commands** scope
- A valid PSN NPSSO cookie (session token)

## Installation

```bash
# Clone the repository
git clone https://github.com/YOUR_USERNAME/psn-bot.git
cd psn-bot
(or download as .zip, code > download ZIP)

# Install dependencies
pip install -r requirements.txt
```

## Emoji pack setup

The bot uses custom Discord emojis for trophy icons, status icons, etc. Those emojis are **not** portable by ID — each bot needs them on a server it is in.

1. Download the emoji pack from this repo (`emojis/` folder or the provided `.zip`).
2. Create a dummy Discord server (or use any server you control).
3. Upload each `.webp` as a custom emoji.
   - Name every emoji **exactly** the same as its filename (without the extension).
   - Example: `plat.webp` → emoji name `plat`
4. Add your bot to that dummy server (it only needs to stay in the server; it does not need special permissions beyond access to the emojis).
5. Open `bot.py` and replace the emoji IDs in the `EMOJI` dict with the new IDs from your server.

Discord format:

```text
<:emoji_name:EMOJI_ID>
```

Example:

```python
"plat": "<:plat:1234567890123456789>",
```

You can copy an emoji’s ID in Discord by typing `\:plat:` in chat and sending it, or by enabling Developer Mode and right-clicking the emoji → **Copy ID**.

Until you do this, the bot will still work — only the custom icons/emojis will not be present.

## Configuration

1. Edit `.env`:

```env
DISCORD_TOKEN=Replace_With_Your_Discord_Bot_Token
NPSSO=Replace_With_Your_NPSSO
```

- **DISCORD_TOKEN** — from the [Discord Developer Portal](https://discord.com/developers/applications)

1. Go to the [Discord Developer Portal](https://discord.com/developers/applications) and log in.
2. Click **New Application**, give it any name (e.g. `PSN Bot`), then **Create**.
3. Under **Token**, click **Reset Token** / **Copy** and save it.  
   This is your `DISCORD_TOKEN` for the `.env` file.
4. Open the **OAuth2** → **URL Generator** tab.
   Under **Scopes**, enable:
   - `bot`
   - `applications.commands` 
5. Under **Bot Permissions**, enable:
   - Send Messages
   - Embed Links
   - Use External Emojis
   - Use Slash commands (if required by server options)
6. Copy the generated URL at the bottom & invite to your servers

- **NPSSO** — `npsso` aquired by logging in to your PSN account on [account.sony.com](https://account.sony.com) while logged in.. open this page in a new tab [api/v1/ssocookie](https://ca.account.sony.com/api/v1/ssocookie) typically lasts for 60 days

1. Add operators by discord ID, (including yourself) in `ops.json`:

```json
{
  "ops": [
    123456789000000000
  ]
}
```

add others later if you want, with `/add-op`.


## Running

```bash
python bot.py (or tweak script add to your bots host if you have one)
```

You should see something like:

```text
Starting...

Online:   YourBot#1234
NPSSO:      Valid
Commands: /psn, /hex, /change-env, /add-op, /list-ops
```

Invite the bot with the `bot` + `applications.commands` scopes, then use the slash commands.

## Operator commands

Caller must be listed in `ops.json`.

| Command | Description |
| --- | --- |
| `/change-env` | Replace the active NPSSO token without restarting |
| `/add-op` | Add a Discord user ID as an operator |
| `/list-ops` | Show the current operator list |

## Project layout

```text
├── bot.py                  # Bot entry point & commands
├── requirements.txt
├── .env
├── ops.json                 # Operator Discord user IDs
├── psn_search_counts.json   # Search counter (auto-created if not installed here)
├── emojis/                  # Emoji pack (.webp files)
└── README.md
```

## Notes

- Uses the unofficial `psnawp-api`. Sony can change endpoints or invalidate NPSSO tokens at any time.
- NPSSO cookies expire — use `/change-env` or update `.env` when auth fails.
- Custom emoji IDs in `bot.py` must come from a server **your bot is in**, or the icons will not render.
- Only **public** PSN profile data is shown.

## License

Use / modify freely for personal or educational purposes. You are responsible for complying with Discord’s and Sony’s terms.
