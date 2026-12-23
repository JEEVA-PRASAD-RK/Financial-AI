# Finace phone app (Android)

Adds payments to Finace by itself, from:

- **New bank SMS** (needs the SMS permission). Only messages from bank sender ids such as `VK-HDFCBK`;
  messages from people's phone numbers are ignored, and the inbox is never read.
- **Payment app notifications** (needs notification access). Only the apps in
  [`PaymentApps.java`](app/src/main/java/com/finace/companion/PaymentApps.java): Google Pay, PhonePe, Paytm, BHIM,
  CRED and the main bank apps. Chats and shopping apps are never read.

The phone sends only the amount, debit or credit, who, the time, the reference and the account's last 4 digits.
It never sends the message itself. Payments wait in a small queue on the phone until they are sent, and are
deleted from the phone 30 days after that.

## What it does on the phone

- **Full Finace:** the app opens directly to Home after the Finace logo. The bottom tabs open Home, Transactions, AI Advisor, and Profile. Capture permissions live in a small settings control on Transactions, payment alerts on Dashboard, and both phone-link actions are in Profile. Sign in with your regular Finace account; this web session is separate from the limited phone-capture link key. Statement uploads can use Android's document picker.

- **Payment alert:** a soft buzz and "₹240 at Swiggy" the moment the message arrives. When the server answers, the
  same alert quietly adds "₹1,160 left for food this month". A payment that goes over a budget buzzes longer. A
  locked screen shows no amounts.
- **Widget:** what is safe to spend today. It keeps only the last totals, never a list of payments.
- **Share → Finace:** a receipt photo (made smaller, and without its location details, before it is sent) or a bank
  message the app didn't catch.
- **Lock:** open the app with the phone's own fingerprint, face or PIN.

Amounts on the phone can be turned off on the website: Profile → Phone app.

## Linking a phone (no password on the phone)

1. On the website: **Profile → Phone app (Android) → Link a phone**. After "Confirm it's you", it shows a code
   like `K7PM-W2QX` for 10 minutes.
2. In the app: type the Finace address (for example `finace.example.com`) and the code, then tap **Link this phone**.
3. The app gets its own phone key, kept encrypted on the phone. The key can add transactions and read a few
   totals for the alert and the widget; it can't sign in or read transactions. Removing the phone in Profile stops it at once, and the account owner gets an e-mail when a
   phone is linked.

This works for accounts with two-step sign-in and for Google sign-in, and the phone never sees the password.

## Build

Open this folder in Android Studio and run the `app` configuration, or:

```
./gradlew assembleDebug
```

The full site uses `https://whiteheart.taile6f906.ts.net` by default. For another deployment, update `DEFAULT_URL` in `WebActivity.java` and rebuild. The phone-link form still accepts a separate backend URL. For a local test server on your computer, run the backend and type
`http://10.0.2.2:8000` in the Android emulator (plain `http` works only in debug builds and only for that address).

## Before publishing on Google Play

- **SMS permission.** Google Play only allows `RECEIVE_SMS` for approved uses. Fill in the *Permissions
  Declaration Form* in Play Console and choose the SMS-based money management exception, with a short video of the
  feature. If it is refused, remove `RECEIVE_SMS` and ship with notification capture only.
- **Notification access** needs a clear explanation in the app (it has one) and in the Play listing.
- **Data safety form:** declare financial info (transactions) collected and sent to your server, encrypted in transit.
- Sign the release build with your own key; don't commit the keystore.

## Server side

`backend/phone.py`: `POST /phone/link-code` (website), `POST /phone/link`, `POST /phone/sync`, `POST /phone/unlink`,
`GET /phone/summary`, `POST /phone/receipt`, `GET` and `PUT /phone/amounts` (website),
`GET /phone/devices`, `DELETE /phone/devices/{id}`. Payments are stored with bank SMS and other manual rows, so every
insight, the score and the Transactions page include them. The same payment seen as both a bank SMS and a UPI app
notification is kept once.
