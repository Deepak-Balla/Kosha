# Ways to sign in

Email and password work straight away, with nothing to set up. Everything below is optional. Each button appears on the
sign-in page once its settings are filled in.

To add settings, copy `.env.example` to `.env`, remove the `#` in front of the lines you need, fill them in, then run
`docker compose up -d --build`. `.env` holds secrets: don't share it or put it on GitHub.

| What people see | What you need | Cost |
|---|---|---|
| Email and password | nothing | free |
| Mobile number, code shown on screen | nothing; only works on your own computer | free |
| Continue with Google | a Google Cloud project | free |
| Code by email, "forgot password" emails | an email account that can send, or Supabase | free to start |
| Code by WhatsApp or SMS | a Meta or Twilio account | paid per message |

## Continue with Google

1. Open <https://console.cloud.google.com/>, make a project, and find **Google Auth Platform**. Fill in the app name and
   your email, and choose **External**.
2. Under **Clients**, create a client of type **Web application**.
3. Under **Authorised redirect URIs**, add exactly `http://localhost:8001/login/google/back/`. If Kosha is online, also
   add `https://your-address/login/google/back/`.
4. Put the two values in `.env`:

   ```
   GOOGLE_CLIENT_ID=...
   GOOGLE_CLIENT_SECRET=...
   ```

While the Google project is in "Testing", only the people you list under **Audience** can sign in.

## Emails from your own address

With Gmail, turn on 2-step verification, then make an **app password** at <https://myaccount.google.com/apppasswords>.

```
EMAIL_HOST=smtp.gmail.com
EMAIL_HOST_USER=you@gmail.com
EMAIL_HOST_PASSWORD=the 16-letter app password
EMAIL_FROM=Kosha <you@gmail.com>
```

This switches on email codes, password resets and reminder emails.

## Supabase, as in Ballava

Supabase can check passwords, send the emails and handle Google for you. You don't need it if you did the two steps above.

**Make a new Supabase project for Kosha.** Don't reuse Ballava's. The first time someone comes in with a code or Google,
Kosha replaces any password already saved for them in Supabase, so nobody can plant one early. When someone deletes their
Kosha account, their Supabase sign-in goes too. In a shared project, both would lock people out of Ballava.

1. Make a project at <https://supabase.com/dashboard>.
2. **Authentication → URL Configuration**: set the Site URL to `http://localhost:8001` and add the redirect URL
   `http://localhost:8001/**`.
3. **Authentication → Email Templates**: put `{{ .Token }}` in *Confirm signup*, *Magic Link* and *Reset Password*, so
   the email shows a code to type.
4. Under **Authentication → Sign In / Providers**, keep **Confirm email** switched on. For Google, turn it on there too.
5. Copy the values from **Project Settings → API Keys**:

   ```
   SUPABASE_URL=https://xxxx.supabase.co
   SUPABASE_PUBLISHABLE_KEY=...
   SUPABASE_SECRET_KEY=...
   ```

With Supabase on, new people type a code from their email first and then choose a password.

The secret key stays on the server. Kosha needs it only to delete someone's sign-in when they delete their account.

## Codes to a mobile number

**On your own computer** nothing is sent: the code appears on screen, marked as test mode. A test code can never open an
account that also has an email or password, and test mode turns itself off when Kosha is online. `OTP_DEV_MODE=0` hides it.

**WhatsApp:** in Meta's WhatsApp Manager, make an *authentication* template named `kosha_code` with a copy-code button.

```
WHATSAPP_TOKEN=...
WHATSAPP_PHONE_ID=...
```

**SMS:** from the Twilio console. In India, businesses must first register their sender name and message (DLT).

```
TWILIO_SID=...
TWILIO_TOKEN=...
TWILIO_FROM=+1...
```

With both set, Kosha uses WhatsApp and offers SMS. Only Indian numbers are accepted unless you add country codes, for
example `PHONE_COUNTRY_CODES=91,971`.

## Adding another way in

Under **You → Signing in**, someone who joined with a mobile number can add an email, and the other way round. Kosha asks
for their password first, or asks them to sign in again, so a phone left open isn't enough to take over an account.

## App lock

Under **You → App lock**, anyone can set a PIN of 4 to 6 numbers. Kosha asks for it after five quiet minutes. Forgot
it? Sign out and sign in again.

## Alerts on a phone or computer

**You → Reminders → Alerts on this device.** There's nothing to set up. Alerts never show amounts, because others may see
your screen. Browsers only allow them on `localhost` or an `https://` address, and an iPhone needs Kosha added to the Home
Screen first.
