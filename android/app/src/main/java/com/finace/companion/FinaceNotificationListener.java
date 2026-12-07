
package com.finace.companion;

import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;
import android.util.Log;
import android.os.Bundle;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class FinaceNotificationListener
        extends NotificationListenerService {

    private static final String TAG = "FinaceListener";

    private final ExecutorService databaseExecutor =
            Executors.newSingleThreadExecutor();

    @Override
    public void onListenerConnected() {
        super.onListenerConnected();
        Log.d(TAG, "Finace notification listener connected!");
    }

    @Override
    public void onNotificationPosted(StatusBarNotification sbn) {
        super.onNotificationPosted(sbn);

        if (sbn == null || sbn.getNotification() == null) {
            return;
        }

        String packageName = sbn.getPackageName();

        if (packageName == null || packageName.equals(getPackageName()) || !PaymentApps.isAllowed(packageName)) {
            return; // only payment and bank apps; never chats or shopping offers
        }
        if ((sbn.getNotification().flags & android.app.Notification.FLAG_GROUP_SUMMARY) != 0) {
            return; // a group summary repeats the notifications under it
        }

        if (sbn.getNotification().extras == null) {
            return;
        }

        CharSequence titleValue =
                sbn.getNotification().extras.getCharSequence("android.title");

        Bundle extras = sbn.getNotification().extras;
        CharSequence messageValue = extras.getCharSequence("android.text");
        CharSequence bigTextValue = extras.getCharSequence("android.bigText");
        CharSequence subTextValue = extras.getCharSequence("android.subText");

        String title = titleValue == null ? "" : titleValue.toString();
        StringBuilder messageBuilder = new StringBuilder();
        appendUnique(messageBuilder, messageValue);
        appendUnique(messageBuilder, bigTextValue);
        appendUnique(messageBuilder, subTextValue);
        CharSequence[] textLines = extras.getCharSequenceArray("android.textLines");
        if (textLines != null) {
            for (CharSequence line : textLines) appendUnique(messageBuilder, line);
        }
        String message = messageBuilder.toString();

        TransactionParser.ParsedTransaction transaction =
                TransactionParser.parse(title, message);

        if (transaction == null) {
            Log.d(TAG, "Not a recognized transaction notification.");
            return;
        }

        long timestamp = sbn.getPostTime();

        String deduplicationKey = createDeduplicationKey(
                packageName,
                sbn.getKey(),
                title,
                message,
                timestamp
        );

        TransactionEntity entity = new TransactionEntity(
                transaction.amount,
                transaction.type,
                transaction.accountLast4,
                transaction.reference,
                transaction.counterparty,
                packageName,
                deduplicationKey,
                timestamp
        );

        databaseExecutor.execute(() -> {
            try {
                long result = FinaceDatabase
                        .getDatabase(getApplicationContext())
                        .transactionDao()
                        .insert(entity);

                if (result == -1) {
                    Log.d(TAG, "Duplicate transaction ignored.");
                } else {
                    Log.d(TAG, "Transaction saved locally!");
                    Log.d(TAG, "Transaction ID: " + result);
                    SyncScheduler.enqueue(getApplicationContext());
                }

            } catch (Exception e) {
                Log.e(TAG, "Failed to save transaction locally.", e);
            }
        });
    }

    private static void appendUnique(StringBuilder target, CharSequence value) {
        if (value == null) return;
        String candidate = value.toString().trim();
        if (candidate.isEmpty() || target.toString().contains(candidate)) return;
        if (target.length() > 0) target.append(' ');
        target.append(candidate);
    }

    private String createDeduplicationKey(
            String packageName,
            String notificationKey,
            String title,
            String message,
            long timestamp
    ) {
        try {
            String input = packageName + "|"
                    + notificationKey + "|"
                    + title + "|"
                    + message + "|"
                    + timestamp;

            MessageDigest digest = MessageDigest.getInstance("SHA-256");

            byte[] hash = digest.digest(
                    input.getBytes(StandardCharsets.UTF_8)
            );

            StringBuilder result = new StringBuilder();

            for (byte b : hash) {
                result.append(String.format("%02x", b));
            }

            return result.toString();

        } catch (Exception e) {
            throw new IllegalStateException(
                    "Unable to create transaction key", e
            );
        }
    }

    @Override
    public void onListenerDisconnected() {
        super.onListenerDisconnected();
        Log.w(TAG, "Finace notification listener disconnected!");
    }

    @Override
    public void onDestroy() {
        databaseExecutor.shutdown();
        super.onDestroy();
    }
}
