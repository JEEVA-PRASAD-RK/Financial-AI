package com.finace.companion;

import android.content.Context;

import androidx.annotation.NonNull;
import androidx.work.Worker;
import androidx.work.WorkerParameters;

/** Fetches today's totals for the widget and the app's first screen. */
public class TotalsWorker extends Worker {

    public TotalsWorker(@NonNull Context context, @NonNull WorkerParameters params) { super(context, params); }

    @NonNull @Override
    public Result doWork() {
        AuthManager auth;
        try {
            auth = new AuthManager(getApplicationContext());
        } catch (Exception e) {
            return Result.failure();
        }
        if (!auth.isLinked()) return Result.success();
        try {
            SafeWidget.save(getApplicationContext(), ApiClient.summary(auth.getServer(), auth.getToken()));
            return Result.success();
        } catch (ApiClient.UnlinkedException e) {
            auth.unlink(true);
            SafeWidget.clear(getApplicationContext());
            return Result.failure();
        } catch (Exception e) {
            return getRunAttemptCount() < 3 ? Result.retry() : Result.failure();
        }
    }
}
