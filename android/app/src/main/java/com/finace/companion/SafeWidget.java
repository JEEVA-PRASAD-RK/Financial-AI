package com.finace.companion;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.widget.RemoteViews;

import org.json.JSONObject;

/**
 * Home screen widget: what is safe to spend today. It keeps only the last
 * totals the server sent, never a list of payments.
 */
public class SafeWidget extends AppWidgetProvider {

    private static final String PREFS = "finace_totals";

    private static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    @Override
    public void onUpdate(Context context, AppWidgetManager manager, int[] ids) {
        draw(context);
        SyncScheduler.refreshTotals(context); // about once an hour, and when it is added
    }

    /** New totals from the server; a null or "allowed": false answer empties the widget. */
    public static void save(Context context, JSONObject totals) {
        SharedPreferences.Editor edit = prefs(context).edit().clear();
        if (totals != null && totals.optBoolean("allowed", true)) {
            edit.putBoolean("ready", totals.optBoolean("ready"))
                    .putFloat("safe", (float) totals.optDouble("safe_today", 0))
                    .putString("state", totals.optString("state", ""))
                    .putFloat("spent", (float) totals.optDouble("spent_month", 0))
                    .putString("day", java.time.LocalDate.now().toString());
        } else if (totals != null) {
            edit.putBoolean("off", true);
        }
        edit.apply();
        draw(context);
    }

    public static void clear(Context context) { save(context, null); }

    /** The big number and the line under it, for the widget and for the app's own screen. */
    public static String[] lines(Context context) {
        SharedPreferences p = prefs(context);
        if (p.getBoolean("off", false)) return new String[]{"—", "Amounts are turned off in Profile"};
        String day = p.getString("day", null);
        if (day == null) return new String[]{"—", "Open Finace to start"};
        // Yesterday's "today" must never be shown as today's.
        if (!day.equals(java.time.LocalDate.now().toString())) return new String[]{"…", "Getting today's number"};
        String spent = PaymentText.rupees(p.getFloat("spent", 0)) + " spent this month";
        String safe = PaymentText.safeToday(p.getBoolean("ready", false), p.getFloat("safe", 0));
        if (safe == null) return new String[]{PaymentText.rupees(p.getFloat("spent", 0)), "spent this month"};
        return new String[]{safe, "over".equals(p.getString("state", "")) ? "Over for this month. " + spent : "safe to spend today"};
    }

    private static void draw(Context context) {
        AppWidgetManager manager = AppWidgetManager.getInstance(context);
        int[] ids = manager.getAppWidgetIds(new ComponentName(context, SafeWidget.class));
        if (ids.length == 0) return;
        String[] text = lines(context);
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.safe_widget);
        views.setTextViewText(R.id.widgetAmount, text[0]);
        views.setTextViewText(R.id.widgetNote, text[1]);
        views.setOnClickPendingIntent(R.id.widgetRoot, PendingIntent.getActivity(context, 1,
                new Intent(context, MainActivity.class), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        manager.updateAppWidget(ids, views);
    }
}
