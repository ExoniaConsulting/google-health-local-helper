# Google Cloud setup for Pete

This walkthrough creates a personal Google Cloud project for **google-health-local-helper**. Use a **personal Google Account** (for example `@gmail.com`). Google Health does not support Google Workspace accounts.

You will:

1. Create a project and enable `health.googleapis.com`
2. Configure an External OAuth consent screen
3. Add the read-only scopes
4. Create a **Desktop** OAuth client
5. Publish to **Production** (unverified)
6. Complete the one-time unverified-app click-through

Official references:

- https://developers.google.com/health/setup
- https://developers.google.com/health/scopes
- https://developers.google.com/identity/protocols/oauth2/native-app

## 1. Sign in and create a project

1. Open [Google Cloud Console](https://console.cloud.google.com/) with your personal Google Account.
2. Create a project, for example `google-health-local-helper`.
3. Make sure that project is selected in the top bar.

## 2. Enable the Google Health API

1. Open [APIs & Services → Library](https://console.cloud.google.com/apis/library).
2. Search for **Google Health API**.
3. Open it and click **Enable**.
4. Confirm the service name is `health.googleapis.com`.

Do **not** enable the legacy Fitbit Web API. Those endpoints were turned off and return `HTTP 410`.

## 3. Configure the OAuth consent screen

Open [Google Auth Platform / OAuth consent](https://console.cloud.google.com/auth/overview) (or **APIs & Services → OAuth consent screen**).

1. If prompted, click **Get started**.
2. App name: `Google Health Local Helper`
3. User support email: your personal Gmail address
4. Audience / user type: **External**
   - Do **not** choose Internal. Internal apps are for Google Workspace and cannot link to Google Health.
5. Contact email: your personal Gmail address
6. Agree to the Google API Services User Data Policy and create the app.

### App information URLs

Google requires an application homepage and privacy policy for a Production consent screen. Use the ready-to-paste text in [PRIVACY.md](PRIVACY.md).

Practical hosting options:

- Application homepage: the GitHub repository README  
  `https://github.com/ExoniaConsulting/google-health-local-helper`
- Privacy policy: the published `docs/PRIVACY.md` file  
  `https://github.com/ExoniaConsulting/google-health-local-helper/blob/main/docs/PRIVACY.md`

If GitHub blob pages are rejected as a privacy-policy URL, paste the same text onto a simple public page you control (GitHub Pages is enough). The policy must stay public and must state that this is a personal local-only tool with zero server-side data collection.

Authorized domains: if the console asks, add `github.com` or the domain that actually hosts the two URLs.

## 4. Add the read-only scopes

Open **Data Access** (or **Scopes** on the consent screen).

1. Click **Add or remove scopes**.
2. Filter for **Google Health API**.
3. Add these read-only scopes only:

```
https://www.googleapis.com/auth/googlehealth.activity_and_fitness.readonly
https://www.googleapis.com/auth/googlehealth.health_metrics_and_measurements.readonly
https://www.googleapis.com/auth/googlehealth.sleep.readonly
https://www.googleapis.com/auth/googlehealth.profile.readonly
https://www.googleapis.com/auth/googlehealth.ecg.readonly
https://www.googleapis.com/auth/googlehealth.irn.readonly
https://www.googleapis.com/auth/googlehealth.nutrition.readonly
https://www.googleapis.com/auth/googlehealth.mindfulness.readonly
https://www.googleapis.com/auth/googlehealth.location.readonly
https://www.googleapis.com/auth/googlehealth.settings.readonly
```

The first nine are the owner-confirmed set. Add `settings.readonly` as well so the helper can read settings and paired devices.

4. Do **not** add any `writeonly` scope.
5. Click **Update**, then **Save**.

If a scope is missing from the picker, paste the full URI into the manual scope box.

## 5. Create a Desktop OAuth client

1. Open [Clients](https://console.cloud.google.com/auth/clients) or **APIs & Services → Credentials**.
2. **Create client**.
3. Application type: **Desktop app** (not Web application).
4. Name: `Google Health Local Helper Mac`
5. Click **Create**.
6. Download the JSON file. It looks like `client_secret_….json` and contains an `"installed"` object.

Desktop clients allow loopback redirects to `http://127.0.0.1:<port>` automatically. You do not add redirect URIs.

Keep this JSON off shared drives and out of git. After `google-health-local-helper auth --client-secrets …` stores it in Keychain, delete the download.

## 6. Publish to Production (unverified)

Refresh tokens issued while the app is in **Testing** expire after **7 days**. For personal long-lived use:

1. Open **Audience**.
2. Confirm user type is **External**.
3. Click **Publish app** and confirm the move to **In production**.

You do **not** need to submit for Google verification for this personal project. Unverified Production apps can serve a small number of personal Google Accounts (under the ~100-user cap) without a CASA security assessment. Stay well under that cap: this project is for Pete and Carol.

Leave the app unverified. Do not add strangers as users.

Optional but useful while first testing: add your Gmail and Carol's Gmail under Test users. After Production publishing, personal accounts can authorize without remaining on the Testing list, but they will see the unverified-app warning.

## 7. One-time unverified click-through

When you later run `google-health-local-helper auth`:

1. Sign in with the **same personal Google Account** that is linked in the Google Health mobile app.
2. Google shows **Google hasn't verified this app**.
3. Click **Advanced**.
4. Click **Go to Google Health Local Helper (unsafe)** (wording varies slightly).
5. Review the read-only scopes and click **Continue** / **Allow**.
6. The browser returns to `http://127.0.0.1:…/callback`. You can close the tab.

If Google says the account is not linked, open the Google Health mobile app, sign in with that personal account, and finish Fitbit/Google Health linking first.

## 8. Authorize this Mac

```bash
python3 -m pip install --user .
google-health-local-helper auth --client-secrets ~/Downloads/client_secret_XXXX.json
google-health-local-helper status
google-health-local-helper doctor
```

`status` should show `"authorized": true` and the granted read-only scopes. It must never print tokens.

## 9. Carol

Carol should use **this same Desktop client JSON** only if you intentionally share the personal Cloud project with her as a second user of the unverified Production app. The simpler and safer pattern is:

- You complete this Cloud setup once.
- You send Carol the Desktop client JSON through a private channel (not email if you can avoid it).
- Carol imports it on her MacBook Air and authorizes **her own** Google Account.

Her tokens stay in **her** Mac Keychain. See [carol-setup.md](carol-setup.md).

## Checklist

- [ ] Personal Google Account, not Workspace
- [ ] Google Health API enabled (`health.googleapis.com`)
- [ ] External consent screen
- [ ] Homepage and privacy policy URLs set
- [ ] Only read-only Health scopes added, including `settings.readonly`
- [ ] Desktop OAuth client created and JSON downloaded
- [ ] App published to Production (unverified)
- [ ] Google Health mobile app linked
- [ ] Unverified click-through completed
- [ ] `status` and `doctor` succeed
- [ ] Downloaded client JSON deleted after Keychain import
