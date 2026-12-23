package com.finace.companion;

import android.Manifest;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.text.InputType;
import android.text.TextUtils;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.ProgressBar;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Button;
import android.widget.TextView;
import android.widget.Toast;

import androidx.appcompat.app.AlertDialog;
import androidx.activity.OnBackPressedCallback;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.app.ActivityCompat;
import androidx.core.app.NotificationManagerCompat;
import androidx.core.content.ContextCompat;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;

import com.google.android.material.bottomnavigation.BottomNavigationView;

import java.net.URI;

/** Full account experience using the same responsive pages as the desktop app. */
public class WebActivity extends AppCompatActivity {
    private static final int FILE_PICKER_REQUEST = 87;
    private static final String DEFAULT_URL = "https://whiteheart.taile6f906.ts.net/";
    private WebView webView;
    private String siteOrigin;
    private ValueCallback<Uri[]> fileCallback;
    private boolean askingToUnlock;
    private static final int SMS_PERMISSION_REQUEST = 51;
    private static final int ALERT_PERMISSION_REQUEST = 52;
    private AuthManager authManager;

    @Override protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        setContentView(R.layout.activity_web);
        View root = findViewById(R.id.webRoot);
        ViewCompat.setOnApplyWindowInsetsListener(root, (view, windowInsets) -> {
            Insets bars = windowInsets.getInsets(WindowInsetsCompat.Type.systemBars());
            int bottom = Math.max(0, bars.bottom - Math.round(8 * getResources().getDisplayMetrics().density));
            view.setPadding(bars.left, bars.top, bars.right, bottom);
            return windowInsets;
        });
        webView = findViewById(R.id.finaceWebView);
        ProgressBar progress = findViewById(R.id.webProgress);
        BottomNavigationView navigation = findViewById(R.id.mobileNavigation);

        String websiteUrl = getWebsiteUrl();
        String requestedUrl = getIntent().getStringExtra("url");
        String startUrl = requestedUrl != null && originOf(requestedUrl).equalsIgnoreCase(originOf(websiteUrl))
                ? requestedUrl : websiteUrl;
        siteOrigin = originOf(startUrl);

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(true);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setSafeBrowsingEnabled(true);
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(webView, false);
        try { authManager = new AuthManager(getApplicationContext()); } catch (Exception ignored) { }
        webView.addJavascriptInterface(new MobileActions(), "FinacePhone");

        webView.setWebViewClient(new WebViewClient() {
            @Override public void onPageFinished(WebView view, String url) {
                super.onPageFinished(view, url);
                exposePageSettings();
            }
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if (isFinaceHost(uri)) return false;
                try { startActivity(new Intent(Intent.ACTION_VIEW, uri)); }
                catch (ActivityNotFoundException ignored) { }
                return true;
            }
        });
        webView.setWebChromeClient(new WebChromeClient() {
            @Override public void onProgressChanged(WebView view, int value) {
                progress.setProgress(value);
                progress.setVisibility(value >= 100 ? View.GONE : View.VISIBLE);
            }
            @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if (fileCallback != null) fileCallback.onReceiveValue(null);
                fileCallback = callback;
                Intent chooser = params.createIntent();
                try { startActivityForResult(chooser, FILE_PICKER_REQUEST); }
                catch (ActivityNotFoundException e) { fileCallback = null; callback.onReceiveValue(null); return false; }
                return true;
            }
        });

        navigation.setOnItemSelectedListener(item -> {
            int id = item.getItemId();
            String page = id == R.id.nav_transactions ? "transactions.html"
                    : id == R.id.nav_ai ? "index.html"
                    : id == R.id.nav_profile ? "profile.html" : "Home.html";
            webView.loadUrl(siteOrigin + "/" + page);
            return true;
        });
        navigation.setSelectedItemId(R.id.nav_home);
        if (savedInstanceState == null) webView.loadUrl(startUrl);
        else webView.restoreState(savedInstanceState);

        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override public void handleOnBackPressed() {
                if (webView.canGoBack()) webView.goBack(); else finish();
            }
        });
    }

    private void exposePageSettings() {
        String js = "(function(){"
                + "function show(id,action){var b=document.getElementById(id);if(!b)return;b.hidden=false;if(b.dataset.finaceNativeBound)return;b.dataset.finaceNativeBound='1';b.addEventListener('click',function(e){e.preventDefault();window.FinacePhone[action]();});}"
                + "function bind(){show('txp-capture-settings','openCaptureSettings');show('dash-alert-settings','openAlertSettings');show('pf-connect-this-phone','openLinkDialog');var help=document.getElementById('pf-connect-help');if(help)help.hidden=false;}"
                + "bind();if(!window.__finacePhoneUiObserver&&document.body){window.__finacePhoneUiObserver=new MutationObserver(bind);window.__finacePhoneUiObserver.observe(document.body,{childList:true,subtree:true});}"
                + "})();";
        webView.evaluateJavascript(js, null);
    }

    public final class MobileActions {
        @JavascriptInterface public void openCaptureSettings() { runOnUiThread(WebActivity.this::showCaptureSettings); }
        @JavascriptInterface public void openAlertSettings() { runOnUiThread(WebActivity.this::showAlertSettings); }
        @JavascriptInterface public void openLinkDialog() { runOnUiThread(WebActivity.this::showPhoneLinkDialog); }
    }

    private boolean notificationCaptureEnabled() {
        return NotificationManagerCompat.getEnabledListenerPackages(this).contains(getPackageName());
    }

    private void showCaptureSettings() {
        String sms = ContextCompat.checkSelfPermission(this, Manifest.permission.RECEIVE_SMS) == PackageManager.PERMISSION_GRANTED
                ? "Bank SMS capture · On" : "Bank SMS capture · Turn on";
        String alerts = notificationCaptureEnabled() ? "Payment app capture · On" : "Payment app capture · Turn on";
        new AlertDialog.Builder(this)
                .setTitle("Transaction capture")
                .setItems(new String[]{sms, alerts}, (dialog, which) -> {
                    if (which == 0) requestSmsCapture(); else requestNotificationCapture();
                })
                .setNegativeButton("Done", null)
                .show();
    }

    private void requestSmsCapture() {
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECEIVE_SMS) == PackageManager.PERMISSION_GRANTED) {
            Toast.makeText(this, "Bank SMS capture is on.", Toast.LENGTH_SHORT).show();
        } else {
            ActivityCompat.requestPermissions(this, new String[]{Manifest.permission.RECEIVE_SMS}, SMS_PERMISSION_REQUEST);
        }
    }

    private void requestNotificationCapture() {
        if (notificationCaptureEnabled()) {
            Toast.makeText(this, "Payment app capture is on.", Toast.LENGTH_SHORT).show();
        } else {
            startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS));
        }
    }

    private void showAlertSettings() {
        if (Alerts.on(this)) {
            new AlertDialog.Builder(this).setTitle("Payment alerts are on")
                    .setMessage("Finace can show an alert when it captures a payment.")
                    .setPositiveButton("Done", null)
                    .setNeutralButton("Notification settings", (d, w) -> openAppNotificationSettings())
                    .show();
            return;
        }
        new AlertDialog.Builder(this).setTitle("Turn on payment alerts")
                .setMessage("Allow Finace notifications so payment alerts can appear on this phone.")
                .setNegativeButton("Not now", null)
                .setPositiveButton("Turn on", (d, w) -> requestPaymentAlerts())
                .show();
    }

    private void requestPaymentAlerts() {
        if (Alerts.on(this)) return;
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            ActivityCompat.requestPermissions(this, new String[]{Manifest.permission.POST_NOTIFICATIONS}, ALERT_PERMISSION_REQUEST);
        } else {
            openAppNotificationSettings();
        }
    }

    private void openAppNotificationSettings() {
        startActivity(new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                .putExtra(Settings.EXTRA_APP_PACKAGE, getPackageName()));
    }

    private void showPhoneLinkDialog() {
        if (authManager == null) {
            Toast.makeText(this, "Secure phone storage is unavailable on this device.", Toast.LENGTH_LONG).show();
            return;
        }
        if (authManager.isLinked()) {
            String current = TextUtils.isEmpty(authManager.getEmail()) ? "another Finace account" : authManager.getEmail();
            new AlertDialog.Builder(this).setTitle("This phone is already connected")
                    .setMessage("It is linked to " + current + ". Reconnecting will replace that link and clear captured payments still waiting to sync, to keep them out of the wrong account.")
                    .setNegativeButton("Cancel", null)
                    .setPositiveButton("Reconnect", (d, w) -> showPhoneLinkForm(true))
                    .show();
        } else {
            showPhoneLinkForm(false);
        }
    }

    private void showPhoneLinkForm(boolean replacing) {
        LinearLayout form = new LinearLayout(this);
        form.setOrientation(LinearLayout.VERTICAL);
        int pad = Math.round(22 * getResources().getDisplayMetrics().density);
        form.setPadding(pad, pad, pad, 0);
        TextView note = new TextView(this);
        note.setText(replacing
                ? "Reconnect this phone to a different Finace account? Unsent captured payments on this phone will be cleared to prevent them being added to the wrong account."
                : "Enter the secure address and one-time code shown in Profile → Phone app on the account you want this phone to use.");
        form.addView(note);

        EditText server = new EditText(this);
        server.setSingleLine(true);
        server.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        server.setHint("Finace server address");
        String currentServer = authManager.getServer();
        server.setText(currentServer == null ? "https://whiteheart.taile6f906.ts.net:8443" : currentServer);
        form.addView(server);

        EditText code = new EditText(this);
        code.setSingleLine(true);
        code.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        code.setHint("One-time link code");
        form.addView(code);

        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle("Connect this phone")
                .setView(form)
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Connect", null)
                .create();
        dialog.setOnShowListener(ignored -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            String normalized = ApiConfig.normaliseServer(server.getText().toString());
            String inviteCode = code.getText().toString().trim();
            if (normalized == null) { server.setError("Use an HTTPS Finace address."); return; }
            if (inviteCode.replaceAll("[^A-Za-z0-9]", "").length() < 8) { code.setError("Enter the 8-character code."); return; }
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);
            Toast.makeText(this, "Connecting this phone…", Toast.LENGTH_SHORT).show();
            String deviceName = (Build.MANUFACTURER + " " + Build.MODEL).trim();
            ApiClient.link(normalized, inviteCode, deviceName, new ApiClient.ApiCallback() {
                @Override public void onSuccess(org.json.JSONObject response) {
                    String token = response.optString("token", "");
                    if (token.isEmpty()) { onError("The server did not return a phone key."); return; }
                    if (replacing && authManager.isLinked()) ApiClient.unlink(authManager.getServer(), authManager.getToken());
                    authManager.saveLink(normalized, token, response.optString("email", ""));
                    if (replacing) {
                        FinaceDatabase.getDatabase(getApplicationContext()).transactionDao().deleteAll();
                    }
                    runOnUiThread(() -> {
                        dialog.dismiss();
                        SyncScheduler.enqueue(WebActivity.this);
                        SyncScheduler.refreshTotals(WebActivity.this);
                        Toast.makeText(WebActivity.this, "Phone connected to Finace.", Toast.LENGTH_LONG).show();
                    });
                }
                @Override public void onError(String error) {
                    runOnUiThread(() -> {
                        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(true);
                        Toast.makeText(WebActivity.this, error, Toast.LENGTH_LONG).show();
                    });
                }
            });
        }));
        dialog.show();
    }

    @Override protected void onStart() {
        super.onStart();
        if (AppLock.mustAsk(this) && !askingToUnlock) {
            askingToUnlock = true;
            AppLock.ask(this, "Unlock Finace", () -> askingToUnlock = false, () -> {
                askingToUnlock = false;
                finish();
            });
        }
    }

    @Override protected void onStop() {
        super.onStop();
        AppLock.left();
    }

    private String getWebsiteUrl() {
        String saved = getSharedPreferences("finace_mobile", MODE_PRIVATE).getString("website_url", null);
        if (saved != null && saved.startsWith("https://")) return saved;
        try {
            AuthManager auth = new AuthManager(getApplicationContext());
            String server = auth.getServer();
            if (server != null && server.startsWith("https://")) {
                // Phone capture uses the API listener at :8443; the website is served on HTTPS :443.
                return server.replaceFirst(":8443/?$", "").replaceAll("/$", "") + "/Home.html";
            }
        } catch (Exception ignored) { }
        return DEFAULT_URL + "Home.html";
    }

    private boolean isFinaceHost(Uri uri) {
        if (uri == null || !"https".equalsIgnoreCase(uri.getScheme())) return false;
        String requestedOrigin = uri.getScheme() + "://" + uri.getAuthority();
        return requestedOrigin.equalsIgnoreCase(siteOrigin)
                || "whiteheart.taile6f906.ts.net".equalsIgnoreCase(uri.getHost());
    }

    private static String originOf(String url) {
        try {
            URI uri = URI.create(url);
            return uri.getScheme() + "://" + uri.getRawAuthority();
        } catch (Exception e) { return DEFAULT_URL.substring(0, DEFAULT_URL.length() - 1); }
    }

    @Override protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == FILE_PICKER_REQUEST && fileCallback != null) {
            Uri[] result = WebChromeClient.FileChooserParams.parseResult(resultCode, data);
            fileCallback.onReceiveValue(result);
            fileCallback = null;
        }
    }

    @Override protected void onDestroy() {
        if (fileCallback != null) fileCallback.onReceiveValue(null);
        if (webView != null) webView.destroy();
        super.onDestroy();
    }

    @Override public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == SMS_PERMISSION_REQUEST) {
            Toast.makeText(this, grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED
                    ? "Bank SMS capture is on." : "Bank SMS capture was not enabled.", Toast.LENGTH_LONG).show();
        } else if (requestCode == ALERT_PERMISSION_REQUEST) {
            Toast.makeText(this, Alerts.on(this) ? "Payment alerts are on." : "Payment alerts are still off.", Toast.LENGTH_LONG).show();
        }
    }
}
