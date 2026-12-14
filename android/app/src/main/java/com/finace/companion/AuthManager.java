package com.finace.companion;

import android.content.Context;
import android.content.SharedPreferences;

import androidx.security.crypto.EncryptedSharedPreferences;
import androidx.security.crypto.MasterKey;

/**
 * Keeps this phone's link to a Finace account, encrypted on the phone.
 * The phone key can add transactions and read a few totals (what is left in a
 * budget, safe to spend today). It can't sign in or read transactions, and
 * removing the phone in Profile on the website stops it at once.
 */
public class AuthManager {

    private static final String PREF_NAME = "finace_secure_auth";
    private static final String TOKEN_KEY = "phone_key";
    private static final String SERVER_KEY = "server";
    private static final String EMAIL_KEY = "user_email";
    private static final String UNLINKED_KEY = "unlinked_by_server";

    private final SharedPreferences preferences;

    public AuthManager(Context context) throws Exception {
        MasterKey masterKey = new MasterKey.Builder(context)
                .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
                .build();
        preferences = EncryptedSharedPreferences.create(
                context,
                PREF_NAME,
                masterKey,
                EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
                EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
        );
    }

    public void saveLink(String server, String token, String email) {
        preferences.edit()
                .putString(SERVER_KEY, server)
                .putString(TOKEN_KEY, token)
                .putString(EMAIL_KEY, email)
                .putBoolean(UNLINKED_KEY, false)
                .apply();
    }

    public String getToken() { return preferences.getString(TOKEN_KEY, null); }

    public String getServer() { return preferences.getString(SERVER_KEY, null); }

    public String getEmail() { return preferences.getString(EMAIL_KEY, null); }

    public boolean isLinked() {
        String token = getToken();
        String server = getServer();
        return token != null && !token.isEmpty() && server != null && !server.isEmpty();
    }

    /** True when the server said the key no longer works (the phone was removed on the website). */
    public boolean wasUnlinkedByServer() { return preferences.getBoolean(UNLINKED_KEY, false); }

    public void unlink(boolean byServer) {
        String server = getServer();
        preferences.edit().clear()
                .putString(SERVER_KEY, server)
                .putBoolean(UNLINKED_KEY, byServer)
                .apply();
    }
}
