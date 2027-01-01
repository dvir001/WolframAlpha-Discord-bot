replace these two lines with your own api keys and tokens

1. key='YOUR API KEY'

2. bot.run('YOUR DISCORD BOT TOKEN')

to apply WolframAlpha API go to this link:
https://products.wolframalpha.com/api


# Using the bot
### /status command:

![](https://github.com/Eli410/WolframAlpha-Discord-bot/blob/main/DemoGif/status.gif)

### /query command:
On the first call, the bot will return an overview embed with buttons that can later be clicked on to expand that section

![](https://github.com/Eli410/WolframAlpha-Discord-bot/blob/main/DemoGif/tanxOverview.gif)
![](https://github.com/Eli410/WolframAlpha-Discord-bot/blob/main/DemoGif/TuringOverview.gif)

Clicking on any button will change the embed to display that section only, embedding images if available

![](https://github.com/Eli410/WolframAlpha-Discord-bot/blob/main/DemoGif/tanxButtons.gif)
![](https://github.com/Eli410/WolframAlpha-Discord-bot/blob/main/DemoGif/TuringButtons.gif)

### Bot Owner Admin Commands (DM Only)

Set `BOT_OWNER_IDS` in `.env` to one or more comma-separated Discord user IDs to enable private DM `/admin` commands (when unset or empty, all callers are denied):

- `/admin servers`: lists all servers the bot is currently in with name, ID, and member count.
- `/admin leave server`: makes the bot leave a server after confirmation (with server autocomplete).

### Docker / GHCR

Prebuilt multi-arch images (`linux/amd64`, `linux/arm64`) are published to GitHub Container Registry on pushes to `main`:

```sh
docker pull ghcr.io/dvir001/wolframalpha-discord-bot:latest
```
