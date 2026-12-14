package com.finace.companion;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;

import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;
import androidx.core.content.ContextCompat;

/**
 * "₹240 at Swiggy", the moment the bank's message arrives. It shows at once,
 * without waiting for the internet; when the server answers, the same alert
 * quietly gets its second line: "₹1,160 left for food this month".
 */
public final class Alerts {

    private static final String PAYMENTS = "payments";
    private static final String OVER = "over_budget";

    private Alerts() { }

    public static boolean allowed(Context context) {
        return Build.VERSION.SDK_INT < 33
                || ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED;
    }

    /** Alerts can also be switched off in Android's own settings. */
    public static boolean on(Context context) {
        return allowed(context) && NotificationManagerCompat.from(context).areNotificationsEnabled();
    }

    private static void channels(Context context) {
        NotificationChannel payments = new NotificationChannel(PAYMENTS, "Payments", NotificationManager.IMPORTANCE_DEFAULT);
        payments.setDescription("A soft buzz when Finace sees a payment");
        payments.setSound(null, null);
        payments.enableVibration(true);
        payments.setVibrationPattern(new long[]{0, 35});
        NotificationChannel over = new NotificationChannel(OVER, "Over budget", NotificationManager.IMPORTANCE_DEFAULT);
        over.setDescription("A longer buzz when a payment takes you over a budget");
        over.setSound(null, null);
        over.enableVibration(true);
        over.setVibrationPattern(new long[]{0, 60, 90, 220});
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        manager.createNotificationChannel(payments);
        manager.createNotificationChannel(over);
    }

    /** Straight away, from what the phone itself knows. */
    public static void payment(Context context, long id, TransactionEntity t) {
        show(context, (int) id, PaymentText.title(t.amount, t.type, t.counterparty), "Adding it to Finace", "ok", false);
    }

    /** The server's answer, on the same alert: no second buzz, unless this payment went over a budget. */
    public static void answer(Context context, int id, String title, String body, String level) {
        show(context, id, title, body, level, true);
    }

    private static void show(Context context, int id, String title, String body, String level, boolean update) {
        if (!on(context)) return;
        channels(context);
        boolean over = "over".equals(level);
        PendingIntent open = PendingIntent.getActivity(context, 0,
                new Intent(context, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP),
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        int colour = over ? 0xFFE5484D : 0xFF5F3BF2;
        // A locked screen that hides private alerts shows only this.
        Notification locked = new NotificationCompat.Builder(context, PAYMENTS)
                .setSmallIcon(R.drawable.ic_notification).setColor(colour).setContentTitle("New payment in Finace").build();
        Notification alert = new NotificationCompat.Builder(context, over ? OVER : PAYMENTS)
                .setSmallIcon(R.drawable.ic_notification)
                .setColor(colour)
                .setContentTitle(title)
                .setContentText(body)
                .setStyle(new NotificationCompat.BigTextStyle().bigText(body))
                .setContentIntent(open)
                .setAutoCancel(true)
                .setOnlyAlertOnce(!over)
                .setSilent(update && !over)
                .setCategory(NotificationCompat.CATEGORY_STATUS)
                .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
                .setPublicVersion(locked)
                .build();
        try {
            NotificationManagerCompat.from(context).notify(id, alert);
        } catch (SecurityException ignored) { } // permission taken away a moment ago
    }
}
