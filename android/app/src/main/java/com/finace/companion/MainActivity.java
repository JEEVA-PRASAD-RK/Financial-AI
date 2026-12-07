package com.finace.companion;

import android.Manifest;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.text.TextUtils;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.TextView;
import android.widget.Toast;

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
    private AuthManager authManager;
    private EditText serverInput;
    private EditText codeInput;
    private Button linkButton;
    private Button unlinkButton;
    private TextView accountStatus;
    private TextView linkHelp;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        WindowCompat.enableEdgeToEdge(getWindow());
        setContentView(R.layout.activity_main);
        ViewCompat.setOnApplyWindowInsetsListener(findViewById(R.id.main), (v, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars());
            v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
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
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshState();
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
        if (!linked && authManager.getServer() != null && serverInput.getText().length() == 0) {
            serverInput.setText(authManager.getServer().replaceFirst("^https://", ""));
        }
        if (linked) {
            String who = TextUtils.isEmpty(authManager.getEmail()) ? "your Finace account" : authManager.getEmail();
            accountStatus.setText("Linked to " + who + ".\n" + captureStatus());
            SyncScheduler.enqueue(this);
        } else if (authManager.wasUnlinkedByServer()) {
            accountStatus.setText("This phone was removed from your Finace account. Make a new code in Profile > Phone app to link it again; payments waiting here will be sent then.");
        } else {
            accountStatus.setText("Not linked yet.");
        }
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
        }
    }
}
