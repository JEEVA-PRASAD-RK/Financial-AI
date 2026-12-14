package com.finace.companion;

import android.content.Context;

import androidx.annotation.NonNull;
import androidx.work.Worker;
import androidx.work.WorkerParameters;

import org.json.JSONArray;
import org.json.JSONObject;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;

public class TransactionSyncWorker extends Worker {
    private static final int BATCH = 200;
    private static final long ALERT_FOR_MS = 6L * 60 * 60 * 1000;
    private static final long KEEP_SENT_MS = 30L * 24 * 60 * 60 * 1000;

    public TransactionSyncWorker(@NonNull Context context, @NonNull WorkerParameters params) {
        super(context, params);
    }

    @NonNull @Override
    public Result doWork() {
        AuthManager auth;
        try {
            auth = new AuthManager(getApplicationContext());
        } catch (Exception e) {
            return Result.failure();
        }
        if (!auth.isLinked()) return Result.success();
        TransactionDao dao = FinaceDatabase.getDatabase(getApplicationContext()).transactionDao();
        try {
            List<TransactionEntity> pending = dao.getPendingTransactions();
            for (int offset = 0; offset < pending.size(); offset += BATCH) {
                List<TransactionEntity> batch = new ArrayList<>(pending.subList(offset, Math.min(offset + BATCH, pending.size())));
                JSONArray json = new JSONArray();
                for (TransactionEntity transaction : batch) json.put(toJson(transaction));
                JSONObject answer = ApiClient.sync(auth.getServer(), auth.getToken(), json);
                for (TransactionEntity transaction : batch) dao.markAsSynced(transaction.id);
                tell(answer, batch);
            }
            // Sent payments aren't needed on the phone for long.
            dao.deleteSyncedBefore(System.currentTimeMillis() - KEEP_SENT_MS);
            return Result.success();
        } catch (ApiClient.UnlinkedException e) {
            // Removed on the website (or the key stopped working): stop trying and
            // keep the queue; the app asks to link again and sends it then.
            auth.unlink(true);
            SafeWidget.clear(getApplicationContext());
            return Result.failure();
        } catch (Exception e) {
            return getRunAttemptCount() < 20 ? Result.retry() : Result.failure();
        }
    }

    /** The second line of the payment alert, and fresh numbers for the widget. */
    private void tell(JSONObject answer, List<TransactionEntity> batch) {
        JSONArray messages = answer.optJSONArray("messages");
        for (int i = 0; messages != null && i < messages.length(); i++) {
            JSONObject m = messages.optJSONObject(i);
            int at = m == null ? -1 : m.optInt("ref", -1);
            // Old payments that only now found a connection stay quiet.
            if (at < 0 || at >= batch.size() || System.currentTimeMillis() - batch.get(at).timestamp > ALERT_FOR_MS) continue;
            Alerts.answer(getApplicationContext(), batch.get(at).id, m.optString("title"), m.optString("body"), m.optString("level"));
        }
        JSONObject totals = answer.optJSONObject("summary");
        if (totals != null) SafeWidget.save(getApplicationContext(), totals);
    }

    private JSONObject toJson(TransactionEntity transaction) throws Exception {
        String origin = transaction.sourcePackage == null ? "" : transaction.sourcePackage;
        boolean sms = origin.startsWith("ANDROID_SMS:");
        String sender = sms ? origin.substring("ANDROID_SMS:".length()) : origin;
        return new JSONObject()
                .put("amount", transaction.amount)
                .put("txn_type", transaction.type)
                .put("merchant", transaction.counterparty == null ? "" : transaction.counterparty)
                .put("description", sms ? "Bank SMS" : "Payment app notification")
                .put("sender", sender.length() > 80 ? sender.substring(0, 80) : sender)
                .put("txn_date", Instant.ofEpochMilli(transaction.timestamp).toString())
                .put("source", sms ? "ANDROID_SMS" : "ANDROID_NOTIFICATION")
                .put("reference", transaction.reference == null ? JSONObject.NULL : transaction.reference)
                .put("status", "SUCCESS")
                .put("account_mask", transaction.accountLast4 == null || transaction.accountLast4.isEmpty()
                        ? JSONObject.NULL : "XX" + transaction.accountLast4);
    }
}
