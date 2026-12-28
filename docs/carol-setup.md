# Carol's MacBook Air setup

This is the short version. You do **not** need to create a Google Cloud project. Pete already did that. You will install the helper on your MacBook Air, import the Desktop OAuth client file Pete sends you, and sign in with **your own** personal Google Account.

Your health data stays on your Mac. Pete cannot see it through this helper.

## Before you start

1. Use a **personal Google Account** (Gmail). Google Health does not work with a work or school Google Workspace account.
2. On your iPhone, open the **Google Health** app (or Fitbit app, if that is what you still use to sync) and confirm you are signed in with that same personal Google Account.
3. Ask Pete for:
   - this project folder, or the GitHub download
   - the Desktop OAuth client JSON file (`client_secret_….json`)
4. Keep that JSON private. Do not post it in chat screenshots.

## 1. Check Python

Open **Terminal** (Applications → Utilities → Terminal) and run:

```bash
python3 --version
```

You need **Python 3.12 or newer**. If Terminal says Python is missing or too old, install a current Python 3 from [python.org](https://www.python.org/downloads/macos/) and open a new Terminal window.

## 2. Install the helper

In Terminal, go to the project folder Pete shared. Example:

```bash
cd ~/Downloads/google-health-local-helper
python3 -m pip install --user .
```

Check that it installed:

```bash
google-health-local-helper version
```

You should see `1.0.0`. If the command is not found, use:

```bash
python3 -m google_health_local_helper version
```

and use that longer form for every command below.

## 3. Authorize your Google Account

Put the JSON file somewhere easy, for example Downloads, then run:

```bash
google-health-local-helper auth --client-secrets ~/Downloads/client_secret_XXXX.json
```

Use the real file name.

What happens next:

1. Terminal prints a Google URL and your browser opens.
2. Sign in with **your** personal Google Account, not Pete's.
3. Google may say the app is unverified. That is expected. Click **Advanced**, then continue to **Google Health Local Helper**.
4. Approve the read-only permissions. You can untick any category you do not want to share with the helper on your Mac.
5. When the browser says authorization is complete, go back to Terminal.

Then check:

```bash
google-health-local-helper status
google-health-local-helper doctor
```

`status` should say you are authorized. It will not show passwords or tokens.

After this works, delete the downloaded `client_secret_….json` from Downloads. The helper already stored what it needs in your Mac Keychain.

## 4. Connect Claude Desktop or Cursor (optional)

If you want an assistant on your Mac to read your health data, add this MCP server.

Claude Desktop file:

`~/Library/Application Support/Claude/claude_desktop_config.json`

```json
{
  "mcpServers": {
    "google-health": {
      "command": "google-health-local-helper",
      "args": ["mcp"]
    }
  }
}
```

Quit and reopen Claude Desktop.

Ask things like: "How did I sleep last night?" or "What were my steps this week?"

## 5. If something goes wrong

| What you see | What to do |
| --- | --- |
| `command not found` | Use `python3 -m google_health_local_helper` in front of the command. |
| Google says the account is not linked | Open the Google Health phone app and finish signing in with the same Gmail. |
| Unverified app warning | Click Advanced, then continue. Pete's project is personal and unverified on purpose. |
| Browser redirect error | Tell Pete. The Cloud client must be a **Desktop app**. |
| You want to disconnect | Run `google-health-local-helper revoke`, and also remove the app at [Google Account permissions](https://myaccount.google.com/permissions). |

You never need to send Pete your password, tokens, or health export.
