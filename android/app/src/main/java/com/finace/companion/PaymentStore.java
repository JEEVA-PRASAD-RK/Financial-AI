package com.finace.companion;

import android.content.Context;

/** Where every payment goes, whether it came from an SMS, an app's alert or a share: save, alert, send. */
public final class PaymentStore {

    private static final long SAME_PAYMENT_MS = 180_000; // the same window as the server

    private PaymentStore() { }

    /** Call from a background thread. Returns false when this exact message was saved before. */
    public static boolean save(Context context, TransactionEntity payment) {
        TransactionDao dao = FinaceDatabase.getDatabase(context).transactionDao();
        long id = dao.insert(payment);
        if (id == -1) return false;
        // The bank's SMS and the UPI app's alert tell of one payment: buzz once.
        boolean told = dao.countFromOthers(payment.amount, payment.type, payment.sourcePackage,
                payment.timestamp - SAME_PAYMENT_MS, payment.timestamp + SAME_PAYMENT_MS) > 0;
        if (!told && linked(context)) Alerts.payment(context, id, payment);
        SyncScheduler.enqueue(context);
        return true;
    }

    private static boolean linked(Context context) {
        try {
            return new AuthManager(context).isLinked();
        } catch (Exception e) {
            return false;
        }
    }
}
