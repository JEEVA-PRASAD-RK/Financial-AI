package com.finace.companion;

import java.net.URI;
import java.util.Locale;

/**
 * The Finace server address is typed in once, when the phone is linked
 * (Profile > Phone app on the website shows the code). Nothing is built in,
 * so one APK works for every server.
 */
public final class ApiConfig {

    private ApiConfig() { }

    /** "finace.example.com" or "https://finace.example.com/" → "https://finace.example.com"; null if unusable. */
    public static String normaliseServer(String typed) {
        if (typed == null) return null;
        String value = typed.trim();
        if (value.isEmpty()) return null;
        if (!value.contains("://")) value = "https://" + value;
        while (value.endsWith("/")) value = value.substring(0, value.length() - 1);
        try {
            URI uri = new URI(value);
            String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase(Locale.ROOT);
            String host = uri.getHost();
            if (host == null || host.isEmpty()) return null;
            // Money data only over HTTPS. Plain http only for a test server on this
            // computer, seen from the Android emulator (debug builds only).
            boolean localTest = BuildConfig.DEBUG && ("10.0.2.2".equals(host) || "localhost".equals(host));
            if (!"https".equals(scheme) && !("http".equals(scheme) && localTest)) return null;
            return value;
        } catch (Exception e) {
            return null;
        }
    }

    public static String link(String server) { return server + "/phone/link"; }

    public static String sync(String server) { return server + "/phone/sync"; }

    public static String summary(String server) { return server + "/phone/summary"; }

    public static String receipt(String server) { return server + "/phone/receipt"; }

    public static String unlink(String server) { return server + "/phone/unlink"; }
}
