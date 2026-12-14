package com.finace.companion;

import android.content.Context;
import android.os.SystemClock;

import androidx.annotation.NonNull;
import androidx.biometric.BiometricManager;
import androidx.biometric.BiometricPrompt;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.FragmentActivity;

/** Optional lock: the phone's own fingerprint, face or PIN. Finace never sees any of them. */
public final class AppLock {

    private static final String PREFS = "finace_lock";
    private static final int WAYS = BiometricManager.Authenticators.BIOMETRIC_WEAK | BiometricManager.Authenticators.DEVICE_CREDENTIAL;
    private static final long STAYS_OPEN_MS = 30_000; // a quick look at another app doesn't lock it
    private static long leftAt = -1; // -1: not opened since the app started

    private AppLock() { }

    public static boolean possible(Context context) {
        return BiometricManager.from(context).canAuthenticate(WAYS) == BiometricManager.BIOMETRIC_SUCCESS;
    }

    public static boolean isOn(Context context) {
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean("on", false);
    }

    public static void set(Context context, boolean on) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean("on", on).apply();
    }

    public static boolean mustAsk(Context context) {
        // No fingerprint and no PIN on the phone any more: there is nothing left to ask for.
        if (!isOn(context) || !possible(context)) return false;
        return leftAt < 0 || SystemClock.elapsedRealtime() - leftAt > STAYS_OPEN_MS;
    }

    public static void left() { leftAt = SystemClock.elapsedRealtime(); }

    public static void ask(FragmentActivity activity, String why, Runnable yes, Runnable no) {
        BiometricPrompt prompt = new BiometricPrompt(activity, ContextCompat.getMainExecutor(activity),
                new BiometricPrompt.AuthenticationCallback() {
                    @Override public void onAuthenticationSucceeded(@NonNull BiometricPrompt.AuthenticationResult result) {
                        left();
                        yes.run();
                    }
                    @Override public void onAuthenticationError(int code, @NonNull CharSequence message) { no.run(); }
                });
        prompt.authenticate(new BiometricPrompt.PromptInfo.Builder()
                .setTitle("Finace").setSubtitle(why).setAllowedAuthenticators(WAYS).build());
    }
}
