package com.finace.companion;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.provider.Telephony;
import android.telephony.SmsMessage;
import android.util.Log;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class FinaceSmsReceiver extends BroadcastReceiver {
    private static final String TAG = "FinaceSmsReceiver";
    private static final ExecutorService DATABASE_EXECUTOR = Executors.newSingleThreadExecutor();

    @Override public void onReceive(Context context, Intent intent) {
        if (intent == null || !Telephony.Sms.Intents.SMS_RECEIVED_ACTION.equals(intent.getAction())) return;
        SmsMessage[] messages = Telephony.Sms.Intents.getMessagesFromIntent(intent);
        if (messages == null || messages.length == 0) return;
        Log.d(TAG, "Incoming SMS received; checking for a transaction.");
        StringBuilder body = new StringBuilder();
        String sender = messages[0].getOriginatingAddress();
        long timestamp = messages[0].getTimestampMillis();
        // Banks send from short codes like VK-HDFCBK. A message from a person's
        // phone number ("sent you Rs 500") is not a bank record.
        if (sender != null && sender.replaceAll("[\\s+-]", "").matches("\\d{10,}")) return;
        for (SmsMessage message : messages) {
            if (message != null) body.append(message.getMessageBody());
        }
        TransactionParser.ParsedTransaction parsed = TransactionParser.parse(sender, body.toString());
        if (parsed == null) {
            Log.d(TAG, "SMS did not match transaction parsing rules.");
            return;
        }
        Log.d(TAG, "Transaction SMS parsed; saving transaction locally.");

        String from = sender == null ? "unknown" : sender;
        String key = digest(from + "|" + timestamp + "|" + body);
        TransactionEntity entity = new TransactionEntity(
                parsed.amount, parsed.type, parsed.accountLast4, parsed.reference,
                parsed.counterparty, "ANDROID_SMS:" + from, key, timestamp);
        Context appContext = context.getApplicationContext();
        // Android may stop the app as soon as onReceive returns; this keeps it
        // alive until the payment is saved.
        PendingResult pending = goAsync();
        DATABASE_EXECUTOR.execute(() -> {
            try {
                long id = FinaceDatabase.getDatabase(appContext).transactionDao().insert(entity);
                if (id != -1) {
                    Log.d(TAG, "Transaction saved locally; queuing sync.");
                    SyncScheduler.enqueue(appContext);
                } else {
                    Log.d(TAG, "Duplicate SMS transaction ignored.");
                }
            } catch (Exception e) {
                Log.e(TAG, "Could not save a parsed bank message", e);
            } finally {
                pending.finish();
            }
        });
    }

    private static String digest(String value) {
        try {
            byte[] bytes = MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8));
            StringBuilder result = new StringBuilder();
            for (byte b : bytes) result.append(String.format(java.util.Locale.ROOT, "%02x", b));
            return result.toString();
        } catch (Exception e) {
            throw new IllegalStateException("Could not create SMS duplicate key", e);
        }
    }
}
