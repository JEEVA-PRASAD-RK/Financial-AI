package com.finace.companion;

import android.Manifest;
import android.appwidget.AppWidgetManager;
import android.content.ComponentName;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.text.TextUtils;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.TextView;
import android.widget.Toast;

import com.google.android.material.materialswitch.MaterialSwitch;

import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.app.ActivityCompat;
import androidx.core.app.NotificationManagerCompat;
import androidx.core.content.ContextCompat;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;

import org.json.JSONObject;

import java.util.concurrent.Executors;

public class MainActivity extends AppCompatActivity {
    private static final int SMS_PERMISSION_REQUEST = 41;
    private static final int ALERT_PERMISSION_REQUEST = 42;
    private AuthManager authManager;
    private EditText serverInput;
    private EditText codeInput;
    private Button linkButton;
    private Button unlinkButton;
    private TextView accountStatus;
    private TextView linkHelp;
    private View content;
    private View lockPanel;
    private MaterialSwitch lockSwitch;
    private boolean asking;
    private final SharedPreferences.OnSharedPreferenceChangeListener totalsChanged = (p, key) -> showTotals();

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        WindowCompat.enableEdgeToEdge(getWindow());
        setContentView(R.layout.activity_main);
        ViewCompat.setOnApplyWindowInsetsListener(findViewById(R.id.main), (v, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars());
            int space = Math.round(24 * getResources().getDisplayMetrics().density);
            v.setPadding(bars.left + space, bars.top, bars.right + space, bars.bottom + space);
            return insets;
        });

        serverInput = findViewById(R.id.serverInput);
        codeInput = findViewById(R.id.codeInput);
        linkButton = findViewById(R.id.linkButton);
        unlinkButton = findViewById(R.id.unlinkButton);
        accountStatus = findViewById(R.id.accountStatus);
        linkHelp = findViewById(R.id.linkHelp);
        Button notificationButton = findViewById(R.id.notificationButton);
        Button smsButton = findViewById(R.id.smsButton);

        try {
            authManager = new AuthManager(getApplicationContext());
        } catch (Exception e) {
            accountStatus.setText("This phone's secure storage isn't working, so Finace can't link safely. Update Android and try again.");
            linkButton.setEnabled(false);
        }

        linkButton.setOnClickListener(v -> link());
        unlinkButton.setOnClickListener(v -> new AlertDialog.Builder(this)
                .setMessage("Unlink this phone? It stops sending payments to Finace, and payments not yet sent are deleted from this phone.")
                .setPositiveButton("Unlink", (d, w) -> unlink())
                .setNegativeButton("Cancel", null)
                .show());
        notificationButton.setOnClickListener(v -> startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)));
        smsButton.setOnClickListener(v -> requestSmsPermission());

        content = findViewById(R.id.content);
        lockPanel = findViewById(R.id.lockPanel);
        lockSwitch = findViewById(R.id.lockSwitch);
        findViewById(R.id.unlockButton).setOnClickListener(v -> askToOpen());
        findViewById(R.id.alertsButton).setOnClickListener(v -> turnOnAlerts());
        findViewById(R.id.widgetButton).setOnClickListener(v -> addWidget());
        lockSwitch.setOnClickListener(v -> changeLock(lockSwitch.isChecked()));
    }

    @Override
    protected void onStart() {
        super.onStart();
        boolean lock = AppLock.isOn(this);
        // With the lock on, the recent-apps picture stays blank too.
        if (lock) getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        if (AppLock.mustAsk(this)) {
            showLocked(true);
            askToOpen();
        } else {
            showLocked(false);
        }
    }

    @Override
    protected void onStop() {
        super.onStop();
        if (lockPanel.getVisibility() != View.VISIBLE) AppLock.left();
    }

    private void showLocked(boolean locked) {
        lockPanel.setVisibility(locked ? View.VISIBLE : View.GONE);
        content.setVisibility(locked ? View.GONE : View.VISIBLE);
    }

    private void askToOpen() {
        if (asking) return;
        asking = true;
        AppLock.ask(this, "Unlock to see your money", () -> { asking = false; showLocked(false); refreshState(); }, () -> asking = false);
    }

    private void changeLock(boolean on) {
        lockSwitch.setChecked(!on); // until the phone says it's you
        if (!AppLock.possible(this)) {
            Toast.makeText(this, "Set up a fingerprint, face or PIN in Android settings first.", Toast.LENGTH_LONG).show();
            return;
        }
        AppLock.ask(this, on ? "Turn on the lock" : "Turn off the lock", () -> {
            AppLock.set(this, on);
            lockSwitch.setChecked(on);
            if (on) getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
            else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_SECURE);
        }, () -> { });
    }

    private void turnOnAlerts() {
        if (Alerts.on(this)) {
            Toast.makeText(this, "Payment alerts are on.", Toast.LENGTH_LONG).show();
        } else if (!Alerts.allowed(this) && !asksNoMore()) {
            ActivityCompat.requestPermissions(this, new String[]{Manifest.permission.POST_NOTIFICATIONS}, ALERT_PERMISSION_REQUEST);
        } else {
            startActivity(new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, getPackageName()));
        }
    }

    /** After two refusals Android shows no question any more; only its settings page helps then. */
    private boolean asksNoMore() {
        return getPreferences(MODE_PRIVATE).getBoolean("alerts_refused", false)
                && !ActivityCompat.shouldShowRequestPermissionRationale(this, Manifest.permission.POST_NOTIFICATIONS);
    }

    private void addWidget() {
        AppWidgetManager manager = AppWidgetManager.getInstance(this);
        if (!manager.isRequestPinAppWidgetSupported()
                || !manager.requestPinAppWidget(new ComponentName(this, SafeWidget.class), null, null)) {
            Toast.makeText(this, "Hold an empty spot on your home screen, tap Widgets, then Finace.", Toast.LENGTH_LONG).show();
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshState();
        getSharedPreferences("finace_totals", MODE_PRIVATE).registerOnSharedPreferenceChangeListener(totalsChanged);
    }

    @Override
    protected void onPause() {
        super.onPause();
        getSharedPreferences("finace_totals", MODE_PRIVATE).unregisterOnSharedPreferenceChangeListener(totalsChanged);
    }

    private void link() {
        String server = ApiConfig.normaliseServer(serverInput.getText().toString());
        String code = codeInput.getText().toString().trim();
        if (server == null) {
            Toast.makeText(this, "Type the Finace address, like finace.example.com (it must use https).", Toast.LENGTH_LONG).show();
            return;
        }
        if (TextUtils.isEmpty(code) || code.replaceAll("[^A-Za-z0-9]", "").length() < 8) {
            Toast.makeText(this, "Type the 8-character code from Profile > Phone app.", Toast.LENGTH_LONG).show();
            return;
        }
        linkButton.setEnabled(false);
        accountStatus.setText("Linking…");
        String deviceName = (Build.MANUFACTURER + " " + Build.MODEL).trim();
        ApiClient.link(server, code, deviceName, new ApiClient.ApiCallback() {
            @Override public void onSuccess(JSONObject response) {
                String token = response.optString("token", "");
                if (token.isEmpty()) { onError("The server's answer didn't include a phone key."); return; }
                authManager.saveLink(server, token, response.optString("email", ""));
                runOnUiThread(() -> {
                    codeInput.setText("");
                    refreshState();
                    SyncScheduler.enqueue(MainActivity.this);
                    Toast.makeText(MainActivity.this, "Linked. New payments will show up in Finace.", Toast.LENGTH_LONG).show();
                    if (!Alerts.allowed(MainActivity.this)) turnOnAlerts();
                });
            }
            @Override public void onError(String error) {
                runOnUiThread(() -> {
                    linkButton.setEnabled(true);
                    accountStatus.setText(error);
                });
            }
        });
    }

    private void unlink() {
        ApiClient.unlink(authManager.getServer(), authManager.getToken());
        authManager.unlink(false);
        SafeWidget.clear(getApplicationContext());
        Executors.newSingleThreadExecutor().execute(() ->
                FinaceDatabase.getDatabase(getApplicationContext()).transactionDao().deleteAll());
        refreshState();
        Toast.makeText(this, "Unlinked. If this phone was offline, also remove it in Profile > Phone app.", Toast.LENGTH_LONG).show();
    }

    private void refreshState() {
        if (authManager == null) return;
        boolean linked = authManager.isLinked();
        int visibleWhenOut = linked ? View.GONE : View.VISIBLE;
        serverInput.setVisibility(visibleWhenOut);
        codeInput.setVisibility(visibleWhenOut);
        linkHelp.setVisibility(visibleWhenOut);
        linkButton.setVisibility(visibleWhenOut);
        linkButton.setEnabled(true);
        unlinkButton.setVisibility(linked ? View.VISIBLE : View.GONE);
        findViewById(R.id.totals).setVisibility(linked ? View.VISIBLE : View.GONE);
        findViewById(R.id.linkTitle).setVisibility(visibleWhenOut);
        lockSwitch.setChecked(AppLock.isOn(this));
        ((Button) findViewById(R.id.alertsButton)).setText(Alerts.on(this) ? "Payment alerts are on" : "Turn on payment alerts");
        if (!linked && authManager.getServer() != null && serverInput.getText().length() == 0) {
            serverInput.setText(authManager.getServer().replaceFirst("^https://", ""));
        }
        if (linked) {
            String who = TextUtils.isEmpty(authManager.getEmail()) ? "your Finace account" : authManager.getEmail();
            accountStatus.setText("Linked to " + who + ".\n" + captureStatus());
            showTotals();
            SyncScheduler.enqueue(this);
            SyncScheduler.refreshTotals(this);
        } else if (authManager.wasUnlinkedByServer()) {
            accountStatus.setText("This phone was removed from your Finace account. Make a new code in Profile > Phone app to link it again; payments waiting here will be sent then.");
        } else {
            accountStatus.setText("Not linked yet.");
        }
    }

    private void showTotals() {
        String[] text = SafeWidget.lines(this);
        ((TextView) findViewById(R.id.totalAmount)).setText(text[0]);
        ((TextView) findViewById(R.id.totalNote)).setText(text[1]);
    }

    private String captureStatus() {
        boolean notifications = NotificationManagerCompat.getEnabledListenerPackages(this).contains(getPackageName());
        boolean sms = ContextCompat.checkSelfPermission(this, Manifest.permission.RECEIVE_SMS) == PackageManager.PERMISSION_GRANTED;
        if (notifications && sms) return "Reading bank SMS and payment app alerts.";
        if (notifications) return "Reading payment app alerts. Turn on SMS capture for bank SMS too.";
        if (sms) return "Reading bank SMS. Turn on notification access for Google Pay and PhonePe alerts too.";
        return "Turn on notification access or SMS capture below so Finace can see new payments.";
    }

    private void requestSmsPermission() {
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECEIVE_SMS) == PackageManager.PERMISSION_GRANTED) {
            Toast.makeText(this, "SMS capture is on for new bank messages.", Toast.LENGTH_LONG).show();
            return;
        }
        ActivityCompat.requestPermissions(this, new String[]{Manifest.permission.RECEIVE_SMS}, SMS_PERMISSION_REQUEST);
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(requestCode, permissions, results);
        if (requestCode == SMS_PERMISSION_REQUEST) {
            boolean granted = results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED;
            Toast.makeText(this, granted ? "SMS capture is on for new bank messages."
                    : "SMS capture is off. Payment app alerts still work.", Toast.LENGTH_LONG).show();
            refreshState();
        } else if (requestCode == ALERT_PERMISSION_REQUEST) {
            if (!Alerts.allowed(this)) getPreferences(MODE_PRIVATE).edit().putBoolean("alerts_refused", true).apply();
            refreshState();
        }
    }
}
