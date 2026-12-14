package com.finace.companion;

import android.content.Context;
import android.os.Build;

import androidx.work.Constraints;
import androidx.work.ExistingWorkPolicy;
import androidx.work.NetworkType;
import androidx.work.OneTimeWorkRequest;
import androidx.work.OutOfQuotaPolicy;
import androidx.work.WorkManager;

public final class SyncScheduler {
    private static final String UNIQUE_WORK = "finace-transaction-sync";
    private SyncScheduler() { }

    public static void enqueue(Context context) {
        Constraints constraints = new Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED)
                .build();
        OneTimeWorkRequest.Builder request = new OneTimeWorkRequest.Builder(TransactionSyncWorker.class)
                .setConstraints(constraints);
        // At once, so "what is left" follows the payment alert within seconds.
        // Before Android 12 this would need a permanent notification, so there it runs as normal work.
        if (Build.VERSION.SDK_INT >= 31) request.setExpedited(OutOfQuotaPolicy.RUN_AS_NON_EXPEDITED_WORK_REQUEST);
        WorkManager.getInstance(context.getApplicationContext())
                .enqueueUniqueWork(UNIQUE_WORK, ExistingWorkPolicy.APPEND_OR_REPLACE, request.build());
    }

    /** Today's totals, for the widget and the first screen. */
    public static void refreshTotals(Context context) {
        OneTimeWorkRequest request = new OneTimeWorkRequest.Builder(TotalsWorker.class)
                .setConstraints(new Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .build();
        WorkManager.getInstance(context.getApplicationContext())
                .enqueueUniqueWork("finace-totals", ExistingWorkPolicy.REPLACE, request);
    }
}
