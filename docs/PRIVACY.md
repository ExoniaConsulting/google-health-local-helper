# Privacy policy and app homepage

Use the two sections below on the Google Cloud OAuth consent screen. They describe **google-health-local-helper**, a personal local-only tool.

Suggested URLs after this repository is public:

- Homepage: `https://github.com/ExoniaConsulting/google-health-local-helper`
- Privacy policy: `https://github.com/ExoniaConsulting/google-health-local-helper/blob/main/docs/PRIVACY.md`

---

## Application homepage text

**Google Health Local Helper** is a personal, local-only macOS helper for reading Google Health data (the Google Health API v4, which replaced the Fitbit Web API).

The app runs entirely on the user's own Mac. It lets that person authorize their own personal Google Account and then read their own activity, sleep, health metrics, and related records through a local command-line tool and a local MCP server.

The app does not provide a website login, cloud dashboard, or shared backend. It does not sell data, show ads, or send health records to the developer or to any third-party server.

This project is intended only for the account owner and a very small number of personal users who install it on their own computers.

Contact: the user support email listed on the Google Cloud OAuth consent screen.

---

## Privacy policy

**Last updated: 28 December 2026**

### Who we are

Google Health Local Helper ("the helper") is a personal desktop application. It is not a hosted service.

### What the helper does

If you install the helper on your Mac and complete Google OAuth, it can read Google Health data that you explicitly approve, such as activity, sleep, heart-rate metrics, and profile details. Access is **read-only**. The helper cannot create, edit, or delete Google Health records.

### Data collection

**The helper does not collect data on any server operated by the developer.**

There is:

- no developer backend
- no analytics service
- no advertising SDK
- no cloud relay
- no remote logging of health records

OAuth tokens and the Desktop OAuth client credentials are stored in **your Mac's Keychain**. Health API responses are returned only to the local CLI or to the local MCP client you choose to run (for example Claude Desktop or Cursor on the same Mac).

### Google user data

The helper requests Google Health read-only scopes so it can display your data to you. Google's OAuth consent screen lists the exact permissions. You can deny any scope. You can revoke access at any time:

1. Run `google-health-local-helper revoke` on your Mac, and/or
2. Remove the app at [https://myaccount.google.com/permissions](https://myaccount.google.com/permissions)

Google's handling of your Google Account and Google Health data is governed by Google's own privacy policy.

### Sharing

The helper does not sell, rent, or share your Google Health data with the developer or with third parties. If you connect a local MCP client, that client can see the health data you ask it to read. Choose MCP clients you trust. Those clients are outside this helper.

### Storage and retention

- Tokens remain in macOS Keychain until you revoke them or delete the Keychain items.
- The helper does not keep a long-term database of your health records.
- Uninstalling the helper and revoking Google access removes its ability to read new data.

### Security

The helper uses OAuth 2.0 for installed apps with PKCE, a loopback redirect bound to `127.0.0.1`, Keychain storage, and a hard-coded allowlist that blocks write scopes and write API methods.

### Children

The helper is not directed at children. Google Health / Fitbit children's accounts are not supported.

### Changes

If this policy changes, the updated text will be published at the same privacy-policy URL used on the OAuth consent screen.

### Contact

Questions about this personal tool can be sent to the user support email configured on the Google Cloud consent screen.
